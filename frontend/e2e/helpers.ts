import { expect, type Page } from "@playwright/test";

export const PASSWORD = "Pilot-Test-2026";

export function uniqueEmail(tag: string) {
  return `e2e-${tag}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
}

export async function registerUser(page: Page, email: string, name = "Asha Rao") {
  await page.goto("/register");
  await page.getByLabel("Full name").fill(name);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/onboarding$/);
}

export async function completeOnboarding(page: Page) {
  await page.getByRole("button", { name: "+ Backend Developer" }).click();
  await page.getByRole("radio", { name: "Entry level (0–2 yrs)" }).click();
  await page.getByLabel("What are you working towards?").fill("An entry-level backend role in Bengaluru.");
  await page.getByRole("button", { name: "Continue" }).click();

  await page.getByRole("button", { name: "+ Bengaluru" }).click();
  await page.getByRole("checkbox", { name: "Remote" }).click();
  await page.getByRole("checkbox", { name: "Internship" }).click();
  await page.getByRole("button", { name: "Continue" }).click();

  await page.getByRole("button", { name: "Finish setup" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}
