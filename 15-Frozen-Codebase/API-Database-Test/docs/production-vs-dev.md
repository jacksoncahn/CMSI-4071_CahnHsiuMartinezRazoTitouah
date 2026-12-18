# `data-api-dev` vs `production`

Which Neon branch the MD Gooey app should use, what the `data-api-dev`
backend provides, and how to switch an app from `production` to it. Facts
below were checked on Neon (read-only) on 2026-11-05.

**Short answer: use `data-api-dev`.** It is the reviewed, tested backend.
`production` currently runs a separate, unreviewed setup with a security flaw
(section 3). Do not save real data through it.

## 1. How the branches are related

Both branches live in the Neon project `MD-Database` (`round-brook-43607150`).

- **`data-api-dev` was copied from `production` on 2026-10-28 at 01:27 UTC.**
  At that moment production held:
  - the two tables `public.simulations` and `public.simulation_versions`
    (this repo's `migrations/001_initial_schema.sql`);
  - Neon Auth.

  It had no Data API, no `api` schema, and no `db` schema.
- **The branches then diverged:**
  - `data-api-dev` received migrations 002–004 from this repo, reviewed,
    applied with approval, and tested.
  - `production` was changed separately: the tables were moved into a `db`
    schema and renamed (`db.simulation`, `db.simulation_version`), a view
    `api.simulations` was added, and the Data API was enabled. There are no
    migration files for these changes, and Neon does not record who made
    them.

In one line: *`data-api-dev` continues production as it was on 2026-10-28;
production has since gone a different way.*

Each branch has its own database, Data API endpoint, and Neon Auth with its
own users.

| | `data-api-dev` | `production` |
| --- | --- | --- |
| Branch ID | `br-red-voice-b54y390z` | `br-nameless-leaf-b5samg4v` |
| Data API | `https://ep-shy-night-b5nx1ym4.apirest.c-7.us-east-2.aws.neon.tech/neondb/rest/v1` | `https://ep-sparkling-glitter-b51qpcsg.apirest.c-7.us-east-2.aws.neon.tech/neondb/rest/v1` |
| Neon Auth | `https://ep-shy-night-b5nx1ym4.neonauth.c-7.us-east-2.aws.neon.tech/neondb/auth` | `https://ep-sparkling-glitter-b51qpcsg.neonauth.c-7.us-east-2.aws.neon.tech/neondb/auth` |
| Data | 14 simulations, 13 users (all automated test accounts, `@example.com`) | 0 simulations, 1 user |

## 2. What `data-api-dev` provides

Starting from the same tables production had on 2026-10-28, `data-api-dev`
adds:

1. **Locked-down access.**
   - Only the `api` schema is exposed.
   - Reads go through views marked `security_invoker`, so each user's
     row-level rules apply and users see only their own simulations.
   - Signed-in users have no direct write access to any table. Anonymous
     requests get nothing.
2. **Safe saving through two database functions.**
   `api.create_simulation` and `api.update_simulation`:
   - take the owner from the login token, never from the request, so it
     cannot be faked;
   - save **drafts**: any subset of settings, only the name required;
   - allow editing **every field**;
   - record an immutable **version** on every save, with the list of changed
     fields;
   - reject a stale edit with **409** instead of silently overwriting newer
     work (for example from another tab).
3. **A completion flag.** `is_complete` is computed by the database: true
   when every required setting is filled in.
4. **Input checks.** These keep stored settings safe for a future job runner
   that will run scripts on shared hardware:
   - PDB IDs must be 4 characters (`^[1-9][A-Za-z0-9]{3}$`);
   - names may only contain letters, numbers, spaces, `- _ .`, which blocks
     shell injection;
   - box distance must be greater than 0;
   - text fields have length limits.

   It also accepts every value the frontend offers, including `amber03`.
5. **No stored scripts.** The database stores settings only; the frontend
   generates the script from them when shown, and a future job runner will
   generate its own with trusted code (migration 005).
6. **Cold-start reliability.** After the database wakes from idle, Neon's
   Data API can briefly lose the user identity. Reads fail loudly instead of
   looking empty, and `src/client/data-api.ts` retries exactly those
   failures. This was proven against real cold starts.
7. **Ready for the GitHub Pages site.** Neon Auth trusts
   `https://molecular-dynamics-gui.github.io` and `localhost`.
8. **Evidence and documentation.**
   - `npm run test:e2e`: 28 end-to-end checks with real users.
   - `npm test`: 33 unit tests.
   - `npm run test:cold-start`: the cold-start diagnostic.
   - The README, `docs/frontend-integration.md`, and `docs/decisions.md`.

The README's "Using the Data API" section has the full request and error
reference.

## 3. What is on `production` now

- `db.simulation` and `db.simulation_version`: this repo's migration-001
  tables, moved and renamed. Every setting is required, and their constraint
  names still read `simulations_*`.
- Four row-level policies on `db.simulation` (`select own`, `insert own`,
  `update own`, `delete own`), each `owner_user_id = auth.user_id()`. On
  their own these are the standard, correct pattern.
- A view `api.simulations` (`SELECT` every column, including
  `owner_user_id`, `FROM db.simulation`). Signed-in users have `SELECT`,
  `INSERT`, `UPDATE`, and `DELETE` on it and on `db.simulation`.
- Default privileges that give signed-in users full read and write on any
  future table in `db` or `api`.
- Neon Auth with no trusted websites (only `localhost`).

**The security flaw.** `api.simulations` is not `security_invoker`, so it
checks permissions as its owner, `neondb_owner`. That role also owns
`db.simulation`, and a table's owner bypasses row-level security (it is not
forced). The Data API only serves `api`, so every app request goes through
the view and **none of the four policies apply**. Any signed-in user could
read, change, or delete every user's simulations and insert rows under any
owner ID. Nothing is exposed today only because production holds no
simulations.

**Other gaps:**

- `db.simulation_version` has RLS enabled but no policies or grants, so
  version history cannot be read or written through the API.
- `owner_user_id` has no default, so clients must send it, and through the
  view they can send anyone's.
- There are no drafts, no conflict detection, no input-format checks, no
  `amber03`, and no completion flag.
- The deployed GitHub Pages site cannot sign in, because the origin is not
  trusted.

The minimal fix for the flaw, if production keeps this setup:

```sql
ALTER VIEW api.simulations SET (security_invoker = true);
```

The other gaps would remain.

## 4. Switching the app from `production` to `data-api-dev`

The frontend's Neon settings live in its local `.env` (not committed). As of
2026-11-05, the frontend (`md-gooey`, `dev` branch) has sign-in and a test
read, and no saving yet, so the switch is small.

1. **Point the app at `data-api-dev`** in `md-gooey/.env`:

   ```
   VITE_NEON_AUTH_URL=https://ep-shy-night-b5nx1ym4.neonauth.c-7.us-east-2.aws.neon.tech/neondb/auth
   VITE_NEON_DATA_API_URL=https://ep-shy-night-b5nx1ym4.apirest.c-7.us-east-2.aws.neon.tech/neondb/rest/v1
   ```

   For deployed builds, set the same two values in the GitHub Actions
   workflow's build step. They are public URLs, not secrets.
2. **Sign up again.** Users are per branch. A `production` account does not
   exist on `data-api-dev`.
3. **Existing reads keep working.** Both branches serve
   `GET /rest/v1/simulations` with the same column names. On
   `data-api-dev`, `owner_user_id` is not returned (ownership is enforced by
   the database) and `is_complete` is added.
4. **Write through the functions, not the table.** When saving is built, use
   `create_simulation` and `update_simulation` (or the matching methods in
   `src/client/data-api.ts`). Do not insert or update `simulations` directly;
   on `data-api-dev` that is refused by design. Send settings in the
   camelCase shape and never send an owner ID.
5. **Add the cold-start retry.** Route Data API calls through
   `src/client/data-api.ts`, or wrap neon-js calls with the same narrow retry
   (README, "Cold starts"). Without it, the first requests after idle can
   fail.
6. **Check the deployed address.** `data-api-dev` trusts
   `https://molecular-dynamics-gui.github.io`. A site under another GitHub
   account or a custom domain needs that origin added to Neon Auth, which is
   an owner-approved change (`/neon-change`).

No data needs to move: production has no simulations, and its one account can
re-register.

`docs/frontend-integration.md` has the full step-by-step plan, including
verified sign-in code.

## 5. Later: bringing `production` up to this design

When the team wants a real production backend, the options are below. Each
is a Neon change that needs the project owner's approval, and should be
agreed with whoever set up production's current schema.

- **Rebuild production's schema:** drop the empty `db` tables and the
  `api.simulations` view, apply this repo's migrations in order, set
  the Data API to expose only `api`, add the site's origin to Neon Auth, and
  run `npm run test:e2e` against it. This is simple while production is
  empty.
- **Promote a branch:** create a fresh branch from `data-api-dev` and make it
  the default. This brings the test accounts and sample simulations along
  unless they are deleted first, and it changes endpoint URLs.

Until then, the app should use `data-api-dev`.
