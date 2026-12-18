import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createDataApiClient,
  DataApiError,
  isColdStartError,
} from "../src/client/data-api";
// Resolves to tests/fakes/neon-auth-client.ts (see vitest.config.ts).
import { fake, type FakeResponse } from "@/services/auth";

const ok = (data: unknown): FakeResponse => ({ data, error: null, status: 200 });
const signInRequired: FakeResponse = {
  data: null,
  error: { code: "42501", message: "Sign-in required" },
  status: 403,
};
const schemaCacheMiss: FakeResponse = {
  data: null,
  error: { code: "PGRST202", message: "Could not find the function" },
  status: 404,
};
const conflict: FakeResponse = {
  data: null,
  error: { code: "PT409", message: "Simulation has a newer version; reload and try again" },
  status: 409,
};

function newClient(now: () => number = () => 0) {
  return createDataApiClient({ sleep: async () => {}, now });
}

// "rpc current_user_id", "from simulations", ...
const callNames = () => fake.calls.map((call) => `${call.kind} ${call.name}`);

beforeEach(() => {
  fake.reset();
  // request() logs failures to the console; keep test output clean.
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("isColdStartError", () => {
  it("matches only the two cold-start failures", () => {
    expect(isColdStartError(new DataApiError(403, "42501", "Sign-in required", null))).toBe(true);
    expect(isColdStartError(new DataApiError(404, "PGRST202", "x", null))).toBe(true);
    expect(isColdStartError(new DataApiError(404, "PGRST205", "x", null))).toBe(true);
    expect(isColdStartError(new DataApiError(403, "42501", "permission denied for view simulations", null))).toBe(false);
    expect(isColdStartError(new DataApiError(404, "PT404", "Simulation not found", null))).toBe(false);
    expect(isColdStartError(new DataApiError(409, "PT409", "Simulation has a newer version", null))).toBe(false);
    expect(isColdStartError(new Error("Sign-in required"))).toBe(false);
  });
});

describe("warm-up", () => {
  it("retries the identity check through cold-start failures before the first request", async () => {
    fake.reply(signInRequired, schemaCacheMiss, ok("user-1"), ok([{ id: "a" }]));
    const rows = await newClient().listSimulations();

    expect(rows).toEqual([{ id: "a" }]);
    expect(callNames()).toEqual([
      "rpc current_user_id",
      "rpc current_user_id",
      "rpc current_user_id",
      "from simulations",
    ]);
  });

  it("gives up after the warm-up retries are used", async () => {
    fake.setFallback(() => signInRequired);
    await expect(newClient().listSimulations()).rejects.toMatchObject({ status: 403 });
    // 1 attempt + 5 retries, and the read never runs.
    expect(callNames()).toEqual(Array(6).fill("rpc current_user_id"));
  });

  it("shares one warm-up between requests made at the same time", async () => {
    const client = newClient();
    await Promise.all([client.listSimulations(), client.listSimulations(), client.listSimulations()]);
    expect(callNames().filter((name) => name === "rpc current_user_id")).toHaveLength(1);
    expect(callNames().filter((name) => name === "from simulations")).toHaveLength(3);
  });

  it("skips the warm-up while recently used, and warms up again after being idle", async () => {
    let time = 0;
    const client = newClient(() => time);

    await client.listSimulations();
    time = 60_000;
    await client.listSimulations();
    expect(callNames()).toEqual(["rpc current_user_id", "from simulations", "from simulations"]);

    time = 60_000 + 5 * 60_000;
    await client.listSimulations();
    expect(callNames().slice(3)).toEqual(["rpc current_user_id", "from simulations"]);
  });
});

describe("retries", () => {
  it("retries a request that hits a cold-start failure", async () => {
    fake.reply(ok("user-1"), schemaCacheMiss, ok([{ id: "a" }]));
    expect(await newClient().listSimulations()).toEqual([{ id: "a" }]);
    expect(callNames()).toEqual(["rpc current_user_id", "from simulations", "from simulations"]);
  });

  it("never retries other errors, so a save cannot run twice", async () => {
    fake.reply(ok("user-1"), conflict);
    const error = await newClient()
      .updateSimulation({ simulationId: "s1", expectedVersion: 1, changes: { boxType: "cubic" } })
      .catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(DataApiError);
    expect(error).toMatchObject({ status: 409, code: "PT409" });
    expect(callNames()).toEqual(["rpc current_user_id", "rpc update_simulation"]);
  });

  it("stops retrying a request after the retry limit", async () => {
    fake.reply(ok("user-1"));
    fake.setFallback(() => schemaCacheMiss);
    await expect(newClient().listSimulations()).rejects.toMatchObject({ status: 404 });
    // 1 attempt + 3 retries.
    expect(callNames().filter((name) => name === "from simulations")).toHaveLength(4);
  });
});

describe("requests", () => {
  it("lists simulations newest first", async () => {
    await newClient().listSimulations();
    expect(fake.calls[1]).toMatchObject({
      kind: "from",
      name: "simulations",
      select: "*",
      filters: [],
      order: { column: "updated_at", ascending: false },
    });
  });

  it("gets one simulation by ID, or null when it is missing or not the user's", async () => {
    fake.reply(ok("user-1"), ok([{ id: "s1" }]), ok([]));
    const client = newClient();

    expect(await client.getSimulation("s1")).toEqual({ id: "s1" });
    expect(await client.getSimulation("s2")).toBeNull();
    expect(fake.calls[1]).toMatchObject({ name: "simulations", filters: [["id", "s1"]] });
  });

  it("lists a simulation's versions newest first", async () => {
    await newClient().listVersions("s1");
    expect(fake.calls[1]).toMatchObject({
      name: "simulation_versions",
      filters: [["simulation_id", "s1"]],
      order: { column: "version_number", ascending: false },
    });
  });

  it("calls create_simulation and update_simulation with the database's argument names", async () => {
    fake.reply(
      ok("user-1"),
      ok({ id: "s1", version: 1, is_complete: false }),
      ok({ id: "s1", version: 2, is_complete: true }),
    );
    const client = newClient();

    expect(await client.createSimulation({ simName: "Draft" })).toEqual({
      id: "s1",
      version: 1,
      is_complete: false,
    });
    await client.updateSimulation({
      simulationId: "s1",
      expectedVersion: 1,
      changes: { temperatureK: 310 },
      scriptGeneratorVersion: "1.0.0",
    });

    expect(fake.calls[1]).toMatchObject({
      kind: "rpc",
      name: "create_simulation",
      args: { sim_name: "Draft", settings: {}, script_generator_version: null },
    });
    expect(fake.calls[2]).toMatchObject({
      kind: "rpc",
      name: "update_simulation",
      args: {
        simulation_id: "s1",
        expected_version: 1,
        changes: { temperatureK: 310 },
        script_generator_version: "1.0.0",
      },
    });
  });

  it("refuses writes to tables, which must go through the api functions", async () => {
    const client = newClient();
    await client.currentUserId();
    await expect(client.request("POST", "/simulations", { sim_name: "x" })).rejects.toThrow(
      "Unsupported Data API method",
    );
    expect(fake.calls.every((call) => call.kind === "rpc" && call.name === "current_user_id")).toBe(true);
  });
});
