## Assumed workflow

Pick an arbitrary worker name when the process starts (string), such as `tower-<pid>`, and **reuse it**. 

*(talk to the database as the daemon login- client setup will probably be spun up when the daemon starts, kind of a one-time thing)

1. Call `daemon_claim_simulation` rpc with the worker name you chose. The function gets the oldest waiting job, or doesn't get anything if there are no valid jobs queued. If no jobs are found, wait and try again. When a run IS claimed by the rpc, the reply already includes `settings` from the matching simulation_versions row. The daemon builds the run from those `settings`. It does not look up simulation_versions itself.

2. **EVERY MINUTE** while that claimed job's GROMACS simulation runs, call `daemon_update_status` with _**arguments:**_ _the `run_id` of the job that has been running so far_, the same worker name, status argument = `running`, and whatever the current step is of the GROMACS simulation (idk, probably preprocessing or something?). If the result of daemon_update_status says stop was requested (`stop_requested` is true in the json response), stop the GROMACS simulation and call `daemon_update_status` with status = `cancelled` and the same `run_id`, worker name, and current step.

   #### **If `daemon_update_status` doesn't occur for long enough (>10 min gap) ->>>**(encountering a REFUSAL from `daemon_update_status`):

   _The database does not see GROMACS. It only sees `heartbeat_at`. Each check-in sets `heartbeat_at` to now, and while that time is fresh, `status` stays `running`. If 10 minutes pass with no check-in, the next `daemon_claim_simulation` treats the worker as gone. The program on the tower may still be running. The database has only the old timestamp._

   _If the call is refused (the run is no longer `running` on this worker, so this worker name can't update it), drop the job on this daemon- stop the GROMACS simulation; do not save results for it w/ `daemon_add_sim_results`. A late check-in plus a stop request does not hand the job to another daemon: the next claim cancels it. A late check-in with no stop request, and `attempts` still under 3, puts the job back on the line so another claim can take it. With one daemon process on the tower, that reclaiming does not happen during the run, because nothing else calls claim or recover while the GROMACS simulation is still running. It can happen if that daemon is restarted and the new daemon instance calls `daemon_claim_simulation`, and only when no stop was requested and `attempts` is under 3. If a stop was already requested, that new claim cancels the run instead of taking it._

3. When the GROMACS simulation finishes with an exit code and start and finish times, call `daemon_add_sim_results` with the `run_id` for the simulation_runs row that is currently being run (the item that was in the queue), the same worker name you chose, and _**json**_ results of the shape: `exit_code`, `started_at`, `finished_at` (required). The database computes the runtime from those two times. If the GROMACS simulation failed and there are no results, call `daemon_update_status` with the same `run_id`, the same worker name, `failed`, and an error message given by the daemon. If the daemon quits before the GROMACS simulation starts, call `daemon_update_status` with the same `run_id`, the same worker name, and `queued`. Then go back to step 1.

**Optional:** `daemon_get_pending_simulations` only shows what is waiting. It does not start a job, and you do not pass an id from that list into claim. `daemon_recover_stale_runs` is already done inside claim, with a 10-minute silence. Call it yourself only when you want a different silence limit.

### Happy path

![Accounted-for paths. Claim can wait or start GROMACS. A check-in can continue, confirm a stop, or be refused after 10 minutes. The job can finish, fail, or go back on the line.](daemon-happy-path.svg)

---

## daemon_recover_stale_runs

role: daemon

### About

> This reads `simulation_runs` rows where `status` is `running` and `heartbeat_at` is older than now minus `p_stale_after_seconds`. It does not read rows where `status` is `queued`. If `stop_requested_at` is not null, it sets `status` to `cancelled` and `finished_at` to now. If `stop_requested_at` is null and `attempts` is 3 or more, it sets `status` to `failed`, `finished_at` to now, and `error_message` to `The job runner stopped responding during this run N times; giving up`. If `stop_requested_at` is null and `attempts` is under 3, it sets `status` to `queued` and sets `claimed_by`, `claimed_at`, `heartbeat_at`, and `current_step` to null.

arguments:

- `p_stale_after_seconds` — how old `heartbeat_at` must be before a `running` row is treated as lost. Default 600 (10 minutes). Must be 1–86400.

Reads from:

- `simulation_runs` rows with `status = 'running'`
- and `("Date.now()" - heartbeat_at) >` the time length (default `600`)
- only rows older than `p_stale_after_seconds`

Writes:

Only those `running` rows. `stop_requested_at` is checked first.

- `stop_requested_at != null`: `status -> 'cancelled'`, `finished_at` is set, even when `attempts >= 3`. `claimed_by`, `claimed_at`, `heartbeat_at`, and `current_step` are not cleared
- `stop_requested_at` is null and `attempts >= 3`: `status = 'failed'`, `finished_at` is set to now, and `error_message` is set to `The job runner stopped responding during this run N times; giving up`. `claimed_by`, `claimed_at`, `heartbeat_at`, and `current_step` are not cleared
- `stop_requested_at` is null and `attempts < 3`: `status` changes from `'running'` to `'queued'`, and `claimed_by`, `claimed_at`, `heartbeat_at`, and `current_step` are cleared

If `p_stale_after_seconds > 86,400` or `< 1`, raise error `"p_stale_after_seconds must be 1-86,400"`

*not a Data API call -> SQL error

### Use Case

> `daemon_claim_simulation` already runs this with `p_stale_after_seconds` of 600 before it reads a queued row. Call this function directly when the daemon wants a different number of seconds and is not about to claim. A row this sets to `queued` can show up in the next `daemon_get_pending_simulations` array and can be taken by a later `daemon_claim_simulation`. A row this sets to `failed` or `cancelled` is not passed to `daemon_update_status` or `daemon_add_sim_results`.

---

## daemon_claim_simulation

role: daemon

### About

> This first runs the same `simulation_runs` updates as `daemon_recover_stale_runs` with `p_stale_after_seconds` of 600. It does not return those rows. It then reads one `simulation_runs` row with `status` `queued`, oldest `requested_at` then `id`, whose `simulation_id` and `simulation_version` match a `simulation_versions` row with `is_complete` true. It sets that row's `status` to `running`, `claimed_by` to `p_worker_name`, `claimed_at` and `heartbeat_at` to now, `attempts` to `attempts + 1`, and `current_step` to null. The return JSON includes `run_id`, `simulation_id`, `simulation_version`, `requested_at`, `claimed_at`, `sim_name`, `simulation_created_at`, `version_created_at`, `is_complete`, and `settings`. If no queued row matches, it returns null.

arguments:

- `p_worker_name` — this worker's name. Saved in `simulation_runs.claimed_by`. 1–64 letters, numbers, `.`, `_`, or `-`.

(1st) update stale `running` rows in `simulation_runs` with *daemon_recover_stale_runs* using 600 seconds (this does not return those rows, or their `simulation_versions` rows)

THEN, Reads:

- the SINGLE oldest queued run whose `simulation_id` AND `simulation_version` match a COMPLETE `simulation_versions` row (`is_complete == true`)

Writes:

- `status = 'running'`
- `claimed_by = p_worker_name`
- `claimed_at` and `heartbeat_at` = `"Date.now()"`
- `attempts += 1`
- `current_step` cleared

Reply also gets:

- `simulation_runs.simulation_version`
- `simulations.created_at`
- `simulation_versions.sim_name`
- `simulation_versions.is_complete`
- `simulation_versions.created_at` (when this version was created)
- `settings`: that `simulation_versions` row with `id`, `simulation_id`, `version_number`, `sim_name`, `script_generator_version`, `changed_fields`, `change_summary`, `is_complete`, and `created_at` removed

*not a Data API call -> SQL error
*A bad worker name causes an SQL error

### Use Case

> This is the call that starts work on one simulation. The daemon passes `p_worker_name`. If the return is null, no `simulation_runs` row was set to `running`, and the daemon waits or calls `daemon_get_pending_simulations`. If the return has `run_id` and `settings`, the daemon keeps that `run_id`. While GROMACS runs, it calls `daemon_update_status` with that `run_id`, the same `p_worker_name`, and `p_status` `running` at least every minute. It uses the `settings` object to build the files. It calls `daemon_add_sim_results` with that same `run_id` only after GROMACS exits and the daemon has `exit_code`, `started_at`, and `finished_at`.

---

## daemon_update_status

role: daemon

### About

> This reads one `simulation_runs` row where `id` equals `p_run_id`. `status` must already be `running` and `claimed_by` must equal `p_worker_name`. `daemon_claim_simulation` is what sets `status` to `running`. When `p_status` is `running`, `heartbeat_at` is set to now, and `current_step` is set to `p_current_step` only if that argument is sent. When `p_status` is `failed`, `status` is set to `failed`, `finished_at` and `heartbeat_at` are set to now, and `error_message` is set to `p_error_message`. When `p_status` is `cancelled`, this requires `stop_requested_at` to be already set, then sets `status` to `cancelled` and sets `finished_at` and `heartbeat_at` to now. When `p_status` is `queued` and `stop_requested_at` is null, `status` is set to `queued`, `attempts` becomes `attempts - 1` (not below 0), and `claimed_by`, `claimed_at`, `heartbeat_at`, and `current_step` are set to null. When `p_status` is `queued` and `stop_requested_at` is not null, `status` is set to `cancelled` and `finished_at` and `heartbeat_at` are set to now.

arguments:

- `p_run_id` — the `simulation_runs.id` to update
- `p_worker_name` — must match that row's `claimed_by`
- `p_status` — `running`, `failed`, `cancelled`, or `queued`
- `p_current_step` — optional step name for `running`, `failed`, or `cancelled`. Ignored when `p_status` is `queued`
- `p_error_message` — required when `p_status` is `failed`. Written to `simulation_runs.error_message`

Reads:

- ONE `simulation_runs` row by `p_run_id`
- the row MUST currently be `running`
- `claimed_by` must match `p_worker_name`

Writes:

`running`

- `heartbeat_at = Date.now()`
- `current_step` is set to `p_current_step` only if that argument is sent; otherwise `current_step` stays as it is

`failed`

- `status = 'failed'`
- `finished_at = Date.now()`
- `heartbeat_at = Date.now()`
- `error_message = p_error_message` (must exist)
- `current_step = p_current_step` if given, otherwise the old step stays

`cancelled`

- `status = 'cancelled'`
- `finished_at` and `heartbeat_at` are set to now
- `current_step = p_current_step` if given, otherwise the old step stays
- if `stop_requested_at` is null, throws an error

`queued`

- sets `claimed_by`, `claimed_at`, `heartbeat_at`, and `current_step` to null
- `status = 'queued'`
- `attempts` is set to `attempts - 1`, and not below 0
- `p_current_step` is ignored (`current_step -> null`)
- UNLESS `stop_requested_at` is set: `status = 'cancelled'`, sets `finished_at`, sets `heartbeat_at`

For `'running'`, `'failed'`, and `'cancelled'`, `p_current_step` is optional.

*not a Data API call -> SQL error

### Use Case

> After `daemon_claim_simulation` returns a `run_id`, the daemon calls this with that `run_id`, the same `p_worker_name`, and `p_status` `running` at least every minute. The return has `stop_requested`. When `stop_requested` is true, the daemon stops GROMACS and calls this again with `p_status` `cancelled`. If GROMACS exits and the daemon has result numbers, it calls `daemon_add_sim_results` instead of `p_status` `failed`. If there are no result numbers, it calls this with `p_status` `failed` and a non-empty `p_error_message`. On shutdown before GROMACS starts, it calls this with `p_status` `queued` so a later `daemon_claim_simulation` can set that same row to `running` again. If this raises `PT409`, this worker no longer holds the row and must not call `daemon_add_sim_results` for that `run_id`.

---

## daemon_add_sim_results

role: daemon

### About

> This reads one `simulation_runs` row where `id` equals `p_run_id`. `claimed_by` must equal `p_worker_name`. If `status` is `finished` or `failed` and a `simulation_results` row with that `run_id` exists, it inserts nothing and returns that row's `status` with `already_recorded` true. If `status` is `running`, it inserts one `simulation_results` row. `simulation_id` and `simulation_version` are copied from the `simulation_runs` row. The other `simulation_results` columns come from `p_results`. If `exit_code` is 0, `simulation_runs.status` is set to `finished` and `error_message` is set to null. Any other `exit_code` sets `status` to `failed`. `finished_at` and `heartbeat_at` are set to now.

arguments:

- `p_run_id` — the `simulation_runs.id` being finished
- `p_worker_name` — must match that row's `claimed_by`
- `p_results` — one JSON object. Required keys: `exit_code`, `started_at`, `finished_at`. Optional keys: `failed_step`, `gromacs_version`, `error_message`, `log_tail`, `simulated_time_ps`, `final_potential_energy_kj_mol`, `average_temperature_k`, `average_pressure_bar`, `average_density_kg_m3`, `summary`

Reads:

- ONE `simulation_runs` row found with `p_run_id`
- `claimed_by` must match `p_worker_name`
- also reads `simulation_results` using that `run_id`
- if `status` is `'finished'` or `'failed'` AND a results row exists, return and don't write anything
- if `status` is `'finished'` or `'failed'` AND no results row exists, throw an error

Writes:

ONLY WRITE IF `status == 'running'`

- insert `simulation_results` from `p_results` (json)
- copy `simulation_id` and `simulation_version` from the run
- on the `simulation_runs` row, `current_step` becomes `p_results.failed_step` when that key is present (the step the simulation failed on, created by the daemon directly)
- if `failed_step` is omitted, the old step stays
- exit code `0`: `simulation_runs.error_message` = null, `status = 'finished'`
- any other exit code: `status = 'failed'`, and `error_message` comes from `p_results`, or a database message with that exit code if `error_message` is empty
- `finished_at` and `heartbeat_at` = `"Date.now()"`
- `simulation_results` itself generates `runtime_seconds`

*not a Data API call -> SQL error

### Use Case

> This is the last write for a run that `daemon_claim_simulation` set to `running` and that `daemon_update_status` has been updating with `p_status` `running`. The daemon passes that same `run_id`, the same `p_worker_name`, and a `p_results` object from the GROMACS exit. It does not call `daemon_update_status` with a `finished` status. `exit_code` 0 is what sets `simulation_runs.status` to `finished`. If the reply is lost and the daemon sends the same `p_run_id` again, `already_recorded` true means the `simulation_results` row is already there. If `daemon_update_status` was already called with `cancelled`, or with `failed` and no results row was inserted, this call raises `PT409` because `status` is not `running`.

---

## daemon_get_pending_simulations

role: daemon

### About

> This function does not update any row. It reads `simulation_runs` where `status` is `queued`, joined to `simulation_versions` where `simulation_id` matches and `version_number` equals `simulation_runs.simulation_version` and `is_complete` is true. It returns those rows ordered by `requested_at`, then `id`, at most `p_limit` rows. Each JSON object has `run_id`, `simulation_id`, `simulation_version`, and `requested_at`. It does not return settings columns. If no row matches, it returns `[]`.

arguments:

- `p_limit` — how many queued runs to return. Default 20. Must be 1–100.

Reads from:

- `simulation_runs` rows with `status == 'queued'`
- columns: `id`, `simulation_id`, `simulation_version`, `requested_at`
- matching `simulation_versions` rows:
  - `simulation_versions.simulation_id` = `simulation_runs.simulation_id`
  - `simulation_versions.version_number` = `simulation_runs.simulation_version`
  - `simulation_versions.is_complete == true`

Returns a json array of `(run id, simulation_id, simulation_version, requested_at)`, up to `p_limit`.

*not a Data API call so it does not return HTTP codes, it only throws SQL errors

### Use Case

> Call this before `daemon_claim_simulation` when the daemon wants to see which `run_id` values are waiting. This call does not choose a row and does not set `status` to `running`. `daemon_claim_simulation` still picks the oldest queued row itself and does not take a `run_id` argument. If this returns `[]`, the daemon waits and calls this again. A `run_id` in this array is the same value later passed as `p_run_id` to `daemon_update_status` and `daemon_add_sim_results`, but only after `daemon_claim_simulation` has set that row's `status` to `running` and `claimed_by` to this worker's name.
