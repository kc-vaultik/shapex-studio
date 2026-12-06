import { expect, test } from "@playwright/test";

const apiKey = process.env.AIPOS_API_KEY || "test-key";

test("operator approves a pending send from the console", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("API key").fill(apiKey);
  await page.getByRole("button", { name: "Enter" }).click();
  await expect(page.getByRole("heading", { name: "Portfolio" })).toBeVisible();
  await expect(page.getByRole("link", { name: /Ledgerboard/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /Northline Consulting/ })).toBeVisible();

  await page.getByRole("link", { name: /Approvals/ }).click();
  const card = page.locator("article", { hasText: "send_external_message" });
  await expect(card).toBeVisible();
  await expect(card.getByText("Send the pilot follow-up")).toBeVisible();
  await card.getByRole("button", { name: "Approve" }).click();

  await expect(page.getByText("Nothing is waiting.")).toBeVisible();
  await page.goto("/");
  await page.getByRole("link", { name: /Ledgerboard/ }).click();
  await expect(page.getByRole("heading", { name: "Ledgerboard" })).toBeVisible();
  await expect(page.getByRole("cell", { name: /Send the pilot follow-up/ }).first()).toBeVisible();
  await expect(page.getByText("completing").first()).toBeVisible();
});
