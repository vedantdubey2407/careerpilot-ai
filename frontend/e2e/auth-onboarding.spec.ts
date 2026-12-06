import { expect, test } from "@playwright/test";

import { completeOnboarding, PASSWORD, registerUser, uniqueEmail } from "./helpers";

test("register, onboard, see real preferences on the dashboard", async ({ page }) => {
  const email = uniqueEmail("onboard");
  await registerUser(page, email);
  await completeOnboarding(page);

  await expect(page.getByRole("heading", { level: 1 })).toContainText("Asha");
  await expect(page.getByText("An entry-level backend role in Bengaluru.")).toBeVisible();
  const prefs = page.locator("section", { has: page.getByRole("heading", { name: "What you're looking for" }) });
  await expect(prefs.getByText("Backend Developer")).toBeVisible();
  await expect(prefs.getByText("Bengaluru")).toBeVisible();
  await expect(prefs.getByText("Remote")).toBeVisible();
  // No fabricated data: the jobs step states honestly what's loaded (no sources, or sample data only).
  await expect(
    page.getByText(/No job sources are connected on this server yet|Only invented sample jobs are loaded/),
  ).toBeVisible();
});

test("onboarding blocks progress until required answers are given", async ({ page }) => {
  await registerUser(page, uniqueEmail("validate"));
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Add at least one role" })).toBeVisible();
  await expect(page).toHaveURL(/\/onboarding$/);
});

test("session survives a reload, and sign-out ends it", async ({ page }) => {
  const email = uniqueEmail("session");
  await registerUser(page, email);
  await completeOnboarding(page);

  await page.reload();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("heading", { name: "Your plan" })).toBeVisible();

  await page.getByRole("button", { name: /Asha Rao/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login\?next=%2Fdashboard/);

  // Sign back in and land where we were headed.
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
});

test("wrong password shows an inline error", async ({ page }) => {
  const email = uniqueEmail("badpw");
  await registerUser(page, email);
  await page.context().clearCookies();
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("not-the-password-1");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Invalid email or password" })).toBeVisible();
});

test("register form validates before submitting", async ({ page }) => {
  await page.goto("/register");
  await page.getByLabel("Email").fill("not-an-email");
  await page.getByLabel("Password").fill("short");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Enter a valid email address.")).toBeVisible();
  await expect(page.getByText("Use at least 10 characters.")).toBeVisible();
});

test("settings changes persist", async ({ page }) => {
  await registerUser(page, uniqueEmail("settings"));
  await completeOnboarding(page);

  await page.getByRole("link", { name: "Settings" }).first().click();
  await page.getByLabel("Headline").fill("Final-year AI/ML student");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Profile saved")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Headline")).toHaveValue("Final-year AI/ML student");

  await page.getByRole("link", { name: /Analytics/ }).click();
  await expect(page.getByRole("heading", { name: "Analytics", level: 1 })).toBeVisible();
});

test("an account can be deleted with its password, and then can't sign in", async ({ page }) => {
  const email = uniqueEmail("delete");
  await registerUser(page, email);
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Settings" }).first().click();
  await page.getByRole("button", { name: "Delete my account" }).click();
  await page.getByLabel("Your password").fill("wrong-password-1");
  await page.getByRole("button", { name: "Delete everything" }).click();
  await expect(page.getByText("That password isn't right.")).toBeVisible();
  await page.getByLabel("Your password").fill(PASSWORD);
  await page.getByRole("button", { name: "Delete everything" }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});
