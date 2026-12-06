import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const screenshots = process.env.P06_SCREENSHOT_DIR || fileURLToPath(new URL("../../docs/screenshots", import.meta.url));

test("plans, replays and documents the running application", async ({ page }) => {
  const key = process.env.P06_API_KEY;
  if (!key) throw new Error("P06_API_KEY is required for end-to-end testing");
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));

  await page.goto("/");
  await page.getByLabel("API key", { exact: true }).fill(key);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Connected workspace")).toBeVisible();

  // Plan Lab: fixture plan with an injected transient failure, retried and completed.
  await page.getByLabel("Injected scenario").selectOption("transient_failure");
  const created = page.waitForResponse((response) =>
    response.request().method() === "POST" && new URL(response.url()).pathname === "/api/v1/runs");
  await page.getByRole("button", { name: "Run plan", exact: true }).click();
  expect((await created).status()).toBe(201);
  await expect(page.locator(".evidence-panel .card-heading .status-succeeded")).toBeVisible({ timeout: 15000 });
  await expect(page.locator(".mini-metrics")).toContainText("tool calls");
  await expect(page.getByLabel("Run graph replay")).toContainText("Step");
  await page.screenshot({ path: join(screenshots, "plan-lab.png"), fullPage: true });

  // Least privilege: an engineer's incident plan is denied at the operator-only step.
  await page.getByLabel("Injected scenario").selectOption("none");
  await page.getByLabel("Template", { exact: true }).selectOption("incident_triage");
  await page.getByRole("button", { name: "Run plan", exact: true }).click();
  await expect(page.locator(".evidence-panel")).toContainText("POLICY_DENIED", { timeout: 15000 });
  await expect(page.locator(".evidence-panel table")).toContainText("denied");

  // Rejected proposal: a cycle is refused before anything runs.
  await page.getByLabel("Injected scenario").selectOption("cyclic_proposal");
  await page.getByRole("button", { name: "Run plan", exact: true }).click();
  await expect(page.locator(".error-card")).toContainText("GRAPH_CYCLE", { timeout: 15000 });

  await page.getByRole("button", { name: "Run History", exact: true }).click();
  await expect(page.locator(".history-table tbody tr")).not.toHaveCount(0);
  await page.screenshot({ path: join(screenshots, "run-history.png"), fullPage: true });

  await page.getByRole("button", { name: "About this Project", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Evidence, not summaries" })).toBeVisible();
  await page.screenshot({ path: join(screenshots, "knowledge-base.png"), fullPage: true });

  await page.getByRole("button", { name: "API Explorer", exact: true }).click();
  await expect(page.getByRole("heading", { name: "API Explorer" })).toBeVisible();
  await page.screenshot({ path: join(screenshots, "api-explorer.png"), fullPage: true });

  await page.getByRole("button", { name: "Check My Understanding", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Check My Understanding" })).toBeVisible();
  const grade = page.getByRole("button", { name: "Check all 7 answers" });
  await expect(grade).toBeDisabled();
  const questions = page.locator("article.question");
  await expect(questions).toHaveCount(7);
  for (let index = 0; index < 7; index += 1) {
    await questions.nth(index).getByRole("button").first().click();
  }
  await grade.click();
  await expect(page.getByRole("status")).toContainText("/ 7 correct");
  await page.screenshot({ path: join(screenshots, "understanding.png"), fullPage: true });

  expect(failures).toEqual([]);
});
