import path from "node:path";

import { expect, test } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "./helpers";

// Scores come from the TEST-ONLY scripted model in CI; the rubric checks, integrity check, storage and
// summary are the real backend.

const ANSWER =
  "During my internship our API got slow, so I profiled the endpoints and found a query that ran once per row. " +
  "I replaced it with a join and added an index in PostgreSQL. I added a test so it would not come back, and the " +
  "page loaded much faster afterwards.";

test("a mock interview asks grounded questions, scores each answer and summarises the session", async ({ page }) => {
  await registerUser(page, uniqueEmail("interview"));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Resume" }).first().click();
  await page.getByLabel("Upload a resume").setInputFiles(path.join(__dirname, "fixtures", "asha-rao-resume.pdf"));
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });

  await page
    .getByRole("link", { name: /Mock interviews/ })
    .first()
    .click();
  await page.getByLabel("Questions").selectOption("3");
  await page.getByRole("button", { name: "Start interview" }).click();
  await expect(page).toHaveURL(/\/interviews\?id=/, { timeout: 30_000 });
  await expect(page.getByText("Question 1 of 3")).toBeVisible();

  // Answer the first question: rubric scores with reasons, and a rewrite that only uses what was said.
  await page.getByLabel("Your answer").fill(ANSWER);
  await page.getByRole("button", { name: "Submit answer" }).click();
  const ev = page.getByRole("region", { name: "Evaluation" });
  await expect(ev.getByText(/How this answer scored|Basic checks/)).toBeVisible({ timeout: 30_000 });
  await expect(ev.getByRole("img", { name: /^Clarity: \d of 5$/ })).toBeVisible();
  await expect(ev.getByText("A stronger version, using only what you said")).toBeVisible();

  // Retry keeps the earlier attempt.
  await page.getByRole("button", { name: "Try this question again" }).click();
  await page.getByLabel("Your answer").fill(ANSWER + " I would also measure it next time.");
  await page.getByRole("button", { name: "Submit answer" }).click();
  await expect(page.getByText("Your answer (attempt 2)")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/Earlier attempts:/)).toBeVisible();

  // Next question, then finish.
  await page.getByRole("button", { name: "Next question" }).click();
  await expect(page.getByText("Question 2 of 3")).toBeVisible();
  await page.getByRole("button", { name: "Finish and see summary" }).click();
  const summary = page.getByRole("region", { name: "Summary" });
  await expect(summary.getByText(/1 of 3 questions answered/)).toBeVisible();
  await expect(summary.getByRole("img", { name: /^Clarity: [\d.]+ of 5$/ })).toBeVisible();

  // History lists it.
  await page.getByRole("button", { name: "All interviews" }).click();
  await expect(page.getByRole("region", { name: "Past interviews" }).getByText(/1 of 3 answered/)).toBeVisible();
});
