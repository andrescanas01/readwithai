import { expect, test, type WebSocketRoute } from "playwright/test";

const DEMO_CONTENT: Record<string, string> = {
  flopsy:
    "Once upon a sunny morning, a curious bunny named Flopsy hopped out of her burrow. She loved exploring the garden, sniffing the sweet clover and greeting ladybugs. Today, Flopsy wanted to find the tallest sunflower so she could see the whole meadow.",
  river:
    "Milo skipped stones across the wide, whispering river. Each skipping stone sent ripples that shimmered like tiny stars. When a stone sank, Milo listened to the bubbling water and imagined it cheering him on to try again.",
};

function configure(socket: WebSocketRoute, storyId: string) {
  socket.send(
    JSON.stringify({
      type: "session_config",
      story_id: storyId,
      story_content: DEMO_CONTENT[storyId],
      realtime_tutoring_enabled: false,
      resume_token: "browser-test-resume-credential",
      checkpoint: {
        attempt_id: "2a5615e1-1288-42d8-b0c2-cc19c3fd36c2",
        story_id: storyId,
        story_version: "a".repeat(64),
        word_count: DEMO_CONTENT[storyId].split(/\s+/).length,
        current_index: 0,
        sequence: 0,
        complete: false,
        started: false,
        saved_at: "2026-09-07T12:00:00+00:00",
      },
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() =>
    localStorage.setItem("auth_token", "isolated-journey-fixture"),
  );
  await page.route(
    /https?:\/\/(localhost|127\.0\.0\.1):8000\//,
    async (route) => {
      const pathname = new URL(route.request().url()).pathname;
      const headers = {
        "access-control-allow-origin": "*",
        "access-control-allow-headers": "*",
      };
      if (route.request().method() === "OPTIONS")
        return route.fulfill({ status: 204, headers });
      const missing = /^\/users\/me\/stories\/\d+$/.test(pathname);
      const body =
        pathname === "/auth/me"
          ? {
              user_id: 900001,
              username: "Journey Test",
              onboarding_completed: true,
            }
          : pathname === "/users/me/stories"
            ? { stories: [] }
            : pathname === "/users/me/known-words"
              ? { words: [] }
              : pathname === "/users/me/word-library"
                ? {
                    entries: [],
                    familiar_count: 0,
                    parent_known_count: 0,
                    app_independent_word_count: 0,
                  }
                : pathname === "/users/me/reading-progress"
                  ? { stories: [], completed_attempts: 0, outcomes: {} }
                  : missing
                    ? { detail: "Story not found" }
                    : {
                        illustration_status: "failed",
                        animation_status: "failed",
                      };
      await route.fulfill({ status: missing ? 404 : 200, headers, json: body });
    },
  );
  await page.routeWebSocket("**/ws/session**", (socket) => {
    const storyId = new URL(socket.url()).searchParams.get("story_id")!;
    configure(socket, storyId);
  });
});

test("microphone denial explains recovery instead of claiming to listen", async ({
  page,
}) => {
  await page.goto("/read/flopsy");
  await page.evaluate(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      throw new DOMException("Denied", "NotAllowedError");
    };
  });
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  await expect(page.getByRole("alert")).toContainText(
    /microphone.*permission|allow.*microphone/i,
  );
  await expect(
    page.getByText("I'm listening! Start reading to begin."),
  ).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("late microphone permission after leaving stops the acquired track", async ({
  page,
}) => {
  await page.goto("/home");
  await page.locator("button.sq-demo-card").first().click();
  await page.evaluate(() => {
    const scope = window as typeof window & {
      pendingMic?: () => void;
      testStream?: MediaStream;
      testContext?: AudioContext;
    };
    scope.testContext = new AudioContext();
    scope.testStream = scope.testContext.createMediaStreamDestination().stream;
    navigator.mediaDevices.getUserMedia = () =>
      new Promise((resolve) => {
        scope.pendingMic = () => resolve(scope.testStream!);
      });
  });
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  await page.goBack();
  await expect(
    page.getByRole("heading", { name: "Welcome, Journey Test!" }),
  ).toBeVisible();
  await page.evaluate(() => {
    (window as typeof window & { pendingMic?: () => void }).pendingMic?.();
  });
  await expect
    .poll(() =>
      page.evaluate(() => {
        const scope = window as typeof window & { testStream?: MediaStream };
        return scope.testStream?.getTracks().map((track) => track.readyState);
      }),
    )
    .toEqual(["ended"]);
  await page.evaluate(async () => {
    await (
      window as typeof window & { testContext?: AudioContext }
    ).testContext?.close();
  });
});

test("missing requested stories cannot become a demo", async ({ page }) => {
  await page.goto("/read/999999");
  await expect(page.getByRole("alert")).toContainText(/story/i);
  await expect(page.locator(".story-text")).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "No story to read yet", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".status-indicator .label")).toHaveText(
    "Story unavailable",
  );
  await expect(
    page.getByText("Waiting for the reading connection.", { exact: true }),
  ).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Retry story" })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeDisabled();
});

test("mobile controls stay named, reachable, and outside the reading content", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/read/flopsy");
  const start = page.getByRole("button", {
    name: "Start Reading",
    exact: true,
  });
  await expect(start).toBeVisible();
  await start.scrollIntoViewIfNeeded();
  const box = await start.boundingBox();
  expect(box).not.toBeNull();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(320);
  await expect(
    page.getByRole("combobox", { name: "Choose a story" }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
  const dock = await page.locator(".controls-dock").boundingBox();
  const coach = await page.locator(".coach-section").boundingBox();
  expect(dock!.y).toBeGreaterThanOrEqual(coach!.y + coach!.height);
  await page.screenshot({
    path: testInfo.outputPath("mobile-reading.png"),
    animations: "disabled",
  });
});

test("connection loss stops capture and requires explicit capture restart at the saved place", async ({
  page,
}) => {
  const sockets: WebSocketRoute[] = [];
  await page.routeWebSocket("**/ws/session**", (socket) => {
    sockets.push(socket);
    configure(socket, "flopsy");
  });
  await page.goto("/read/flopsy");
  await page.evaluate(() => {
    const scope = window as typeof window & {
      testStream?: MediaStream;
      testContext?: AudioContext;
    };
    scope.testContext = new AudioContext();
    scope.testStream = scope.testContext.createMediaStreamDestination().stream;
    navigator.mediaDevices.getUserMedia = async () => scope.testStream!;
  });
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Stop Reading", exact: true }),
  ).toBeVisible();
  const initialConnections = sockets.length;
  sockets[initialConnections - 1].close({
    code: 1001,
    reason: "Injected network interruption",
  });
  await expect
    .poll(() =>
      page.evaluate(() =>
        (window as typeof window & { testStream?: MediaStream }).testStream
          ?.getTracks()
          .map((track) => track.readyState),
      ),
    )
    .toEqual(["ended"]);
  await expect(
    page.getByText(
      "Connected again. Your saved place is ready. Choose Start Reading to continue.",
    ),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  expect(sockets).toHaveLength(initialConnections + 1);
  await page.evaluate(async () => {
    await (
      window as typeof window & { testContext?: AudioContext }
    ).testContext?.close();
  });
});

test("the reading session rejects a server using different story text", async ({
  page,
}) => {
  await page.routeWebSocket("**/ws/session**", (socket) => {
    socket.send(
      JSON.stringify({
        type: "session_config",
        story_id: "flopsy",
        story_content: "a different story",
      }),
    );
  });
  await page.goto("/read/flopsy");
  await expect(
    page.getByText(
      "This story's text has changed. Start the updated story as a new reading; your earlier history will be kept.",
    ),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeDisabled();
});
