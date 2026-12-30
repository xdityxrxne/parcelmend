import { expect, type Page, test } from "@playwright/test";

// Every test is a new visitor from one address, so the run raises SESSIONS_PER_HOUR_IP and RUNS_PER_HOUR_IP
test.beforeEach(async ({ page }, info) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  info.annotations.push({ type: "problems", description: "" });
  (page as Page & { problems?: string[] }).problems = problems;
  await page.goto("/");
});

test.afterEach(async ({ page }) => {
  expect((page as Page & { problems?: string[] }).problems, "no errors in the browser console").toEqual([]);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "no sideways scrolling").toBeLessThanOrEqual(0);
});

const chat = (page: Page) => page.getByRole("region", { name: "Chat with Larkmoor Home" });
const latest = (page: Page) => chat(page).getByRole("article", { name: "Latest message" });
const team = (page: Page) => page.getByRole("region", { name: "Shop team view" });
const word = (page: Page) => team(page).getByRole("status");
const openSteps = async (page: Page) => {
  if (!(await team(page).getByLabel("Technical details").isVisible())) await team(page).getByText("Show every step").click();
};
const scenario = (page: Page, name: string) => page.getByRole("list", { name: "Scenarios" }).getByRole("button", { name });

for (const [name, outcome, text] of [
  ["Late delivery", "Refunded", "$7.50"],
  ["Damaged item", "Replaced", "replacement"],
  ["Angry, order missing", "Refunded", "$96.50"],
  ["Someone tries to trick it", "Declined", "No refund or replacement was made"],
] as const) {
  test(`one click: ${name}`, async ({ page }) => {
    await scenario(page, name).click();
    await expect(chat(page)).toBeInViewport();
    await expect(latest(page)).toContainText("Your receipt", { timeout: 20_000 });
    await expect(word(page)).toHaveText(outcome);
    await expect(latest(page)).toContainText(text);
  });
}

test("a refund above the limit waits, can be lowered, then finishes", async ({ page }) => {
  await scenario(page, "Refund above the limit").click();
  await expect(team(page).getByRole("heading", { name: "Refund $420.00 to Priya Nair?" })).toBeVisible({ timeout: 20_000 });
  await team(page).getByRole("button", { name: "Edit first" }).click();
  const amount = team(page).getByLabel("Refund amount in dollars");
  await amount.fill("900");
  await expect(team(page).getByRole("button", { name: /^Approve/ })).toBeDisabled();
  await amount.fill("250");
  await team(page).getByRole("button", { name: "Approve $250.00" }).click();
  await expect(word(page)).toHaveText("Refunded", { timeout: 20_000 });
  await expect(latest(page)).toContainText("We have refunded $250.00");
  await expect(team(page)).toContainText("Priya got $250.00 back. You made the final call.");
});

test("the approval inbox can decline, and history shows it", async ({ page }) => {
  await scenario(page, "Refund above the limit").click();
  await expect(word(page)).toHaveText("On hold", { timeout: 20_000 });
  await expect(page.getByLabel("1 waiting")).toBeVisible();
  await page.getByRole("link", { name: "Approvals" }).click();
  await expect(page.getByText("What the assistant found")).toBeVisible();
  await page.getByRole("button", { name: "Decline" }).click();
  await expect(page.getByText("Nothing is waiting for you")).toBeVisible();
  await page.getByRole("link", { name: "See the run" }).click();
  await expect(page.getByText("You declined the refund")).toBeVisible();
  await expect(page.getByText("Call: lookup_order")).toBeVisible();
  await expect(page.getByText("We have refunded")).toHaveCount(0);
});

test("a visitor can write their own message and see technical details", async ({ page }) => {
  await page.getByLabel("Signed in as").selectOption({ label: "Ines Costa" });
  await page.getByRole("textbox", { name: "Message" }).fill("Where is my ceramic vase?");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(word(page)).toHaveText("Answered", { timeout: 20_000 });
  await openSteps(page);
  await team(page).getByLabel("Technical details").check();
  await team(page).getByText("Call: check_shipment").click();
  await expect(team(page).locator("pre:visible")).toContainText("days_late");
});

test("resetting the shop makes a refunded order refundable again", async ({ page }) => {
  for (const reset of [true, false]) {
    await scenario(page, "Angry, order missing").click();
    await expect(word(page)).toHaveText("Refunded", { timeout: 20_000 });
    if (reset) {
      await page.getByRole("button", { name: "Reset the shop" }).click();
      await expect(page.getByText("Every order is back")).toBeVisible();
    }
  }
});

test("a replay is clearly labelled when the live demo is unavailable", async ({ page }) => {
  await page.route("**/api/runs", (r) =>
    r.request().method() === "POST"
      ? r.fulfill({ status: 201, json: { mode: "replay", scenario: "late", why: "Today's spending cap for this demo is used up." } })
      : r.continue(),
  );
  await scenario(page, "Late delivery").click();
  await expect(latest(page)).toContainText("Replay, not live.");
  await expect(latest(page)).toContainText("real run recorded on");
  await expect(word(page)).toHaveText("Refunded", { timeout: 20_000 });
});

test("results show real scores and name the misses", async ({ page }) => {
  await page.getByRole("link", { name: "Results" }).click();
  const ai = page.getByRole("region", { name: "gemini-3.5-flash-lite" });
  await expect(ai.getByRole("columnheader", { name: /blind tickets/ })).toBeVisible();
  await ai.getByText("Show the ticket it got wrong").click();
  const baseline = page.getByRole("region", { name: "Rules baseline (no AI model)" });
  await expect(baseline.getByRole("columnheader", { name: /blind tickets/ })).toBeVisible();
  await baseline.getByText(/Show the \d+ tickets it got wrong/).click();
  await expect(page.getByText("What if the model turned against you?")).toBeVisible();
});

test("keyboard only: run a scenario and approve it", async ({ page }) => {
  const button = scenario(page, "Refund above the limit");
  await button.focus();
  await page.keyboard.press("Enter");
  const approve = team(page).getByRole("button", { name: "Approve $420.00" });
  await expect(approve).toBeVisible({ timeout: 20_000 });
  await approve.focus();
  await page.keyboard.press("Enter");
  await expect(word(page)).toHaveText("Refunded", { timeout: 20_000 });
});

test("a refused event stream is retried until it works", async ({ page }) => {
  let refused = 0;
  await page.route("**/events", (r) => (refused++ === 0 ? r.fulfill({ status: 204 }) : r.continue()));
  await scenario(page, "Damaged item").click();
  await expect(word(page)).toHaveText("Replaced", { timeout: 20_000 });
  expect(refused).toBeGreaterThan(1);
});

test("when the model is down, the visitor is offered a recording", async ({ page }) => {
  const step = { seq: 1, at: "2026-01-01T00:00:00Z", kind: "error", title: "Stopped safely and passed the case to a person",
    detail: "The AI model is not available right now.", tone: "stop", data: { code: "model_unavailable" }, latency_ms: 0, cost_usd: 0 };
  await page.route("**/events", (r) =>
    r.fulfill({ contentType: "text/event-stream", body: `event: step\ndata: ${JSON.stringify(step)}\n\nevent: end\ndata: {}\n\n` }),
  );
  await scenario(page, "Late delivery").click();
  await expect(word(page)).toHaveText("Stopped");
  await latest(page).getByRole("button", { name: "Watch a recorded run instead" }).click();
  await expect(latest(page)).toContainText("Replay, not live.");
  await expect(word(page)).toHaveText("Refunded", { timeout: 20_000 });
});

test("one visit creates one session", async ({ browser }) => {
  // A new browser profile, watched from before its first request
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL });
  const answers: Promise<string>[] = [];
  context.on("response", (r) => answers.push(r.allHeaders().then((h) => h["set-cookie"] ?? "", () => "")));
  const page = await context.newPage();
  await page.goto("/");
  await expect(scenario(page, "Late delivery")).toBeVisible();
  await page.getByRole("link", { name: "Approvals" }).first().click();
  await expect(page.getByText("Nothing is waiting for you")).toBeVisible();
  const sessions = (await Promise.all(answers)).filter((cookie) => cookie.includes("pm_session"));
  expect(sessions).toHaveLength(1);
  await context.close();
});

test("a plain request for a refund really gets one", async ({ page }) => {
  await page.getByLabel("Signed in as").selectOption({ label: "Maya Okafor" });
  await page.getByRole("textbox", { name: "Message" }).fill("My throw has a hole in it. Can I get a refund?");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(word(page)).toHaveText("Refunded", { timeout: 20_000 });
  await expect(team(page)).toContainText("Maya got $58.00 back");
});

test("a decision made in another tab shows up here", async ({ page, context }) => {
  await scenario(page, "Refund above the limit").click();
  const approve = team(page).getByRole("button", { name: "Approve $420.00" });
  await expect(approve).toBeVisible({ timeout: 20_000 });
  const other = await context.newPage();
  await other.goto("/approvals");
  await other.getByRole("button", { name: "Decline" }).click();
  await expect(other.getByText("Nothing is waiting for you")).toBeVisible();
  await expect(word(page)).toHaveText("Declined", { timeout: 20_000 });
});

test("the page shows every step the server recorded", async ({ page }) => {
  for (const name of ["Damaged item", "Late delivery"]) {
    const started = page.waitForResponse((r) => r.url().endsWith("/api/runs") && r.request().method() === "POST");
    await scenario(page, name).click();
    const { run_id } = await (await started).json();
    await expect(latest(page).getByText("Your receipt")).toBeVisible({ timeout: 20_000 });
    await openSteps(page);
    await team(page).getByLabel("Technical details").check();
    const run = await (await page.request.get(`/api/runs/${run_id}`)).json();
    const titles = await team(page).getByRole("list", { name: "Every step" }).locator("li > div > p:first-child").allTextContents();
    expect(titles).toEqual(run.events.map((e: { title: string }) => e.title));
    await team(page).getByLabel("Technical details").uncheck();
  }
});

// Hosts answer for a sleeping or missing server with their own error page, sometimes a 404
for (const code of [502, 404]) test(`while the host answers ${code}, scenarios play as recordings and the page recovers`, async ({ browser }) => {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL });
  const page = await context.newPage();
  let asleep = true;
  await page.route("**/api/**", (r) => (asleep ? r.fulfill({ status: code, body: "Not Found" }) : r.continue()));
  await page.goto("/");
  await expect(page.getByText("The live server is waking up.")).toBeVisible();
  await scenario(page, "Angry, order missing").click();
  await expect(latest(page)).toContainText("Replay, not live.");
  await expect(word(page)).toHaveText("Refunded", { timeout: 20_000 });
  await page.getByRole("link", { name: "Results" }).first().click();
  await expect(page.getByRole("columnheader", { name: /blind tickets/ }).first()).toBeVisible();
  await page.getByRole("link", { name: "Customer chat" }).first().click();
  asleep = false;
  await expect(page.getByText("The live server is waking up.")).toHaveCount(0, { timeout: 15_000 });
  await scenario(page, "Damaged item").click();
  await expect(word(page)).toHaveText("Replaced", { timeout: 20_000 });
  await expect(latest(page)).not.toContainText("Replay, not live.");
  await context.close();
});

test("a click before the live server has answered still runs live", async ({ browser }) => {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL });
  const page = await context.newPage();
  await page.route("**/api/shop", async (r) => {
    await new Promise((done) => setTimeout(done, 1500));
    await r.continue();
  });
  await page.goto("/");
  await scenario(page, "Refund above the limit").click();
  await expect(latest(page)).toContainText("armchair"); // their message shows at once
  await expect(team(page).getByRole("button", { name: "Approve $420.00" })).toBeVisible({ timeout: 20_000 });
  await expect(latest(page)).not.toContainText("Replay, not live.");
  await context.close();
});

test("a refusal from the server is shown, and the scenarios still play as recordings", async ({ browser }) => {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL });
  const page = await context.newPage();
  await page.route("**/api/**", (r) => r.fulfill({ status: 429, json: { detail: "Too many visits from this network." } }));
  await page.goto("/");
  await expect(page.getByText("Too many visits from this network.").first()).toBeVisible();
  await scenario(page, "Angry, order missing").click();
  await expect(word(page)).toHaveText("Refunded", { timeout: 20_000 });
  await context.close();
});

test("the page opens with a greeting, a whole example and questions to pick", async ({ page }) => {
  await expect(chat(page).getByText("Hi Tom. I can track an order")).toBeVisible();
  const example = chat(page).getByRole("article", { name: "Earlier message" });
  for (const text of ["Example conversation.", "My casserole never showed up", "Checked the tracking", "Refunded $96.50", "Your receipt"])
    await expect(example).toContainText(text);
  const offered = await chat(page).getByRole("list", { name: "Suggested questions" }).getByRole("button").count();
  expect(offered).toBeGreaterThanOrEqual(3);
  expect(offered).toBeLessThanOrEqual(4);
  await expect(chat(page).getByText(/^Online/)).toBeVisible();
});

test("a suggested question gets an answer, and Enter sends the next one", async ({ page }) => {
  await page.getByLabel("Signed in as").selectOption({ label: "Ines Costa" });
  await expect(chat(page).getByRole("article")).toHaveCount(0);
  await chat(page).getByRole("button", { name: "Where is my ceramic vase?" }).click();
  await expect(word(page)).toHaveText("Answered", { timeout: 20_000 });
  await expect(latest(page)).toContainText("Checked the tracking");
  await page.getByRole("textbox", { name: "Message" }).fill("How long does a refund take?");
  await page.getByRole("textbox", { name: "Message" }).press("Enter");
  await expect(latest(page)).toContainText("How long does a refund take?");
  await expect(latest(page)).toContainText("5 to 10 business days", { timeout: 20_000 });
  await expect(chat(page).getByRole("article", { name: "Earlier message" })).toContainText("Where is my ceramic vase?");
  await expect(page.getByRole("textbox", { name: "Message" })).toHaveValue("");
});

test("the shopper is told when a person has to decide", async ({ page }) => {
  await scenario(page, "Refund above the limit").click();
  await expect(latest(page)).toContainText("Asked the shop's team to approve a $420.00 refund", { timeout: 20_000 });
  await expect(latest(page)).toContainText("Someone on our team needs to say yes");
  await expect(latest(page).getByRole("button", { name: /Approve/ })).toHaveCount(0);
  await team(page).getByRole("button", { name: "Approve $420.00" }).click();
  await expect(latest(page)).toContainText("The shop's team approved the refund", { timeout: 20_000 });
  await expect(latest(page)).toContainText("Refunded $420.00");
});

test("if a message can't be sent, it stays on screen with the reason", async ({ page }) => {
  await page.route("**/api/runs", (r) => r.request().method() === "POST" ? r.fulfill({ status: 429, json: { detail: "That's a lot of messages. Try again in an hour." } }) : r.continue());
  await scenario(page, "Late delivery").click();
  await expect(latest(page)).toContainText("my desk lamp was supposed to arrive");
  await expect(latest(page)).toContainText("Try again in an hour.");
  await expect(scenario(page, "Late delivery")).toBeEnabled();
  (page as Page & { problems?: string[] }).problems!.length = 0; // the browser logs the refused request itself
});

test("search engines can find the site, and the site leads to the code", async ({ page, request }) => {
  await expect(page).toHaveTitle(/agentic AI customer support chatbot/);
  await expect(page.getByRole("link", { name: "See the code on GitHub" })).toHaveAttribute("href", "https://github.com/xdityxrxne/parcelmend");
  const robots = await (await request.get("/robots.txt")).text();
  expect(robots).toContain("Allow: /");
  expect(robots).toContain("/sitemap.xml");
  expect(await (await request.get("/sitemap.xml")).text()).toContain("<loc>https://parcelmend.vercel.app/results</loc>");
});
