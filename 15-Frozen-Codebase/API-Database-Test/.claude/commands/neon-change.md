---
description: Write up a Neon change for the project owner's approval (does not apply it)
argument-hint: "<what needs to change and why>"
---

Prepare a change request for this Neon change: $ARGUMENTS

Do not apply anything. Changes to Neon need the project owner's explicit
approval (`CLAUDE.md` rule 1).

1. Gather facts read-only: the current state of what would change (catalog
   queries, Data API settings, Auth config) if Neon tools are available.
   Otherwise, use the README's "Current Neon state".
2. If it involves SQL, write it as the next numbered migration in
   `migrations/`, following the conventions of the existing ones (header
   comment explaining why; explicit REVOKE/GRANT on new functions;
   SECURITY DEFINER functions with `SET search_path = ''`). Update the Zod
   schemas and tests if rules change, and run `npm test`.
3. Write the request in plain language, in this structure:
   1. **Target:** project `MD-Database` (`round-brook-43607150`), branch,
      database.
   2. **Action:** the exact SQL or setting change.
   3. **Effects and risks:** what it enables, what could break, data effects,
      and how to reverse it.
   4. **After approval:** the verification you will run, including
      `npm run test:e2e`.
4. Check it against `docs/decisions.md`. If it reverses a recorded decision,
   say so explicitly.
5. End by asking for approval. Wait for an explicit yes before running
   anything on Neon.
