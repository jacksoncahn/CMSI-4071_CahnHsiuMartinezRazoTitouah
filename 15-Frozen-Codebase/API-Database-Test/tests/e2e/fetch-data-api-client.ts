// Fetch-based Data API client used only by the cold-start diagnostic.
// It was src/client/data-api.ts until 2026-12-06, when the frontend's
// neon-js version (same retry rules) became the shared client. It has no
// dependencies, so it runs under plain Node against the real Data API.

// Browser-ready client for the MD Gooey Data API with the cold-start workaround.
//
// The first request on each new Data API database connection can fail, either
// as 403 "Sign-in required" (no user identity yet) or as 404
// PGRST202/PGRST205 (schema cache not loaded). New connections open after the
// compute wakes from scale-to-zero and whenever more requests run at once.
// See "Cold starts" in the README. This client:
//
//   1. Narrow retry (the fix): any request that hits one of those two failures
//      is retried a few times. Nothing else is retried, so saves cannot
//      duplicate.
//   2. Warm-up gate (reduces failures): before the first request, and after
//      the client has been idle, it calls /rpc/current_user_id on its own and
//      retries until it succeeds. Other requests wait for it.
//
// It has no dependencies beyond fetch and can be copied into the frontend.

export type DataApiClientOptions = {
  // Data API base URL, ending in /rest/v1.
  apiUrl: string;
  // Returns the current Neon Auth JWT; called for every request so the auth
  // client can refresh expired tokens.
  getToken: () => Promise<string>;
  // Re-run the warm-up gate after this long without a successful request.
  // The dev compute suspends after about 5 idle minutes.
  idleMs?: number;
  // Waits between warm-up attempts; the length sets the number of retries.
  warmUpBackoffMs?: number[];
  // Waits between retries of ordinary requests.
  retryBackoffMs?: number[];
  fetch?: typeof fetch;
  sleep?: (ms: number) => Promise<void>;
  now?: () => number;
};

export class DataApiError extends Error {
  readonly status: number;
  readonly code: string | null;
  readonly body: unknown;

  constructor(status: number, code: string | null, message: string, body: unknown) {
    super(message);
    this.name = "DataApiError";
    this.status = status;
    this.code = code;
    this.body = body;
  }
}

// The two failures seen while the Data API is still getting ready after a
// cold start. "Sign-in required" is matched by message because 403 with the
// same SQLSTATE is also used for real permission errors.
export function isColdStartError(error: unknown): boolean {
  if (!(error instanceof DataApiError)) {
    return false;
  }
  if (error.status === 403) {
    return error.message === "Sign-in required";
  }
  if (error.status === 404) {
    return error.code === "PGRST202" || error.code === "PGRST205";
  }
  return false;
}

export type SimulationSettings = Record<string, unknown>;

export type SaveResult = { id: string; version: number; is_complete: boolean };

export type DataApiClient = {
  request<T>(method: string, path: string, body?: unknown): Promise<T>;
  currentUserId(): Promise<string>;
  listSimulations<T = Record<string, unknown>>(): Promise<T[]>;
  getSimulation<T = Record<string, unknown>>(id: string): Promise<T | null>;
  listVersions<T = Record<string, unknown>>(simulationId: string): Promise<T[]>;
  createSimulation(input: {
    simName: string;
    settings?: SimulationSettings;
    // Version of the frontend's script generator. Scripts are never stored.
    scriptGeneratorVersion?: string;
  }): Promise<SaveResult>;
  updateSimulation(input: {
    simulationId: string;
    expectedVersion: number;
    changes: SimulationSettings;
    scriptGeneratorVersion?: string;
  }): Promise<SaveResult>;
};

export function createDataApiClient(options: DataApiClientOptions): DataApiClient {
  const apiUrl = options.apiUrl.replace(/\/$/, "");
  const idleMs = options.idleMs ?? 4 * 60 * 1000;
  const warmUpBackoffMs = options.warmUpBackoffMs ?? [200, 400, 800, 1600, 3200];
  const retryBackoffMs = options.retryBackoffMs ?? [300, 800, 1500];
  const fetchImpl = options.fetch ?? globalThis.fetch.bind(globalThis);
  const sleep = options.sleep ?? ((ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms)));
  const now = options.now ?? Date.now;

  let lastSuccessAt: number | null = null;
  let warmUp: Promise<void> | null = null;

  async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
    const response = await fetchImpl(`${apiUrl}${path}`, {
      method,
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${await options.getToken()}`,
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const text = await response.text();
    let parsed: unknown = null;
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = text;
      }
    }
    if (!response.ok) {
      const details = parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : {};
      throw new DataApiError(
        response.status,
        typeof details.code === "string" ? details.code : null,
        typeof details.message === "string" ? details.message : `HTTP ${response.status}`,
        parsed,
      );
    }
    lastSuccessAt = now();
    return parsed as T;
  }

  async function runWarmUp(): Promise<void> {
    for (let attempt = 0; ; attempt += 1) {
      try {
        await send<string>("GET", "/rpc/current_user_id");
        return;
      } catch (error) {
        if (!isColdStartError(error) || attempt >= warmUpBackoffMs.length) {
          throw error;
        }
        await sleep(warmUpBackoffMs[attempt]);
      }
    }
  }

  // Every request waits here. Only one warm-up runs at a time; a failed
  // warm-up is not cached, so the next request tries again.
  async function ready(): Promise<void> {
    if (lastSuccessAt !== null && now() - lastSuccessAt < idleMs) {
      return;
    }
    if (!warmUp) {
      warmUp = runWarmUp().finally(() => {
        warmUp = null;
      });
    }
    await warmUp;
  }

  async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    await ready();
    for (let attempt = 0; ; attempt += 1) {
      try {
        return await send<T>(method, path, body);
      } catch (error) {
        if (!isColdStartError(error) || attempt >= retryBackoffMs.length) {
          throw error;
        }
        await sleep(retryBackoffMs[attempt]);
      }
    }
  }

  return {
    request,
    currentUserId: () => request<string>("GET", "/rpc/current_user_id"),
    listSimulations: () =>
      request("GET", "/simulations?select=*&order=updated_at.desc"),
    getSimulation: async <T,>(id: string) => {
      const rows = await request<T[]>("GET", `/simulations?select=*&id=eq.${encodeURIComponent(id)}`);
      return rows[0] ?? null;
    },
    listVersions: (simulationId) =>
      request(
        "GET",
        `/simulation_versions?select=*&simulation_id=eq.${encodeURIComponent(simulationId)}&order=version_number.desc`,
      ),
    createSimulation: (input) =>
      request<SaveResult>("POST", "/rpc/create_simulation", {
        sim_name: input.simName,
        settings: input.settings ?? {},
        script_generator_version: input.scriptGeneratorVersion ?? null,
      }),
    updateSimulation: (input) =>
      request<SaveResult>("POST", "/rpc/update_simulation", {
        simulation_id: input.simulationId,
        expected_version: input.expectedVersion,
        changes: input.changes,
        script_generator_version: input.scriptGeneratorVersion ?? null,
      }),
  };
}
