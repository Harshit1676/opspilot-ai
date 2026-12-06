import { test, expect, Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
const example = "Order database unavailable",
  which = process.env.M5_CASE!;
const pictures = "../docs/dashboard";
async function login(page: Page) {
  await page.goto("/");
  await page.getByLabel("Pairing code").fill(process.env.M5_PAIR!);
  await page.getByRole("button", { name: "Open workspace" }).click();
  await expect(page.getByRole("heading", { name: "Incident overview" })).toBeVisible();
}
test("workflow pairs, investigates, replays evidence and records an explicit decision", async ({
  page,
}) => {
  let pending = false,
    streams: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/investigations")) pending = true;
    if (r.url().endsWith("/events")) streams.push(r.headers()["last-event-id"]);
  });
  page.on("response", (r) => {
    if (r.request().method() === "POST" && r.url().endsWith("/investigations")) pending = false;
  });
  await page.addInitScript(() => {
    const original = window.fetch.bind(window);
    window.fetch = (url, options) => {
      if (typeof url === "string" && url.endsWith("/events")) {
        const cut = new AbortController();
        options?.signal?.addEventListener("abort", () => cut.abort(), { once: true });
        Object.assign(window, { cutStream: () => cut.abort() });
        return original(url, { ...options, signal: cut.signal });
      }
      return original(url, options);
    };
  });
  await login(page);
  await page.getByRole("button", { name: "Create incident" }).click();
  await page.getByLabel("Title", { exact: true }).fill(example);
  await page
    .getByLabel("Symptom")
    .fill("Order submissions time out while the synthetic database fault is active.");
  await page.getByRole("button", { name: "Create and inspect" }).click();
  await expect(page.getByRole("heading", { name: example })).toBeVisible();
  const path = "/api/v1" + new URL(page.url()).pathname;
  const foreign = await page.request.post(path + "/investigations", {
    headers: { Origin: "https://foreign.invalid" },
  });
  expect(foreign.status()).toBe(403);
  const foreignPage = await page.context().newPage();
  const otherOrigin = new URL(page.url());
  otherOrigin.port = otherOrigin.port === "5174" ? "5175" : "5174";
  await foreignPage.route(otherOrigin.origin + "/", (route) =>
    route.fulfill({
      contentType: "text/html",
      body: '<form method="post"><button>Submit</button></form>',
    }),
  );
  await foreignPage.goto(otherOrigin.origin);
  await foreignPage.locator("form").evaluate(
    (form, url) => {
      form.setAttribute("action", url);
    },
    process.env.M5_ORIGIN + path + "/investigations",
  );
  const blocked = foreignPage.waitForResponse((r) => r.url().endsWith("/investigations"));
  await foreignPage.getByRole("button").click();
  expect((await blocked).status()).toBe(403);
  await foreignPage.close();
  await expect(page.getByRole("status", { name: "" }).filter({ hasText: /^Live$/ })).toBeVisible();
  await page.getByRole("button", { name: "Save report" }).click();
  await expect(page.getByRole("heading", { name: "Report version 1" })).toBeVisible();
  await page.getByRole("button", { name: "Start investigation" }).click();
  await expect(
    page.locator(".timeline strong").filter({ hasText: /^evidence saved$/ }),
  ).toBeVisible();
  expect(pending).toBe(true);
  await page.evaluate(() => (window as unknown as { cutStream: () => void }).cutStream());
  await expect.poll(() => streams.length).toBeGreaterThan(1);
  await expect(page.getByRole("button", { name: "Inspect recovery proposal" })).toBeEnabled();
  await expect(page.locator(".timeline strong").filter({ hasText: "evidence saved" })).toHaveCount(
    2,
  );
  await page.getByRole("button", { name: "Inspect recovery proposal" }).click();
  const decision = which === "denied" ? "denial" : "approval";
  await page.getByRole("button", { name: "Review " + decision }).click();
  await expect(page.getByText("Digest", { exact: true })).toBeVisible();
  if (process.env.M5_LIVE === "1" && which === "approved") {
    mkdirSync(pictures, { recursive: true });
    await page.screenshot({ path: pictures + "/approval.png", fullPage: true });
  }
  await page.getByRole("button", { name: "Confirm " + decision }).click();
  const outcome =
    which === "denied"
      ? "unresolved"
      : which === "unverified"
        ? "Repair applied · verification unsuccessful"
        : "resolved";
  await expect(
    page.locator(".record .badge").filter({ hasText: new RegExp("^" + outcome + "$") }),
  ).toBeVisible({ timeout: 30000 });
  await page.getByRole("button", { name: "Save report" }).click();
  await expect(page.getByRole("heading", { name: "Report version 2" })).toBeVisible();
  const result = await (await page.request.get(path + "/reports/2")).json();
  const recovery = result.recoveries[0];
  console.log(
    JSON.stringify({
      case: which,
      incident: result.incident.incident_id,
      incident_status: result.incident.status,
      replay: streams,
      intermediate_evidence_while_pending: true,
      cutoff: result.cutoff,
      state: recovery.state,
      reason: recovery.reason,
      receipt: recovery.receipt?.outcome ?? null,
      verification: recovery.verification.map((v: { outcome: string }) => v.outcome),
    }),
  );
  expect(result.incident.status).toBe("open");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByLabel("Pairing code")).toBeVisible();
  expect((await page.request.get(path)).status()).toBe(401);
});
test("restart reopens the saved report in a freshly paired browser", async ({ page }) => {
  await login(page);
  if (process.env.M5_LIVE === "1" && which === "approved") {
    await expect(page.getByRole("link", { name: example })).toBeVisible();
    await page.screenshot({ path: pictures + "/overview.png" });
  }
  await page.getByRole("link", { name: example }).click();
  await page.getByRole("button", { name: "Open version 1" }).click();
  await expect(page.getByRole("heading", { name: "Report version 1" })).toBeVisible();
  const first = await (
    await page.request.get("/api/v1" + new URL(page.url()).pathname + "/reports/1")
  ).json();
  expect(first.investigations).toHaveLength(0);
  expect(first.recoveries).toHaveLength(0);
  expect(first.saved_by).toBe("demo-operator");
  expect(first.snapshot_format).toBe(2);
  expect(first.timeline.map((e: { id: string; kind: string }) => [e.id, e.kind])).toEqual([
    [first.incident.incident_id + ".1", "incident_created"],
  ]);
  await page.getByRole("button", { name: "Open version 2" }).click();
  await expect(page.getByRole("heading", { name: "Report version 2" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByLabel("Pairing code")).toBeVisible();
});
