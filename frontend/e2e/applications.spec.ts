import path from "node:path";

import { expect, test } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "./helpers";

test("saved matches land on the board, and entries can be moved, edited and added by hand", async ({ page }) => {
  await registerUser(page, uniqueEmail("apps"));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Resume" }).first().click();
  await page.getByLabel("Upload a resume").setInputFiles(path.join(__dirname, "fixtures", "asha-rao-resume.pdf"));
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });

  // Save the top match.
  await page.getByRole("link", { name: "Matches" }).first().click();
  await page.getByRole("button", { name: "Find my matches" }).click();
  const first = page.getByRole("region", { name: "For you matches" }).locator("article").first();
  const title = (await first.getByRole("heading", { level: 3 }).innerText()).trim();
  await first.getByRole("button", { name: "Save", exact: true }).click();
  await expect(first.getByRole("button", { name: "Saved" })).toHaveAttribute("aria-pressed", "true");

  // It's on the board under Saved.
  await page.getByRole("link", { name: "Applications" }).first().click();
  await expect(page.getByRole("heading", { name: "Applications", level: 1 })).toBeVisible();
  const saved = page.getByRole("region", { name: /^Saved/ });
  await expect(saved.getByRole("button", { name: new RegExp(title) })).toBeVisible();

  // Drag it to Applied.
  const applied = page.getByRole("region", { name: /^Applied/ });
  await saved.locator("li").first().dragTo(applied.locator("ul"));
  await expect(page.getByText("Moved to Applied")).toBeVisible();
  await expect(applied.getByRole("button", { name: new RegExp(title) })).toBeVisible();

  // Open it: set an interview, a follow-up date in the past, and a recruiter.
  await applied.getByRole("button", { name: new RegExp(title) }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Status").selectOption("interview");
  await dialog.getByLabel("Note for this change (optional)").fill("Phone screen booked");
  await dialog.getByLabel("Follow up on").fill("2026-01-05");
  await dialog.getByLabel("Recruiter", { exact: true }).fill("Priya");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Application saved")).toBeVisible();
  const interview = page.getByRole("region", { name: /^Interview/ });
  await expect(interview.getByRole("button", { name: new RegExp(title) })).toBeVisible();
  await expect(interview.getByText("Follow up now")).toBeVisible();
  await expect(page.getByRole("region", { name: "Follow-ups in the next 7 days" })).toContainText(title);

  // History survives a reload.
  await page.reload();
  await interview.getByRole("button", { name: new RegExp(title) }).click();
  await expect(page.getByRole("dialog").getByText("Phone screen booked")).toBeVisible();
  await expect(page.getByRole("dialog").getByText(/from your matches/)).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).click();

  // Add one found elsewhere; a duplicate is refused.
  for (let i = 0; i < 2; i++) {
    await page.getByRole("button", { name: "Add an application" }).first().click();
    await page.getByLabel("Role").fill("Platform Intern");
    await page.getByLabel("Company").fill("Example Labs");
    await page.getByRole("button", { name: "Add", exact: true }).click();
  }
  await expect(page.getByText("You already track Platform Intern at Example Labs.")).toBeVisible();
  await expect(saved.getByRole("button", { name: /Platform Intern/ })).toHaveCount(1);
});
