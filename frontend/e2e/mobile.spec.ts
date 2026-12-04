import { expect, test } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "./helpers";

test("mobile navigation drawer works", async ({ page }) => {
  await registerUser(page, uniqueEmail("mobile"));
  await completeOnboarding(page);
  await page.getByRole("button", { name: "Open menu" }).click();
  const drawer = page.getByRole("dialog", { name: "Navigation" });
  await drawer.getByRole("link", { name: "Settings" }).click();
  await expect(page).toHaveURL(/\/settings$/);
  await expect(drawer).toBeHidden();
});
