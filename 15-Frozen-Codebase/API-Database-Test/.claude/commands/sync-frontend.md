---
description: Copy the shared client and schemas into md-gooey and verify
argument-hint: "<path-to-md-gooey>"
---

Sync the shared backend files into the frontend at `$ARGUMENTS`.

1. If no path was given, ask for it.
2. Run `npm test` here first. If it fails, stop: never copy broken code.
3. Run `npm run check:frontend -- $ARGUMENTS` and show which files differ.
4. If the frontend copies were edited by hand (they differ but this repo's
   files did not change recently), stop and show the differences. Those edits
   belong in this repo first.
5. Run `npm run sync:frontend -- $ARGUMENTS`. Files land in
   `src/lib/backend/` in the frontend.
6. In the frontend, run its lint and build (`npm run lint`, `npm run build`)
   and report the results. Fix only import-path or lint-config issues caused by
   the copy; anything else, report.
7. Remind the user to commit the frontend change on their feature branch.
