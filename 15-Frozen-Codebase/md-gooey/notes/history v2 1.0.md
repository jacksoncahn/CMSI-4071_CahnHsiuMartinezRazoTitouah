# Overview of changes

## Part 1: Commit groups

### a563dc6 — Completed authentication

The authentication group added Neon sign-in, sign-out, and account state for the app. Users can now sign up or sign in and keep that state while React renders authenticated pages.

- **a563dc6 — replaced authClient with all-purpose data api and authentication client, added simple health check for data api**
  - `package-lock.json`: Replaced the package dependency tree with Neon client packages and the larger resolved dependency set.
  - `package.json`: Added `@neondatabase/neon-js` and `@neon/neon-js` client dependencies.
  - `src/App.tsx`: Changed session loading and authentication calls from `authClient` to the combined `client.auth` API.
  - `src/components/shared/nav-bar.tsx`: Changed sign-out to use `client.auth.signOut` and moved users to the home route.
  - `src/pages/Dashboard.tsx`: Called `fetchSimulations` and `dataApiHealthCheck` when the dashboard mounted.
  - `src/services/auth.ts`: Replaced the separate auth client with `createClient`, including both auth and Data API configuration.
  - `src/services/dataApi.ts`: Added `fetchSimulations` and `dataApiHealthCheck` functions for direct Neon Data API queries.

- **d60294f — implemented email/password authentication using Neon Auth, user and session state are now managed via a Zustand store that triggers React re-renders on auth state changes, added case: autofill styling to the Input component (delays specific styling overrides from autofill for an indefinite amount of time to preserve pre-existing component styling)**
  - `package-lock.json`: Added dependencies and resolved packages for Neon authentication and Zustand state.
  - `package.json`: Added the Neon auth package and Zustand dependency.
  - `src/App.tsx`: Added Neon sign-up and sign-in, loaded the current session, and moved user and session state into `useAuthStore`.
  - `src/components/shared/nav-bar.tsx`: Replaced the React auth context with `useAuthStore` and added auth-backed sign-out.
  - `src/components/ui/input.tsx`: Added a long autofill transition rule so browser autofill does not override input colors for a long period.
  - `src/services/auth.ts`: Added `authClient`, the `useAuthStore` Zustand store, and `signUp` and `signIn` helpers.

### 941694e — Connected the database client

This group added the Neon development Data API connection, backend row mapping, and simulation functions. The app can now read and save database-backed simulation data through the same authenticated client used for auth.

- **941694e — updated createDataApiClient to use the client from @/services/auth.ts instead of re-authorizign with a JWT token every time**
  - `src/lib/backend/client/data-api.ts`: Replaced direct fetch calls and manual JWT handling with Neon `client.rpc` and `client.from` operations.
  - `src/lib/backend/index.ts`: Changed `backend` creation to use `createDataApiClient()` without a separate API URL or token callback.
  - `src/pages/Dashboard.tsx`: Removed the temporary dashboard calls to `fetchSimulations` and `dataApiHealthCheck`.
  - `src/services/dataApi.ts`: Removed the temporary Data API helper file.

- **df6b2fb — Add data-api-dev connection layer and backend functions for the UI**
  - `.env.development`: Added development endpoints for the Neon Data API and Neon Auth services.
  - `docs/backend-integration-notes.md`: Documented the backend client, simulation functions, schemas, record types, and frontend integration rules.
  - `src/lib/backend/client/data-api.ts`: Added a browser-ready Data API client with RPC and table access functions.
  - `src/lib/backend/client/mapping.ts`: Added row-to-frontend converters and settings comparison helpers for simulation records.
  - `src/lib/backend/index.ts`: Added `backend`, `verifyBackendIdentity`, and backend record exports.
  - `src/lib/backend/schemas/simulation.ts`: Added Zod schemas for saved and draft simulation settings.
  - `src/lib/backend/simulations.ts`: Added frontend functions for listing, loading, creating, and updating simulations.

- **38dbfd9 — added markdown to log changes made**
  - `Senior_Project_Changes.md`: Added a markdown log describing the project changes.

### 4c7dc3d — Added database-backed simulation writes

This group converted the wizard from browser storage to separate name and settings state and added database create and update calls. Users can now create a simulation on step zero and save later wizard changes to the database.

- **4c7dc3d — createSimulation when going from step 0 to step 1 (when we have a name, the minimum for a simulation row); updateSimulation on every other step**
  - `src/contexts/SimulationContext.ts`: Renamed the stored snapshot value to `previousSnapshot` and exposed the snapshot fields to wizard consumers.
  - `src/contexts/SimulationProvider.tsx`: Added create, update, and load behavior that stores the database ID, version, name, and settings.
  - `src/hooks/useSimulationLogic.ts`: Made `handleNext` async and chose `createSimulation` on step zero or `updateSimulation` on later steps.
  - `src/lib/backend/client/data-api.ts`: Added cold-start options and retry handling back into `createDataApiClient`.
  - `src/lib/backend/index.ts`: Configured the backend client with warm-up and retry delays.

- **b3d46e5 — Add simulation API methods to wizard context**
  - `src/contexts/SimulationContext.ts`: Added `createSimulation`, `updateSimulation`, and `getSimulationById` to the wizard context.
  - `src/contexts/SimulationProvider.tsx`: Added methods that call the backend, retain database versions, and update the local snapshot.
  - `src/lib/backend/api.ts`: Renamed `src/lib/backend/simulations.ts` to `api.ts` and kept the frontend-owned simulation API functions.

- **63486dd — nav-bar.tsx — New-simulation navigation no longer removes a session-storage draft. SimulationContext.ts — Exposes separate simName and draft settings, plus a simulation UUID stored in currentSimulation. SimulationProvider.tsx — Replaces persisted draft state with in-memory name and settings; completion/reset now clear those values. usePDBLookup.ts — Reads the protein ID from the separate draft settings. useSimulationLogic.ts — Validates using the separate simulation name and draft settings. SimulationDetail.tsx — (temporarily) displays an empty script and no longer transfers a selected simulation into session storage for editing. StepZero.tsx — Binds the name input to simName. StepTen.tsx — Builds the script preview, copy, and download from simName and draft settings. simulation.types.ts — Added amber03 to the force-field type and its water-model map entry. gromacs.utils.ts — Changes step generation to accept draft settings and adds a settings-based complete-script generator; the prior generator is commented out. simulation.utils.ts — Removes browser storage, switches save/delete bookkeeping to memory, and changes step validation to accept separate name and settings.**
  - `src/components/shared/nav-bar.tsx`: Removed draft deletion and kept a new-simulation navigation direct.
  - `src/contexts/SimulationContext.ts`: Exposed `simName`, `simulationParams`, and the current simulation ID separately.
  - `src/contexts/SimulationProvider.tsx`: Replaced the persisted `currentSimulation` draft with in-memory name and settings state.
  - `src/hooks/usePDBLookup.ts`: Read the protein ID from `simulation.simulationParams`.
  - `src/hooks/useSimulationLogic.ts`: Changed step validation to receive `simName` and `simulationParams` separately.
  - `src/pages/SimulationDetail.tsx`: Removed session-storage handoff and temporarily left detail-script generation blank.
  - `src/pages/SimulationStep/steps/StepZero.tsx`: Bound the simulation name input to `simulation.simName`.
  - `src/pages/SimulationStep/steps/StepOne.tsx`: Read GROMACS version values from `simulation.simulationParams`.
  - `src/pages/SimulationStep/steps/StepTwo.tsx`: Read protein settings and generate step-two commands from `simulationParams`.
  - `src/pages/SimulationStep/steps/StepThree.tsx`: Read force-field and water-model state from `simulationParams` and allow a null water model.
  - `src/pages/SimulationStep/steps/StepFour.tsx`: Read box settings from `simulationParams` and pass them to step-four command generation.
  - `src/pages/SimulationStep/steps/StepFive.tsx`: Read ion and solvent choices from `simulationParams`.
  - `src/pages/SimulationStep/steps/StepSix.tsx`: Read minimization warning settings from `simulationParams`.
  - `src/pages/SimulationStep/steps/StepSeven.tsx`: Read equilibration settings from `simulationParams`.
  - `src/pages/SimulationStep/steps/StepEight.tsx`: Read production settings from `simulationParams`.
  - `src/pages/SimulationStep/steps/StepNine.tsx`: Read run warning settings from `simulationParams`.
  - `src/pages/SimulationStep/steps/StepTen.tsx`: Built copy, download, and preview output from `simName` and `simulationParams`.
  - `src/types/simulation.types.ts`: Added the `amber03` force field and its compatible water-model list.
  - `src/utils/gromacs.utils.ts`: Updated step commands and added `generateBashScriptFromSettings`.
  - `src/utils/simulation.utils.ts`: Replaced browser storage with in-memory simulation state and changed validation to separate name and settings.

### 8024560 — Added saved simulations to the dashboard

This group changed dashboard and detail pages to load Neon Data API records instead of browser-saved simulations. Users can now see database simulations on the dashboard and open a database-backed detail page.

- **8024560 — dashboard page now fetches from database and displays user's simulations (we now use type SimulatioRecord for viewing simulations on the frontend)**
  - `src/components/dashboard/simulation-card.tsx`: Changed the card simulation ID from a number to a string.
  - `src/pages/Dashboard.tsx`: Loaded `SimulationRecord` rows with `listSimulations` and rendered them with `SimulationCard`.
  - `src/pages/SimulationDetail.tsx`: Loaded `SimulationRecord` data with `getSimulation` and generated the script from database settings.

### ab061c5 — Attached saved simulation editing to a route

This group added an edit route and made the wizard keep and reload the selected database simulation. Reloading and route recovery now preserve access to a saved simulation in the editing flow.

- **ab061c5 — Support editing saved simulations**
  - `src/contexts/SimulationProvider.tsx`: Read the `:id` route parameter and reload the saved simulation when the route or page visibility changes.
  - `src/hooks/useSimulationLogic.ts`: Chose the next route from the current location and updated saved simulations instead of always creating a new one.
  - `src/main.tsx`: Added the `/simulation/edit/:id/:stepNumber` route for the editing wizard.
  - `src/pages/SimulationDetail.tsx`: Passed saved simulation editing through the new edit route.

### d9dc9d6 — Fixed the dashboard refetch loop

This group finished the current fixes and handled an unknown-status card display. The dashboard now fetches simulations once instead of repeatedly refetching after every state update.

- **d9dc9d6 — Stop the Dashboard from refetching simulations in a loop**
  - `src/pages/Dashboard.tsx`: Added `[]` to the dashboard effect so `listSimulations` runs once on mount.

- **cf6e573 — commented out unused imports**
  - `src/App.tsx`: Commented out an unused import or declaration.
  - `src/utils/gromacs.utils.ts`: Commented out unused imports or declarations.

- **52d2542 — updated display if simulation has status == 'unknown'**
  - `src/components/dashboard/simulation-card.tsx`: Added an outlined `unknown` badge for simulations whose status is unknown.

## Part 2: Total changes per file

### Root

- `.env.development`: This file supplies development Neon Data API and Auth endpoints. It was added to point development builds at the `data-api-dev` branch.

- `Senior_Project_Changes.md`: This file records project changes in markdown. It was added with 106 lines of change documentation.

- `package.json`: This file declares application dependencies for the auth and database integration. It was changed by adding Neon packages and Zustand, then updated with the combined Neon Data API client dependencies.

- `package-lock.json`: This file locks the installed dependency versions for Neon auth, Neon Data API, and Zustand. It was heavily rewritten as the authentication packages and dependency graph changed.

### docs/

- `docs/backend-integration-notes.md`: This file explains the backend connection and frontend usage rules. It was added with Data API setup, simulation functions, schemas, and integration guidance.

### src/

- `src/App.tsx`: This file owns the top-level app shell, sign-in form, session loading, and routed page outlet. It was rewritten for Neon Zustand authentication, then switched auth calls to the combined Neon client and later lost unused import lines.

- `src/main.tsx`: This file creates the React router and application root. It was changed to add the browser edit route for `/simulation/edit/:id/:stepNumber`.

### src/components/dashboard/

- `src/components/dashboard/simulation-card.tsx`: This file renders one simulation card and status badge. It changed the simulation ID to a string and added a badge for the `unknown` status.

### src/components/shared/

- `src/components/shared/nav-bar.tsx`: This file renders navigation and sign-out controls. It moved sign-out to Zustand and the combined Neon auth client, removed draft deletion, and added route navigation for sign-out.

### src/components/ui/

- `src/components/ui/input.tsx`: This file provides the shared input field. It was changed by adding a long-running autofill transition rule.

### src/contexts/

- `src/contexts/SimulationContext.ts`: This file declares the simulation wizard context interface. It changed from one stored draft object to separate name and settings fields, then gained create, update, load, and snapshot methods.

- `src/contexts/SimulationProvider.tsx`: This file holds wizard state and database actions. It removed session-storage drafts and local completion records, added in-memory name and settings state, and later added route loading and saved-simulation updates.

### src/hooks/

- `src/hooks/usePDBLookup.ts`: This hook looks up PDB protein metadata. It changed from reading protein data through `currentSimulation` to reading it from `simulationParams`.

- `src/hooks/useSimulationLogic.ts`: This hook controls wizard Next and Previous actions and step validation. It gained database create and update calls, then learned to create only new simulations and keep route paths when navigating an edit.

### src/lib/backend/

- `src/lib/backend/api.ts`: This file validates and sends frontend simulation read and write requests. It was renamed from `src/lib/backend/simulations.ts` and now provides list, get, create, update, and completion functions.

- `src/lib/backend/simulations.ts`: This file previously held the frontend simulation API. It was renamed to `src/lib/backend/api.ts`.

- `src/lib/backend/index.ts`: This file creates the shared backend client and identity check. It started as the JWT-backed backend setup, moved to a shared Neon client, and then gained retry configuration.

- `src/lib/backend/client/data-api.ts`: This file translates frontend Data API operations into Neon RPC and table calls. It was added as a browser client, rewritten to remove manual JWT handling, and extended with warm-up and cold-start retries.

- `src/lib/backend/client/mapping.ts`: This file converts database rows into frontend simulation records and compares saved settings. It was added as a frontend-owned mapping and validation support layer.

- `src/lib/backend/schemas/simulation.ts`: This file defines simulation record and draft Zod schemas. It was added to validate simulation names and settings before database writes.

### src/pages/

- `src/pages/Dashboard.tsx`: This page lists the user's simulations and empty-state message. It moved from local browser storage through temporary health checks to `listSimulations`, and the data effect was changed to run once.

- `src/pages/SimulationDetail.tsx`: This page shows a saved simulation's settings, script, copy controls, and edit link. It changed from local storage and numeric IDs to Neon `SimulationRecord` data and then gained loading and not-found handling.

- `src/pages/SimulationStep/SimulationStep.tsx`: This file renders the current simulation wizard step. It did not appear in any commit diff, so purpose changes from this range are unclear from the available data.

### src/pages/SimulationStep/steps/

- `src/pages/SimulationStep/steps/StepZero.tsx`: This step asks for the simulation name. It changed from reading and updating the nested draft to using `simName`.

- `src/pages/SimulationStep/steps/StepOne.tsx`: This step selects the GROMACS version. It changed to read and write the value through `simulationParams`.

- `src/pages/SimulationStep/steps/StepTwo.tsx`: This step handles protein lookup and metadata. It changed to read protein settings and generate commands from `simulationParams`.

- `src/pages/SimulationStep/steps/StepThree.tsx`: This step selects force field and water model. It changed to read `simulationParams`, clear incompatible water models with `null`, and generate commands from the new state.

- `src/pages/SimulationStep/steps/StepFour.tsx`: This step selects box type and distance. It changed to use `simulationParams` for both displayed values and generated commands.

- `src/pages/SimulationStep/steps/StepFive.tsx`: This step selects ions and solvent settings. It changed ion, negative-ion, and solvent controls to read values from `simulationParams`.

- `src/pages/SimulationStep/steps/StepSix.tsx`: This step controls minimization warnings. It changed warning state and code generation to use `simulationParams`.

- `src/pages/SimulationStep/steps/StepSeven.tsx`: This step selects equilibration options. It changed to read equilibration state and generated commands from `simulationParams`.

- `src/pages/SimulationStep/steps/StepEight.tsx`: This step controls production settings. It changed to read production values and generate step-eight commands from `simulationParams`.

- `src/pages/SimulationStep/steps/StepNine.tsx`: This step controls run warnings. It changed warning state and code generation to use `simulationParams`.

- `src/pages/SimulationStep/steps/StepTen.tsx`: This step previews, copies, and downloads the complete GROMACS script. It changed to build output from separate `simName` and `simulationParams` values.

### src/services/

- `src/services/auth.ts`: This file creates the Neon auth and Data API client and exposes auth state. It changed from the old auth-only client and React context to Zustand state and `createClient`.

- `src/services/dataApi.ts`: This file previously provided direct simulation fetch and health-check helpers. It was removed after dashboard and backend client changes made it unnecessary.

### src/types/

- `src/types/simulation.types.ts`: This file defines frontend simulation types and force-field choices. It was changed to add `amber03` and list its compatible water models.

### src/utils/

- `src/utils/gromacs.utils.ts`: This file builds GROMACS commands and complete scripts. It changed to accept draft settings, added a settings-based complete script function, and commented out unused or old declarations.

- `src/utils/simulation.utils.ts`: This file manages simulation records and validates wizard steps. It changed from local-storage draft and completed-simulation state to in-memory state and separate name-and-settings validation.