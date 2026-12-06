import path from "node:path";

import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "./helpers";

// Automated WCAG 2.1 A/AA checks with axe-core on every page, in light and dark mode. Serious and critical
// violations fail the test. Automated checks don't replace a manual pass with a keyboard and screen reader.

const PAGES = [
  "/dashboard",
  "/resume",
  "/jobs",
  "/recommendations",
  "/assistant",
  "/skills",
  "/roadmap",
  "/interviews",
  "/applications",
  "/documents",
  "/analytics",
  "/memory",
  "/settings",
];

async function scan(page: Page, label: string) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const bad = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  const summary = bad.map((v) => `${v.id} (${v.impact}): ${v.nodes.length} × ${v.nodes[0]?.target.join(" ")}`);
  expect(summary, `${label}\n${summary.join("\n")}`).toEqual([]);
}

test("public pages pass automated accessibility checks", async ({ page }) => {
  for (const url of ["/login", "/register"]) {
    await page.goto(url);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await scan(page, url);
  }
});

for (const theme of ["light", "dark"] as const) {
  test(`app pages pass automated accessibility checks (${theme})`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.emulateMedia({ colorScheme: theme });
    await registerUser(page, uniqueEmail(`a11y-${theme}`));
    await completeOnboarding(page);
    await page.getByRole("link", { name: "Resume" }).first().click();
    await page.getByLabel("Upload a resume").setInputFiles(path.join(__dirname, "fixtures", "asha-rao-resume.pdf"));
    await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });
    await page.evaluate((t) => {
      document.documentElement.classList.toggle("dark", t === "dark");
      localStorage.setItem("theme", t);
    }, theme);
    for (const url of PAGES) {
      await page.goto(url);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.waitForLoadState("networkidle");
      await scan(page, `${url} (${theme})`);
    }
  });
}
