import path from "node:path";

import { expect, test } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "./helpers";

// Runs against the labelled SAMPLE dataset (DEMO_JOBS_ENABLED=true) with the lexical embedder.

test("matches ask for a resume before they can be generated", async ({ page }) => {
  await registerUser(page, uniqueEmail("matches-empty"));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Matches" }).first().click();
  await expect(page.getByRole("heading", { name: "Matches", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: "Find my matches" }).click();
  await expect(page.getByText("Matches need your resume first.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Upload a resume" })).toHaveAttribute("href", "/resume");
});

test("ranked matches explain their score and learn from feedback", async ({ page }) => {
  await registerUser(page, uniqueEmail("matches"));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Resume" }).first().click();
  await page.getByLabel("Upload a resume").setInputFiles(path.join(__dirname, "fixtures", "asha-rao-resume.pdf"));
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });

  await page.getByRole("link", { name: "Matches" }).first().click();
  await page.getByRole("button", { name: "Find my matches" }).click();
  await expect(page.getByText(/Scored \d+ postings and kept your top \d+/)).toBeVisible();

  const cards = page.getByRole("region", { name: "For you matches" }).locator("article");
  await expect(cards.first()).toBeVisible();
  const first = cards.first();
  const firstTitle = (await first.getByRole("heading", { level: 3 }).innerText()).trim();
  await expect(first.getByLabel(/^Match score \d+ out of 100$/)).toBeVisible();
  await expect(first.getByText("Sample, not a real job")).toBeVisible();
  await expect(first.getByRole("img", { name: /^\d+ of 100: Skills/ })).toBeVisible();

  // The calculation is inspectable down to individual skills.
  await first.getByRole("button", { name: "How this score was calculated" }).click();
  const calc = first.getByRole("table", { name: "Score calculation" });
  await expect(calc.getByRole("rowheader", { name: "Semantic fit" })).toBeVisible();
  await expect(calc.getByRole("rowheader", { name: "Match score" })).toBeVisible();
  await expect(first.getByText("How each skill in the posting was counted")).toBeVisible();
  await expect(first.getByRole("cell", { name: /^Required \(×1(\.0)?\)$/ }).first()).toBeVisible();

  // Save the top match: it appears under Saved.
  await first.getByRole("button", { name: "Save", exact: true }).click();
  await expect(first.getByRole("button", { name: "Saved" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("tab", { name: /Saved/ }).click();
  const saved = page.getByRole("region", { name: "Saved matches" }).locator("article");
  await expect(saved).toHaveCount(1);
  await expect(saved.first().getByRole("heading", { name: firstTitle })).toBeVisible();

  // Dismiss the second match: it leaves "For you" and shows under Dismissed.
  await page.getByRole("tab", { name: /For you/ }).click();
  const second = page.getByRole("region", { name: "For you matches" }).locator("article").nth(1);
  const secondTitle = (await second.getByRole("heading", { level: 3 }).innerText()).trim();
  await second.getByRole("button", { name: "Dismiss" }).click();
  await expect(page.getByText(/won't be recommended again/)).toBeVisible();
  await expect(
    page.getByRole("region", { name: "For you matches" }).getByRole("heading", { name: secondTitle, exact: true }),
  ).toBeHidden();
  await page.getByRole("tab", { name: /Dismissed/ }).click();
  await expect(
    page.getByRole("region", { name: "Dismissed matches" }).getByRole("heading", { name: secondTitle, exact: true }),
  ).toBeVisible();

  // The match score follows the job into its detail page.
  await page.getByRole("tab", { name: /Saved/ }).click();
  await page.getByRole("region", { name: "Saved matches" }).getByRole("link", { name: firstTitle }).click();
  await expect(page.getByRole("heading", { name: firstTitle, level: 1 })).toBeVisible();
  await expect(page.getByText(/(Strong|Good|Partial|Weak) match/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Saved" })).toHaveAttribute("aria-pressed", "true");
});
