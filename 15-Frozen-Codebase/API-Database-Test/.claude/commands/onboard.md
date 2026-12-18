---
description: Get up to speed on the backend and report where the frontend integration stands
argument-hint: "[path-to-md-gooey]"
---

Get fully up to speed on this project, then report the state of the frontend
integration.

1. Read `CLAUDE.md`, `README.md`, `docs/decisions.md`, and
   `docs/frontend-integration.md` in full. Skim `migrations/` and
   `src/client/`.
2. Find the MD Gooey frontend checkout: use `$ARGUMENTS` if given, otherwise
   any added directory containing a `package.json` named like md-gooey. If none
   is available, say how to add it (`claude --add-dir <path>`) and stop after
   step 3.
3. Run `npm test` here to confirm the backend toolkit works.
4. Inspect the frontend read-only and report, for each PR in section 4 of the
   integration guide, whether it looks not started, in progress, or done, with
   the evidence (files, imports, env vars). Also run
   `npm run check:frontend -- <path>` and report whether the copied backend
   files are in sync.
5. List the open decisions from section 6 of the guide that the code shows
   have not been made yet.
6. Propose the next concrete step. Do not edit anything in this command.

Keep the report short: a status table, then decisions, then the next step.
