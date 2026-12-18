---
description: Run every backend check and summarize
---

Run the backend checks and report the results:

1. `npm run typecheck`
2. `npm test` (no network)
3. `npm run test:e2e` (about 20 seconds; signs up two throwaway users on
   `data-api-dev`, which is expected)

Report pass/fail counts. For any failure, show the failing check's output and
the most likely cause. If an e2e failure is "Sign-in required" or a 404
`PGRST202`/`PGRST205` on the very first request, rerun once: that is the known
cold-start behavior (README, "Cold starts"). Do not change Neon to fix a
failure; use `/neon-change` to write up a request instead.
