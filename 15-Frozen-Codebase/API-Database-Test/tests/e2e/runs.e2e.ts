// End-to-end checks for submitting and cancelling runs (migration 007).
//
// Run with `npm run test:e2e:runs` once 007 is applied. Like test:e2e, it
// signs up throwaway users and calls the Data API as a browser would. It
// covers the user side only: the daemon side needs the daemon password and is
// covered offline by `npm run test:migrations`.
//
// Every run it queues is cancelled before it exits, even when a check fails,
// so it never leaves work in the queue for a job runner.

import {
  API_URL,
  AUTH_URL,
  api,
  check,
  completeSettings,
  finish,
  refused,
  signUp,
  summary,
  warmUp,
} from "./helpers.ts";

async function createComplete(token: string, name: string): Promise<string> {
  const response = await api(token, "POST", "/rpc/create_simulation", {
    sim_name: name,
    settings: completeSettings,
  });
  if (response.status !== 200 || !response.body?.id) {
    throw new Error(`Could not create "${name}": ${summary(response)}`);
  }
  return response.body.id;
}

async function main(): Promise<void> {
  console.log(`Auth: ${AUTH_URL}\nAPI:  ${API_URL}\n`);
  const userA = await signUp("runs-a");
  const userB = await signUp("runs-b");
  console.log("Signed up two test users.\n");
  await warmUp("A", userA);
  await warmUp("B", userB);

  const queuedRuns: string[] = [];
  try {
    const simId = await createComplete(userA, "E2E run");
    const draft = await api(userA, "POST", "/rpc/create_simulation", {
      sim_name: "E2E run draft",
      settings: { proteinId: "1ABC" },
    });

    let response = await api(userA, "GET", `/simulations?select=status,latest_run_id&id=eq.${simId}`);
    check(
      "A complete simulation that never ran is ready",
      response.body?.[0]?.status === "ready" && response.body?.[0]?.latest_run_id === null,
      summary(response),
    );
    response = await api(userA, "GET", `/simulations?select=status&id=eq.${draft.body?.id}`);
    check("A draft is incomplete", response.body?.[0]?.status === "incomplete", summary(response));

    // Submitting
    response = await api(userA, "POST", "/rpc/submit_simulation", {
      simulation_id: draft.body?.id,
      expected_version: 1,
    });
    check("Refuses to run an incomplete draft", response.status === 400, summary(response));

    response = await api(userA, "POST", "/rpc/submit_simulation", {
      simulation_id: simId,
      expected_version: 2,
    });
    check("Refuses a version that is not the current one", response.status === 409, summary(response));

    response = await api(userA, "POST", "/rpc/submit_simulation", {
      simulation_id: simId,
      expected_version: 1,
    });
    const runId: string | undefined = response.body?.run_id;
    if (runId) queuedRuns.push(runId);
    check(
      "A submits version 1",
      response.status === 200 && response.body?.status === "queued" && response.body?.version === 1,
      summary(response),
    );

    response = await api(userA, "POST", "/rpc/submit_simulation", {
      simulation_id: simId,
      expected_version: 1,
    });
    check("Refuses a second submit while queued", response.status === 409, summary(response));

    response = await api(userA, "GET", `/simulations?select=status,latest_run_id&id=eq.${simId}`);
    check(
      "The simulation shows as queued, pointing at the run",
      response.body?.[0]?.status === "queued" && response.body?.[0]?.latest_run_id === runId,
      summary(response),
    );

    // Stop and acknowledge need a running or ended run; only the refusals can
    // be checked without a job runner.
    response = await api(userA, "POST", "/rpc/stop_simulation_run", { run_id: runId });
    check("Refuses to stop a queued run (cancel it instead)", response.status === 409, summary(response));
    response = await api(userA, "POST", "/rpc/acknowledge_run", { run_id: runId });
    check("Refuses to acknowledge a queued run", response.status === 409, summary(response));

    response = await api(userA, "GET", `/simulation_runs?select=*&simulation_id=eq.${simId}`);
    const run = response.body?.[0];
    check(
      "A sees the run, pinned to version 1",
      response.status === 200 &&
        response.body.length === 1 &&
        run?.status === "queued" &&
        run?.simulation_version === 1 &&
        run?.attempts === 0,
      summary(response),
    );

    response = await api(userA, "GET", "/simulation_results?select=run_id");
    check("A has no results yet", response.status === 200 && response.body.length === 0, summary(response));

    // Other users and direct writes
    response = await api(userB, "POST", "/rpc/submit_simulation", {
      simulation_id: simId,
      expected_version: 1,
    });
    check("B cannot submit A's simulation", response.status === 404, summary(response));

    response = await api(userB, "POST", "/rpc/cancel_simulation_run", { run_id: runId });
    check("B cannot cancel A's run", response.status === 404, summary(response));

    response = await api(userB, "POST", "/rpc/stop_simulation_run", { run_id: runId });
    check("B cannot stop A's run", response.status === 404, summary(response));

    response = await api(userB, "POST", "/rpc/acknowledge_run", { run_id: runId });
    check("B cannot acknowledge A's run", response.status === 404, summary(response));

    response = await api(userB, "GET", "/simulation_runs?select=id");
    check("B sees none of A's runs", response.status === 200 && response.body.length === 0, summary(response));

    response = await api(null, "POST", "/rpc/submit_simulation", {
      simulation_id: simId,
      expected_version: 1,
    });
    check("Refuses to submit without a token", refused(response), summary(response));

    response = await api(userA, "POST", "/simulation_runs", {
      simulation_id: simId,
      simulation_version: 1,
    });
    check("Refuses writing to the runs view directly", refused(response), summary(response));

    response = await api(userA, "POST", "/rpc/daemon_claim_simulation", { p_worker_name: "e2e" });
    check("Users cannot call the job runner's functions", refused(response), summary(response));

    // The per-user limit of 3 queued or running runs
    const extra = [
      await createComplete(userA, "E2E run 2"),
      await createComplete(userA, "E2E run 3"),
      await createComplete(userA, "E2E run 4"),
    ];
    for (const id of extra.slice(0, 2)) {
      response = await api(userA, "POST", "/rpc/submit_simulation", {
        simulation_id: id,
        expected_version: 1,
      });
      if (response.body?.run_id) queuedRuns.push(response.body.run_id);
    }
    check("A queues 3 runs", queuedRuns.length === 3, `${queuedRuns.length} queued`);

    response = await api(userA, "POST", "/rpc/submit_simulation", {
      simulation_id: extra[2],
      expected_version: 1,
    });
    if (response.body?.run_id) queuedRuns.push(response.body.run_id);
    check("Refuses a 4th queued run", response.status === 400, summary(response));

    // Cancelling
    response = await api(userA, "POST", "/rpc/cancel_simulation_run", { run_id: runId });
    if (response.status === 200) queuedRuns.splice(queuedRuns.indexOf(runId!), 1);
    check("A cancels a queued run", response.status === 200 && response.body?.status === "cancelled", summary(response));

    response = await api(userA, "GET", `/simulations?select=status&id=eq.${simId}`);
    check("The simulation goes back to ready", response.body?.[0]?.status === "ready", summary(response));

    response = await api(userA, "POST", "/rpc/cancel_simulation_run", { run_id: runId });
    check("Refuses to cancel the same run twice", response.status === 409, summary(response));
  } finally {
    for (const id of queuedRuns) {
      const response = await api(userA, "POST", "/rpc/cancel_simulation_run", { run_id: id });
      if (response.status !== 200) {
        console.log(`WARN  could not cancel run ${id} (${summary(response)})`);
      }
    }
  }

  finish();
}

main().catch((error: unknown) => {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
});
