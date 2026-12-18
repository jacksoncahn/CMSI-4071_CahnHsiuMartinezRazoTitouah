// Test stand-in for the frontend's `@/services/auth` module, which exports the
// neon-js `client` that src/client/data-api.ts uses. Only the parts that file
// calls are implemented: client.rpc, client.from(...).select/eq/order, and
// client.auth.getSession. tsconfig.json (paths) and vitest.config.ts (alias)
// point `@/services/auth` here; the frontend resolves it to the real module.

export type FakeResponse = { data: unknown; error: unknown; status: number };

export type FakeCall = {
  kind: "rpc" | "from";
  name: string;
  args?: Record<string, unknown>;
  select?: string;
  filters: [string, string][];
  order?: { column: string; ascending: boolean };
};

const state: {
  queue: FakeResponse[];
  fallback: (call: FakeCall) => FakeResponse;
  calls: FakeCall[];
} = { queue: [], fallback: defaultFallback, calls: [] };

function defaultFallback(call: FakeCall): FakeResponse {
  if (call.kind === "rpc" && call.name === "current_user_id") {
    return { data: "user-1", error: null, status: 200 };
  }
  return { data: [], error: null, status: 200 };
}

function respond(call: FakeCall): FakeResponse {
  state.calls.push(call);
  return state.queue.shift() ?? state.fallback(call);
}

// Test controls.
export const fake = {
  reset(): void {
    state.queue = [];
    state.fallback = defaultFallback;
    state.calls = [];
  },
  // Replies used in order, before the fallback.
  reply(...responses: FakeResponse[]): void {
    state.queue.push(...responses);
  },
  setFallback(fallback: (call: FakeCall) => FakeResponse): void {
    state.fallback = fallback;
  },
  get calls(): FakeCall[] {
    return state.calls;
  },
};

class FakeQuery implements PromiseLike<FakeResponse> {
  private readonly call: FakeCall;

  constructor(table: string) {
    this.call = { kind: "from", name: table, filters: [] };
  }

  select(columns: string): FakeQuery {
    this.call.select = columns;
    return this;
  }

  eq(column: string, value: string): FakeQuery {
    this.call.filters.push([column, value]);
    return this;
  }

  order(column: string, options: { ascending: boolean }): FakeQuery {
    this.call.order = { column, ascending: options.ascending };
    return this;
  }

  then<TResult1 = FakeResponse, TResult2 = never>(
    onfulfilled?: ((value: FakeResponse) => TResult1 | PromiseLike<TResult1>) | null,
    onrejected?: ((reason: unknown) => TResult2 | PromiseLike<TResult2>) | null,
  ): PromiseLike<TResult1 | TResult2> {
    return Promise.resolve(respond(this.call)).then(onfulfilled, onrejected);
  }
}

export const client = {
  rpc(name: string, args: Record<string, unknown>): Promise<FakeResponse> {
    return Promise.resolve(respond({ kind: "rpc", name, args, filters: [] }));
  },
  from(table: string): FakeQuery {
    return new FakeQuery(table);
  },
  auth: {
    async getSession() {
      return { data: { user: { id: "user-1" }, session: { id: "session-1" } }, error: null };
    },
  },
};
