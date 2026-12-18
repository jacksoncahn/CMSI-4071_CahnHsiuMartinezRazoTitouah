-- Migration 007: the job runner (daemon).
--
-- Adds:
--   - the `daemon` role, the job runner's login (password set by hand after
--     this migration, never in the repo);
--   - the `worker` schema with the daemon's functions (direct Postgres
--     connection, not exposed through the Data API);
--   - public.simulation_runs (one row per "Run" click, pinned to a version)
--     and public.simulation_results (one row per finished run), readable by
--     their owners through api.simulation_runs and api.simulation_results;
--   - a simulation status worked out from the facts instead of stored:
--     incomplete, ready, queued, running, finished or failed (see the
--     api.simulations view below);
--   - user actions: api.submit_simulation (ready -> queued),
--     api.cancel_simulation_run (queued -> ready), api.stop_simulation_run
--     (running -> stop requested; the daemon stops it -> ready) and
--     api.acknowledge_run (finished/failed -> ready);
--   - crash recovery: runs whose heartbeat stops are re-queued, and failed
--     after 3 attempts;
--   - private.schema_migrations, a record of which migrations have run.
--
-- Safety check on the role: if a role named "daemon" already exists with any
-- extra power (superuser, BYPASSRLS, CREATEROLE, CREATEDB) or any role
-- membership, stop. A role created in the Neon console has all of these
-- (it joins neon_superuser); delete it through the Neon API first.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'daemon') THEN
    CREATE ROLE daemon NOLOGIN;
  ELSIF EXISTS (
    SELECT 1 FROM pg_catalog.pg_roles
    WHERE rolname = 'daemon'
      AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb)
  ) OR EXISTS (
    SELECT 1
    FROM pg_catalog.pg_auth_members AS m
    JOIN pg_catalog.pg_roles AS member ON member.oid = m.member
    JOIN pg_catalog.pg_roles AS parent ON parent.oid = m.roleid
    WHERE member.rolname = 'daemon'
  ) THEN
    RAISE EXCEPTION USING ERRCODE = '42501',
      MESSAGE = 'Role daemon already exists with extra privileges or role memberships ';
  END IF;
END
$$;

-- The role is created without login here; login is switched on at the end of
-- this migration. Both checks above were tested against a clean role and a
-- role with extra privileges.

-- Folder for database objects with daemon functions in worker
CREATE SCHEMA worker;
GRANT USAGE ON SCHEMA worker TO daemon;

-- The stored status column (reserved since 001, always 'unknown') is replaced
-- by a status the api.simulations view works out on every read, so it can
-- never fall out of date. The view is recreated below, after the runs table.
DROP VIEW api.simulations;
ALTER TABLE public.simulations DROP COLUMN status;


CREATE TABLE public.simulation_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  simulation_id uuid NOT NULL
    REFERENCES public.simulations (id) ON DELETE CASCADE,
  simulation_version integer NOT NULL,
  -- cancelled: the user cancelled it while queued, or stopped it while
  -- running (stop_requested_at is then set).
  status text NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued', 'running', 'finished', 'failed', 'cancelled')),
  requested_at timestamptz NOT NULL DEFAULT now(),
  claimed_by text
    CHECK (claimed_by ~ '^[A-Za-z0-9_.-]{1,64}$'),
  claimed_at timestamptz,
  -- How many times a worker has taken this run. Crash recovery re-queues a
  -- run whose heartbeat stopped, until it has been tried 3 times.
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  heartbeat_at timestamptz,
  current_step text
    CHECK (current_step ~ '^[a-z0-9_-]{1,50}$'),
  finished_at timestamptz,
  error_message text
    CHECK (char_length(error_message) <= 2000),
  -- The user asked to stop this running run; the daemon sees it on its next
  -- heartbeat, stops GROMACS and confirms (status -> cancelled).
  stop_requested_at timestamptz,
  -- The user has seen this finished or failed run; the simulation then shows
  -- as ready again. The run and its results are kept.
  acknowledged_at timestamptz,

  FOREIGN KEY (simulation_id, simulation_version)
    REFERENCES public.simulation_versions (simulation_id, version_number)
    ON DELETE CASCADE,
  CHECK ((claimed_by IS NULL) = (claimed_at IS NULL)),
  -- Queued runs are unclaimed; running, finished and failed runs were
  -- claimed; a cancelled run may be either (cancelled queued, or stopped).
  CHECK (status <> 'queued' OR claimed_at IS NULL),
  CHECK (status NOT IN ('running', 'finished', 'failed') OR claimed_at IS NOT NULL),
  CHECK ((finished_at IS NOT NULL) = (status IN ('finished', 'failed', 'cancelled'))),
  CHECK (stop_requested_at IS NULL OR claimed_at IS NOT NULL),
  CHECK (acknowledged_at IS NULL OR status IN ('finished', 'failed'))
);

-- One queued-or-running run per simulation.
CREATE UNIQUE INDEX simulation_runs_one_active_idx
  ON public.simulation_runs (simulation_id)
  WHERE status IN ('queued', 'running');

-- FIFO claim order.
CREATE INDEX simulation_runs_queue_idx
  ON public.simulation_runs (requested_at, id)
  WHERE status = 'queued';

CREATE INDEX simulation_runs_simulation_idx
  ON public.simulation_runs (simulation_id, requested_at DESC);

CREATE TABLE public.simulation_results (
  run_id uuid PRIMARY KEY
    REFERENCES public.simulation_runs (id) ON DELETE CASCADE,
  simulation_id uuid NOT NULL
    REFERENCES public.simulations (id) ON DELETE CASCADE,
  simulation_version integer NOT NULL,

  exit_code integer NOT NULL,
  failed_step text
    CHECK (failed_step ~ '^[a-z0-9_-]{1,50}$'),
  started_at timestamptz NOT NULL,
  finished_at timestamptz NOT NULL,
  runtime_seconds double precision
    GENERATED ALWAYS AS (extract(epoch FROM finished_at - started_at)::double precision) STORED,
  gromacs_version text
    CHECK (gromacs_version ~ '^[A-Za-z0-9 ._+()-]{1,50}$'),

  simulated_time_ps double precision CHECK (simulated_time_ps >= 0),
  final_potential_energy_kj_mol double precision,
  average_temperature_k double precision CHECK (average_temperature_k > 0),
  average_pressure_bar double precision,
  average_density_kg_m3 double precision CHECK (average_density_kg_m3 > 0),

    summary jsonb NOT NULL DEFAULT '{}'::jsonb
    CHECK (jsonb_typeof(summary) = 'object' AND pg_column_size(summary) <= 65536),

      log_tail text CHECK (char_length(log_tail) <= 20000),

  recorded_at timestamptz NOT NULL DEFAULT now(),

  CHECK (finished_at >= started_at),
  CHECK (exit_code <> 0 OR failed_step IS NULL)
);

CREATE INDEX simulation_results_simulation_idx
  ON public.simulation_results (simulation_id);


ALTER TABLE public.simulation_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.simulation_results ENABLE ROW LEVEL SECURITY;

CREATE POLICY simulation_runs_read_own
  ON public.simulation_runs
  FOR SELECT
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.simulations
      WHERE simulations.id = simulation_runs.simulation_id
        AND simulations.owner_user_id = (SELECT api.current_user_id())
    )
  );

CREATE POLICY simulation_results_read_own
  ON public.simulation_results
  FOR SELECT
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.simulations
      WHERE simulations.id = simulation_results.simulation_id
        AND simulations.owner_user_id = (SELECT api.current_user_id())
    )
  );

CREATE VIEW api.simulation_runs
WITH (security_invoker = true)
AS
SELECT
  id,
  simulation_id,
  simulation_version,
  status,
  requested_at,
  claimed_at,
  attempts,
  heartbeat_at,
  current_step,
  finished_at,
  error_message,
  stop_requested_at,
  acknowledged_at
FROM public.simulation_runs;

CREATE VIEW api.simulation_results
WITH (security_invoker = true)
AS
SELECT
  run_id,
  simulation_id,
  simulation_version,
  exit_code,
  failed_step,
  started_at,
  finished_at,
  runtime_seconds,
  gromacs_version,
  simulated_time_ps,
  final_potential_energy_kj_mol,
  average_temperature_k,
  average_pressure_bar,
  average_density_kg_m3,
  summary,
  log_tail,
  recorded_at
FROM public.simulation_results;

GRANT SELECT ON public.simulation_runs, public.simulation_results TO authenticated;
GRANT SELECT ON api.simulation_runs, api.simulation_results TO authenticated;

-- Same columns as in 006, with status now worked out from the latest run:
--   queued / running       the latest run is queued or running
--   finished / failed      the latest run ended that way, the user has not
--                          acknowledged it, and the simulation has not been
--                          edited since that run's version
--   ready / incomplete     otherwise, from is_complete
-- latest_run_id lets the frontend act on that run (cancel, stop,
-- acknowledge); stop_requested is true while a stop waits for the daemon
-- (show "Stopping...").
CREATE VIEW api.simulations
WITH (security_invoker = true)
AS
SELECT
  s.id,
  s.sim_name,
  CASE
    WHEN r.status IN ('queued', 'running') THEN r.status
    WHEN r.status IN ('finished', 'failed')
      AND r.acknowledged_at IS NULL
      AND r.simulation_version = s.current_version THEN r.status
    WHEN s.is_complete THEN 'ready'
    ELSE 'incomplete'
  END AS status,
  r.id AS latest_run_id,
  (r.status = 'running' AND r.stop_requested_at IS NOT NULL) IS TRUE AS stop_requested,
  s.current_version,
  s.gromacs_version,
  s.protein_id,
  s.protein_metadata_entry_id,
  s.protein_metadata_title,
  s.protein_metadata_deposited_atom_count,
  s.protein_metadata_experimental_method,
  s.protein_metadata_molecular_weight,
  s.protein_metadata_pdbx_database_id_doi,
  s.protein_metadata_citation_title,
  s.protein_metadata_pdbx_keywords,
  s.protein_metadata_initial_release_date,
  s.protein_metadata_revision_date,
  s.clean_protein,
  s.force_field,
  s.water_model,
  s.box_type,
  s.box_distance,
  s.positive_ion,
  s.negative_ion,
  s.solvent_group,
  s.ion_concentration,
  s.neutralize_system,
  s.use_gpu,
  s.equilibration_options,
  s.verification_temperature,
  s.verification_pressure,
  s.verification_system_volume,
  s.verification_density,
  s.enable_max_ions_warning,
  s.max_ion_warnings,
  s.enable_max_minimization_warning,
  s.max_minimization_warnings,
  s.enable_max_equilibration_warning,
  s.max_equilibration_warnings,
  s.enable_run_simulation_warning,
  s.max_run_simulation_warnings,
  s.temperature_k,
  s.pressure_bar,
  s.nvt_length_ps,
  s.npt_length_ps,
  s.production_length_ns,
  s.frame_interval_ps,
  s.time_step_fs,
  s.bond_constraints,
  s.minimization_algorithm,
  s.minimization_force_tolerance,
  s.minimization_max_steps,
  s.thermostat,
  s.thermostat_tau_ps,
  s.barostat,
  s.barostat_tau_ps,
  s.compressibility,
  s.restrain_protein,
  s.energy_interval_ps,
  s.cutoff_nm,
  s.created_at,
  s.updated_at,
  s.is_complete
FROM public.simulations AS s
LEFT JOIN LATERAL (
  SELECT lr.id, lr.status, lr.simulation_version, lr.stop_requested_at, lr.acknowledged_at
  FROM public.simulation_runs AS lr
  WHERE lr.simulation_id = s.id
  ORDER BY lr.requested_at DESC, lr.id DESC
  LIMIT 1
) AS r ON true;

GRANT SELECT ON api.simulations TO authenticated;

CREATE FUNCTION private.assert_daemon()
RETURNS void
LANGUAGE plpgsql
STABLE
SET search_path = ''
AS $$
BEGIN
  IF NOT pg_catalog.pg_has_role(session_user, 'daemon', 'USAGE') THEN
    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Daemon role required';
  END IF;
END;
$$;

CREATE FUNCTION private.assert_worker_name(p_worker_name text)
RETURNS void
LANGUAGE plpgsql
IMMUTABLE
SET search_path = ''
AS $$
BEGIN
  IF p_worker_name IS NULL OR p_worker_name !~ '^[A-Za-z0-9_.-]{1,64}$' THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = 'worker_name must be 1-64 letters, numbers, ".", "_" or "-"';
  END IF;
END;
$$;

CREATE FUNCTION private.expect_json_type(p_value jsonb, p_key text, p_type text)
RETURNS void
LANGUAGE plpgsql
IMMUTABLE
SET search_path = ''
AS $$
BEGIN
  IF p_value ? p_key
    AND jsonb_typeof(p_value -> p_key) <> 'null'
    AND jsonb_typeof(p_value -> p_key) <> p_type THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = format('results.%s must be a JSON %s', p_key, p_type);
  END IF;
END;
$$;

-- Crash recovery. A running run whose heartbeat is older than
-- p_stale_after_seconds is assumed lost (the worker crashed, lost its
-- connection or was shut down). It goes back to the queue, keeping its place,
-- unless it has already been tried 3 times; then it fails, so a run that
-- crashes the worker every time cannot loop forever. A lost run the user had
-- asked to stop is cancelled instead of re-queued. A worker that comes back
-- after its run was recovered gets 409 on its next call and must stop.
-- Returns {"requeued": [run ids], "failed": [run ids], "cancelled": [run ids]}.
CREATE FUNCTION private.recover_stale_runs(p_stale_after_seconds integer)
RETURNS jsonb
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  -- ASSUMPTION: attempts before a lost run is failed.
  c_max_attempts constant integer := 3;
  v_requeued jsonb := '[]'::jsonb;
  v_failed jsonb := '[]'::jsonb;
  v_cancelled jsonb := '[]'::jsonb;
  v_run record;
BEGIN
  FOR v_run IN
    SELECT r.id, r.simulation_id, r.attempts, r.stop_requested_at
    FROM public.simulation_runs AS r
    WHERE r.status = 'running'
      AND r.heartbeat_at < now() - make_interval(secs => p_stale_after_seconds)
    ORDER BY r.heartbeat_at, r.id
    FOR UPDATE SKIP LOCKED
  LOOP
    IF v_run.stop_requested_at IS NOT NULL THEN
      UPDATE public.simulation_runs
      SET status = 'cancelled',
          finished_at = now()
      WHERE id = v_run.id;
      v_cancelled := v_cancelled || to_jsonb(v_run.id);
    ELSIF v_run.attempts >= c_max_attempts THEN
      UPDATE public.simulation_runs
      SET status = 'failed',
          finished_at = now(),
          error_message = format(
            'The job runner stopped responding during this run %s times; giving up',
            v_run.attempts
          )
      WHERE id = v_run.id;
      v_failed := v_failed || to_jsonb(v_run.id);
    ELSE
      UPDATE public.simulation_runs
      SET status = 'queued',
          claimed_by = NULL,
          claimed_at = NULL,
          heartbeat_at = NULL,
          current_step = NULL
      WHERE id = v_run.id;
      v_requeued := v_requeued || to_jsonb(v_run.id);
    END IF;
  END LOOP;

  RETURN jsonb_build_object(
    'requeued', v_requeued, 'failed', v_failed, 'cancelled', v_cancelled
  );
END;
$$;

REVOKE EXECUTE ON FUNCTION private.assert_daemon() FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION private.assert_worker_name(text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION private.expect_json_type(jsonb, text, text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION private.recover_stale_runs(integer) FROM PUBLIC;

-- ---------------------------------------------------------------------------
-- User RPCs (Data API, role authenticated)
-- ---------------------------------------------------------------------------

-- Queues the caller's simulation at expected_version, which must be its
-- current version and complete. Returns
-- {"run_id", "simulation_id", "version", "status": "queued"}.
-- 404 not found / not yours; 409 stale version or already queued/running;
-- 400 incomplete settings or too many active runs.
CREATE FUNCTION api.submit_simulation(
  simulation_id uuid,
  expected_version integer
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  -- ASSUMPTION: per-user cap on queued + running runs, for shared hardware.
  c_max_active_runs constant integer := 3;
  v_user text := (SELECT auth.user_id());
  v_sim public.simulations%ROWTYPE;
  v_run_id uuid;
BEGIN
  IF v_user IS NULL THEN
    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Sign-in required';
  END IF;

  SELECT * INTO v_sim
  FROM public.simulations AS s
  WHERE s.id = submit_simulation.simulation_id
    AND s.owner_user_id = v_user
  FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION USING ERRCODE = 'PT404', MESSAGE = 'Simulation not found';
  END IF;

  IF v_sim.current_version <> submit_simulation.expected_version THEN
    RAISE EXCEPTION USING ERRCODE = 'PT409',
      MESSAGE = 'Simulation has a newer version; reload and try again';
  END IF;

  IF NOT v_sim.is_complete THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = 'Simulation settings are incomplete';
  END IF;

  IF EXISTS (
    SELECT 1 FROM public.simulation_runs AS r
    WHERE r.simulation_id = v_sim.id
      AND r.status IN ('queued', 'running')
  ) THEN
    RAISE EXCEPTION USING ERRCODE = 'PT409',
      MESSAGE = 'Simulation is already queued or running';
  END IF;

  IF (
    SELECT count(*)
    FROM public.simulation_runs AS r
    JOIN public.simulations AS s ON s.id = r.simulation_id
    WHERE s.owner_user_id = v_user
      AND r.status IN ('queued', 'running')
  ) >= c_max_active_runs THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = format('At most %s simulations can be queued or running at once', c_max_active_runs);
  END IF;

  INSERT INTO public.simulation_runs (simulation_id, simulation_version)
  VALUES (v_sim.id, v_sim.current_version)
  RETURNING id INTO v_run_id;

  RETURN jsonb_build_object(
    'run_id', v_run_id,
    'simulation_id', v_sim.id,
    'version', v_sim.current_version,
    'status', 'queued'
  );
END;
$$;

-- Cancels the caller's run if it is still queued (queued -> ready). A running
-- run is stopped with api.stop_simulation_run instead.
CREATE FUNCTION api.cancel_simulation_run(run_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_user text := (SELECT auth.user_id());
  v_run public.simulation_runs%ROWTYPE;
BEGIN
  IF v_user IS NULL THEN
    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Sign-in required';
  END IF;

  SELECT r.* INTO v_run
  FROM public.simulation_runs AS r
  JOIN public.simulations AS s ON s.id = r.simulation_id
  WHERE r.id = cancel_simulation_run.run_id
    AND s.owner_user_id = v_user
  FOR UPDATE OF r;

  IF NOT FOUND THEN
    RAISE EXCEPTION USING ERRCODE = 'PT404', MESSAGE = 'Run not found';
  END IF;

  IF v_run.status <> 'queued' THEN
    RAISE EXCEPTION USING ERRCODE = 'PT409',
      MESSAGE = format('Only queued runs can be cancelled (this run is %s)', v_run.status);
  END IF;

  UPDATE public.simulation_runs
  SET status = 'cancelled', finished_at = now()
  WHERE id = v_run.id;

  RETURN jsonb_build_object('run_id', v_run.id, 'status', 'cancelled');
END;
$$;

-- Asks the daemon to stop the caller's running run. The run stays running
-- (api.simulations shows stop_requested) until the daemon sees the request on
-- its next heartbeat, stops GROMACS and confirms; then it is cancelled and the
-- simulation is ready again. If the run finishes before the daemon notices,
-- it simply finishes. Asking twice is harmless. Returns
-- {"run_id", "status": "running", "stop_requested": true}.
-- 404 not found / not yours; 409 not running.
CREATE FUNCTION api.stop_simulation_run(run_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_user text := (SELECT auth.user_id());
  v_run public.simulation_runs%ROWTYPE;
BEGIN
  IF v_user IS NULL THEN
    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Sign-in required';
  END IF;

  SELECT r.* INTO v_run
  FROM public.simulation_runs AS r
  JOIN public.simulations AS s ON s.id = r.simulation_id
  WHERE r.id = stop_simulation_run.run_id
    AND s.owner_user_id = v_user
  FOR UPDATE OF r;

  IF NOT FOUND THEN
    RAISE EXCEPTION USING ERRCODE = 'PT404', MESSAGE = 'Run not found';
  END IF;

  IF v_run.status <> 'running' THEN
    RAISE EXCEPTION USING ERRCODE = 'PT409',
      MESSAGE = format('Only running runs can be stopped (this run is %s)', v_run.status);
  END IF;

  UPDATE public.simulation_runs
  SET stop_requested_at = COALESCE(stop_requested_at, now())
  WHERE id = v_run.id;

  RETURN jsonb_build_object('run_id', v_run.id, 'status', 'running', 'stop_requested', true);
END;
$$;

-- Marks the caller's finished or failed run as seen (finished/failed ->
-- ready). The run and its results are kept. Acknowledging twice is harmless.
-- Returns {"run_id", "status", "acknowledged": true}.
-- 404 not found / not yours; 409 not finished or failed.
CREATE FUNCTION api.acknowledge_run(run_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_user text := (SELECT auth.user_id());
  v_run public.simulation_runs%ROWTYPE;
BEGIN
  IF v_user IS NULL THEN
    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Sign-in required';
  END IF;

  SELECT r.* INTO v_run
  FROM public.simulation_runs AS r
  JOIN public.simulations AS s ON s.id = r.simulation_id
  WHERE r.id = acknowledge_run.run_id
    AND s.owner_user_id = v_user
  FOR UPDATE OF r;

  IF NOT FOUND THEN
    RAISE EXCEPTION USING ERRCODE = 'PT404', MESSAGE = 'Run not found';
  END IF;

  IF v_run.status NOT IN ('finished', 'failed') THEN
    RAISE EXCEPTION USING ERRCODE = 'PT409',
      MESSAGE = format('Only finished or failed runs can be acknowledged (this run is %s)', v_run.status);
  END IF;

  UPDATE public.simulation_runs
  SET acknowledged_at = COALESCE(acknowledged_at, now())
  WHERE id = v_run.id;

  RETURN jsonb_build_object('run_id', v_run.id, 'status', v_run.status, 'acknowledged', true);
END;
$$;

REVOKE EXECUTE ON FUNCTION api.submit_simulation(uuid, integer) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION api.cancel_simulation_run(uuid) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION api.stop_simulation_run(uuid) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION api.acknowledge_run(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION api.submit_simulation(uuid, integer) TO authenticated;
GRANT EXECUTE ON FUNCTION api.cancel_simulation_run(uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION api.stop_simulation_run(uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION api.acknowledge_run(uuid) TO authenticated;

-- ---------------------------------------------------------------------------
-- Daemon RPCs (direct connection, role daemon)
-- ---------------------------------------------------------------------------

-- Read-only peek at the queue, oldest first. Claiming is a separate call.
-- Returns a JSON array of {"run_id", "simulation_id", "simulation_version",
-- "requested_at"}.
CREATE FUNCTION worker.daemon_get_pending_simulations(p_limit integer DEFAULT 20)
RETURNS jsonb
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  PERFORM private.assert_daemon();

  IF p_limit IS NULL OR p_limit < 1 OR p_limit > 100 THEN
    RAISE EXCEPTION USING ERRCODE = '22023', MESSAGE = 'p_limit must be 1-100';
  END IF;

  RETURN COALESCE((
    SELECT jsonb_agg(
      jsonb_build_object(
        'run_id', q.id,
        'simulation_id', q.simulation_id,
        'simulation_version', q.simulation_version,
        'requested_at', q.requested_at
      )
      ORDER BY q.requested_at, q.id
    )
    FROM (
      SELECT r.id, r.simulation_id, r.simulation_version, r.requested_at
      FROM public.simulation_runs AS r
      JOIN public.simulation_versions AS v
        ON v.simulation_id = r.simulation_id
       AND v.version_number = r.simulation_version
      WHERE r.status = 'queued'
        AND v.is_complete
      ORDER BY r.requested_at, r.id
      LIMIT p_limit
    ) AS q
  ), '[]'::jsonb);
END;
$$;

-- Re-queues (or, after 3 attempts, fails) runs whose heartbeat is older than
-- p_stale_after_seconds (1 to 86400; default 10 minutes). daemon_claim_simulation
-- already does this with the default before claiming, so a worker only needs
-- to call it directly to use a different threshold (for example, in tests).
CREATE FUNCTION worker.daemon_recover_stale_runs(p_stale_after_seconds integer DEFAULT 600)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  PERFORM private.assert_daemon();

  IF p_stale_after_seconds IS NULL
    OR p_stale_after_seconds < 1 OR p_stale_after_seconds > 86400 THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = 'p_stale_after_seconds must be 1-86400';
  END IF;

  RETURN private.recover_stale_runs(p_stale_after_seconds);
END;
$$;

-- Atomically claims the oldest queued run for this worker and returns it with
-- the pinned version's settings, or NULL when the queue is empty. Concurrent
-- workers never get the same run (FOR UPDATE SKIP LOCKED). Before claiming, it
-- recovers runs with no heartbeat for 10 minutes.
--
-- The worker must send a heartbeat (daemon_update_status 'running') at least
-- every minute while it holds a run, including during long GROMACS steps, or
-- the run will be taken back. Use a worker name that is unique per process
-- start (for example host-pid), so a worker that restarts never mistakes an
-- old run for its own.
--
-- Returns {"run_id", "simulation_id", "simulation_version", "requested_at",
-- "claimed_at", "sim_name", "simulation_created_at", "version_created_at",
-- "is_complete", "settings": <snake_case settings columns of that version>}.
CREATE FUNCTION worker.daemon_claim_simulation(p_worker_name text)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  -- ASSUMPTION: a run with no heartbeat for this long is lost.
  c_stale_after_seconds constant integer := 600;
  v_run public.simulation_runs%ROWTYPE;
  v_version jsonb;
  v_sim_created_at timestamptz;
BEGIN
  PERFORM private.assert_daemon();
  PERFORM private.assert_worker_name(p_worker_name);
  PERFORM private.recover_stale_runs(c_stale_after_seconds);

  SELECT r.* INTO v_run
  FROM public.simulation_runs AS r
  JOIN public.simulation_versions AS v
    ON v.simulation_id = r.simulation_id
   AND v.version_number = r.simulation_version
  WHERE r.status = 'queued'
    AND v.is_complete
  ORDER BY r.requested_at, r.id
  LIMIT 1
  FOR UPDATE OF r SKIP LOCKED;

  IF NOT FOUND THEN
    RETURN NULL;
  END IF;

  UPDATE public.simulation_runs
  SET status = 'running',
      claimed_by = p_worker_name,
      claimed_at = now(),
      attempts = attempts + 1,
      heartbeat_at = now(),
      current_step = NULL
  WHERE id = v_run.id
  RETURNING * INTO v_run;

  SELECT to_jsonb(v.*) INTO v_version
  FROM public.simulation_versions AS v
  WHERE v.simulation_id = v_run.simulation_id
    AND v.version_number = v_run.simulation_version;

  SELECT s.created_at INTO v_sim_created_at
  FROM public.simulations AS s
  WHERE s.id = v_run.simulation_id;

  RETURN jsonb_build_object(
    'run_id', v_run.id,
    'simulation_id', v_run.simulation_id,
    'simulation_version', v_run.simulation_version,
    'requested_at', v_run.requested_at,
    'claimed_at', v_run.claimed_at,
    'sim_name', v_version ->> 'sim_name',
    'simulation_created_at', v_sim_created_at,
    'version_created_at', v_version -> 'created_at',
    'is_complete', v_version -> 'is_complete',
    'settings', v_version - ARRAY[
      'id', 'simulation_id', 'version_number', 'sim_name',
      'script_generator_version', 'changed_fields', 'change_summary',
      'is_complete', 'created_at'
    ]
  );
END;
$$;

-- Changes a run this worker holds. p_status:
--   'running'    heartbeat; optionally records p_current_step (e.g. 'minimization')
--   'failed'     gives up without results; p_error_message required
--   'cancelled'  confirms the user's stop request after stopping GROMACS;
--                only allowed once the user has asked to stop
--   'queued'     releases the claim (e.g. graceful shutdown before starting);
--                if the user has asked to stop, the run is cancelled instead
-- Returns {"run_id", "status", "stop_requested"}. When stop_requested is true
-- on a heartbeat, stop GROMACS and call again with 'cancelled'.
-- 404 unknown run; 409 the run is not running on this worker.
CREATE FUNCTION worker.daemon_update_status(
  p_run_id uuid,
  p_worker_name text,
  p_status text,
  p_current_step text DEFAULT NULL,
  p_error_message text DEFAULT NULL
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_run public.simulation_runs%ROWTYPE;
  v_status text := p_status;
BEGIN
  PERFORM private.assert_daemon();
  PERFORM private.assert_worker_name(p_worker_name);

  SELECT * INTO v_run
  FROM public.simulation_runs AS r
  WHERE r.id = p_run_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION USING ERRCODE = 'PT404', MESSAGE = 'Run not found';
  END IF;

  IF v_run.status <> 'running' OR v_run.claimed_by IS DISTINCT FROM p_worker_name THEN
    RAISE EXCEPTION USING ERRCODE = 'PT409',
      MESSAGE = format('Run is %s and not running on this worker', v_run.status);
  END IF;

  -- Handing back a run the user wants stopped would only queue it again.
  IF p_status = 'queued' AND v_run.stop_requested_at IS NOT NULL THEN
    v_status := 'cancelled';
  END IF;

  IF v_status = 'running' THEN
    UPDATE public.simulation_runs
    SET heartbeat_at = now(),
        current_step = COALESCE(p_current_step, current_step)
    WHERE id = p_run_id;
  ELSIF v_status = 'failed' THEN
    IF p_error_message IS NULL OR btrim(p_error_message) = '' THEN
      RAISE EXCEPTION USING ERRCODE = '22023',
        MESSAGE = 'p_error_message is required when failing a run';
    END IF;
    UPDATE public.simulation_runs
    SET status = 'failed',
        finished_at = now(),
        heartbeat_at = now(),
        current_step = COALESCE(p_current_step, current_step),
        error_message = left(p_error_message, 2000)
    WHERE id = p_run_id;
  ELSIF v_status = 'cancelled' THEN
    IF v_run.stop_requested_at IS NULL THEN
      RAISE EXCEPTION USING ERRCODE = '22023',
        MESSAGE = 'A run can only be cancelled after the user asks to stop it';
    END IF;
    UPDATE public.simulation_runs
    SET status = 'cancelled',
        finished_at = now(),
        heartbeat_at = now(),
        current_step = COALESCE(p_current_step, current_step)
    WHERE id = p_run_id;
  ELSIF v_status = 'queued' THEN
    -- A deliberate hand-back is not a lost attempt.
    UPDATE public.simulation_runs
    SET status = 'queued',
        attempts = GREATEST(attempts - 1, 0),
        claimed_by = NULL,
        claimed_at = NULL,
        heartbeat_at = NULL,
        current_step = NULL
    WHERE id = p_run_id;
  ELSE
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = 'p_status must be running, failed, cancelled or queued';
  END IF;

  RETURN jsonb_build_object(
    'run_id', p_run_id,
    'status', v_status,
    'stop_requested', v_run.stop_requested_at IS NOT NULL
  );
END;
$$;

-- Records a run's results and finishes it in one transaction: exit_code 0
-- makes the run finished, anything else failed. Idempotent: if this worker
-- already recorded results for the run (e.g. the commit succeeded but the
-- reply was lost), it returns the existing outcome with "already_recorded".
--
-- p_results keys (unknown keys are rejected):
--   exit_code (int, required), started_at, finished_at (ISO timestamps,
--   required), failed_step, gromacs_version, error_message, log_tail (text),
--   simulated_time_ps, final_potential_energy_kj_mol, average_temperature_k,
--   average_pressure_bar, average_density_kg_m3 (numbers), summary (object).
CREATE FUNCTION worker.daemon_add_sim_results(
  p_run_id uuid,
  p_worker_name text,
  p_results jsonb
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_allowed text[] := ARRAY[
    'exit_code', 'started_at', 'finished_at', 'failed_step', 'gromacs_version',
    'error_message', 'log_tail', 'simulated_time_ps',
    'final_potential_energy_kj_mol', 'average_temperature_k',
    'average_pressure_bar', 'average_density_kg_m3', 'summary'
  ];
  v_numbers text[] := ARRAY[
    'exit_code', 'simulated_time_ps', 'final_potential_energy_kj_mol',
    'average_temperature_k', 'average_pressure_bar', 'average_density_kg_m3'
  ];
  v_strings text[] := ARRAY[
    'started_at', 'finished_at', 'failed_step', 'gromacs_version',
    'error_message', 'log_tail'
  ];
  v_key text;
  v_unknown text;
  v_run public.simulation_runs%ROWTYPE;
  v_exit_code integer;
  v_status text;
  v_error text;
BEGIN
  PERFORM private.assert_daemon();
  PERFORM private.assert_worker_name(p_worker_name);

  IF jsonb_typeof(p_results) IS DISTINCT FROM 'object' THEN
    RAISE EXCEPTION USING ERRCODE = '22023', MESSAGE = 'results must be an object';
  END IF;

  SELECT string_agg(k, ', ' ORDER BY k) INTO v_unknown
  FROM jsonb_object_keys(p_results) AS k
  WHERE k <> ALL (v_allowed);
  IF v_unknown IS NOT NULL THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = format('Unknown results fields: %s', v_unknown);
  END IF;

  FOREACH v_key IN ARRAY v_numbers LOOP
    PERFORM private.expect_json_type(p_results, v_key, 'number');
  END LOOP;
  FOREACH v_key IN ARRAY v_strings LOOP
    PERFORM private.expect_json_type(p_results, v_key, 'string');
  END LOOP;
  PERFORM private.expect_json_type(p_results, 'summary', 'object');

  IF p_results -> 'exit_code' IS NULL OR jsonb_typeof(p_results -> 'exit_code') = 'null'
    OR p_results ->> 'started_at' IS NULL OR p_results ->> 'finished_at' IS NULL THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = 'results require exit_code, started_at and finished_at';
  END IF;

  SELECT * INTO v_run
  FROM public.simulation_runs AS r
  WHERE r.id = p_run_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION USING ERRCODE = 'PT404', MESSAGE = 'Run not found';
  END IF;

  IF v_run.claimed_by IS DISTINCT FROM p_worker_name THEN
    RAISE EXCEPTION USING ERRCODE = 'PT409',
      MESSAGE = format('Run is %s and not held by this worker', v_run.status);
  END IF;

  IF v_run.status IN ('finished', 'failed') AND EXISTS (
    SELECT 1 FROM public.simulation_results AS res WHERE res.run_id = p_run_id
  ) THEN
    RETURN jsonb_build_object(
      'run_id', p_run_id, 'status', v_run.status, 'already_recorded', true
    );
  END IF;

  IF v_run.status <> 'running' THEN
    RAISE EXCEPTION USING ERRCODE = 'PT409',
      MESSAGE = format('Run is %s and not running on this worker', v_run.status);
  END IF;

  v_exit_code := (p_results ->> 'exit_code')::integer;

  INSERT INTO public.simulation_results (
    run_id, simulation_id, simulation_version,
    exit_code, failed_step, started_at, finished_at, gromacs_version,
    simulated_time_ps, final_potential_energy_kj_mol, average_temperature_k,
    average_pressure_bar, average_density_kg_m3, summary, log_tail
  )
  VALUES (
    v_run.id, v_run.simulation_id, v_run.simulation_version,
    v_exit_code,
    p_results ->> 'failed_step',
    (p_results ->> 'started_at')::timestamptz,
    (p_results ->> 'finished_at')::timestamptz,
    p_results ->> 'gromacs_version',
    (p_results ->> 'simulated_time_ps')::double precision,
    (p_results ->> 'final_potential_energy_kj_mol')::double precision,
    (p_results ->> 'average_temperature_k')::double precision,
    (p_results ->> 'average_pressure_bar')::double precision,
    (p_results ->> 'average_density_kg_m3')::double precision,
    COALESCE(NULLIF(p_results -> 'summary', 'null'::jsonb), '{}'::jsonb),
    p_results ->> 'log_tail'
  );

  IF v_exit_code = 0 THEN
    v_status := 'finished';
    v_error := NULL;
  ELSE
    v_status := 'failed';
    v_error := COALESCE(
      NULLIF(btrim(p_results ->> 'error_message'), ''),
      format('GROMACS workflow exited with code %s', v_exit_code)
    );
  END IF;

  UPDATE public.simulation_runs
  SET status = v_status,
      finished_at = now(),
      heartbeat_at = now(),
      current_step = COALESCE(p_results ->> 'failed_step', current_step),
      error_message = left(v_error, 2000)
  WHERE id = p_run_id;

  RETURN jsonb_build_object(
    'run_id', p_run_id, 'status', v_status, 'already_recorded', false
  );
END;
$$;

REVOKE EXECUTE ON FUNCTION worker.daemon_get_pending_simulations(integer) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION worker.daemon_claim_simulation(text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION worker.daemon_update_status(uuid, text, text, text, text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION worker.daemon_add_sim_results(uuid, text, jsonb) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION worker.daemon_get_pending_simulations(integer) TO daemon;
GRANT EXECUTE ON FUNCTION worker.daemon_claim_simulation(text) TO daemon;
GRANT EXECUTE ON FUNCTION worker.daemon_update_status(uuid, text, text, text, text) TO daemon;
GRANT EXECUTE ON FUNCTION worker.daemon_add_sim_results(uuid, text, jsonb) TO daemon;

REVOKE EXECUTE ON FUNCTION worker.daemon_recover_stale_runs(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION worker.daemon_recover_stale_runs(integer) TO daemon;

-- ---------------------------------------------------------------------------
-- Migration record
-- ---------------------------------------------------------------------------

-- Which migrations have run on this database. Every migration from 008 on
-- ends by inserting its own row. 001-006 ran before this table existed, so
-- their applied_at is unknown (NULL), except 006 (2026-12-06 on data-api-dev).
-- Not exposed: no grants to authenticated or daemon.
CREATE TABLE private.schema_migrations (
  version integer PRIMARY KEY,
  name text NOT NULL UNIQUE,
  applied_at timestamptz DEFAULT now()
);

INSERT INTO private.schema_migrations (version, name, applied_at) VALUES
  (1, '001_initial_schema', NULL),
  (2, '002_data_api_read_surface', NULL),
  (3, '003_write_functions', NULL),
  (4, '004_require_user_id', NULL),
  (5, '005_drop_stored_scripts', NULL),
  (6, '006_mdp_settings', '2026-12-06'),
  (7, '007_daemon_job_runner', now());

-- ---------------------------------------------------------------------------
-- Daemon login
-- ---------------------------------------------------------------------------

-- The job runner logs in as daemon itself (one runner machine, so no
-- separate login role). The password is NOT set here: after applying, the
-- project owner runs ALTER ROLE daemon PASSWORD '...' by hand and stores it
-- only in the runner's configuration. Until then daemon cannot log in.
ALTER ROLE daemon LOGIN;