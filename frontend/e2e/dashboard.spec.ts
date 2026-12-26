import { expect, test, type Page } from "@playwright/test";

const movieTitle = "Avengers: Doomsday";
const storedTokenKey = "cinesniper_api_token";

test.beforeEach(async ({ context, baseURL }) => {
  await context.route((url) => url.origin !== baseURL, (route) => route.abort());
});

function readStoredToken(page: Page) {
  return page.evaluate((key) => localStorage.getItem(key), storedTokenKey);
}

async function unlock(page: Page) {
  const token = String(test.info().config.metadata.dashboardToken);
  await page.getByLabel("API token", { exact: true }).fill(token);
  await page.getByRole("button", { name: "Unlock", exact: true }).click();
  await expect(page.getByText("DRY-RUN MODE ACTIVE.", { exact: true })).toBeVisible();
}

test("unlocks a movie deep link and locks the dashboard again from Settings", async ({ page }) => {
  const moviePath = "/movies/sim-movie-doomsday";
  await page.goto(moviePath);
  const input = page.getByLabel("API token", { exact: true });
  const unlockButton = page.getByRole("button", { name: "Unlock", exact: true });
  await expect(input).toHaveAttribute("type", "password");
  await expect(input).toHaveValue("");

  await input.fill("incorrect-fixture-input");
  const rejected = page.waitForResponse((response) => response.request().method() === "GET" && response.status() === 403);
  await unlockButton.click();
  await rejected;
  await expect(unlockButton).toBeEnabled();
  expect(await readStoredToken(page)).toBeNull();

  await unlock(page);
  await expect(page).toHaveURL(moviePath);
  await expect(page.getByRole("dialog", { name: movieTitle })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("dialog", { name: movieTitle })).toBeVisible();
  expect(await readStoredToken(page)).toBe(test.info().config.metadata.dashboardToken);

  await page.goto("/settings");
  await expect(page.getByLabel("Bot token", { exact: true })).toHaveValue("");
  await page.getByRole("button", { name: "Lock", exact: true }).click();
  await expect(input).toHaveValue("");
  expect(await readStoredToken(page)).toBeNull();
});

test("tracks a simulated ticket drop from the watchlist through Emergency Stop", async ({ page }) => {
  const watchlistPath = `/watchlists?new=${encodeURIComponent(movieTitle)}`;
  await page.goto(watchlistPath);
  await unlock(page);
  const sidebar = page.getByRole("complementary", { name: "Sidebar" });
  const nav = sidebar.getByRole("navigation", { name: "Primary" });

  await test.step("create the prefilled watchlist and edit only the total budget", async () => {
    const editor = page.getByRole("dialog");
    await expect(editor.getByLabel("Movie title *", { exact: true })).toHaveValue(movieTitle);
    await editor.getByLabel("Showtime windows").fill("20:15");
    await editor.getByText("Opening day only", { exact: true }).click();
    await expect(editor.getByRole("checkbox", { name: "Opening day only" })).not.toBeChecked();
    await editor.getByRole("button", { name: "Add watchlist" }).click();

    await page.getByRole("button", { name: `Edit ${movieTitle}` }).click();
    await editor.getByLabel("Max total budget (৳ BDT)").fill("2000");
    const patch = page.waitForResponse((response) =>
      response.request().method() === "PATCH" && new URL(response.url()).pathname.startsWith("/api/watchlists/"),
    );
    await editor.getByRole("button", { name: "Save changes" }).click();
    const patched = await patch;
    expect(patched.ok()).toBe(true);
    expect(patched.request().postDataJSON()).toEqual({ max_total_budget_bdt: 2000 });
    await expect(editor).toBeHidden();
  });

  await test.step("inject a drop and check the simulated booking timeline", async () => {
    await nav.getByRole("link", { name: "Settings" }).click();
    const injection = page.waitForResponse((response) =>
      response.request().method() === "POST" && new URL(response.url()).pathname === "/api/dry-run/inject-release",
    );
    await page.getByRole("button", { name: "Inject simulated ticket drop" }).click();
    const injected = await injection;
    expect(injected.ok()).toBe(true);
    const result = await injected.json();
    expect(result.is_simulated).toBe(true);

    await nav.getByRole("link", { name: "Booking Center" }).click();
    const booking = page.getByRole("article").filter({ has: page.getByRole("heading", { name: /Avengers: Doomsday/ }) });
    await expect(booking.getByText("[SIMULATED]", { exact: true })).toBeVisible();
    const timeline = booking.getByRole("list", { name: "Booking state timeline" });
    await expect(timeline.getByText("Show matched", { exact: true })).toBeVisible();
    await expect(timeline.getByText("Seats ranked", { exact: true })).toBeVisible();
    await expect(timeline.locator('[aria-current="step"]')).toContainText("Awaiting you");

    await page.goto(`/seats/${encodeURIComponent(result.injected_show_id)}`);
    await expect(page.getByRole("grid", { name: /interactive auditorium seat map/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: /top seat groups/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /row .* together/i }).first()).toBeVisible();
  });

  await test.step("engage Emergency Stop with one click and clear it", async () => {
    const stopButton = sidebar.getByRole("button", { name: /emergency stop: halt/i });
    await stopButton.click();
    const stopBanner = page.getByRole("alert").filter({ hasText: "EMERGENCY STOP ENGAGED." });
    await expect(stopBanner).toBeVisible();
    await stopBanner.getByRole("button", { name: "Clear", exact: true }).click();
    await expect(stopBanner).toBeHidden();
    await expect(stopButton).toBeEnabled();
  });
});
