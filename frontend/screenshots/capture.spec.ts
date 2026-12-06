import path from "node:path";

import { expect, type Page, test } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "../e2e/helpers";

const OUT = path.join(__dirname, "..", "..", "docs", "screenshots");
const RESUME = path.join(__dirname, "..", "e2e", "fixtures", "asha-rao-resume.pdf");

async function shot(page: Page, name: string) {
  // The app keeps a stream open, so "networkidle" never fires; let rendering settle instead.
  await page.waitForTimeout(1200);
  // Toasts are transient and would cover the content.
  await page.addStyleTag({ content: "[data-sonner-toaster]{display:none!important}" });
  await page.screenshot({ path: path.join(OUT, `${name}.png`) });
}

async function nav(page: Page, name: RegExp | string) {
  await page.getByRole("link", { name }).first().click();
}

test("capture the main screens", async ({ page }) => {
  await registerUser(page, uniqueEmail("shots"));
  await completeOnboarding(page);
  await nav(page, "Resume");
  await page.getByLabel("Upload a resume").setInputFiles(RESUME);
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 30_000 });

  // Matches with one score opened into its calculation.
  await nav(page, "Matches");
  await page.getByRole("button", { name: "Find my matches" }).click();
  await expect(page.getByText(/Scored \d+ postings/)).toBeVisible({ timeout: 30_000 });
  const first = page.getByRole("article").first();
  await first.getByRole("button", { name: "How this score was calculated" }).click();
  await shot(page, "matches");
  await first.getByRole("button", { name: "Save", exact: true }).click();
  await page.getByRole("article").nth(1).getByRole("button", { name: "Applied", exact: true }).click();
  await page.waitForTimeout(500);
  await page.getByRole("article").nth(2).getByRole("button", { name: "Interested", exact: true }).click();
  await page.waitForTimeout(500);

  await nav(page, /Skill gaps/);
  await expect(page.getByText(/high-importance skills\s+are on your profile/)).toBeVisible({ timeout: 30_000 });
  await shot(page, "skill-gaps");

  await page.getByRole("link", { name: "Plan these gaps" }).click();
  await page.getByLabel("Hours a week").fill("10");
  await page.getByRole("button", { name: "Build roadmap" }).click();
  await expect(
    page
      .getByRole("listitem")
      .filter({ has: page.getByRole("checkbox") })
      .first(),
  ).toBeVisible({
    timeout: 30_000,
  });
  await shot(page, "roadmap");

  await nav(page, "Assistant");
  await page.getByRole("button", { name: /Find Python internships in Bengaluru/ }).click();
  const answer = page.getByRole("article").last();
  await expect(answer.getByText("Here's what I found for your request.")).toBeVisible({ timeout: 60_000 });
  await answer.getByRole("button", { name: /Job Discovery, Skill Gap/ }).click();
  await shot(page, "assistant");

  await nav(page, /Mock interviews/);
  await page.getByLabel("Questions").selectOption("3");
  await page.getByRole("button", { name: "Start interview" }).click();
  await expect(page.getByText("Question 1 of 3")).toBeVisible({ timeout: 30_000 });
  await page
    .getByLabel("Your answer")
    .fill(
      "During my internship our API got slow, so I profiled the endpoints and found a query that ran once per row. " +
        "I replaced it with a join and added an index in PostgreSQL, and added a test so it would not come back.",
    );
  await page.getByRole("button", { name: "Submit answer" }).click();
  await expect(
    page.getByRole("region", { name: "Evaluation" }).getByText(/How this answer scored|Basic checks/),
  ).toBeVisible({ timeout: 30_000 });
  await shot(page, "interview");

  await nav(page, "Applications");
  await expect(page.getByRole("heading", { name: "Applications", level: 1 })).toBeVisible();
  await shot(page, "applications");

  await nav(page, /Analytics/);
  await expect(page.getByRole("heading", { name: "Analytics", level: 1 })).toBeVisible();
  await shot(page, "analytics");
});
