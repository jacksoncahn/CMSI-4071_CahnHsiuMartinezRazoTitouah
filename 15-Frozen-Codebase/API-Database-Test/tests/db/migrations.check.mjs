// Offline check of every migration, in PGlite (Postgres compiled to run inside
// Node). Run with `npm run test:migrations`. No Neon access, no passwords, a
// few seconds.
//
// It stands in for what Neon provides (the authenticated/anonymous roles and
// auth.user_id(), read here from the test.user_id setting), applies
// migrations/*.sql in order, each in one transaction, and then exercises
// migration 007 from both sides: users through the api functions (SET ROLE
// authenticated) and the job runner through the worker functions (SET SESSION
// AUTHORIZATION daemon, so session_user is daemon as in production).
//
// PGlite quirk: RESET SESSION AUTHORIZATION does not switch back, so the
// script switches to "postgres" by name instead.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { PGlite } from "@electric-sql/pglite";

const migrationsDir = join(import.meta.dirname, "..", "..", "migrations");

let failures = 0;
function check(name, ok, detail = "") {
  if (!ok) failures++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  (${detail})` : ""}`);
}
async function expectError(db, name, sql, code) {
  try {
    await db.exec(sql);
    check(name, false, "no error");
  } catch (e) {
    check(name, !code || e.code === code, `${e.code}: ${e.message}`);
  }
}

// Stand-ins for what Neon provides.
const STUBS = `
  CREATE ROLE neondb_owner;
  CREATE ROLE authenticated NOLOGIN;
  CREATE ROLE anonymous NOLOGIN;
  CREATE SCHEMA auth;
  CREATE FUNCTION auth.user_id() RETURNS text LANGUAGE sql STABLE
    AS $$ SELECT nullif(current_setting('test.user_id', true), '') $$;
  GRANT USAGE ON SCHEMA auth TO PUBLIC;
`;

async function freshDb(upTo) {
  const db = new PGlite();
  await db.exec(STUBS);
  const files = readdirSync(migrationsDir).filter((f) => f.endsWith(".sql")).sort();
  for (const file of files) {
    if (Number(file.slice(0, 3)) > upTo) break;
    await db.exec(`BEGIN;\n${readFileSync(join(migrationsDir, file), "utf8")}\nCOMMIT;`);
  }
  return db;
}

const one = async (db, sql) => (await db.query(sql)).rows[0];
const asUser = (id) => `RESET ROLE; SET SESSION AUTHORIZATION postgres; SET ROLE authenticated; SET test.user_id = '${id}';`;
const asOwner = `RESET ROLE; SET SESSION AUTHORIZATION postgres;`;
const asDaemon = `RESET ROLE; SET SESSION AUTHORIZATION daemon;`;

const settings = JSON.stringify({
  gromacsVersion: "gmx", proteinId: "1AKI", proteinMetadata: null, cleanProtein: true,
  forceField: "amber94", waterModel: "tip3p", boxType: "cubic", boxDistance: 1,
  positiveIon: "NA", negativeIon: "CL", solventGroup: "SOL", ionConcentration: null,
  neutralizeSystem: true, useGpu: false, equilibrationOptions: "none",
  verificationParams: { temperature: true, pressure: true, system_volume: false },
  enableMaxIonsWarning: false, maxIonWarnings: null,
  enableMaxMinimizationWarning: false, maxMinimizationWarnings: null,
  enableMaxEquilibrationWarning: false, maxEquilibrationWarnings: null,
  enableRunSimulationWarning: false, maxRunSimulationWarnings: null,
});

// ---------------------------------------------------------------- safety check
{
  const db = await freshDb(6);
  await db.exec(`CREATE ROLE daemon LOGIN BYPASSRLS CREATEDB;`);
  await expectError(
    db, "007 refuses a pre-existing daemon role with extra powers",
    `BEGIN;\n${readFileSync(join(migrationsDir, "007_daemon_job_runner.sql"), "utf8")}\nCOMMIT;`,
    "42501",
  );
  await db.exec("ROLLBACK");
  const left = await one(db, `SELECT count(*)::int AS n FROM pg_namespace WHERE nspname = 'worker'`);
  check("...and leaves nothing behind", left.n === 0);
}

// ---------------------------------------------------------------- full apply
const db = await freshDb(7);
check("migrations 001-007 apply in order", true);

const role = await one(db, `SELECT rolcanlogin, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb,
  (SELECT count(*)::int FROM pg_auth_members m WHERE m.member = r.oid) AS memberships
  FROM pg_roles r WHERE rolname = 'daemon'`);
check("daemon can log in and has no other powers",
  role.rolcanlogin && !role.rolsuper && !role.rolbypassrls && !role.rolcreaterole &&
  !role.rolcreatedb && role.memberships === 0, JSON.stringify(role));

const ledger = await db.query(`SELECT version, applied_at FROM private.schema_migrations ORDER BY version`);
check("schema_migrations lists 001-007", ledger.rows.map((r) => r.version).join() === "1,2,3,4,5,6,7");
check("...with 007's applied_at set", ledger.rows[6].applied_at !== null);

// User A creates and submits.
await db.exec(asUser("user-a"));
const created = await one(db, `SELECT api.create_simulation('Lysozyme', '${settings}'::jsonb) AS r`);
const simId = created.r.id;
check("A creates a complete simulation", created.r.is_complete === true);

const draft = await one(db, `SELECT api.create_simulation('Draft', '{"proteinId":"1AKI"}'::jsonb) AS r`);
const statusOf = async (id) => one(db, `SELECT status, latest_run_id, stop_requested FROM api.simulations WHERE id = '${id}'`);
let sim = await statusOf(simId);
check("a complete simulation that never ran is ready",
  sim.status === "ready" && sim.latest_run_id === null && sim.stop_requested === false, JSON.stringify(sim));
check("a draft is incomplete", (await statusOf(draft.r.id)).status === "incomplete");
await expectError(db, "submit refuses an incomplete draft",
  `SELECT api.submit_simulation('${draft.r.id}', 1)`, "22023");
await expectError(db, "submit refuses a stale version",
  `SELECT api.submit_simulation('${simId}', 0)`, "PT409");

const submitted = await one(db, `SELECT api.submit_simulation('${simId}', 1) AS r`);
check("A submits version 1", submitted.r.status === "queued" && submitted.r.version === 1);
const runId = submitted.r.run_id;
await expectError(db, "a second submit while queued is refused",
  `SELECT api.submit_simulation('${simId}', 1)`, "PT409");
sim = await statusOf(simId);
check("simulation status is queued, pointing at the run", sim.status === "queued" && sim.latest_run_id === runId);

await db.exec(asUser("user-b"));
await expectError(db, "B cannot submit A's simulation", `SELECT api.submit_simulation('${simId}', 1)`, "PT404");
await expectError(db, "B cannot cancel A's run", `SELECT api.cancel_simulation_run('${runId}')`, "PT404");
check("B sees none of A's runs",
  (await one(db, `SELECT count(*)::int AS n FROM api.simulation_runs`)).n === 0);
await expectError(db, "users cannot call daemon functions",
  `SELECT worker.daemon_claim_simulation('x')`, "42501");

// Daemon claims.
await db.exec(asDaemon);
const pending = await one(db, `SELECT worker.daemon_get_pending_simulations() AS r`);
check("daemon sees the queued run", pending.r.length === 1 && pending.r[0].run_id === runId);
let claim = await one(db, `SELECT worker.daemon_claim_simulation('tower-1') AS r`);
check("daemon claims it with the pinned settings",
  claim.r.run_id === runId && claim.r.settings.protein_id === "1AKI" && claim.r.simulation_version === 1);
await expectError(db, "daemon cannot read user tables directly",
  `SELECT * FROM public.simulations`, "42501");
await db.exec(`SELECT worker.daemon_update_status('${runId}', 'tower-1', 'running', 'minimization')`);

await db.exec(asUser("user-a"));
let run = await one(db, `SELECT status, current_step, attempts FROM api.simulation_runs WHERE id = '${runId}'`);
check("A sees running / minimization / attempt 1",
  run.status === "running" && run.current_step === "minimization" && run.attempts === 1, JSON.stringify(run));
await expectError(db, "A cannot cancel a running run", `SELECT api.cancel_simulation_run('${runId}')`, "PT409");
await expectError(db, "A cannot acknowledge a running run", `SELECT api.acknowledge_run('${runId}')`, "PT409");
check("simulation status is running", (await statusOf(simId)).status === "running");

// Crash: heartbeat goes stale; the next claim recovers it.
await db.exec(asOwner + `UPDATE public.simulation_runs SET heartbeat_at = now() - interval '11 minutes' WHERE id = '${runId}'`);
await db.exec(asDaemon);
claim = await one(db, `SELECT worker.daemon_claim_simulation('tower-2') AS r`);
check("a claim recovers a run with no heartbeat for 10 minutes", claim.r?.run_id === runId);
await expectError(db, "the old worker is told to stop",
  `SELECT worker.daemon_update_status('${runId}', 'tower-1', 'running')`, "PT409");
await expectError(db, "the old worker cannot post results",
  `SELECT worker.daemon_add_sim_results('${runId}', 'tower-1', '{"exit_code":0,"started_at":"2026-12-10T00:00:00Z","finished_at":"2026-12-10T01:00:00Z"}')`,
  "PT409");

// A fresh heartbeat is not recovered.
const fresh = await one(db, `SELECT worker.daemon_recover_stale_runs(600) AS r`);
check("a run with a recent heartbeat is left alone", fresh.r.requeued.length === 0 && fresh.r.failed.length === 0);
await expectError(db, "recover rejects a 0-second threshold",
  `SELECT worker.daemon_recover_stale_runs(0)`, "22023");

// Graceful hand-back does not use up an attempt.
await db.exec(`SELECT worker.daemon_update_status('${runId}', 'tower-2', 'queued')`);
await db.exec(asOwner);
check("handing a run back does not count as an attempt",
  (await one(db, `SELECT attempts FROM public.simulation_runs WHERE id = '${runId}'`)).attempts === 1);

// Lose it twice more: attempt 3 fails instead of re-queueing.
for (const worker of ["tower-3", "tower-4"]) {
  await db.exec(asDaemon);
  await db.exec(`SELECT worker.daemon_claim_simulation('${worker}')`);
  await db.exec(asOwner + `UPDATE public.simulation_runs SET heartbeat_at = now() - interval '2 hours' WHERE id = '${runId}'`);
}
await db.exec(asDaemon);
const gaveUp = await one(db, `SELECT worker.daemon_recover_stale_runs(600) AS r`);
check("after 3 lost attempts the run fails", gaveUp.r.failed.includes(runId), JSON.stringify(gaveUp.r));

await db.exec(asUser("user-a"));
run = await one(db, `SELECT status, error_message FROM api.simulation_runs WHERE id = '${runId}'`);
check("A sees it failed with a reason", run.status === "failed" && /stopped responding/.test(run.error_message), run.error_message);
check("simulation status is failed", (await statusOf(simId)).status === "failed");
const ackFailed = await one(db, `SELECT api.acknowledge_run('${runId}') AS r`);
check("A acknowledges the failure", ackFailed.r.acknowledged === true && ackFailed.r.status === "failed");
check("failed -> ready after acknowledging", (await statusOf(simId)).status === "ready");

// Resubmit and finish normally.
const second = await one(db, `SELECT api.submit_simulation('${simId}', 1) AS r`);
await db.exec(asDaemon);
await db.exec(`SELECT worker.daemon_claim_simulation('tower-5')`);
const done = await one(db, `SELECT worker.daemon_add_sim_results('${second.r.run_id}', 'tower-5',
  '{"exit_code":0,"started_at":"2026-12-10T00:00:00Z","finished_at":"2026-12-10T01:30:00Z",
    "average_temperature_k":300.2,"summary":{"note":"ok"}}') AS r`);
check("daemon records results and finishes the run", done.r.status === "finished" && done.r.already_recorded === false);
const again = await one(db, `SELECT worker.daemon_add_sim_results('${second.r.run_id}', 'tower-5',
  '{"exit_code":0,"started_at":"2026-12-10T00:00:00Z","finished_at":"2026-12-10T01:30:00Z"}') AS r`);
check("recording the same results twice is safe", again.r.already_recorded === true);

await db.exec(asUser("user-a"));
const res = await one(db, `SELECT runtime_seconds, average_temperature_k FROM api.simulation_results WHERE run_id = '${second.r.run_id}'`);
check("A reads the results", res?.runtime_seconds === 5400 && res.average_temperature_k === 300.2, JSON.stringify(res));
check("simulation status is finished", (await statusOf(simId)).status === "finished");
await db.exec(asUser("user-b"));
check("B cannot read A's results",
  (await one(db, `SELECT count(*)::int AS n FROM api.simulation_results`)).n === 0);
await expectError(db, "B cannot acknowledge A's run", `SELECT api.acknowledge_run('${second.r.run_id}')`, "PT404");

// Editing after a finished run: the simulation is ready again without an
// acknowledgement, because the run was for the old version.
await db.exec(asUser("user-a"));
await db.exec(`SELECT api.update_simulation('${simId}', 1, '{"temperatureK": 310}'::jsonb)`);
check("finished -> ready after editing the simulation", (await statusOf(simId)).status === "ready");
const ackDone = await one(db, `SELECT api.acknowledge_run('${second.r.run_id}') AS r`);
await one(db, `SELECT api.acknowledge_run('${second.r.run_id}') AS r`);
check("acknowledging a finished run works, twice is harmless", ackDone.r.status === "finished");

// Stopping a running run.
await db.exec(asUser("user-d"));
const stopSim = (await one(db, `SELECT api.create_simulation('Stop me', '${settings}'::jsonb) AS r`)).r.id;
const stopRun = (await one(db, `SELECT api.submit_simulation('${stopSim}', 1) AS r`)).r.run_id;
await expectError(db, "a queued run cannot be stopped (cancel it instead)",
  `SELECT api.stop_simulation_run('${stopRun}')`, "PT409");
await db.exec(asDaemon);
await db.exec(`SELECT worker.daemon_claim_simulation('tower-6')`);
let beat = await one(db, `SELECT worker.daemon_update_status('${stopRun}', 'tower-6', 'running', 'production') AS r`);
check("a heartbeat reports no stop request", beat.r.stop_requested === false);
await expectError(db, "the daemon cannot cancel a run nobody asked to stop",
  `SELECT worker.daemon_update_status('${stopRun}', 'tower-6', 'cancelled')`, "22023");
await db.exec(asUser("user-b"));
await expectError(db, "B cannot stop D's run", `SELECT api.stop_simulation_run('${stopRun}')`, "PT404");
await db.exec(asUser("user-d"));
const stopped = await one(db, `SELECT api.stop_simulation_run('${stopRun}') AS r`);
await one(db, `SELECT api.stop_simulation_run('${stopRun}') AS r`);
check("D asks to stop (twice is harmless)", stopped.r.stop_requested === true);
sim = await statusOf(stopSim);
check("while waiting: still running, with stop_requested", sim.status === "running" && sim.stop_requested === true, JSON.stringify(sim));
await db.exec(asDaemon);
beat = await one(db, `SELECT worker.daemon_update_status('${stopRun}', 'tower-6', 'running') AS r`);
check("the next heartbeat tells the daemon to stop", beat.r.stop_requested === true);
const confirmed = await one(db, `SELECT worker.daemon_update_status('${stopRun}', 'tower-6', 'cancelled') AS r`);
check("the daemon confirms the stop", confirmed.r.status === "cancelled");
await db.exec(asUser("user-d"));
sim = await statusOf(stopSim);
check("running -> ready after the stop", sim.status === "ready" && sim.stop_requested === false, JSON.stringify(sim));

// A stop request survives a crash: the lost run is cancelled, not re-queued.
const crashRun = (await one(db, `SELECT api.submit_simulation('${stopSim}', 1) AS r`)).r.run_id;
await db.exec(asDaemon);
await db.exec(`SELECT worker.daemon_claim_simulation('tower-7')`);
await db.exec(asUser("user-d") + `SELECT api.stop_simulation_run('${crashRun}')`);
await db.exec(asOwner + `UPDATE public.simulation_runs SET heartbeat_at = now() - interval '11 minutes' WHERE id = '${crashRun}'`);
await db.exec(asDaemon);
const recovered = await one(db, `SELECT worker.daemon_recover_stale_runs(600) AS r`);
check("a lost run with a stop request is cancelled", recovered.r.cancelled.includes(crashRun), JSON.stringify(recovered.r));

// Handing back a run the user wants stopped cancels it.
await db.exec(asUser("user-d"));
const handRun = (await one(db, `SELECT api.submit_simulation('${stopSim}', 1) AS r`)).r.run_id;
await db.exec(asDaemon);
await db.exec(`SELECT worker.daemon_claim_simulation('tower-8')`);
await db.exec(asUser("user-d") + `SELECT api.stop_simulation_run('${handRun}')`);
await db.exec(asDaemon);
const handed = await one(db, `SELECT worker.daemon_update_status('${handRun}', 'tower-8', 'queued') AS r`);
check("handing back a run with a stop request cancels it", handed.r.status === "cancelled");

// Cancel and the 3-run limit.
await db.exec(asUser("user-c"));
const ids = [];
for (let i = 0; i < 4; i++) {
  ids.push((await one(db, `SELECT api.create_simulation('C${i}', '${settings}'::jsonb) AS r`)).r.id);
}
const runs = [];
for (let i = 0; i < 3; i++) runs.push((await one(db, `SELECT api.submit_simulation('${ids[i]}', 1) AS r`)).r.run_id);
await expectError(db, "a 4th active run is refused", `SELECT api.submit_simulation('${ids[3]}', 1)`, "22023");
const cancelled = await one(db, `SELECT api.cancel_simulation_run('${runs[0]}') AS r`);
check("C cancels a queued run", cancelled.r.status === "cancelled");
check("queued -> ready after cancelling", (await statusOf(ids[0])).status === "ready");
await expectError(db, "cancelling twice is refused", `SELECT api.cancel_simulation_run('${runs[0]}')`, "PT409");
const fourth = await one(db, `SELECT api.submit_simulation('${ids[3]}', 1) AS r`);
check("after cancelling, a new run fits under the limit", fourth.r.status === "queued");

console.log(`\n${failures === 0 ? "All checks passed." : `${failures} check(s) failed.`}`);
process.exit(failures === 0 ? 0 : 1);
