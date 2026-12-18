// Diagnoses Data API behavior on the first requests after the compute wakes
// from scale-to-zero.
//
// Run with `npm run test:cold-start`. It signs up one test user, saves one
// simulation while warm, then runs several cycles. Each cycle waits for the
// compute to suspend and then tries one request pattern at wake-up:
//
//   burst:       8 identity checks at once, then 5 one after another
//   read-first:  a read first, then 5 more reads
//   write-first: a save first, retried until it succeeds
//   client:      8 reads at once plus a save through the fetch-based client
//                (tests/e2e/fetch-data-api-client.ts, same retry rules as
//                src/client/data-api.ts), which must all succeed
//
// Every request is logged with its start time (ms after the cycle began), its
// duration, and its result. Observed Neon behavior (2026-11-02): the first
// request after a cold start can see auth.user_id() as NULL even with a valid
// token. Tokens and passwords are never printed.
//
// COLD_START_WAIT_SECONDS sets the wait per cycle (default 420; the dev compute
// suspends after about 5 idle minutes). COLD_START_CYCLES picks patterns, comma
// separated (default all four). Override targets with NEON_AUTH_BASE_URL and
// NEON_DATA_API_URL. Never point this at production.

import { createDataApiClient } from "./fetch-data-api-client.ts";

const AUTH_URL =
  process.env.NEON_AUTH_BASE_URL ??
  "https://ep-shy-night-b5nx1ym4.neonauth.c-7.us-east-2.aws.neon.tech/neondb/auth";
const API_URL =
  process.env.NEON_DATA_API_URL ??
  "https://ep-shy-night-b5nx1ym4.apirest.c-7.us-east-2.aws.neon.tech/neondb/rest/v1";
const ORIGIN = "http://localhost:3000";
const WAIT_SECONDS = Number(process.env.COLD_START_WAIT_SECONDS ?? 420);
const CYCLES = (process.env.COLD_START_CYCLES ?? "burst,read-first,write-first,client").split(",");

type Result = { status: number; message: string; rows: number | null };

async function signUp(): Promise<string> {
  const response = await fetch(`${AUTH_URL}/sign-up/email`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: ORIGIN },
    body: JSON.stringify({
      email: `mdgooey-coldstart-${Date.now()}@example.com`,
      password: `${crypto.randomUUID()}Aa1!`,
      name: "E2E cold start",
    }),
  });
  if (!response.ok) {
    throw new Error(`Sign-up failed: HTTP ${response.status} ${await response.text()}`);
  }
  return response.headers
    .getSetCookie()
    .map((value) => value.split(";")[0])
    .join("; ");
}

// Tokens expire after about 15 minutes, so fetch a fresh one each cycle.
async function token(cookie: string): Promise<string> {
  const response = await fetch(`${AUTH_URL}/get-session`, {
    headers: { Cookie: cookie, Origin: ORIGIN },
  });
  const jwt = response.headers.get("set-auth-jwt");
  if (!jwt) throw new Error(`No set-auth-jwt header: HTTP ${response.status}`);
  return jwt;
}

async function api(jwt: string, method: string, path: string, body?: unknown): Promise<Result> {
  const response = await fetch(`${API_URL}${path}`, {
    method,
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${jwt}` },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  let parsed: any = text;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    // Keep the raw text.
  }
  return {
    status: response.status,
    message: parsed && typeof parsed === "object" && "message" in parsed ? parsed.message : "",
    rows: Array.isArray(parsed) ? parsed.length : null,
  };
}

function sleep(seconds: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, seconds * 1000));
}

async function main(): Promise<void> {
  const cookie = await signUp();
  let jwt = await token(cookie);

  // Setup while warm; retry past any glitch so it is reliable.
  const createBody = { sim_name: "Cold start probe", settings: { proteinId: "1ABC" } };
  let created = await api(jwt, "POST", "/rpc/create_simulation", createBody);
  for (let attempt = 0; created.status !== 200 && attempt < 3; attempt += 1) {
    await sleep(1);
    created = await api(jwt, "POST", "/rpc/create_simulation", createBody);
  }
  if (created.status !== 200) throw new Error(`Setup failed: HTTP ${created.status} ${created.message}`);
  const list = await api(jwt, "GET", "/simulations?select=id,current_version");
  if (list.rows !== 1) throw new Error(`Setup read expected 1 row, got ${list.rows}`);
  const simulation = await fetch(`${API_URL}/simulations?select=id,current_version`, {
    headers: { Authorization: `Bearer ${jwt}` },
  }).then((response) => response.json() as Promise<{ id: string; current_version: number }[]>);
  const simulationId = simulation[0].id;
  let version = simulation[0].current_version;
  console.log("Setup done: 1 test user, 1 simulation.\n");

  const summary: string[] = [];

  for (const cycle of CYCLES) {
    console.log(`=== ${cycle}: waiting ${WAIT_SECONDS}s for the compute to suspend...`);
    await sleep(WAIT_SECONDS);
    jwt = await token(cookie);
    const startedAt = Date.now();
    const log: string[] = [];

    const timed = async (label: string, request: () => Promise<Result>): Promise<Result> => {
      const begin = Date.now() - startedAt;
      const result = await request();
      const end = Date.now() - startedAt;
      const outcome = result.rows === null
        ? `HTTP ${result.status}${result.message ? ` ${result.message}` : ""}`
        : `HTTP ${result.status}, ${result.rows} row(s)`;
      log.push(`  ${label.padEnd(12)} start ${String(begin).padStart(5)}ms  took ${String(end - begin).padStart(5)}ms  ${outcome}`);
      return result;
    };
    const failed = (result: Result) => result.status !== 200;
    const emptyRead = (result: Result) => result.status === 200 && result.rows === 0;

    if (cycle === "burst") {
      const burst = await Promise.all(
        Array.from({ length: 8 }, (_, index) =>
          timed(`parallel ${index + 1}`, () => api(jwt, "GET", "/rpc/current_user_id")),
        ),
      );
      const sequential: Result[] = [];
      for (let index = 0; index < 5; index += 1) {
        sequential.push(await timed(`then ${index + 1}`, () => api(jwt, "GET", "/rpc/current_user_id")));
      }
      summary.push(
        `burst: ${burst.filter(failed).length}/8 parallel failed, ${sequential.filter(failed).length}/5 sequential failed`,
      );
    } else if (cycle === "read-first") {
      const reads: Result[] = [];
      for (let index = 0; index < 6; index += 1) {
        reads.push(await timed(`read ${index + 1}`, () => api(jwt, "GET", "/simulations?select=id")));
      }
      summary.push(
        `read-first: ${reads.filter(failed).length}/6 failed loudly, ${reads.filter(emptyRead).length}/6 silently empty`,
      );
    } else if (cycle === "write-first") {
      let attempts = 0;
      let result: Result;
      do {
        attempts += 1;
        result = await timed(`save try ${attempts}`, () =>
          api(jwt, "POST", "/rpc/update_simulation", {
            simulation_id: simulationId,
            expected_version: version,
            changes: { boxDistance: 1 + attempts / 10 },
          }),
        );
      } while (failed(result) && attempts < 5);
      if (!failed(result)) version += 1;
      summary.push(`write-first: ${failed(result) ? "never succeeded" : `succeeded on attempt ${attempts}`}`);
    } else if (cycle === "client") {
      // Log every request the client sends underneath, including its warm-up
      // and retries.
      const loggingFetch = (async (url: string | URL | Request, init?: RequestInit) => {
        const begin = Date.now() - startedAt;
        const response = await fetch(url, init);
        const end = Date.now() - startedAt;
        const path = String(url).replace(API_URL, "").split("?")[0];
        log.push(`  ${`wire ${init?.method ?? "GET"} ${path}`.padEnd(36)} start ${String(begin).padStart(5)}ms  took ${String(end - begin).padStart(5)}ms  HTTP ${response.status}`);
        return response;
      }) as typeof fetch;
      const client = createDataApiClient({ apiUrl: API_URL, getToken: async () => jwt, fetch: loggingFetch });

      const reads = await Promise.allSettled(
        Array.from({ length: 8 }, () => client.listSimulations()),
      );
      const readFailures = reads.filter((read) => read.status === "rejected").length;
      const readsCorrect = reads.filter(
        (read) => read.status === "fulfilled" && read.value.length === 1,
      ).length;
      const save = await client
        .updateSimulation({ simulationId, expectedVersion: version, changes: { boxDistance: 1.5 } })
        .then((saved) => {
          version = saved.version;
          return "succeeded";
        })
        .catch((error: unknown) => `failed (${error instanceof Error ? error.message : error})`);
      summary.push(
        `client: ${readFailures}/8 parallel reads failed, ${readsCorrect}/8 returned the simulation, save ${save}`,
      );
    }

    console.log(log.join("\n"));
    console.log(`  -> ${summary[summary.length - 1]}\n`);
  }

  console.log("SUMMARY");
  for (const line of summary) console.log(`  ${line}`);
}

main().catch((error: unknown) => {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
});
