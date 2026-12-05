import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { completeOnboarding, registerUser, uniqueEmail } from "./helpers";

const FIXTURES = path.join(__dirname, "fixtures");

async function newUserOnResumePage(page: Page, tag: string) {
  await registerUser(page, uniqueEmail(tag));
  await completeOnboarding(page);
  await page.getByRole("link", { name: "Resume" }).first().click();
  await expect(page.getByRole("heading", { name: "Resume", level: 1 })).toBeVisible();
}

async function uploadFixture(page: Page, name: string) {
  await page.getByLabel("Upload a resume").setInputFiles(path.join(FIXTURES, name));
}

test("upload a PDF, see an explained review and the extracted details", async ({ page }) => {
  await newUserOnResumePage(page, "resume-pdf");
  await uploadFixture(page, "asha-rao-resume.pdf");

  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("heading", { name: "How the score was worked out" })).toBeVisible();
  const weak = page.locator("section", { has: page.getByRole("heading", { name: "Bullets to strengthen" }) });
  await expect(weak.getByText("Responsible for data cleaning")).toBeVisible();
  // The rewrite button is only enabled when the server has an AI provider (it never pretends).
  const status = await (await page.request.get("/api/v1/system/status")).json();
  const rewrite = weak.getByRole("button", { name: "Suggest a rewrite" }).first();
  if (status.integrations.llm.configured) await expect(rewrite).toBeEnabled();
  else await expect(rewrite).toBeDisabled();

  // Expand a category to see its reasoning.
  await page.getByText("Impact and achievements").click();
  await expect(page.getByText(/bullets include a number or measurable result/)).toBeVisible();

  await page.getByRole("tab", { name: "Extracted details" }).click();
  await expect(page.getByText("asha.rao.dev@example.com")).toBeVisible();
  await expect(page.getByText("Backend Engineering Intern at Quillstack Labs")).toBeVisible();
  // Without a (working) AI provider, the page says the details came from rules only.
  await expect(page.getByText(/details were extracted with rules only/)).toBeVisible();
  await expect(page.getByRole("heading", { name: /Used in your projects or roles/ })).toBeVisible();

  // Dashboard now reflects the real resume.
  await page.getByRole("link", { name: "Dashboard" }).first().click();
  await expect(page.getByText(/asha-rao-resume\.pdf scores \d+\/100/)).toBeVisible();
  const skills = page.locator("section", { has: page.getByRole("heading", { name: "Skills on record" }) });
  await expect(skills.getByText("FastAPI", { exact: true })).toBeVisible();
});

test("Word documents work too, and unsupported files are refused", async ({ page }) => {
  await newUserOnResumePage(page, "resume-docx");
  await uploadFixture(page, "notes.txt");
  await expect(page.getByRole("alert").filter({ hasText: "Upload a PDF or Word (.docx) file." })).toBeVisible();

  await uploadFixture(page, "asha-rao-resume.docx");
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("button", { name: /asha-rao-resume\.docx/ })).toBeVisible();
});

test("correct extracted details and keep them after reload", async ({ page }) => {
  await newUserOnResumePage(page, "resume-fix");
  await uploadFixture(page, "asha-rao-resume.pdf");
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });

  await page.getByRole("tab", { name: "Extracted details" }).click();
  await page.getByRole("button", { name: "Correct details" }).click();
  await page.getByLabel("Location").fill("Mysuru, Karnataka");
  await page.locator("#c_skills").fill("Kafka");
  await page.locator("#c_skills").press("Enter");
  await page.getByRole("button", { name: "Save corrections" }).click();
  await expect(page.getByText("Profile corrections saved")).toBeVisible();

  await page.goto("/dashboard");
  const skills = page.locator("section", { has: page.getByRole("heading", { name: "Skills on record" }) });
  await expect(skills.getByText("Kafka", { exact: true })).toBeVisible();
});

test("export a version and delete the resume", async ({ page }) => {
  await newUserOnResumePage(page, "resume-export");
  await uploadFixture(page, "asha-rao-resume.pdf");
  await expect(page.getByText("Resume score")).toBeVisible({ timeout: 20_000 });

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "PDF", exact: true }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/^Asha_Rao_v1\.pdf$/);

  await page.getByRole("button", { name: "More resume actions" }).click();
  await page.getByRole("menuitem", { name: "Delete resume" }).click();
  await page.getByRole("button", { name: "Delete resume" }).click();
  await expect(page.getByText("Resume deleted")).toBeVisible();
  await expect(page.getByText("Drop your resume here, or browse")).toBeVisible();
});
