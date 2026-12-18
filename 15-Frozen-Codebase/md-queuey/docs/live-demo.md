# MD-Gooey → Neon → MD-Queuey live demonstration

Use a dedicated development branch and a test account. With migration 007,
polling marks every excluded submission it reserves as failed, including
other users' jobs. Keep unrelated work off the demonstration queue.

## Prepare the workstation

1. Verify that the MD-Gooey deployment's Auth and Data API endpoints and the
   worker's direct PostgreSQL URL all point to the same development branch.
   Check the deployment configuration even if the sign-in screen looks right.
   Do not use the reference project's production environment file.
2. Use an Ubuntu terminal (native or WSL) in the repo root with Python 3.10+, GROMACS
   2025.3 (thread-MPI), outbound access to the development database and
   RCSB, and space for the output. Stop other workers for this demo. The
   worker lock covers one output directory on one local filesystem.
3. Install and create private configuration files. Keep the virtual environment
   in the Ubuntu home directory. For later sessions, repeat only the activation.

```bash
python3 -m venv "$HOME/.venvs/md-queuey"
source "$HOME/.venvs/md-queuey/bin/activate"
python -m pip install -e .
mkdir -p .runs/demo-access
touch .runs/demo-access/allowed_simulations.txt .runs/demo-access/allowed_uids.txt
cp -n .env.example .env.local
```

Set `DAEMON_CONNECTION_STRING` in the ignored `.env.local` file to the direct
development URL supplied for the `daemon` login. Use TLS. Keep secrets out
of command arguments, logs, screenshots and version control. For a shorter
stop-response time during the presentation use the five-second heartbeat below.

## Rehearse with polling off

In MD-Gooey, save three distinct, supported configurations under the demo
account. Use the team's existing short validated demonstration configuration
for A. Choose a tested run for B that lasts long enough to press Stop. Use
another ready record for C. Avoid editing the records after submission.

Copy the simulation UUIDs for **A and B only** from their detail URLs into
`.runs/demo-access/allowed_simulations.txt`, one per line. Leave the private
UID file empty. Check that these are simulation IDs, not submission IDs.
Start the console alongside the browser.

```bash
md-queuey --env-file .env.local --allowlist-dir .runs/demo-access \
  --heartbeat-interval 5 --poll-interval 5
```

- Press **7** for the database and workstation checks. Verify the worker can
  access its functions and run the installed GROMACS version probe.
- Press **9** to verify the two UUIDs. Use **2** to check the queue. These
  manual checks never reserve a run. Start with an empty development queue.
- In MD-Gooey click **Submit Simulation** on C, then A, then B. The reference
  database allows three active submissions per owner. Each must show
  `queued`. Review **2** again. A and B should show Approved and C Excluded.

## Present the live run

| Action | Expected observation |
| --- | --- |
| Press **1**, then **8** | C fails its allowlist check. A starts immediately and B remains queued. |
| Return with Enter and press **3** | The console shows the submitted version, run ID, step, elapsed time and age of the last successful report. |
| Let A finish | The database records a result with exit code 0. A shows finished and B can start. |
| While B runs, click **Stop Simulation Run** in MD-Gooey | The next heartbeat receives the request. MD-Queuey stops the child process before confirming cancellation. |
| Press **6** | C shows failed with an allowlist reason and has no execution artifacts. A is finished and B is cancelled. |
| Press **2** | The demonstration queue is empty. |

Refresh the browser's detail view as needed. The simulation badge shows
`ready` again after a confirmed cancellation. The run history retains
`cancelled`. Use the console for step-level progress. If B finishes before
the worker receives the stop request, its completed result stands.

Keep the demonstration focused on status reporting. With authorized database
access, verify A's run ID in `api.simulation_results` and B's cancellation in
`api.simulation_runs`. The operator can also show the corresponding local
`result.json`, `commands.json` and `claim.json` without exposing credentials.

## Finish and troubleshoot

Pause polling with **1**. Verify the failed status for C in MD-Gooey.
Exit with **0**. Keep the output directory for pending reports and review.
An operator cancellation in the console appears as a failure under 007.
Use the browser Stop button to demonstrate the database cancellation flow.

- If checks fail, verify the branch, direct daemon URL, TLS, grants, binary
  path and writable output directory. Leave `--filtered-rpcs` off for 007.
- If an intended submission was excluded, correct the simulation list, then
  acknowledge the failure in MD-Gooey and submit the simulation again.
- If reporting fails, leave the state file intact. Restart with the same
  output directory and enable polling to retry delivery before new work.
- If a previous worker crashed, the database can recover its run after ten
  minutes on a subsequent reservation check. Earlier artifacts are preserved.

## Repeatable opt-in checks

For the real runner and simulated worker replies, no Neon credentials are needed.

```bash
MD_QUEUEY_TEST_WORKFLOW=1 \
  python -m unittest tests.test_service.ServiceTests.test_real_runner_with_simulated_database -v
```

For an automated **live** check, exit the console, submit one short test
simulation in MD-Gooey on the isolated development branch, and replace the UUID
below. This test enables polling with a private one-simulation allowlist and
writes real results. It waits up to ten minutes before requesting a stop.
Refresh MD-Gooey to verify the final status. The interactive walkthrough above
also exercises cancellation and exclusion.

```bash
MD_QUEUEY_TEST_LIVE=1 MD_QUEUEY_LIVE_SIMULATION_ID='<simulation-uuid>' \
  MD_QUEUEY_LIVE_ENV_FILE=.env.local \
  python -m unittest tests.test_live_service -v
```
