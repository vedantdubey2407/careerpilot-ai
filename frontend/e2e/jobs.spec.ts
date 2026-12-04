import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "./helpers";

// Runs against the labelled SAMPLE dataset (DEMO_JOBS_ENABLED=true): the only job data available offline.

async function openJobSearch(page: Page, tag: string) {
  await registerUser(page, uniqueEmail(tag));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Job search" }).first().click();
  await expect(page.getByRole("heading", { name: "Job search", level: 1 })).toBeVisible();
}

test("natural-language search becomes editable criteria with explained results", async ({ page }) => {
  await openJobSearch(page, "jobs-nl");
  await page.getByRole("button", { name: /Entry-level Python backend internships/ }).click();

  const criteria = page.getByLabel("Search criteria");
  await expect(criteria.getByText("Bengaluru")).toBeVisible();
  await expect(criteria.getByText("Internship")).toBeVisible();
  await expect(criteria.getByText("mentions fastapi")).toBeVisible();

  const first = page.locator("article").first();
  await expect(first.getByRole("link", { name: "Backend Engineer Intern" })).toBeVisible();
  await expect(first.getByText("Sample, not a real job")).toBeVisible();
  await expect(first.getByRole("link", { name: /Original posting/ })).toHaveAttribute("href", /example\.com/);

  await first.getByText("Why this result").click();
  await expect(first.getByText(/Keyword match: #1/)).toBeVisible();

  // Removing criteria re-runs the search with the edited criteria.
  await criteria.getByRole("button", { name: "Remove mentions fastapi" }).click();
  await expect(criteria.getByText("mentions fastapi")).toBeHidden();
  await criteria.getByRole("button", { name: "Remove mentions sql" }).click();
  await expect(criteria.getByText("mentions sql")).toBeHidden();
  await expect(page.locator("article").filter({ hasText: "Python Developer Intern - Automation" })).toBeVisible();
});

test("filters narrow results and the sources panel is honest about sample data", async ({ page }) => {
  await openJobSearch(page, "jobs-filter");
  await expect(page.getByRole("heading", { name: /\d+ jobs/ })).toBeVisible();
  await page.getByRole("group", { name: "Work mode" }).getByRole("checkbox", { name: "Hybrid" }).click();
  await expect(page.getByLabel("Search criteria").getByText("Hybrid")).toBeVisible();
  const cards = page.locator("article");
  await expect(cards.first()).toBeVisible();
  for (const card of await cards.all()) await expect(card.getByText("Hybrid", { exact: true })).toBeVisible();
  const sources = page.getByRole("region", { name: "Where these jobs come from" });
  await expect(sources.getByText("Sample data (not real postings)")).toBeVisible();
  await expect(sources.getByText(/Invented sample postings/)).toBeVisible();
});

test("job detail shows skills against my resume and links to the original", async ({ page }) => {
  await registerUser(page, uniqueEmail("jobs-detail"));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Resume" }).first().click();
  await page.getByLabel("Upload a resume").setInputFiles(path.join(__dirname, "fixtures", "asha-rao-resume.pdf"));
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });

  await page.getByRole("link", { name: "Job search" }).first().click();
  await page.getByLabel("Describe the job you're looking for").fill("backend engineer intern");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  const card = page.locator("article").filter({ hasText: "Backend Engineer Intern" }).first();
  await expect(card.getByText(/of \d+ required skills on your profile/)).toBeVisible();

  await card.getByRole("link", { name: "Backend Engineer Intern" }).click();
  await expect(page.getByRole("heading", { name: "Backend Engineer Intern", level: 1 })).toBeVisible();
  // Sample postings are labelled as such even on the outbound link.
  await expect(page.getByRole("link", { name: /View sample posting/ })).toHaveAttribute("href", /example\.com/);
  await expect(page.getByText(/doesn't mean you don't have it/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Similar postings" })).toBeVisible();
});
