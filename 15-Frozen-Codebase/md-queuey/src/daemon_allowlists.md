# Database request for MD-Queuey

## Goal

Allow a submission when **the owner UID or the simulation UUID is on the
worker's list**. One approved simulation grants no access to the owner's other
simulations. A run ID identifies a submission and never grants access.

If migration 007 has already been deployed, add the following overloads in
the next migration and record it in `private.schema_migrations`. For a fresh
database they can be included alongside the 007 definitions. Retain the old
signatures during rollout.

## Current behavior

The user submits a version in MD-Gooey. The worker can preview the waiting
runs. When idle, it reserves one by calling `worker.daemon_claim_simulation`.
The database marks that run as running and returns the submitted settings.
Both 007 calls include `simulation_id` and omit `owner_user_id`.

MD-Queuey therefore uses [allowed_simulations.txt](allowed_simulations.txt)
with 007. The current function selects the oldest eligible submission globally.
If the actual reservation is excluded, the worker calls
`daemon_update_status` with `failed`, step `allowlist` and a reason in the
same transaction. After commit it records the failure locally and immediately
checks the next submission. It never launches GROMACS for an excluded run.
The proposed filters below would leave other users' excluded submissions
queued because the database would never return them to this worker.

## Proposed overloads

Keep both return types as `jsonb`. Require both arrays so the existing calls
stay unambiguous. MD-Queuey passes arrays of values from
[allowed_uids.txt](allowed_uids.txt) and [allowed_simulations.txt](allowed_simulations.txt).

```sql
worker.daemon_get_pending_simulations(
  p_allowed_user_ids text[],
  p_allowed_simulation_ids uuid[],
  p_limit integer DEFAULT 20
)

worker.daemon_claim_simulation(
  p_worker_name text,
  p_allowed_user_ids text[],
  p_allowed_simulation_ids uuid[]
)
```

Join `public.simulations AS s ON s.id = r.simulation_id` in both selection
queries. Keep the existing join to the submitted version and add this
condition before ordering, limiting or locking.

```sql
AND (
  s.owner_user_id = ANY(COALESCE(p_allowed_user_ids, ARRAY[]::text[]))
  OR r.simulation_id = ANY(COALESCE(p_allowed_simulation_ids, ARRAY[]::uuid[]))
)
```

- Return `owner_user_id` as top-level text alongside `simulation_id` in each
  preview item and the reserved run. Keep the version's `settings` unchanged.
- Preserve complete-version checks, FIFO by `requested_at, id`, the 1–100
  preview limit, stale recovery and `FOR UPDATE OF r SKIP LOCKED`. Only
  reserve the selected eligible row.
- Keep `[]` for an empty preview and SQL `NULL` for an empty reservation.
  Empty or null arrays match nothing on their side of the OR.
- Retain `SECURITY DEFINER`, an empty search path, the daemon identity check
  and existing argument validation. Revoke execution from `PUBLIC` and grant
  it to `daemon` for both new signatures. No direct table grants are needed.
- Keep the existing heartbeat, release, cancellation and result calls.
  The worker passes its own lists, so this feature is an operator preference.
  A daemon credential can supply other lists.

## Rollout and acceptance

Enable `--filtered-rpcs` only after both overloads are available. The worker
checks the signatures and also verifies returned identities locally.

1. Queue an excluded run before an approved one. With a preview limit of one,
   the approved run appears and can be reserved. The excluded run stays queued
   with unchanged attempts.
2. Allow only one of two simulations by the same owner. Only that UUID is
   eligible. Replace the simulation list with the owner's UID and both qualify.
3. Empty lists return no work. A match on both identifiers returns one row.
4. Edit a simulation after submission. Confirm the original version and
   settings are returned with the correct owner.
5. Have two workers request the same job. Only one receives it. Verify
   normal heartbeat, stop and result calls, plus unchanged legacy responses.
