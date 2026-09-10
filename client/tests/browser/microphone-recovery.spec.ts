import { expect, test, type Page } from "playwright/test";

interface MicrophoneFixture {
  streams: MediaStream[];
  captureContexts: AudioContext[];
  generator: AudioContext;
  gain: GainNode;
  capture: () => Promise<MediaStream>;
  allow?: () => Promise<void>;
}

async function installMicrophone(page: Page) {
  await page.evaluate(() => {
    const scope = window as typeof window & { micFixture: MicrophoneFixture };
    const NativeContext = window.AudioContext;
    const generator = new NativeContext();
    const oscillator = generator.createOscillator();
    const gain = generator.createGain();
    gain.gain.value = 0;
    oscillator.connect(gain);
    oscillator.start();
    const fixture: MicrophoneFixture = {
      streams: [],
      captureContexts: [],
      generator,
      gain,
      capture: async () => {
        await generator.resume();
        const destination = generator.createMediaStreamDestination();
        gain.connect(destination);
        fixture.streams.push(destination.stream);
        return destination.stream;
      },
    };
    scope.micFixture = fixture;
    window.AudioContext = class extends NativeContext {
      constructor(options?: AudioContextOptions) {
        super(options);
        if (options?.sampleRate === 16000) fixture.captureContexts.push(this);
      }
    };
    navigator.mediaDevices.getUserMedia = fixture.capture;
  });
}

async function trackStates(page: Page) {
  return page.evaluate(() =>
    (
      window as typeof window & { micFixture: MicrophoneFixture }
    ).micFixture.streams.flatMap((stream) =>
      stream.getTracks().map((track) => track.readyState),
    ),
  );
}

let requests: Record<string, unknown>[];
test.beforeEach(async ({ page }) => {
  requests = [];
  await page.addInitScript(() =>
    localStorage.setItem("auth_token", "microphone-fixture"),
  );
  await page.route(
    /https?:\/\/(localhost|127\.0\.0\.1):8000\//,
    async (route) => {
      const path = new URL(route.request().url()).pathname;
      const headers = {
        "access-control-allow-origin": "*",
        "access-control-allow-headers": "*",
      };
      if (route.request().method() === "OPTIONS")
        return route.fulfill({ status: 204, headers });
      const json =
        path === "/auth/me"
          ? {
              user_id: 900001,
              username: "Microphone Test",
              onboarding_completed: true,
            }
          : path === "/users/me/stories/4321"
            ? {
                story_id: 4321,
                title: "Microphone practice",
                content: "Cat dog sun.",
                learning_plan: null,
              }
            : path === "/users/me/stories"
              ? { stories: [] }
              : path === "/users/me/known-words"
                ? { words: [] }
                : path === "/users/me/reading-progress"
                  ? { stories: [], completed_attempts: 0, outcomes: {} }
                  : {
                      illustration_status: "failed",
                      animation_status: "failed",
                    };
      await route.fulfill({ status: 200, headers, json });
    },
  );
  await page.routeWebSocket("**/ws/session**", (socket) => {
    socket.send(
      JSON.stringify({
        type: "session_config",
        story_id: "4321",
        story_content: "Cat dog sun.",
        realtime_tutoring_enabled: false,
        resume_token: "microphone-resume-fixture",
        checkpoint: {
          attempt_id: "b1fc8c88-622d-45dc-aea9-9ed80143993b",
          story_id: "4321",
          story_version: "a".repeat(64),
          word_count: 3,
          current_index: 0,
          sequence: 0,
          complete: false,
          started: false,
          saved_at: "2026-09-07T12:00:00+00:00",
        },
      }),
    );
    socket.onMessage((message) => {
      if (typeof message === "string")
        requests.push(JSON.parse(message) as Record<string, unknown>);
    });
  });
  await page.goto("/read/4321");
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  await installMicrophone(page);
});

test.afterEach(async ({ page }) => {
  await page.evaluate(async () => {
    const fixture = (
      window as typeof window & { micFixture?: MicrophoneFixture }
    ).micFixture;
    if (!fixture) return;
    fixture.streams.forEach((stream) =>
      stream.getTracks().forEach((track) => track.stop()),
    );
    await fixture.generator.close();
  });
});

for (const [failure, copy] of [
  ["NotAllowedError", /Allow microphone permission/],
  ["NotFoundError", /No microphone was found/],
  ["NotReadableError", /busy or unavailable/],
] as const) {
  test(`${failure} can recover into one working capture without a premature reading start`, async ({
    page,
  }) => {
    await page.evaluate((name) => {
      navigator.mediaDevices.getUserMedia = async () => {
        throw new DOMException("Injected device failure", name);
      };
    }, failure);
    await page
      .getByRole("button", { name: "Start Reading", exact: true })
      .click();
    await expect(page.getByRole("alert")).toContainText(copy);
    expect(
      requests.filter((row) => row.type === "start_recording"),
    ).toHaveLength(0);
    await page.evaluate(() => {
      navigator.mediaDevices.getUserMedia = (
        window as typeof window & { micFixture: MicrophoneFixture }
      ).micFixture.capture;
    });
    await page
      .getByRole("button", { name: "Start Reading", exact: true })
      .click();
    await expect(
      page.getByRole("button", { name: "Stop Reading", exact: true }),
    ).toBeVisible();
    await expect(page.getByRole("alert")).toHaveCount(0);
    expect(await trackStates(page)).toEqual(["live"]);
    expect(
      requests.filter((row) => row.type === "start_recording"),
    ).toHaveLength(1);
    await page
      .getByRole("button", { name: "Stop Reading", exact: true })
      .click();
    await expect.poll(() => trackStates(page)).toEqual(["ended"]);
  });
}

test("device disconnect pauses the server as well as capture and preserves the displayed word", async ({
  page,
}) => {
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Stop Reading", exact: true }),
  ).toBeVisible();
  await page.evaluate(() => {
    const track = (
      window as typeof window & { micFixture: MicrophoneFixture }
    ).micFixture.streams[0].getAudioTracks()[0];
    track.stop();
    track.dispatchEvent(new Event("ended"));
  });
  await expect(page.getByRole("alert")).toContainText("disconnected");
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  await expect
    .poll(() => requests.filter((row) => row.type === "stop_recording").length)
    .toBe(1);
  await expect(page.locator(".story-text .highlight")).toHaveText("Cat ");
});

test("an interrupted audio context cannot continue claiming to listen", async ({
  page,
}, testInfo) => {
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Stop Reading", exact: true }),
  ).toBeVisible();
  await page.evaluate(async () => {
    await (
      window as typeof window & { micFixture: MicrophoneFixture }
    ).micFixture.captureContexts[0].suspend();
  });
  await page.screenshot({
    path: testInfo.outputPath("audio-interruption.png"),
  });
  await expect(page.getByRole("alert")).toContainText(/interrupted|paused/);
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  await expect.poll(() => trackStates(page)).toEqual(["ended"]);
  await expect
    .poll(() => requests.filter((row) => row.type === "stop_recording").length)
    .toBe(1);
});

test("a pending permission request can be canceled without starting when permission arrives late", async ({
  page,
}) => {
  await page.evaluate(() => {
    const fixture = (
      window as typeof window & { micFixture: MicrophoneFixture }
    ).micFixture;
    navigator.mediaDevices.getUserMedia = () =>
      new Promise((resolve) => {
        fixture.allow = async () => resolve(await fixture.capture());
      });
  });
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Cancel microphone request", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  await page.evaluate(async () => {
    await (
      window as typeof window & { micFixture: MicrophoneFixture }
    ).micFixture.allow?.();
  });
  await expect.poll(() => trackStates(page)).toEqual(["ended"]);
  expect(requests.filter((row) => row.type === "start_recording")).toHaveLength(
    0,
  );
});

test("quiet input offers a voluntary local microphone check without blaming a reading pause", async ({
  page,
}, testInfo) => {
  test.setTimeout(30_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  const check = page.getByRole("button", {
    name: "Pause and check microphone",
    exact: true,
  });
  await expect(check).toBeVisible({ timeout: 12_000 });
  await expect(page.getByText("Speak louder!", { exact: true })).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath("quiet-input-390.png") });
  await check.click();
  const dialog = page.getByRole("dialog", {
    name: "Microphone check",
    exact: true,
  });
  await expect(dialog).toBeVisible();
  await expect.poll(() => trackStates(page)).toEqual(["ended"]);
  await expect
    .poll(() => requests.filter((row) => row.type === "stop_recording").length)
    .toBe(1);
  await dialog
    .getByRole("button", { name: "Check microphone", exact: true })
    .click();
  await page.evaluate(() => {
    (
      window as typeof window & { micFixture: MicrophoneFixture }
    ).micFixture.gain.gain.value = 0.1;
  });
  await expect
    .poll(() =>
      dialog
        .getByRole("meter")
        .evaluate((meter) => (meter as HTMLMeterElement).value),
    )
    .toBeGreaterThan(0.1);
  await expect(dialog.getByRole("status")).toContainText(
    "Sound is reaching the microphone",
  );
  await page.screenshot({
    path: testInfo.outputPath("microphone-check-390.png"),
  });
  const sentAtCheck = requests.filter(
    (row) => row.type === "audio_chunk",
  ).length;
  await page.waitForTimeout(600);
  expect(requests.filter((row) => row.type === "audio_chunk")).toHaveLength(
    sentAtCheck,
  );
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect.poll(() => trackStates(page)).toEqual(["ended", "ended"]);
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeFocused();
  expect(requests.filter((row) => row.type === "manual_advance")).toHaveLength(
    0,
  );
  await expect(page.locator(".story-text .highlight")).toHaveText("Cat ");
});

test("closing a pending microphone check on a small screen cannot steal the next reading's capture", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 320, height: 568 });
  await page.evaluate(() => {
    const fixture = (
      window as typeof window & { micFixture: MicrophoneFixture }
    ).micFixture;
    navigator.mediaDevices.getUserMedia = () =>
      new Promise((resolve) => {
        fixture.allow = async () => resolve(await fixture.capture());
      });
  });
  await page
    .getByRole("button", { name: "Check microphone", exact: true })
    .click();
  const dialog = page.getByRole("dialog", {
    name: "Microphone check",
    exact: true,
  });
  await dialog
    .getByRole("button", { name: "Check microphone", exact: true })
    .click();
  await expect(
    dialog.getByRole("button", {
      name: "Cancel microphone request",
      exact: true,
    }),
  ).toBeEnabled();
  await page.screenshot({
    path: testInfo.outputPath("microphone-check-pending-320.png"),
  });
  const geometry = await dialog.evaluate((node) => {
    const rect = node.getBoundingClientRect();
    return {
      left: rect.left,
      right: rect.right,
      top: rect.top,
      bottom: rect.bottom,
      overflow: node.scrollWidth > node.clientWidth,
    };
  });
  expect(geometry.left).toBeGreaterThanOrEqual(0);
  expect(geometry.right).toBeLessThanOrEqual(320);
  expect(geometry.top).toBeGreaterThanOrEqual(0);
  expect(geometry.bottom).toBeLessThanOrEqual(568);
  expect(geometry.overflow).toBe(false);
  await dialog
    .getByRole("button", { name: "Back to reading", exact: true })
    .click();
  await expect(dialog).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeFocused();
  await page.evaluate(() => {
    navigator.mediaDevices.getUserMedia = (
      window as typeof window & { micFixture: MicrophoneFixture }
    ).micFixture.capture;
  });
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Stop Reading", exact: true }),
  ).toBeVisible();
  await page.evaluate(async () => {
    await (
      window as typeof window & { micFixture: MicrophoneFixture }
    ).micFixture.allow?.();
  });
  await expect.poll(() => trackStates(page)).toEqual(["live", "ended"]);
  expect(requests.filter((row) => row.type === "start_recording")).toHaveLength(
    1,
  );
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page.getByRole("button", { name: "Stop Reading", exact: true }).click();
  await expect.poll(() => trackStates(page)).toEqual(["ended", "ended"]);
});
