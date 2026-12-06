import path from "node:path";

import { expect, test } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "./helpers";

// Drafts come from the TEST-ONLY scripted model in CI; fact checks, storage, editing and export are real.

test("draft a cover letter for a tracked job, edit it and export it", async ({ page }) => {
  await registerUser(page, uniqueEmail("docs"));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Resume" }).first().click();
  await page.getByLabel("Upload a resume").setInputFiles(path.join(__dirname, "fixtures", "asha-rao-resume.pdf"));
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });

  // Track a job by hand, then draft from its detail panel.
  await page.getByRole("link", { name: "Applications" }).first().click();
  await page.getByRole("button", { name: "Add an application" }).first().click();
  await page.getByLabel("Role").fill("Backend Intern");
  await page.getByLabel("Company").fill("Example Labs");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await page.getByRole("button", { name: /Backend Intern/ }).click();
  await page.getByRole("dialog").getByRole("link", { name: "Draft a cover letter" }).click();

  await expect(page.getByRole("heading", { name: "Documents", level: 1 })).toBeVisible();
  await expect(page.getByLabel("Document type")).toHaveValue("cover_letter");
  await expect(page.getByLabel(/^For/)).toHaveValue(/.+/);
  await page.getByRole("button", { name: "Write draft" }).click();
  await expect(page.getByText(/^Draft ready/)).toBeVisible({ timeout: 30_000 });

  const doc = page.getByRole("article", { name: "Document" });
  await expect(doc.getByLabel("Text")).toHaveValue(/Backend Intern role at Example Labs/);

  // Edit and save; then export both formats.
  await doc.getByLabel("Text").fill("Dear Hiring Manager,\n\nMy own words.\n\nBest regards");
  await doc.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Document saved")).toBeVisible();
  await expect(doc.getByText("· edited by you")).toBeVisible();
  const [pdf] = await Promise.all([page.waitForEvent("download"), doc.getByRole("button", { name: "PDF" }).click()]);
  expect(pdf.suggestedFilename()).toMatch(/\.pdf$/);
  const [word] = await Promise.all([page.waitForEvent("download"), doc.getByRole("button", { name: "Word" }).click()]);
  expect(word.suggestedFilename()).toMatch(/\.docx$/);

  // It's in the list after a reload.
  await page.reload();
  await expect(page.getByRole("region", { name: "Your documents" }).getByText(/Cover letter ·/)).toBeVisible();
});

test("follow-ups need a tracked job", async ({ page }) => {
  await registerUser(page, uniqueEmail("docs-follow"));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Documents" }).first().click();
  await page.getByLabel("Document type").selectOption("followup");
  await expect(page.getByRole("button", { name: "Write draft" })).toBeDisabled();
  await expect(page.getByText(/Save a match or add one there first/)).toBeVisible();
});
