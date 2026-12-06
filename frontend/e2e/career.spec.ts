import path from "node:path";

import { expect, type Page, test } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "./helpers";

// Runs against the labelled SAMPLE dataset (DEMO_JOBS_ENABLED=true). Roadmap wording comes from the
// TEST-ONLY scripted model in CI and is validated by the real backend.

async function withResume(page: Page, tag: string) {
  await registerUser(page, uniqueEmail(tag));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Resume" }).first().click();
  await page.getByLabel("Upload a resume").setInputFiles(path.join(__dirname, "fixtures", "asha-rao-resume.pdf"));
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });
}

test("skill gaps compare the target role with my resume and show the sample behind the numbers", async ({ page }) => {
  await withResume(page, "skills");
  await page
    .getByRole("link", { name: /Skill gaps/ })
    .first()
    .click();
  await expect(page.getByRole("heading", { name: "Skill gaps", level: 1 })).toBeVisible();

  // Defaults to the target role chosen in onboarding.
  await expect(page.getByLabel("Target role")).toHaveValue("Backend Developer");
  await expect(page.getByText(/high-importance skills\s+are on your profile/)).toBeVisible();

  // Every market figure carries its sample size and says it isn't the whole market.
  const market = page.getByRole("region", { name: "In the postings" });
  await expect(market.getByText(/matching postings/)).toBeVisible();
  await expect(market.getByText(/not the whole job market/)).toBeVisible();

  // Ranked gaps; a skill not on the resume is labelled as such, not as lacking.
  const gaps = page.getByRole("listitem").filter({ hasText: "Not on your resume" });
  await expect(gaps.first()).toBeVisible();
  const skill = (await gaps.first().getByRole("heading", { level: 3 }).innerText()).trim();

  // Telling CareerPilot you have it moves it out of the gaps.
  await gaps
    .first()
    .getByRole("button", { name: `Update ${skill}` })
    .click();
  await page.getByRole("menuitem", { name: "I have this" }).click();
  await expect(page.getByText(`${skill}: added to your profile`)).toBeVisible();
  const have = page.getByRole("region", { name: "Already on your profile" });
  await expect(have.getByText(skill, { exact: true })).toBeVisible();

  // No readiness percentage anywhere on the page.
  await expect(page.getByText(/\d+\s?%\s*(ready|readiness|job[- ]ready)/i)).toHaveCount(0);
});

test("a roadmap can be built, edited, reordered and ticked off", async ({ page }) => {
  await withResume(page, "roadmap");
  await page
    .getByRole("link", { name: /Skill gaps/ })
    .first()
    .click();
  await page.getByRole("link", { name: "Plan these gaps" }).click();
  await expect(page.getByRole("heading", { name: "Build a roadmap" })).toBeVisible();
  await page.getByLabel("Hours a week").fill("10");
  await page.getByRole("button", { name: "Build roadmap" }).click();
  await expect(page.getByText("Roadmap created")).toBeVisible({ timeout: 30_000 });

  await expect(page.getByText(/^0 of \d+ milestones done/)).toBeVisible();
  const items = page.getByRole("region", { name: "Milestones" }).locator("ol > li");
  const count = await items.count();
  expect(count).toBeGreaterThan(1);
  await expect(page.getByText(/Finishes around/)).toBeVisible();
  // Each milestone has a practice project and official docs or a named resource.
  await expect(items.first().getByText("Project:")).toBeVisible();

  // Tick off the first milestone.
  const firstTitle = (await items.first().getByRole("heading", { level: 3 }).innerText()).trim();
  await items.first().getByRole("checkbox").click();
  await expect(page.getByText(`Completed “${firstTitle}”`)).toBeVisible();
  await expect(page.getByText(/^1 of \d+ milestones done/)).toBeVisible();

  // Edit the second one.
  await items.nth(1).getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Title").fill("My own milestone title");
  await page.getByRole("button", { name: "Save milestone" }).click();
  await expect(items.nth(1).getByRole("heading", { name: "My own milestone title" })).toBeVisible();

  // Move it to the top; order and progress survive a reload.
  await page.getByRole("button", { name: "Move “My own milestone title” up" }).click();
  await expect(items.first().getByRole("heading", { level: 3 })).toHaveText("My own milestone title");
  await page.reload();
  await expect(items.first().getByRole("heading", { level: 3 })).toHaveText("My own milestone title");
  await expect(page.getByText(/^1 of \d+ milestones done/)).toBeVisible();

  // Reassessing only suggests.
  await page.getByRole("button", { name: "Check now" }).click();
  await expect(page.getByText(/None of the planned skills is on your profile yet|Now on your profile/)).toBeVisible();
});

test("the assistant can build a roadmap and link to it", async ({ page }) => {
  await withResume(page, "assistant-roadmap");
  await page.getByRole("link", { name: "Assistant" }).first().click();
  await page.getByRole("textbox", { name: "Message" }).fill("Make me a learning roadmap for backend roles");
  await page.getByRole("button", { name: "Send" }).click();
  const answer = page.getByRole("article").last();
  await expect(answer.getByText("Here's what I found for your request.")).toBeVisible({ timeout: 30_000 });
  await answer.getByRole("link", { name: "Open roadmap" }).click();
  await expect(page).toHaveURL(/\/roadmap\?id=/);
  await expect(page.getByText(/^0 of \d+ milestones done/)).toBeVisible();
});
