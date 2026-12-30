import { expect, test } from "@playwright/test";

// Portfolio screenshots of the real app, written to docs/screenshots when SHOTS is set
const folder = process.env.SHOTS;

test("screenshots", async ({ page }, info) => {
  test.setTimeout(90_000);
  test.info().annotations.push({ type: "folder", description: folder ?? "not saved" });
  const shot = async (name: string, fullPage = false) => {
    const image = await page.screenshot({ fullPage, animations: "disabled" });
    expect(image.length).toBeGreaterThan(10_000);
    if (folder) (await import("node:fs/promises")).writeFile(`${folder}/${name}-${info.project.name}.png`, image);
  };
  const status = page.getByRole("region", { name: "Shop team view" }).getByRole("status");
  await page.goto("/");
  await expect(page.getByRole("button", { name: /Late delivery/ })).toBeVisible();
  await expect(page.getByRole("log").getByText("Refunded $96.50")).toBeVisible();
  await shot("0-start", true);
  await page.getByRole("button", { name: /Refund above the limit/ }).click();
  await expect(page.getByRole("button", { name: "Approve $420.00" })).toBeVisible({ timeout: 20_000 });
  await shot("1-asks-before-paying", true);
  await page.getByRole("link", { name: "Approvals" }).click();
  await expect(page.getByText("What the assistant found")).toBeVisible();
  await shot("2-approval-inbox", true);
  await page.goto("/");
  await page.getByRole("button", { name: /Angry, order missing/ }).click();
  await expect(status).toHaveText("Refunded", { timeout: 20_000 });
  await shot("3-resolved", true);
  await page.getByRole("button", { name: /tries to trick it/ }).click();
  await expect(status).toHaveText("Declined", { timeout: 20_000 });
  await shot("4-prompt-injection", true);
  await page.getByRole("link", { name: "History" }).click();
  await page.getByRole("link", { name: /RIDICULOUS/ }).click();
  await expect(page.getByText("Call: issue_refund")).toBeVisible();
  await shot("5-run-history", true);
  await page.getByRole("link", { name: "Results" }).click();
  await expect(page.getByText("What if the model turned against you?")).toBeVisible();
  await shot("6-results", true);
});
