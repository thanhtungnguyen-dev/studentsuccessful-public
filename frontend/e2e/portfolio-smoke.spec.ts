import { expect, test } from "@playwright/test";

test("sample jobs, fit and applications remain accessible without backend", async ({ page }) => {
  const apiRequests: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.startsWith("/api/v1/")) apiRequests.push(request.url());
  });
  await page.goto("/demo?tab=jobs");
  await expect(page.getByRole("heading", { name: "Jobs", exact: true })).toBeVisible();
  await expect(page.getByText("AMD", { exact: true }).first()).toBeVisible();
  await page.goto("/demo?tab=fit");
  await expect(page.getByRole("heading", { name: "Fit analysis", exact: true })).toBeVisible();
  await page.goto("/demo?tab=tracker");
  await expect(page.getByRole("heading", { name: "Applications", exact: true })).toBeVisible();
  await page.goto("/automation");
  await expect(page.getByRole("heading", { name: "Public portfolio mode" })).toBeVisible();
  expect(apiRequests).toEqual([]);
});

test("mobile workspace opens and retains readable navigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/demo?tab=jobs");
  await expect(page.getByRole("heading", { name: "Jobs", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open navigation" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("dialog").getByRole("link", { name: "Applications", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Applications", exact: true })).toBeVisible();
});

test("demo sign-in does not solicit personal credentials", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Try the sample workspace" })).toBeVisible();
  await expect(page.locator('input[type="password"]')).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Enter workspace without signing in" })).toBeVisible();
});
