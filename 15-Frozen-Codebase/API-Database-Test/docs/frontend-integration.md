# Frontend integration guide

How to connect the MD Gooey frontend (`md-gooey` repo) to this backend so
users can sign in, save simulations (including unfinished drafts), and come
back to view and edit them on any device.

Audience: the frontend developer and the Claude Code session helping them.
Read `CLAUDE.md` (rules) and the README's "Using the Data API" section
(contract) first. `docs/decisions.md` explains why things are the way they are.

**Use the `data-api-dev` endpoints below, not `production`.** If the app is
already connected to production (`ep-sparkling-glitter-…`), follow
`docs/production-vs-dev.md` section 4 to switch.

## 0. Start here (status as of 2026-11-07)

- **Backend: done.** Migrations 001–007 are applied to `data-api-dev`;
  `npm run test:e2e` passes 38/38. Reads, drafts, edits, version history, and
  conflict detection all work. Scripts are never stored (migration 005).
- **Frontend: PR 1 (sign-in) is mostly done on Jackson's `dev` branch.**
  Section 2 lists what is there. PR 2 onward (read, save, edit through the
  backend) is not started. No backend files have been synced yet
  (`src/lib/backend/` does not exist).
- **Next:** finish PR 1 against `data-api-dev` (create a local `.env`, wire
  the backend client to the existing auth client), then PR 2, 3, and 4.

Kickoff prompt for a new Claude Code session (see section 1 for how to start
it):

> The backend for this app is in
> C:\Users\marcu\OneDrive\Desktop\ExpressTest\API-Database-Test. Read its
> CLAUDE.md, README.md, docs/decisions.md and docs/frontend-integration.md in
> full before anything else, and follow the CLAUDE.md rules: no Neon changes,
> and backend code (src/client, src/schemas) is changed only in that repo and
> copied here with its `npm run sync:frontend`. Then report where this repo
> stands against the guide's PR plan. We work directly on md-gooey's `dev`
> branch. Goal: finish PR 1 against data-api-dev, then build PR 2–4 (read,
> save, edit). Use plan mode before editing, one PR at a time.

(If Claude is started in this repo with `--add-dir` instead, the shorter
version is: read the four documents, run `/onboard <md-gooey path>`, then the
same goal.)

**Update (Dec 6):** read/save/edit through the backend works on `dev`. The
next frontend work (run-setting inputs, density check, `.mdp` downloads) is in
[`team-plan.md`](team-plan.md), section 3; PR 7 below summarizes it.

**Update (Dec 6): the shared client is Jackson's neon-js version.** On `dev`,
Jackson rewrote `src/lib/backend/client/data-api.ts` to send requests through
the neon-js `client` from `src/services/auth.ts` instead of raw `fetch`. The
warm-up and narrow-retry rules are unchanged. This repo adopted that file as
`src/client/data-api.ts`. `createDataApiClient` now takes only timing options
(no `apiUrl` or `getToken`). md-gooey's `src/lib/backend/index.ts` creates
`backend` with it, and `api.ts` wraps it. Both are frontend-owned. The PR 1
example below shows the original fetch-based wiring and is kept for history.

## 1. Setup

Clone both repos side by side and start Claude in this one with the frontend
added, so Claude loads this repo's rules (`CLAUDE.md`) and slash commands
automatically and can still edit the frontend:

```powershell
cd API-Database-Test
npm install
npm test                       # confirms the backend toolkit works (no network)
claude --add-dir ..\md-gooey   # adjust the path to your checkout
```

On the project owner's PC the paths are
`C:\Users\marcu\OneDrive\Desktop\ExpressTest\API-Database-Test` and
`C:\Users\marcu\OneDrive\Desktop\MDGooey Production\md-gooey` (quote the
space). In an already-running session, `/add-dir <path>` does the same.

Starting Claude in `md-gooey` instead also works, with
`--add-dir` pointing here, but this repo's `CLAUDE.md` and slash commands are
then not loaded automatically; begin with the kickoff prompt in section 0.

Do all frontend work on a branch in `md-gooey`. Do not change anything on
Neon. If something needs a Neon change, write it up for the project owner (see
`CLAUDE.md` rule 1).

## 2. The frontend today

Findings from a read-only review of `md-gooey` on 2026-11-02. Verify against
the current code before editing, because line positions drift.

- **Stack:**
  - Vite 7, React 19 (with the React Compiler), TypeScript, Tailwind 4, shadcn.
  - `react-router` 7 with `createHashRouter` in `src/main.tsx`, so URLs look like `/md-gooey/#/dashboard`.
  - Deployed to GitHub Pages by `.github/workflows/deploy.yml` (Vite `base: '/md-gooey/'`).
  - No env vars, no backend, no auth, no tests. CI only lints and builds.
- **Wizard state:**
  - `src/contexts/SimulationContext.ts` and `SimulationProvider.tsx` hold the draft in **`sessionStorage`** under `simulation-draft`. Only `CreateSimulation` is wrapped.
  - Steps are `src/pages/SimulationStep/steps/StepZero.tsx` … `StepTen.tsx`: 0 = name, 4 = box, 10 = script review.
  - Per-step validators are in `src/utils/simulation.utils.ts`.
- **Saved simulations:**
  - Stored in **`localStorage`** under `gromacs-simulations` with numeric IDs (`max(id)+1`), via `getAllSimulations` / `getSimulationById` in `src/utils/simulation.utils.ts`.
  - `completeSimulation()` in `SimulationProvider.tsx` saves there, sets `status: 'complete'`, and goes to `/dashboard`. "Finish" is wired through `src/hooks/useSimulationLogic.ts`.
- **Reading:**
  - `src/pages/Dashboard.tsx` lists simulations; `src/pages/SimulationDetail.tsx` shows one (`getSimulationById(parseInt(id))`).
  - Its "Edit Simulation" button copies the simulation into the draft and restarts the wizard at step 0.
- **Types:**
  - `src/types/simulation.types.ts`: `Simulation {id: number, simName, created_at, updated_at, simulation_params, status}`, and `SimulationDraft` (all fields optional).
  - Settings key names match the backend exactly.
- **Script generator:**
  - `generateCompleteBashScript` in `src/utils/gromacs.utils.ts`. It is a pure function of the settings, except for a `new Date()` header.
  - `APP_VERSION` (defined in `vite.config.ts` from `package.json`) is the natural `script_generator_version`.
- **Sign-in placeholder:** `src/pages/Home.tsx` has a comment that its buttons may become sign-in or sign-up. `src/components/shared/nav-bar.tsx` is on every page.

**Update: Jackson's `dev` branch (read-only review, 2026-11-07, head
`38dbfd9`).** `main` is unchanged; `dev` adds:

- **Sign-in:** `src/services/auth.ts` creates one client with
  `createClient` from `@neondatabase/neon-js` (`auth` with
  `BetterAuthReactAdapter`, plus `dataApi`), reading `VITE_NEON_AUTH_URL` and
  `VITE_NEON_DATA_API_URL`. A Zustand store (`useAuthStore`) holds `user` and
  `session`. `signUp`/`signIn` helpers report errors with `alert()`.
  `src/App.tsx` gates the app behind sign-in and loads the session on start;
  `nav-bar.tsx` signs out.
- **Data API:** `src/services/dataApi.ts` calls
  `client.from('simulations').select('*')` directly (a console-logged test
  read and a health check). This bypasses `src/client/data-api.ts`, so it has
  no cold-start retry (`CLAUDE.md` rule 5).
- **Routing and deploy:** `createBrowserRouter` with base
  `/gh-pages-browser-router/dev/`, a GitHub Pages `404.html` redirect, and a
  `deploy_dev.yml` that publishes `dev` under `/dev`. Those paths are on
  Jackson's own GitHub account; the site's real origin decides which origin
  Neon Auth must trust (PR 6).
- **Packages:** both `@neon/neon-js` (^0.10.2) and `@neondatabase/neon-js`
  (^0.9.0-beta) are installed, plus `zustand`. Use one SDK.
- **Env:** `.env` is git-ignored and was not present on the owner's PC, so
  which branch the app pointed at is unknown (likely `production`). Create a
  local `.env` with the `data-api-dev` values in section 3.
- `Senior_Project_Changes.md` logs Jackson's commits.

What this means for the plan:

- Keep Jackson's auth client and store; do not replace them with PR 1's
  `createAuthClient` example.
- Route every Data API call through `createDataApiClient`, with `getToken`
  reading a JWT from the existing auth client. Check how the installed
  neon-js version exposes the JWT (the access token for the Data API, not the
  Better Auth session token) before wiring it; confirm with
  `backend.currentUserId()`.
- Replace `dataApi.ts`'s direct `client.from(...)` calls with the backend
  client, or delete them.
- Settle on one neon-js package and remove the other.

## 3. What the backend gives you

Everything is in this repo. Copy it into the frontend with
`npm run sync:frontend -- ..\md-gooey` (or `/sync-frontend` in Claude). This
writes `src/lib/backend/client/*` and `src/lib/backend/schemas/*` with a
"source of truth" header. `npm run check:frontend -- ..\md-gooey` fails if
the copies drift.

| Copy | Purpose |
| --- | --- |
| `src/client/data-api.ts` | `createDataApiClient`: typed calls for every operation, with the cold-start retry and warm-up built in. Uses the neon-js `client` from `@/services/auth`. **All Data API calls must go through it.** |
| `src/client/mapping.ts` | `rowToSettings` (database row → settings shape), `diffSettings` (what changed, for edits), and row types |
| `src/schemas/simulation.ts` | Zod: `simulationParamsDraftSchema` (any save), `simulationParamsSchema` (finished), `simNameSchema`, `proteinIdSchema`, edit schemas |

The sync keeps the relative layout, so `mapping.ts`'s import of
`../schemas/simulation` resolves. The frontend already depends on `zod` 4.

Endpoints are public values, not secrets:

```
VITE_NEON_DATA_API_URL=https://ep-shy-night-b5nx1ym4.apirest.c-7.us-east-2.aws.neon.tech/neondb/rest/v1
VITE_NEON_AUTH_URL=https://ep-shy-night-b5nx1ym4.neonauth.c-7.us-east-2.aws.neon.tech/neondb/auth
```

Put them in a committed `.env` (or `.env.development`) and in `deploy.yml`'s
build environment.

## 4. Plan, as a sequence of PRs

### PR 1: sign-in

- Install Neon's SDK: `npm install @neon/neon-js`. Verified against Neon's
  docs on 2026-11-02 ("Use Managed Better Auth with React" and the JWT
  plugin page). Recheck the docs if anything below does not match the
  installed version.
- Create the auth client and the Data API client once, for example in
  `src/lib/backend/index.ts`. (Superseded on Dec 6: `dev` now uses the
  neon-js `client` from `src/services/auth.ts`, and `createDataApiClient`
  takes no `apiUrl`/`getToken`. See the update in section 0.)

  ```ts
  import { createAuthClient } from "@neon/neon-js/auth";
  import { createDataApiClient } from "./client/data-api";

  // credentials: "include" is required because the app (github.io or
  // localhost) and Neon Auth (*.neon.tech) are different origins; without it
  // authClient.token() returns no token.
  export const authClient = createAuthClient(import.meta.env.VITE_NEON_AUTH_URL, {
    fetchOptions: { credentials: "include" },
  });

  export const backend = createDataApiClient({
    apiUrl: import.meta.env.VITE_NEON_DATA_API_URL,
    getToken: async () => {
      const { data, error } = await authClient.token();
      if (error || !data?.token) throw new Error("Not signed in");
      return data.token;
    },
  });
  ```

  `getToken` runs on every request and `authClient.token()` returns a valid
  JWT (they expire after 15 minutes), so do not cache tokens yourself.
- SDK calls for the UI:
  - `authClient.signUp.email({ name, email, password })`
  - `authClient.signIn.email({ email, password })`
  - `authClient.getSession()` (on load: `result.data?.session` and `result.data?.user`)
  - `authClient.signOut()`

  Each returns `{ data, error }`; show `error.message` to the user.
- Email/password works on the dev branch with no verification. A shared Google
  provider is also enabled. Which to show is an open decision (section 6).
- Sign-in and sign-out UI go in `nav-bar.tsx` and/or the `Home.tsx` buttons.
- **Test Safari first.** The sign-in session is a cookie on Neon Auth's domain,
  so for a site on `github.io` it is a third-party cookie. Neon's docs warn
  that Safari (ITP) blocks these, and the documented workarounds (a reverse
  proxy or a shared parent domain) are not available on plain GitHub Pages.
  Check early whether sign-in survives a reload in Safari, and in any browser
  with third-party cookies blocked. If it does not, raise it before building
  further (section 6).
- On sign-out, drop the client and any loaded data.
- Done when: a signed-in user's `backend.currentUserId()` returns their ID.

### PR 2: reads (Dashboard and detail)

- **Types:** change `Simulation.id` to `string` (UUID) everywhere (routes,
  cards, `parseInt` calls). Add `currentVersion: number` and
  `isComplete: boolean`.
- **Conversion:** turn a `SimulationRow` into the frontend `Simulation`:

  ```ts
  {
    id: row.id,
    simName: row.sim_name,
    created_at: row.created_at,
    updated_at: row.updated_at,
    status: row.status,
    currentVersion: row.current_version,
    isComplete: row.is_complete,
    simulation_params: rowToSettings(row),
  }
  ```
- **Screens:**
  - `Dashboard.tsx`: replace `getAllSimulations()` with `backend.listSimulations()`, and add loading and error states.
  - `SimulationDetail.tsx`: replace `getSimulationById` with `backend.getSimulation(id)`. `null` means not found or not yours. Convert the row as above; the configuration grid then works unchanged.
  - **Script on the detail page:** keep generating it in the browser with `generateCompleteBashScript(simulation, false)`, as today. The backend never stores scripts. Generate it only when `isComplete` is true; for a draft, show a "finish the settings to get the script" message instead.
  - Version history (optional in this PR): `backend.listVersions(id)`.
- **Status display:**
  - Show "Draft" vs "Complete" from `isComplete`.
  - `status` stays `unknown` until migration 007 is applied. From 007 it is `incomplete`, `ready`, `queued`, `running`, `finished` or `failed`, with `stopRequested` (show "Stopping…") and `latestRunId` (the run to cancel, stop or acknowledge). `simulation-card.tsx` currently renders `unknown` as "Loading...", which needs changing.
- Done when: two accounts each see only their own simulations.

### PR 3: saving (create)

- **Clean values before saving.** The wizard stores "not set" as `undefined`,
  `""` (water model reset in `StepThree.tsx`), or `0` (cleared box distance in
  `StepFour.tsx`). Before sending, convert `""` and a cleared `boxDistance` to
  `null`. Missing keys are fine on create.
- **Validate** with `simulationParamsDraftSchema` before every save and
  `simNameSchema` for the name. Show field errors instead of sending bad data.
  The database refuses it anyway, with less friendly messages.
- **Save:** call `backend.createSimulation({ simName, settings,
  scriptGeneratorVersion: APP_VERSION })`. Do not send the script; the
  backend does not accept or store one.
- **Keep the result:** store the returned `{id, version}` with the draft, so
  later saves become updates.
- When to save (an explicit "Save draft" button, on leaving each step, or only
  on "Finish") is an open decision. Build a single `saveDraft()` that any
  trigger can call.
- `completeSimulation()` should save through the backend instead of
  `localStorage`, then show the result of `is_complete`.
- Done when: a draft saved at step 2 shows on the Dashboard as a draft, and
  finishing makes it complete.

### PR 4: editing

- When editing, load the simulation from the backend into the draft. Keep:
  - `simulationId`;
  - `baseVersion` (`current_version`);
  - a snapshot of the saved settings (`rowToSettings(row)`) to diff against.
- On save, call `backend.updateSimulation({ simulationId, expectedVersion:
  baseVersion, changes })`. `changes` is `diffSettings(savedSnapshot,
  editedSettings)`, plus `simName` if it changed. Skip the call if nothing
  changed. Then update `baseVersion` and the snapshot from the response.
- **409** means the simulation changed elsewhere (another tab or device). Tell
  the user and offer to reload. Never retry a 409 automatically.
- The existing "Edit Simulation" button restarts at step 0. Jumping straight to
  a step is now possible, because every field is editable.
- `StepTwo.tsx` keeps its lookup status in component state. With a loaded
  draft, the metadata panel stays hidden until a new lookup, although
  `proteinMetadata` is already saved. Consider showing the saved metadata.
- Done when: an edit creates version N+1 with the right `changed_fields`, and a
  stale edit shows the conflict message.

### PR 5: frontend fixes found in review

These matter more once data persists and may one day run on shared hardware:

1. **Quote values in generated scripts.** `gromacs.utils.ts` interpolates
   values unquoted, for example `echo "Starting GROMACS simulation: ${simName}"`
   and `wget …/${proteinId}.pdb`. The backend now restricts `simName` and
   `proteinId` to safe characters, but the generator should quote anyway.
2. **`amber03` crash.** `ForceFieldToWaterModelMap` has no `amber03` entry.
   Choosing a water model and then switching to `amber03` makes
   `handleForceFieldChange` in `StepThree.tsx` call `.includes` on
   `undefined`. Also add `amber03` to the `ForceField` Zod union (the UI
   offers it; the backend accepts it with any water model).
3. **PDB ID check.** `isValidPDBId` allows a leading `0`, but real PDB IDs (and
   the backend) require `1`–`9`. Also, step 2's validator does not itself
   check the format.
4. **Deterministic script header.** `new Date()` in the script header makes
   every generation differ. Use `created_at` or pass the date in.
5. **Name validation.** `StepZero.tsx` only checks non-empty. Use
   `simNameSchema` so users see the rule (letters, numbers, spaces, `- _ .`;
   at most 100 characters) before saving fails.

### PR 6: deploy

- Add the two `VITE_` variables to `deploy.yml`.
- The site's origin is `https://molecular-dynamics-gui.github.io` (from the
  repo's GitHub remote, `Molecular-Dynamics-GUI/md-gooey`). Neon Auth already
  trusts it (added 2026-11-02). If the site moves to another address, ask the
  project owner (`/neon-change`). The Data API's CORS is
  currently open to any origin (development setting); restricting it to the
  site and `localhost` is a later hardening step.
- The deployed site will use the `data-api-dev` branch. That is fine for the
  proof of concept, but a separate production branch is a later decision.
- If Google sign-in is used, its redirect must work with the hash router and
  `/md-gooey/` base path.

### PR 7: run settings (after migration 006)

Full list in [`team-plan.md`](team-plan.md), section 3. In short: sync the new
schemas, add basic and advanced run-setting inputs pre-filled from
`mdpDefaults`, add a density checkbox in step 8, keep `density` when
`updateVerification` rebuilds `verificationParams`, show run settings on the
detail page, and send `null` (never `0`) for cleared values.

- Done when: a new simulation saves with the chosen run settings, editing one
  creates a version that records it, and the detail page shows them.

## 5. Testing

- **Backend toolkit:** `npm test` here after recopying any file.
- **Backend behavior:** `npm run test:e2e` here (about 20 seconds; signs up
  two throwaway users).
- **Manual checklist** on the frontend dev server, with two accounts:
  - [ ] Each account sees only its own simulations.
  - [ ] Opening another account's simulation URL shows "not found".
  - [ ] A draft saves at an early step and reopens with its values.
  - [ ] Finishing makes it complete. Clearing a field makes it a draft again.
  - [ ] Editing in two tabs: the second save shows the conflict message.
  - [ ] Cold start: leave the app idle for 6+ minutes, then reload the
    Dashboard and save. Nothing should fail or appear empty.
  - [ ] An invalid PDB ID or name shows a friendly error, not a database
    message.
- The frontend has no test framework. Adding Vitest for the save-cleaning and
  conversion logic would be cheap.

## 6. Open decisions for the team

1. **When to save:** an explicit "Save draft" button, autosave when leaving
   each step, or only on "Finish"?
2. **Sign-in methods:** email/password only, or Google too?
3. **Signed-out use:** should the wizard still work without an account (copy
   the script, no saving)? Recommended: yes, and require sign-in only to save.
4. **Existing `localStorage` simulations:** import them on first sign-in
   (through `createSimulation`), or let them go? There are no real users yet.
5. **Code sharing:** copy files from this repo (current plan, can drift), or
   later share them as a package or a monorepo?
6. **Who fixes the PR 5 bugs,** and when?
7. **Safari and third-party cookies:** if sign-in does not persist in Safari
   (section 4, PR 1), options include accepting it for the proof of concept,
   hosting the app on a domain that shares a parent with Neon Auth (needs a
   custom domain), or another auth approach. Decide once it has been tested.

## 7. Claude Code commands in this repo

| Command | What it does |
| --- | --- |
| `/onboard [path-to-md-gooey]` | Reads everything, checks the backend, and reports which integration PRs are done and what is next (read-only) |
| `/sync-frontend <path>` | Tests, then copies the shared client and schemas into the frontend, then runs its lint and build |
| `/verify-backend` | Typecheck, unit tests, and the end-to-end tests against Neon |
| `/neon-change <what and why>` | Writes a Neon change request for the owner's approval; never applies it |

`docs/claude-settings.example.json` is a suggested `.claude/settings.json`:
it pre-approves the safe test commands and denies Neon's destructive tools.
Review it before copying it into place.
