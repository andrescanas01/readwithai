import { expect, test, type Page } from "playwright/test";

test.use({ video: "on" });

const content =
  "The dog sees a cat. The dog wants to play. The cat is a friend. The dog runs and jumps in the grass. The cat runs too. They chase each other around the big tree. It is a fun day. The dog and the cat sit under the tree. They rest together in the shade.";
const count = content.split(/\s+/).length;
const attemptId = "2a5615e1-1288-42d8-b0c2-cc19c3fd36c2";
const realMedia = process.env.READING_LAYOUT_REAL_MEDIA === "1";
const clipUrl = realMedia ? "/api/animations/5/1" : "/__layout__/clip.webm";
let fixtureClip: Buffer;

test.beforeAll(async ({ browser }) => {
  if (realMedia) return;
  const fixturePage = await browser.newPage();
  try {
    // Portable, model-free video. Colored corners expose accidental cropping.
    const bytes = await fixturePage.evaluate(async () => {
      const canvas = document.createElement("canvas");
      canvas.width = 1280;
      canvas.height = 720;
      const context = canvas.getContext("2d")!;
      const stream = canvas.captureStream(10);
      const recorder = new MediaRecorder(stream, { mimeType: "video/webm" });
      const chunks: Blob[] = [];
      recorder.ondataavailable = (event) => chunks.push(event.data);
      const stopped = new Promise<void>((resolve) => {
        recorder.onstop = () => resolve();
      });
      recorder.start();
      let frame = 0;
      const draw = setInterval(() => {
        context.fillStyle = "#e0eee2";
        context.fillRect(0, 0, 1280, 720);
        for (const [x, y, color] of [
          [0, 0, "#ca7b38"],
          [1180, 0, "#337a85"],
          [0, 620, "#5e477f"],
          [1180, 620, "#b7a43b"],
        ] as const) {
          context.fillStyle = color;
          context.fillRect(x, y, 100, 100);
        }
        context.fillStyle = "#315660";
        context.font = "48px sans-serif";
        context.fillText(`Reading animation · frame ${++frame}`, 240, 380);
      }, 100);
      await new Promise((resolve) => setTimeout(resolve, 2100));
      recorder.stop();
      await stopped;
      clearInterval(draw);
      stream.getTracks().forEach((track) => track.stop());
      return Array.from(
        new Uint8Array(
          await new Blob(chunks, { type: "video/webm" }).arrayBuffer(),
        ),
      );
    });
    fixtureClip = Buffer.from(bytes);
  } finally {
    await fixturePage.close();
  }
});

async function completedStory(
  page: Page,
  disconnected = false,
  failMedia = false,
  initiallyComplete = true,
) {
  let mediaFails = failMedia;
  await page.addInitScript(() =>
    localStorage.setItem("auth_token", "layout-fixture-only"),
  );
  await page.route(/https?:\/\/(localhost|127\.0\.0\.1):8000\//, (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === clipUrl) {
      if (mediaFails)
        return route.fulfill({
          status: 404,
          body: "Fixture media unavailable",
        });
      return realMedia
        ? route.continue()
        : route.fulfill({ body: fixtureClip, contentType: "video/webm" });
    }
    const body =
      path === "/auth/me"
        ? {
            user_id: 900001,
            username: "Layout Review",
            onboarding_completed: true,
          }
        : path === "/users/me/stories/5"
          ? {
              id: 5,
              title: "The Dog and the Cat",
              content,
              new_words: [],
              completed: initiallyComplete,
              created_at: "2026-09-07T12:00:00Z",
            }
          : path.endsWith("/media-status")
            ? {
                illustration_status: "not_started",
                animation_status: "ready",
                illustration_url: null,
                animation_url: clipUrl,
              }
            : path.endsWith("/learning-summary")
              ? {
                  attempt_id: attemptId,
                  complete: true,
                  counts: { manual: count },
                  parent_observation: null,
                  practice: null,
                  comprehension: {
                    question: "Where did the friends rest?",
                    evidence: "They rest together in the shade.",
                  },
                  next_activity: "Choose another short reading together.",
                }
              : path === "/users/me/stories"
                ? { stories: [] }
                : path === "/users/me/word-library"
                  ? {
                      entries: [],
                      familiar_count: 0,
                      parent_known_count: 0,
                      app_independent_word_count: 0,
                    }
                  : path === "/users/me/reading-progress"
                    ? { stories: [], completed_attempts: 0, outcomes: {} }
                    : path === "/users/me/practice"
                      ? { items: [], max_words: 3, schedule_version: "fixture" }
                      : { success: true };
    return route.fulfill({
      json: body,
      headers: { "access-control-allow-origin": "*" },
    });
  });
  let connections = 0;
  const checkpoint = (complete: boolean) => ({
    attempt_id: attemptId,
    story_id: "5",
    story_version: "a".repeat(64),
    word_count: count,
    current_index: complete ? count : count - 1,
    sequence: complete ? count : count - 1,
    complete,
    started: true,
    saved_at: "2026-09-07T12:00:00Z",
  });
  await page.routeWebSocket("**/ws/session**", (socket) => {
    if (disconnected && connections++ > 0) {
      socket.close({ code: 1011 });
      return;
    }
    socket.onMessage((message) => {
      const data = JSON.parse(String(message)) as { type?: string };
      if (data.type === "manual_advance")
        socket.send(
          JSON.stringify({
            type: "checkpoint",
            checkpoint: checkpoint(true),
          }),
        );
    });
    socket.send(
      JSON.stringify({
        type: "session_config",
        story_id: "5",
        story_content: content,
        realtime_tutoring_enabled: false,
        resume_token: "layout-only-resume-credential",
        checkpoint: checkpoint(initiallyComplete),
      }),
    );
    if (disconnected) setTimeout(() => socket.close({ code: 1011 }), 300);
  });
  await page.goto("/read/5", { waitUntil: "domcontentloaded" });
  if (!initiallyComplete) {
    await expect(
      page.getByRole("button", { name: "Start Reading", exact: true }),
    ).toBeEnabled();
    return () => {
      mediaFails = false;
    };
  }
  await expect(page.locator("video")).toBeVisible();
  if (!failMedia) {
    await expect
      .poll(() =>
        page
          .locator("video")
          .evaluate((video: HTMLVideoElement) => video.readyState),
      )
      .toBe(4);
    await page.locator("video").evaluate(async (video: HTMLVideoElement) => {
      video.muted = true;
      await new Promise<void>((resolve) => {
        video.requestVideoFrameCallback(() => resolve());
        video.currentTime = 0.2;
      });
    });
    await expect
      .poll(() =>
        page
          .locator("video")
          .evaluate(
            (video: HTMLVideoElement) =>
              !video.seeking && video.readyState === 4,
          ),
      )
      .toBe(true);
  }
  return () => {
    mediaFails = false;
  };
}

test("completed story keeps the entire video inside its visible frame at desktop and mobile sizes", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await completedStory(page, true);
  for (const size of [
    { width: 1440, height: 900 },
    { width: 1024, height: 768 },
    { width: 390, height: 844 },
    { width: 320, height: 640 },
  ]) {
    await page.setViewportSize(size);
    await page.locator("video").scrollIntoViewIfNeeded();
    await page.screenshot({
      path: testInfo.outputPath(`completed-${size.width}.png`),
      animations: "disabled",
    });
    const geometry = await page
      .locator("video")
      .evaluate((video: HTMLVideoElement) => {
        const rect = video.getBoundingClientRect();
        const containers = [
          ".immersive-video-container",
          ".media-display",
          ".finale-film-frame",
        ].map((selector) => video.closest(selector)!.getBoundingClientRect());
        return {
          x: rect.x,
          right: rect.right,
          width: rect.width,
          height: rect.height,
          contained: containers.every(
            (parent) =>
              rect.top >= parent.top - 1 &&
              rect.bottom <= parent.bottom + 1 &&
              rect.left >= parent.left - 1 &&
              rect.right <= parent.right + 1,
          ),
          horizontalOverflow: document.documentElement.scrollWidth > innerWidth,
        };
      });
    expect(geometry.contained, JSON.stringify(geometry)).toBe(true);
    expect(geometry.height).toBeGreaterThan(size.width < 400 ? 110 : 240);
    expect(geometry.width / geometry.height).toBeCloseTo(16 / 9, 1);
    expect(geometry.horizontalOverflow).toBe(false);
    expect(geometry.x).toBeGreaterThanOrEqual(0);
    expect(geometry.right).toBeLessThanOrEqual(size.width);
  }
});

test("animation plays and pauses with accessible controls and stops when the reading view is left", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await completedStory(page);
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toHaveCount(0);
  await expect(page.locator("video")).not.toHaveAttribute("controls");
  await page
    .getByRole("button", { name: "Watch the story", exact: true })
    .click();
  await expect(page.locator("video")).toHaveAttribute("controls", "");
  await expect(page.locator(".finale-video-play")).toHaveCount(0);
  await expect(page.locator("video")).toBeFocused();
  await expect
    .poll(() =>
      page
        .locator("video")
        .evaluate((video: HTMLVideoElement) => video.currentTime),
    )
    .toBeGreaterThan(0.25);
  await page.locator("video").press("Space");
  expect(
    await page
      .locator("video")
      .evaluate((video: HTMLVideoElement) => video.paused),
  ).toBe(true);
  const before = await page.locator("video").boundingBox();
  await expect(page.locator(".completion-story p")).toHaveText(content);
  await expect(
    page.getByRole("heading", { name: "For parents", exact: true }),
  ).toBeVisible();
  await page.getByText("Parent notes & next steps", { exact: true }).click();
  const expanded = await page.locator("video").boundingBox();
  expect(expanded?.height).toBe(before?.height);
  await page.locator("video").press("Space");
  await page.locator("video").evaluate((video: HTMLVideoElement) => {
    (
      window as typeof window & { lastLayoutVideo?: HTMLVideoElement }
    ).lastLayoutVideo = video;
  });
  await page
    .getByRole("link", { name: "Optional word practice", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "A little word practice" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () =>
        (window as typeof window & { lastLayoutVideo?: HTMLVideoElement })
          .lastLayoutVideo?.paused,
    ),
  ).toBe(true);
  expect(errors).toEqual([]);
});

test("unavailable animation offers a working retry without losing saved story access", async ({
  page,
}) => {
  const recover = await completedStory(page, false, true);
  await expect(page.getByRole("alert")).toContainText(
    "animation couldn't load",
  );
  await expect(page.locator(".completion-story p")).toHaveText(content);
  recover();
  await page
    .getByRole("button", { name: "Retry artwork", exact: true })
    .click();
  await expect
    .poll(() =>
      page
        .locator("video")
        .evaluate((video: HTMLVideoElement) => video.readyState),
    )
    .toBeGreaterThanOrEqual(2);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("the whole animation plays, can replay and enter full screen, with a readable finished page", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await completedStory(page);
  await page
    .getByRole("button", { name: "Watch the story", exact: true })
    .click();
  await expect
    .poll(
      () =>
        page
          .locator("video")
          .evaluate((video: HTMLVideoElement) => video.ended),
      {
        timeout: 8000,
      },
    )
    .toBe(true);
  await expect(page.locator("video")).not.toHaveAttribute("controls");
  await expect(
    page.getByRole("button", { name: "Watch again", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Play animation", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByText("Sound and full screen are in the video controls.", {
      exact: true,
    }),
  ).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath("finished-desktop.png") });
  await page.getByRole("button", { name: "Watch again", exact: true }).click();
  await expect
    .poll(() =>
      page
        .locator("video")
        .evaluate(
          (video: HTMLVideoElement) =>
            !video.ended && video.currentTime < video.duration,
        ),
    )
    .toBe(true);
  await page.locator("video").evaluate(async (video: HTMLVideoElement) => {
    await video.requestFullscreen();
  });
  expect(await page.evaluate(() => document.fullscreenElement?.tagName)).toBe(
    "VIDEO",
  );
  await page.evaluate(() => document.exitFullscreen());
  await page.locator("video").press("Space");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator("video").scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("finished-mobile.png") });
  await page.locator(".completion-story p").scrollIntoViewIfNeeded();
  await expect(page.locator(".completion-story p")).toContainText(
    "They rest together in the shade.",
  );
  expect(
    await page
      .locator(".reading-layout")
      .evaluate((element) => element.scrollWidth <= element.clientWidth),
  ).toBe(true);
});

test("the finished view exposes the story and parent observations without opening disclosures", async ({
  page,
}, testInfo) => {
  await completedStory(page);
  for (const size of [
    { width: 1440, height: 900 },
    { width: 1024, height: 768 },
    { width: 390, height: 844 },
    { width: 320, height: 640 },
  ]) {
    await page.setViewportSize(size);
    await page
      .locator(".reading-layout")
      .evaluate((element) => (element.scrollTop = 0));
    await expect(page.locator(".completion-story p")).toHaveText(content);
    await expect(
      page
        .locator(".parent-observation-counts > div")
        .filter({ has: page.getByText("Moved past manually", { exact: true }) })
        .locator("dd"),
    ).toHaveText("55");
    await expect(page.locator("video")).toHaveCount(1);
    await expect(
      page.getByRole("button", { name: /^(Play|Pause) animation$/ }),
    ).toHaveCount(0);
    await expect(page.locator("video")).not.toHaveAttribute("controls");
    await expect(
      page.getByRole("button", { name: "Watch the story", exact: true }),
    ).toBeVisible();
    await expect
      .poll(() =>
        page
          .locator("video")
          .evaluate((video: HTMLVideoElement) => video.readyState),
      )
      .toBeGreaterThanOrEqual(2);
    await page.screenshot({
      path: testInfo.outputPath(`finale-${size.width}.png`),
      animations: "disabled",
    });
    for (const name of size.width > 720
      ? ["Read the story", "For parents"]
      : ["Read the story"]) {
      const heading = await page
        .getByRole("heading", { name, exact: true })
        .boundingBox();
      expect(
        heading!.y,
        `${name} should be discoverable on ${size.width}px`,
      ).toBeLessThan(size.height);
    }
    const parentLink = page.getByRole("link", {
      name: "For parents ↓",
      exact: true,
    });
    await expect(parentLink).toBeInViewport();
    await parentLink.click();
    await expect(
      page.getByRole("heading", { name: "For parents", exact: true }),
    ).toBeInViewport();
    await expect(page.locator(".parent-observation-counts")).toBeInViewport();
    await page.screenshot({
      path: testInfo.outputPath(`parent-${size.width}.png`),
      animations: "disabled",
    });
    expect(
      await page
        .locator(".reading-layout")
        .evaluate((element) => element.scrollWidth <= element.clientWidth),
    ).toBe(true);
  }
});

test.describe("completion transition", () => {
  for (const reducedMotion of ["no-preference", "reduce"] as const) {
    test(`the last saved word releases the microphone and reveals a paused finale (${reducedMotion})`, async ({
      page,
    }, testInfo) => {
      await page.emulateMedia({ reducedMotion });
      await completedStory(page, false, false, false);
      await page.evaluate(() => {
        const scope = window as typeof window & {
          fixtureStream?: MediaStream;
          fixtureAudio?: AudioContext;
          finaleAnimations?: Animation[];
        };
        scope.fixtureAudio = new AudioContext();
        scope.fixtureStream =
          scope.fixtureAudio.createMediaStreamDestination().stream;
        navigator.mediaDevices.getUserMedia = async () => scope.fixtureStream!;
        scope.finaleAnimations = [];
        const animate = Element.prototype.animate;
        Element.prototype.animate = function (...args) {
          const animation = animate.apply(this, args);
          if (this.matches(".reading-finale, .reading-finish-actions h1"))
            scope.finaleAnimations!.push(animation);
          return animation;
        };
      });
      await page
        .getByRole("button", { name: "Start Reading", exact: true })
        .click();
      await expect(
        page.getByRole("button", { name: "Stop Reading", exact: true }),
      ).toBeVisible();
      await page.locator(".story-text").press("ArrowRight");
      await expect(
        page.getByRole("heading", { name: "The end.", exact: true }),
      ).toBeFocused();
      await expect(
        page.locator(".story-text, .controls-dock, .congrats-popup"),
      ).toHaveCount(0);
      await expect(
        page.getByText(`Saved · ${count} of ${count} words moved through`, {
          exact: true,
        }),
      ).toBeVisible();
      await expect(
        page.getByRole("button", { name: "Watch the story", exact: true }),
      ).toBeVisible();
      expect(
        await page
          .locator("video")
          .evaluate(
            (video: HTMLVideoElement) => video.paused && !video.autoplay,
          ),
      ).toBe(true);
      const state = await page.evaluate(() => {
        const scope = window as typeof window & {
          fixtureStream?: MediaStream;
          finaleAnimations?: Animation[];
        };
        return {
          tracks: scope.fixtureStream
            ?.getTracks()
            .map((track) => track.readyState),
          timings: [
            ...new Set(
              scope.finaleAnimations?.map(
                (animation) => animation.effect?.getTiming().duration,
              ),
            ),
          ].sort(),
          scrollTop: document.querySelector(".reading-layout")!.scrollTop,
        };
      });
      expect(state.tracks).toEqual(["ended"]);
      expect(state.scrollTop).toBe(0);
      expect(state.timings).toEqual(
        reducedMotion === "reduce" ? [] : [280, 520],
      );
      await expect
        .poll(() =>
          page.evaluate(() => {
            const scope = window as typeof window & {
              finaleAnimations?: Animation[];
            };
            return scope.finaleAnimations?.every((animation) =>
              ["finished", "idle"].includes(animation.playState),
            );
          }),
        )
        .toBe(true);
      expect(
        await page.locator(".reading-finale").evaluate((element) => ({
          opacity: getComputedStyle(element).opacity,
          transform: getComputedStyle(element).transform,
        })),
      ).toEqual({ opacity: "1", transform: "none" });
      await page.screenshot({ path: testInfo.outputPath("fresh-finale.png") });
      await page
        .getByRole("link", { name: "Optional word practice", exact: true })
        .click();
      await expect(
        page.getByRole("heading", { name: "A little word practice" }),
      ).toBeVisible();
      const remaining = await page.evaluate(async () => {
        const scope = window as typeof window & {
          fixtureAudio?: AudioContext;
          finaleAnimations?: Animation[];
        };
        await scope.fixtureAudio?.close();
        return scope.finaleAnimations?.filter(
          (animation) => animation.playState !== "idle",
        ).length;
      });
      expect(remaining).toBe(0);
    });
  }
});

test("the reading page renders its intended typography without external font requests", async ({
  page,
}) => {
  const externalFonts: string[] = [];
  page.on("request", (request) => {
    if (/fonts\.(googleapis|gstatic)\.com/.test(request.url()))
      externalFonts.push(request.url());
  });
  await page.route(/fonts\.(googleapis|gstatic)\.com/, (route) =>
    route.abort(),
  );
  await completedStory(page);
  const loaded = await page.evaluate(async () => {
    await document.fonts.ready;
    return [
      ...new Set(
        Array.from(document.fonts)
          .filter((face) => face.status === "loaded")
          .map((face) => face.family.replaceAll('"', "")),
      ),
    ];
  });
  expect(externalFonts).toEqual([]);
  expect(loaded).toEqual(expect.arrayContaining(["Fredoka", "Poppins"]));
});

test("switching away from the browser pauses the story without starting it again on return", async ({
  page,
}) => {
  await completedStory(page);
  await page
    .getByRole("button", { name: "Watch the story", exact: true })
    .click();
  await expect
    .poll(() =>
      page.locator("video").evaluate((video: HTMLVideoElement) => video.paused),
    )
    .toBe(false);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: true,
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect
    .poll(() =>
      page.locator("video").evaluate((video: HTMLVideoElement) => video.paused),
    )
    .toBe(true);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: false,
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  expect(
    await page
      .locator("video")
      .evaluate((video: HTMLVideoElement) => video.paused),
  ).toBe(true);
  await expect(page.locator("video")).toHaveAttribute("controls", "");
  await expect(page.locator(".finale-video-play")).toHaveCount(0);
});
