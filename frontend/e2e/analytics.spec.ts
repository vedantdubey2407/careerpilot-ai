import path from "node:path";

import { expect, test } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "./helpers";

test("analytics start empty, then reflect real activity", async ({ page }) => {
  await registerUser(page, uniqueEmail("analytics"));
  await completeOnboarding(page);
  await page
    .getByRole("link", { name: /Analytics/ })
    .first()
    .click();
  await expect(page.getByRole("heading", { name: "Analytics", level: 1 })).toBeVisible();
  await expect(page.getByText("Nothing tracked yet.")).toBeVisible();
  await expect(page.getByText(/Refresh your matches at least twice/)).toBeVisible();

  // Some real activity: a resume, matches, two tracked jobs, one applied.
  await page.getByRole("link", { name: "Resume" }).first().click();
  await page.getByLabel("Upload a resume").setInputFiles(path.join(__dirname, "fixtures", "asha-rao-resume.pdf"));
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });
  await page.getByRole("link", { name: "Matches" }).first().click();
  await page.getByRole("button", { name: "Find my matches" }).click();
  await expect(page.getByText(/Scored \d+ postings/)).toBeVisible();
  await page.getByRole("button", { name: "Refresh matches" }).click();
  await expect(page.getByText(/Scored \d+ postings/).first()).toBeVisible();
  await page.getByRole("link", { name: "Applications" }).first().click();
  for (const [role, status] of [
    ["Backend Intern", "applied"],
    ["SDE Intern", "saved"],
  ]) {
    await page.getByRole("button", { name: "Add an application" }).first().click();
    await page.getByLabel("Role").fill(role);
    await page.getByLabel("Company").fill("Example Labs");
    await page.getByLabel("Status").selectOption(status);
    await page.getByRole("button", { name: "Add", exact: true }).click();
    await expect(page.getByText(`Added ${role} at Example Labs`)).toBeVisible();
  }

  await page
    .getByRole("link", { name: /Analytics/ })
    .first()
    .click();
  const totals = page.getByRole("region", { name: "Totals" });
  await expect(totals.getByText("Tracked")).toBeVisible();
  await expect(totals.locator("div", { hasText: /^Tracked2/ })).toBeVisible();
  await expect(totals.locator("div", { hasText: /^Applied1/ })).toBeVisible();

  // Charts have accessible names and a table view with the same numbers.
  await expect(page.getByRole("img", { name: "Applications added and applied per week" })).toBeVisible();
  const apps = page.getByRole("region", { name: "Applications over time" });
  await apps.getByText("Show as table").click();
  await expect(apps.getByRole("table").locator("tbody tr").last()).toContainText("2");
  await expect(page.getByRole("region", { name: "Where your applications are" }).getByText("of 2")).toBeVisible();
  await expect(page.getByRole("img", { name: "Average match score per refresh" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Skill demand for your target role" })).toContainText(
    /collected postings/,
  );

  // AI usage lists features by name, never content.
  await expect(
    page.getByRole("region", { name: "AI usage" }).getByRole("rowheader", { name: /Resume reading/ }),
  ).toBeVisible();
});
