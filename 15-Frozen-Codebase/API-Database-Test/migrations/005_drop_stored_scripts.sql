-- Stop storing generated scripts.
--
-- Decision (2026-11-07): scripts are never stored. The frontend generates the
-- script from the saved settings whenever it is shown, as the local-storage
-- version already does, and a future job runner will generate its own from
-- settings with trusted code. Not storing scripts removes untrusted code from
-- the database entirely and keeps settings as the only source of truth.
--
-- script_generator_version stays: it records which version of the frontend's
-- generator the user had when saving, so the app can tell when regenerating
-- the script today may give a different result. It is informational only.
--
-- The functions change signature (generated_script is removed), so they are
-- dropped and recreated rather than replaced. The versions view selects the
-- column, so it is recreated too.

DROP FUNCTION api.create_simulation(text, jsonb, text, text);
DROP FUNCTION api.update_simulation(uuid, integer, jsonb, text, text);
DROP FUNCTION private.snapshot_version(uuid, text, text, text[], text);

DROP VIEW api.simulation_versions;

ALTER TABLE public.simulation_versions
  DROP CONSTRAINT simulation_versions_script_pair_check,
  DROP CONSTRAINT simulation_versions_script_length_check,
  DROP COLUMN generated_script,
  ADD CONSTRAINT simulation_versions_script_generator_version_length_check
    CHECK (char_length(script_generator_version) <= 50);

COMMENT ON COLUMN public.simulation_versions.script_generator_version IS
  'Version of the frontend script generator the user had when saving. '
  'Informational only; scripts are never stored.';

CREATE VIEW api.simulation_versions
WITH (security_invoker = true)
AS
SELECT
  id,
  simulation_id,
  version_number,
  sim_name,
  gromacs_version,
  protein_id,
  protein_metadata_entry_id,
  protein_metadata_title,
  protein_metadata_deposited_atom_count,
  protein_metadata_experimental_method,
  protein_metadata_molecular_weight,
  protein_metadata_pdbx_database_id_doi,
  protein_metadata_citation_title,
  protein_metadata_pdbx_keywords,
  protein_metadata_initial_release_date,
  protein_metadata_revision_date,
  clean_protein,
  force_field,
  water_model,
  box_type,
  box_distance,
  positive_ion,
  negative_ion,
  solvent_group,
  ion_concentration,
  neutralize_system,
  use_gpu,
  equilibration_options,
  verification_temperature,
  verification_pressure,
  verification_system_volume,
  enable_max_ions_warning,
  max_ion_warnings,
  enable_max_minimization_warning,
  max_minimization_warnings,
  enable_max_equilibration_warning,
  max_equilibration_warnings,
  enable_run_simulation_warning,
  max_run_simulation_warnings,
  script_generator_version,
  changed_fields,
  change_summary,
  is_complete,
  created_at
FROM public.simulation_versions;

GRANT SELECT ON api.simulation_versions TO authenticated;

-- Copies a simulation's current settings into a new immutable version row
-- numbered current_version.
CREATE FUNCTION private.snapshot_version(
  p_simulation_id uuid,
  p_script_generator_version text,
  p_changed_fields text[],
  p_change_summary text
)
RETURNS void
LANGUAGE sql
SET search_path = ''
AS $$
  INSERT INTO public.simulation_versions (
    simulation_id, version_number,
    sim_name, gromacs_version, protein_id,
    protein_metadata_entry_id, protein_metadata_title,
    protein_metadata_deposited_atom_count, protein_metadata_experimental_method,
    protein_metadata_molecular_weight, protein_metadata_pdbx_database_id_doi,
    protein_metadata_citation_title, protein_metadata_pdbx_keywords,
    protein_metadata_initial_release_date, protein_metadata_revision_date,
    clean_protein, force_field, water_model, box_type, box_distance,
    positive_ion, negative_ion, solvent_group, ion_concentration,
    neutralize_system, use_gpu, equilibration_options,
    verification_temperature, verification_pressure, verification_system_volume,
    enable_max_ions_warning, max_ion_warnings,
    enable_max_minimization_warning, max_minimization_warnings,
    enable_max_equilibration_warning, max_equilibration_warnings,
    enable_run_simulation_warning, max_run_simulation_warnings,
    script_generator_version, changed_fields, change_summary
  )
  SELECT
    id, current_version,
    sim_name, gromacs_version, protein_id,
    protein_metadata_entry_id, protein_metadata_title,
    protein_metadata_deposited_atom_count, protein_metadata_experimental_method,
    protein_metadata_molecular_weight, protein_metadata_pdbx_database_id_doi,
    protein_metadata_citation_title, protein_metadata_pdbx_keywords,
    protein_metadata_initial_release_date, protein_metadata_revision_date,
    clean_protein, force_field, water_model, box_type, box_distance,
    positive_ion, negative_ion, solvent_group, ion_concentration,
    neutralize_system, use_gpu, equilibration_options,
    verification_temperature, verification_pressure, verification_system_volume,
    enable_max_ions_warning, max_ion_warnings,
    enable_max_minimization_warning, max_minimization_warnings,
    enable_max_equilibration_warning, max_equilibration_warnings,
    enable_run_simulation_warning, max_run_simulation_warnings,
    p_script_generator_version, p_changed_fields, p_change_summary
  FROM public.simulations
  WHERE id = p_simulation_id;
$$;

-- Creates a simulation owned by the caller plus its immutable version 1.
-- settings may be partial (a draft) and must not contain simName.
-- Returns {"id": ..., "version": 1, "is_complete": ...}.
CREATE FUNCTION api.create_simulation(
  sim_name text,
  settings jsonb DEFAULT '{}'::jsonb,
  script_generator_version text DEFAULT NULL
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_user text := (SELECT auth.user_id());
  v_id uuid;
  v_is_complete boolean;
BEGIN
  IF v_user IS NULL THEN
    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Sign-in required';
  END IF;

  IF create_simulation.settings ? 'simName' THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = 'Pass the name as sim_name, not inside settings';
  END IF;

  INSERT INTO public.simulations (owner_user_id, sim_name)
  VALUES (v_user, create_simulation.sim_name)
  RETURNING id INTO v_id;

  PERFORM private.apply_settings(v_id, create_simulation.settings);

  PERFORM private.snapshot_version(
    v_id,
    create_simulation.script_generator_version,
    NULL,
    NULL
  );

  SELECT s.is_complete INTO v_is_complete
  FROM public.simulations AS s
  WHERE s.id = v_id;

  RETURN jsonb_build_object('id', v_id, 'version', 1, 'is_complete', v_is_complete);
END;
$$;

-- Applies changes to the caller's simulation and records a new immutable
-- version. changes may include simName and any setting; absent keys are left
-- unchanged and null clears a setting. Fails with 409 if expected_version is
-- stale and 404 if the simulation is missing or not the caller's.
-- Returns {"id": ..., "version": <new version>, "is_complete": ...}.
CREATE FUNCTION api.update_simulation(
  simulation_id uuid,
  expected_version integer,
  changes jsonb,
  script_generator_version text DEFAULT NULL
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_user text := (SELECT auth.user_id());
  v_changed text[];
  v_new_version integer;
  v_is_complete boolean;
BEGIN
  IF v_user IS NULL THEN
    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Sign-in required';
  END IF;

  IF jsonb_typeof(update_simulation.changes) IS DISTINCT FROM 'object'
    OR update_simulation.changes = '{}'::jsonb THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = 'changes must be a non-empty object';
  END IF;

  -- Claims the next version number; a concurrent edit with the same
  -- expected_version waits on the row lock and then matches no row.
  UPDATE public.simulations AS s
  SET current_version = s.current_version + 1, updated_at = now()
  WHERE s.id = update_simulation.simulation_id
    AND s.owner_user_id = v_user
    AND s.current_version = update_simulation.expected_version
  RETURNING s.current_version INTO v_new_version;

  IF v_new_version IS NULL THEN
    IF EXISTS (
      SELECT 1 FROM public.simulations AS s
      WHERE s.id = update_simulation.simulation_id
        AND s.owner_user_id = v_user
    ) THEN
      RAISE EXCEPTION USING ERRCODE = 'PT409',
        MESSAGE = 'Simulation has a newer version; reload and try again';
    END IF;
    RAISE EXCEPTION USING ERRCODE = 'PT404', MESSAGE = 'Simulation not found';
  END IF;

  PERFORM private.apply_settings(update_simulation.simulation_id, update_simulation.changes);

  SELECT array_agg(k ORDER BY k) INTO v_changed
  FROM jsonb_object_keys(update_simulation.changes) AS k;

  PERFORM private.snapshot_version(
    update_simulation.simulation_id,
    update_simulation.script_generator_version,
    v_changed,
    left('Changed ' || array_to_string(v_changed, ', '), 500)
  );

  SELECT s.is_complete INTO v_is_complete
  FROM public.simulations AS s
  WHERE s.id = update_simulation.simulation_id;

  RETURN jsonb_build_object(
    'id', update_simulation.simulation_id,
    'version', v_new_version,
    'is_complete', v_is_complete
  );
END;
$$;

REVOKE EXECUTE ON FUNCTION private.snapshot_version(uuid, text, text[], text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION api.create_simulation(text, jsonb, text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION api.update_simulation(uuid, integer, jsonb, text) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION api.create_simulation(text, jsonb, text) TO authenticated;
GRANT EXECUTE ON FUNCTION api.update_simulation(uuid, integer, jsonb, text) TO authenticated;

-- After applying: refresh the Data API schema cache so the new function
-- signatures and view appear.
