# Backend integration notes

For Jackson. The connection to the Neon `data-api-dev` branch and the functions the UI calls are in place. None of your existing files were changed. Wiring them into the UI (Dashboard, detail, save, edit) is yours. The backend contract and rules are in the `API-Database-Test` repo (`README.md`, `docs/frontend-integration.md`).

## What was added

| File | What it is |
| --- | --- |
| `.env.development` | `data-api-dev` endpoints (public values). In dev mode Vite prefers this file over a local `.env`. |
| `src/lib/backend/client/*`, `src/lib/backend/schemas/*` | Copies from the backend repo. **Don't edit them.** Change them there, then run `npm run sync:frontend -- <md-gooey path>`. `npm run check:frontend -- <md-gooey path>` reports drift. |
| `src/lib/backend/index.ts` | `backend` (the Data API client, with cold-start retry and warm-up) and `verifyBackendIdentity()` |
| `src/lib/backend/simulations.ts` | The functions below |

Every Data API call must go through these files. Calling `client.from(...)` directly skips the cold-start retry, and the first request after the database wakes up can fail.

## Type change: `Simulation.id` becomes a string

Saved simulations have UUID IDs. The functions return `SimulationRecord`:

```ts
{
  id: string              // UUID, was a number
  simName: string
  created_at: string
  updated_at: string
  status: 'paused' | 'running' | 'complete' | 'unknown'  // always 'unknown' for now
  currentVersion: number  // pass it as expectedVersion when saving edits
  isComplete: boolean     // the database's flag: every required setting is filled in
  simulation_params: {...} // unset settings are null for drafts
}
```

- **Use `SimulationRecord` directly** for the Dashboard, cards and detail page (`import type { SimulationRecord } from '@/lib/backend'`) instead of converting records to the existing `Simulation` type. Changing `Simulation.id` to `string` alone doesn't make them compatible:
  - Record settings are `null` when unset (drafts). `SimulationParams` requires every field, and `SimulationDraft`'s `Partial<…>` allows `undefined` but not `null`.
  - `forceField` can be `amber03`, which the frontend's `ForceField` union lacks. Add it in `simulation.types.ts`; the UI already offers it.
- IDs are UUID strings: remove `parseInt(id)` in `SimulationDetail.tsx` (line 23) and pass route IDs through as strings.
- The detail grid has to handle `null` settings for drafts.
- **Draft/Complete for saved simulations comes from the record's `isComplete`** (the database's flag), not from `status`. `simulation-card.tsx` currently shows `unknown` as "Loading...". `isSimulationComplete()` is only for unsaved wizard drafts.
- **Script on the detail page:** generate it only when `record.isComplete` is true. Show a "finish the settings to get the script" message for drafts. For typed, non-null settings, parse first, then build the generator's input from the result:
  ```ts
  import { simulationParamsSchema } from '@/lib/backend/schemas/simulation'

  if (record.isComplete) {
    const settings = simulationParamsSchema.parse(record.simulation_params) // every required setting, no nulls
    const script = generateBashScript({ ...record, simulation_params: settings }, false)
  }
  ```
  `generateBashScript` still takes the old `Simulation` type, so this needs the `id: string` and `amber03` type changes above. The backend never stores scripts.

## Using the functions

```ts
import { verifyBackendIdentity, DataApiError } from '@/lib/backend'
import type { SimulationRecord, SimulationVersionRecord } from '@/lib/backend'
import {
  listSimulations, getSimulation, listVersions, createSimulation, updateSimulation,
  isSimulationComplete, SimulationValidationError, SimulationConflictError
} from '@/lib/backend/simulations'
import type { SaveResult } from '@/lib/backend/simulations'
```

**`verifyBackendIdentity(expectedUserId?)`**: call once after sign-in. It confirms the database sees the signed-in user and warms up the connection.

```ts
const userId = await verifyBackendIdentity(user.id) // throws if the IDs differ
```

**`listSimulations()`**: the signed-in user's simulations (for the Dashboard).

```ts
const simulations = await listSimulations()
```

**`getSimulation(id)`**: one simulation. `null` means not found or not yours.

```ts
const simulation = await getSimulation(id)
if (!simulation) { /* show "not found" */ }
```

**`listVersions(simulationId)`**: saved versions, newest first (optional history view).

```ts
const versions = await listVersions(id) // [{ versionNumber, changedFields, created_at, simulation_params, ... }]
```

**`createSimulation({ simName, settings })`**: first save of a draft or a finished simulation. Pass the wizard's settings as they are; `""` and a cleared box distance are cleaned for you. Keep the returned `id` and `version` with the draft, so later saves become updates.

```ts
try {
  const { id, version, isComplete } = await createSimulation({ simName, settings: draft.simulation_params ?? {} })
} catch (error) {
  if (error instanceof SimulationValidationError) {
    setErrors(error.fieldErrors) // e.g. { simName: ['Use 1-100 letters, ...'], proteinId: [...] }
  } else {
    throw error
  }
}
```

**`updateSimulation({ simulationId, expectedVersion, saved, edited })`**: saves an edit as a new version. `saved` is the name and settings as last loaded or saved, and `edited` is the current state. **Pass the full settings in both, not just the fields that changed:** a setting missing from `edited` counts as cleared and is saved as empty. It sends only what changed, and returns `null` without a request when nothing changed. After saving, use the returned `version` as the next `expectedVersion`, and use `edited` as the next `saved`.

```ts
try {
  const result = await updateSimulation({
    simulationId: record.id,
    expectedVersion: record.currentVersion,
    saved: { simName: record.simName, settings: record.simulation_params },
    edited: { simName, settings: draft.simulation_params ?? {} }
  })
  if (result) { /* result.version, result.isComplete */ }
} catch (error) {
  if (error instanceof SimulationConflictError) {
    // Saved elsewhere since it was loaded. Show error.message and offer to reload. Never retry automatically.
  } else if (error instanceof SimulationValidationError) {
    setErrors(error.fieldErrors)
  } else {
    throw error
  }
}
```

**`isSimulationComplete(settings)`**: for unsaved wizard drafts only. True when every required setting is filled in and valid.

```ts
const canFinish = isSimulationComplete(draft.simulation_params ?? {})
```

**Cleaning:** before validating, `""` becomes `null` for any setting, and a `boxDistance` of `0` or `NaN` (how StepFour stores a cleared box) becomes `null`. **Other numeric fields keep `0` as a real value.** If another field uses `0` to mean "not set", store `null` for it in the wizard. A `proteinMetadata.pdbx_keywords` string is turned into a one-item list (see fix 8).

**Other errors** come through as `DataApiError` (`status`, `code`, `message`). An expired session shows up as an error from `getToken` ("Not signed in"). Send the user back to sign-in.

## Fixes needed in existing files

1. **`src/App.tsx`: `npm run build` fails right now.**
   - Delete line 7: `import { useNavigate } from 'react-router'` (unused; `tsc` error TS6133).
   - Line 51 needs braces for lint (`curly`): `if (sessionResult.data?.session && sessionResult.data?.user) { ... }`.
   - Change the `useEffect` dependencies from `[]` to `[setSession, setUser]` (fixes the `react-hooks/exhaustive-deps` warning; the Zustand setters are stable).
   - After the session is set, call `verifyBackendIdentity(user.id)` (see above).
2. **`src/services/auth.ts`: sign-in errors are lost.** The SDK returns `{ data, error }` and doesn't throw, so the `try/catch` never sees a wrong password. Return the message and show it inline instead of using `alert`:
   ```ts
   export async function signIn(email: string, password: string): Promise<string | null> {
     const { error } = await client.auth.signIn.email({ email, password })
     return error?.message ?? null
   }
   ```
   Do the same for `signUp`.
3. **`src/pages/Dashboard.tsx`:** the `useEffect` has no dependency array, so it calls the Data API on every render. Replace it and `getAllSimulations()` with `listSimulations()` in an effect with `[]`, and add loading and error states.
4. **Delete `src/services/dataApi.ts`.** It calls `client.from('simulations')` directly, which has no cold-start retry.
5. **Remove the duplicate SDK:** run `npm uninstall @neon/neon-js`. Nothing imports it; the app uses `@neondatabase/neon-js`.
6. **`src/components/shared/nav-bar.tsx`:** `await client.auth.signOut()` before clearing the store, and clear any loaded simulations on sign-out.
7. **`.prettierignore`:** add `src/lib/backend/client` and `src/lib/backend/schemas`. These are copies that use the backend repo's formatting; `npm run format` would rewrite them and break `check:frontend`. They already pass ESLint.

8. **`pdbx_keywords` type is wrong.** `src/services/rscb.ts` and `ProteinMetadata` in `src/types/simulation.types.ts` say `string[]`, but RCSB's GraphQL returns a single string (for 4HHB: `"OXYGEN TRANSPORT"`), so the wizard actually stores a string. The backend stores a list. Saving works because `cleanSettingsForSave` wraps the string, but the types should match reality. Either convert in `rscb.ts` (`pdbx_keywords: kw ? [kw] : []`, keeping `string[]`) or type it as `string | null`. `StepTwo.tsx` line 151 displays it directly, so check it renders either way.

## Still open

- **When to save:** a "Save draft" button, on leaving each step, or only on Finish. `createSimulation` and `updateSimulation` work for any of these.
- **Safari / third-party cookies:** the sign-in session is a cookie on Neon's domain. Check early whether sign-in survives a reload in Safari, or in Chrome with third-party cookies blocked.
- **Deploy:** `deploy_dev.yml` needs the two `VITE_` variables, and Neon Auth trusts only `https://molecular-dynamics-gui.github.io` (plus localhost). Ask the project owner before any Neon change.
