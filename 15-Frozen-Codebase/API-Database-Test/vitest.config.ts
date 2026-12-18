import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: {
      // src/client/data-api.ts imports the frontend's neon-js client from
      // `@/services/auth`; tests use a stand-in.
      "@/services/auth": fileURLToPath(new URL("./tests/fakes/neon-auth-client.ts", import.meta.url)),
    },
  },
  test: {
    // The default "forks" pool intermittently fails to start workers on this
    // Windows/OneDrive checkout ("Cannot read properties of undefined (reading
    // 'config')"); threads are reliable.
    pool: "threads",
  },
});
