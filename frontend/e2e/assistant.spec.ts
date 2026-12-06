import path from "node:path";

import { expect, type Page, test } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "./helpers";

// The backend runs against tests/fakes/fake_llm_server.py in CI (a scripted model). Tools, scores,
// cards, citation checks, approvals and memory are all real.

async function withResume(page: Page, email: string) {
  await registerUser(page, uniqueEmail(email));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Resume" }).first().click();
  await page.getByLabel("Upload a resume").setInputFiles(path.join(__dirname, "fixtures", "asha-rao-resume.pdf"));
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });
}

test("multi-agent answer shows its steps, cards and cited sources", async ({ page }) => {
  await withResume(page, "assistant");
  await page.getByRole("link", { name: "Assistant" }).first().click();
  await expect(page.getByRole("heading", { name: "Assistant", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: /Find Python internships in Bengaluru/ }).click();

  const answer = page.getByRole("article").last();
  await expect(answer.getByText("Here's what I found for your request.")).toBeVisible({ timeout: 30_000 });
  // The work log collapses to one line listing the specialists that ran.
  await expect(answer.getByRole("button", { name: /Job Discovery, Skill Gap: \d+ steps?/ })).toBeVisible();
  await answer.getByRole("button", { name: /Job Discovery, Skill Gap/ }).click();
  await expect(answer.getByText(/Searched postings: \d+ of \d+ postings/)).toBeVisible();

  // A result card with real postings from the sample dataset.
  await expect(answer.getByText(/found$/).first()).toBeVisible();
  await expect(answer.getByText("Sample").first()).toBeVisible();

  // Citation chip opens the source it points at.
  await answer.getByRole("button", { name: "Source S1" }).click();
  await expect(answer.getByText("From your documents")).toBeVisible();
  await expect(answer.locator("li", { hasText: "Your resume" }).first()).toBeVisible();

  // The conversation is listed and reloads from the server.
  await page.reload();
  await page
    .getByRole("button", { name: /Find Python internships in Bengaluru/ })
    .first()
    .click();
  await expect(page.getByText("Here's what I found for your request.")).toBeVisible();
});

test("memory needs consent, records stated preferences, and can be forgotten", async ({ page }) => {
  await registerUser(page, uniqueEmail("memory"));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Memory" }).first().click();
  await expect(page.getByRole("heading", { name: "Memory", level: 1 })).toBeVisible();
  await expect(page.getByText("Nothing remembered yet.")).toBeVisible();
  const consent = page.getByLabel("Let CareerPilot remember career preferences from my messages");
  if (!(await consent.isChecked())) await consent.click();
  await expect(page.getByText("Memory is on")).toBeVisible();

  await page.getByRole("link", { name: "Assistant" }).first().click();
  await page.getByRole("textbox", { name: "Message" }).fill("I prefer remote roles from now on.");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(/Remembered: Remote/)).toBeVisible({ timeout: 30_000 });

  await page.getByRole("link", { name: "Review or undo" }).click();
  await expect(page.getByRole("heading", { name: "Job preferences" })).toBeVisible();
  await expect(page.getByText("Work modes", { exact: true })).toBeVisible();
  await expect(page.getByText("From your words: “I prefer remote roles from now on”")).toBeVisible();
  await page.getByRole("button", { name: "Forget Work modes" }).click();
  await expect(page.getByText("Nothing remembered yet.")).toBeVisible();
});

test("saving a job waits for approval", async ({ page }) => {
  await withResume(page, "approve");
  await page.getByRole("link", { name: "Assistant" }).first().click();
  await page.getByRole("textbox", { name: "Message" }).fill("Find backend internships and save the top one");
  await page.getByRole("button", { name: "Send" }).click();

  const approval = page.getByRole("region", { name: "Action waiting for your approval" });
  await expect(approval).toBeVisible({ timeout: 30_000 });
  await expect(approval.getByText(/^Mark “.+” at .+ as saved in your tracker\?$/)).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Message" })).toBeDisabled();
  await approval.getByRole("button", { name: "Approve" }).click();

  await expect(page.getByText(/^Marked “.+” as saved\.$/)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("textbox", { name: "Message" })).toBeEnabled();

  await page.getByRole("link", { name: "Matches" }).first().click();
  await page.getByRole("tab", { name: /Saved/ }).click();
  await expect(page.getByRole("region", { name: "Saved matches" }).locator("article")).toHaveCount(1);

  // The approved action also put it on the application board.
  await page.getByRole("link", { name: "Applications" }).first().click();
  await expect(page.getByRole("region", { name: /^Saved/ }).locator("li")).toHaveCount(1);
});
