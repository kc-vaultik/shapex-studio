import { defineConfig, devices } from "@playwright/test";

const apiKey = process.env.AIPOS_API_KEY || "test-key";
const databaseUrl = process.env.DATABASE_URL || "postgresql+psycopg://aipos:aipos@127.0.0.1:5432/aipos";
const checkpointUrl = process.env.AIPOS_CHECKPOINT_URL || databaseUrl.replace("postgresql+psycopg://", "postgresql://");

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 20_000 },
  use: { ...devices["Desktop Chrome"], baseURL: "http://127.0.0.1:3000" },
  webServer: [
    {
      command: `sh -c 'cd ../.. && uv run alembic upgrade head && PYTHONPATH=src:packages:apps/api AIPOS_SEED_DEMO=1 AIPOS_RUN_INLINE=1 AIPOS_FAKE_LLM=1 AIPOS_ENV=dev AIPOS_API_KEY="$AIPOS_API_KEY" DATABASE_URL="$DATABASE_URL" AIPOS_CHECKPOINT_URL="$AIPOS_CHECKPOINT_URL" uv run uvicorn app.main:app --host 127.0.0.1 --port 8000'`,
      url: "http://127.0.0.1:8000/ready",
      reuseExistingServer: !process.env.CI,
      timeout: 180_000,
      env: {
        ...process.env,
        AIPOS_API_KEY: apiKey,
        DATABASE_URL: databaseUrl,
        AIPOS_CHECKPOINT_URL: checkpointUrl,
      },
    },
    {
      command: "npm run dev",
      url: "http://127.0.0.1:3000/login",
      reuseExistingServer: !process.env.CI,
      timeout: 180_000,
      env: {
        ...process.env,
        AIPOS_API_URL: "http://127.0.0.1:8000",
        AIPOS_API_KEY: apiKey,
      },
    },
  ],
});
