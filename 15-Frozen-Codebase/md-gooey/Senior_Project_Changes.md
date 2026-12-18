# Senior Project Changes

This document summarizes the changes in commit `19dbc0f5d18f7cba07135c910d56a1d5db597d1a` and its descendants through `a563dc6b6b90d271fc815641f5fd838a2a1d1f4d` (current `HEAD`). Each entry is based on the commit message and its diff. Merge commits are noted where they occur in this range.

## Commit-by-commit history

### `19dbc0f`: use browser router instead of hash router
- Replaced React Router's hash router with `createBrowserRouter` and configured the `/md-gooey` basename.
- Added the `src/assets/0001-0500.mp4` video asset.

### `7ff49d2`: remove createHashRouter import in main.tsx to appease linter
- Removed the now-unused `createHashRouter` import from `src/main.tsx`.

### `a7a27e3`: updated a comment
- Adjusted a comment in `src/main.tsx`; no runtime behavior changed.

### `991ae8d`: updated base name in vite config and in main.txt createBrowserRouter to match my repo name
- Changed both the router basename and Vite build base from `/md-gooey` to `/gh-pages-browser-router/`.

### `4d4335f`: added custom 404 redirect and URL restoration
- Added a GitHub Pages `404.html` fallback that encodes the requested route into a redirect URL.
- Added startup logic in `index.html` to restore the route into browser history before React Router initializes, enabling direct navigation and refreshes on nested routes.

### `53757c4`: added test console log for custom 404 file
- Added a console message to the custom 404 handler for deployment troubleshooting.

### `6fe6b5c`: 404.html into public
- Moved the fallback page into `public/404.html` so Vite includes it in build output.

### `538aaee`: Merge remote-tracking branch 'origin/main' into test-react-router
- Merged the latest `origin/main` history into the router-development branch; no separate merge-resolution changes were recorded.

### `0504b70`: replaced regular deploy yaml with new dev + preserved-production deploy workflow
- Replaced the single-site deployment workflow with a workflow that builds the `test-react-router` production site and `dev` site separately, then assembles them at the Pages root and `/dev`.
- Adjusted CI comments; its existing all-branch push trigger and lint/build steps remained in place.

### `5ae8d9e`: gated development deployment workflow to only execute on dev branch
- Restricted the workflow-run deployment trigger to CI runs for `dev`.
- Updated production and development worktree fetches to use the `origin` remote.

### `2a9d67a`: set the Vite base path for the development subdirectory
- Changed Vite's asset base to `/gh-pages-browser-router/dev/` for the development site's subdirectory deployment.

### `ebd3943`: activate workflow
- Added only a whitespace line to the deployment workflow; no functional workflow change is present in the diff.

### `02d2101`: update basename in createBrowserRouter in main.tsx
- Changed the browser router basename to `/gh-pages-browser-router/dev` to match the development deployment path.

### `246b039`: update development version for visible differentiation
- Changed the home-page heading to identify the site as "MD Gooey Development."

### `e7ece5f`: keep two path segments in the custom 404 script
- Updated the fallback's path handling to preserve both the repository and `dev` path segments during route restoration.

### `aa7a992`: removed 404 handling from production branch
- Removed the SPA redirect script from the root `index.html` and removed `public/404.html`, leaving the production site without that redirect handling.

### `0d34374`: development needs its own index.html to support the redirect
- Added redirect-restoration logic to `index.html` for the development build.

### `194821a`: modified path reconstruction for development branch
- Revised the development index page's URL reconstruction so it restores the development route and base path correctly.

### `3b858b2`: reinstated custom 404 handler for dev branch
- Added a development-oriented `public/404.html` handler so the deployed application can route nested URLs through GitHub Pages.

### `98d7d48`: deploy 404.html to root where production version is
- Updated the development 404 fallback's path handling.
- Updated the deployment workflow to copy the fallback into the root of the assembled Pages artifact, where GitHub Pages expects it.

### `0c0b5c5`: fixed path to 404.html in deploy_dev.html
- Corrected the workflow comment to identify the fallback's `public/` source path; the actual copy command is updated in the following commit.

### `149ecd5`: committing fake update to force redeploy
- Added a `#fake update` comment to the deployment workflow to create a change that triggers redeployment; no app behavior changed.

### `7a6acc7`: update filepath to fetch dev 404 and place into root of dist
- Corrected the workflow's copy command to read `../development/public/404.html` and place it at the root of `dist`.

### `37c0450`: removed dev's CI
- Deleted `.github/workflows/ci.yml`.
- Removed direct `push` and manual deployment triggers from the development deployment workflow, leaving it configured to run after CI. Since CI was removed here, this also removed the configured workflow that would have triggered that deployment path.
- Corrected a comment in `vite.config.ts`; the configured Vite base did not change in this commit.

### `f105876`: gated development deployment workflow on CI completion and dev branch
- Added `workflow_dispatch` so deployment could be started manually.
- Commented out the `workflow_run` trigger while retaining a job condition that allows manual runs or successful CI runs on `dev`; the diff therefore does not configure an automatic CI-completion trigger.
- Removed some deployment-workflow comments.

### `e40279c`: placeholder auth
- Added a sign-up/sign-in form and local placeholder session/user state in `src/App.tsx`, with a navigation-bar greeting and sign-out action. At this stage the Neon authentication calls were commented out, so the form did not authenticate against a service.
- Added an auth context, the `@neon/neon-js` dependency, and `.env` to `.gitignore`.
- Adjusted the SPA redirect scripts to accommodate the application routes.

### `d60294f`: implement email/password authentication using Neon Auth
- Connected sign-up, sign-in, session restoration, and sign-out to Neon Auth.
- Moved user and session state into a Zustand store so authentication changes rerender React components.
- Updated the navigation bar to show the authenticated user's name and expose sign-out.
- Added input autofill styling to preserve the input's existing appearance when browsers autofill credentials.

### `a563dc6`: replace authClient with all-purpose data API and authentication client
- Replaced the auth-only client with a unified Neon client configured for authentication and the data API.
- Updated authentication calls to use the unified client's `auth` interface.
- Added `src/services/dataApi.ts` helpers to query simulations and check data API health.
- Added dashboard effects that invoke the simulations query and health check.
