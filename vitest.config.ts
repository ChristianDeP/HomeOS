import { defineConfig } from "vitest/config";

// Only the Routing Middleware is tested from the repository root.
// The frontend has its own vitest config in frontend/.
export default defineConfig({
  test: {
    environment: "node",
    include: ["middleware.test.ts"],
  },
});
