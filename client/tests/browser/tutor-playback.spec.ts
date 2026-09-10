import { expect, test, type Page, type WebSocketRoute } from "playwright/test";

interface PlaybackFixture {
  clips: HTMLAudioElement[];
  playing: number[];
  streams: MediaStream[];
  generator?: AudioContext;
}

function tone(seconds = 5) {
  const sampleRate = 8000;
  const samples = sampleRate * seconds;
  const wav = Buffer.alloc(44 + samples * 2);
  wav.write("RIFF", 0);
  wav.writeUInt32LE(wav.length - 8, 4);
  wav.write("WAVEfmt ", 8);
  wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(sampleRate, 24);
  wav.writeUInt32LE(sampleRate * 2, 28);
  wav.writeUInt16LE(2, 32);
  wav.writeUInt16LE(16, 34);
  wav.write("data", 36);
  wav.writeUInt32LE(samples * 2, 40);
  for (let i = 0; i < samples; i++)
    wav.writeInt16LE(
      Math.round(1000 * Math.sin((2 * Math.PI * 220 * i) / sampleRate)),
      44 + i * 2,
    );
  return wav.toString("base64");
}

let sockets: WebSocketRoute[];
let requests: Record<string, unknown>[];
let pageErrors: string[];

function last<T>(items: T[]) {
  return items[items.length - 1];
}

function checkpoint(storyId = "4321", sequence = 0) {
  return {
    attempt_id: "b1fc8c88-622d-45dc-aea9-9ed80143993b",
    story_id: storyId,
    story_version: "a".repeat(64),
    word_count: 3,
    current_index: 0,
    sequence,
    complete: false,
    started: sequence > 0,
    saved_at: "2026-09-07T12:00:00+00:00",
  };
}

function coach(message: string, seconds = 5, clips?: string[]) {
  last(sockets).send(
    JSON.stringify({
      type: "tutor_action",
      action: "supply_word_model",
      payload: {
        word: "Cat",
        message,
        audio: {
          format: "wav",
          autoplay: true,
          sequence: (clips ?? [tone(seconds)]).map((audio_base64) => ({
            audio_base64,
          })),
        },
      },
    }),
  );
}

async function playback(page: Page) {
  return page.evaluate(() => {
    const fixture = (
      window as typeof window & { playbackFixture: PlaybackFixture }
    ).playbackFixture;
    return {
      created: fixture.clips.length,
      playing: fixture.playing,
      active: fixture.clips.filter(
        (clip) => !clip.paused && !clip.ended && !clip.error,
      ).length,
      liveTracks: fixture.streams
        .flatMap((stream) => stream.getTracks())
        .filter((track) => track.readyState === "live").length,
    };
  });
}

test.beforeEach(async ({ page }) => {
  sockets = [];
  requests = [];
  pageErrors = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await page.addInitScript(() => {
    localStorage.setItem("auth_token", "tutor-playback-fixture");
    const fixture: PlaybackFixture = { clips: [], playing: [], streams: [] };
    (
      window as typeof window & { playbackFixture: PlaybackFixture }
    ).playbackFixture = fixture;
    const NativeAudio = window.Audio;
    window.Audio = class extends NativeAudio {
      constructor(src?: string) {
        super(src);
        const index = fixture.clips.length;
        fixture.clips.push(this);
        this.volume = 0.02;
        this.addEventListener("playing", () => fixture.playing.push(index));
      }
    };
  });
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
              username: "Playback Test",
              onboarding_completed: true,
            }
          : /\/users\/me\/stories\/\d+$/.test(path)
            ? {
                id: Number(last(path.split("/"))),
                title: path.endsWith("4321")
                  ? "Audio practice"
                  : "Another practice",
                content: "Cat dog sun.",
                learning_plan: null,
                new_words: [],
                completed: false,
                created_at: "2026-09-07T12:00:00Z",
              }
            : path === "/users/me/stories"
              ? {
                  stories: [
                    {
                      id: 4321,
                      title: "Audio practice",
                      completed: false,
                      created_at: "2026-09-07T12:00:00Z",
                    },
                    {
                      id: 9876,
                      title: "Another practice",
                      completed: false,
                      created_at: "2026-09-07T12:00:00Z",
                    },
                  ],
                }
              : path === "/users/me/known-words"
                ? { words: [] }
                : path === "/users/me/word-library"
                  ? {
                      entries: [],
                      familiar_count: 0,
                      parent_known_count: 0,
                      app_independent_word_count: 0,
                    }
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
    sockets.push(socket);
    const storyId = new URL(socket.url()).searchParams.get("story_id")!;
    socket.send(
      JSON.stringify({
        type: "session_config",
        story_id: storyId,
        story_content: "Cat dog sun.",
        realtime_tutoring_enabled: false,
        resume_token: "tutor-playback-resume-fixture",
        checkpoint: checkpoint(storyId),
      }),
    );
    socket.onMessage((message) => {
      if (typeof message === "string")
        requests.push(JSON.parse(message) as Record<string, unknown>);
    });
  });
  await page.goto("/home");
  await page
    .locator("button.sq-story-card")
    .filter({ hasText: "Audio practice" })
    .click();
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  await page.evaluate(() => {
    const fixture = (
      window as typeof window & { playbackFixture: PlaybackFixture }
    ).playbackFixture;
    const generator = new AudioContext();
    fixture.generator = generator;
    navigator.mediaDevices.getUserMedia = async () => {
      const stream = generator.createMediaStreamDestination().stream;
      fixture.streams.push(stream);
      return stream;
    };
  });
});

test.afterEach(async ({ page }) => {
  await page.evaluate(async () => {
    const fixture = (
      window as typeof window & { playbackFixture: PlaybackFixture }
    ).playbackFixture;
    fixture.clips.forEach((clip) => clip.pause());
    fixture.streams.forEach((stream) =>
      stream.getTracks().forEach((track) => track.stop()),
    );
    await fixture.generator?.close();
  });
  expect(pageErrors).toEqual([]);
});

test("Stop Reading clears queued audio and ignores delayed autoplay until a fresh reading action", async ({
  page,
}, testInfo) => {
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  coach("First coaching clip");
  await expect
    .poll(() => playback(page))
    .toEqual({ created: 1, playing: [0], active: 1, liveTracks: 1 });
  coach("Queued coaching clip");
  await expect(
    page.getByText("Queued coaching clip", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Stop Reading", exact: true }).click();
  await expect
    .poll(() => playback(page))
    .toEqual({ created: 1, playing: [0], active: 0, liveTracks: 0 });
  coach("Delayed coaching after pause");
  // A subsequent accepted checkpoint is an ordered socket-delivery barrier.
  last(sockets).send(
    JSON.stringify({ type: "checkpoint", checkpoint: checkpoint("4321", 1) }),
  );
  await expect(
    page.getByRole("status").filter({ hasText: "Saved" }),
  ).toHaveText("Saved · 0 of 3 words moved through");
  await expect(
    page.getByText("Delayed coaching after pause", { exact: true }),
  ).toHaveCount(0);
  await page.screenshot({
    path: testInfo.outputPath("paused-delayed-coaching.png"),
  });
  expect(await playback(page)).toEqual({
    created: 1,
    playing: [0],
    active: 0,
    liveTracks: 0,
  });
  expect(last(requests.filter((row) => row.type === "tutor_playback"))).toEqual(
    { type: "tutor_playback", playing: false },
  );
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Stop Reading", exact: true }),
  ).toBeVisible();
  expect(await playback(page)).toEqual({
    created: 1,
    playing: [0],
    active: 0,
    liveTracks: 1,
  });
  coach("Fresh coaching after restart", 0.25);
  await expect.poll(async () => (await playback(page)).playing).toEqual([0, 1]);
  await expect.poll(async () => (await playback(page)).active).toBe(0);
  await expect
    .poll(() => last(requests.filter((row) => row.type === "tutor_playback")))
    .toEqual({ type: "tutor_playback", playing: false });
  await page.getByRole("button", { name: "Stop Reading", exact: true }).click();
});

test("a failed clip cannot make the remaining tutor clips overlap", async ({
  page,
}, testInfo) => {
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  coach("Coaching after a broken clip", 5, ["AAAA", tone(), tone()]);
  await expect
    .poll(async () => (await playback(page)).playing.length)
    .toBeGreaterThan(0);
  await page.screenshot({
    path: testInfo.outputPath("broken-clip-playback.png"),
  });
  expect(await playback(page)).toEqual({
    created: 2,
    playing: [1],
    active: 1,
    liveTracks: 1,
  });
  await page.getByRole("button", { name: "Stop Reading", exact: true }).click();
  await expect.poll(async () => (await playback(page)).active).toBe(0);
});

test("leaving and choosing another story releases all old audio and capture", async ({
  page,
}, testInfo) => {
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  coach("Coaching from the first story");
  await expect.poll(async () => (await playback(page)).playing).toEqual([0]);
  coach("Queued in the first story");
  await expect(
    page.getByText("Queued in the first story", { exact: true }),
  ).toBeVisible();
  await page.goBack();
  await expect(
    page.getByRole("heading", { name: "Welcome, Playback Test!" }),
  ).toBeVisible();
  expect(await playback(page)).toEqual({
    created: 1,
    playing: [0],
    active: 0,
    liveTracks: 0,
  });
  await page
    .locator("button.sq-story-card")
    .filter({ hasText: "Another practice" })
    .click();
  await expect(page).toHaveURL(/\/read\/9876$/);
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  await page.evaluate(() => {
    const clip = (
      window as typeof window & { playbackFixture: PlaybackFixture }
    ).playbackFixture.clips[0];
    clip.dispatchEvent(new Event("ended"));
    clip.dispatchEvent(new Event("error"));
  });
  await page.screenshot({ path: testInfo.outputPath("new-story-ready.png") });
  expect(await playback(page)).toEqual({
    created: 1,
    playing: [0],
    active: 0,
    liveTracks: 0,
  });
  await expect(
    page.getByText("Queued in the first story", { exact: true }),
  ).toHaveCount(0);
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  coach("New story coaching", 0.25);
  await expect.poll(async () => (await playback(page)).playing).toEqual([0, 1]);
  await expect.poll(async () => (await playback(page)).active).toBe(0);
  await page.getByRole("button", { name: "Stop Reading", exact: true }).click();
  expect((await playback(page)).liveTracks).toBe(0);
});

test("connection loss releases current and queued tutor clips and does not resume them on reconnect", async ({
  page,
}) => {
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  coach("Before connection loss");
  await expect.poll(async () => (await playback(page)).playing).toEqual([0]);
  coach("Queued before connection loss");
  await expect(
    page.getByText("Queued before connection loss", { exact: true }),
  ).toBeVisible();
  last(sockets).close({ code: 1012, reason: "Injected connection loss" });
  await expect.poll(() => sockets.length).toBe(2);
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  expect(await playback(page)).toEqual({
    created: 1,
    playing: [0],
    active: 0,
    liveTracks: 0,
  });
  await expect(
    page.getByText("Queued before connection loss", { exact: true }),
  ).toHaveCount(0);
});

test("Hear again replaces playback without overlap and remains available while reading is paused", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  coach("First explanation");
  await expect.poll(async () => (await playback(page)).playing).toEqual([0]);
  coach("Explanation to replay", 0.5);
  const replay = page
    .locator(".helper-card")
    .filter({ hasText: "Explanation to replay" })
    .getByRole("button", { name: "Hear again", exact: true });
  await replay.click();
  await expect.poll(async () => (await playback(page)).playing).toEqual([0, 1]);
  expect((await playback(page)).active).toBeLessThanOrEqual(1);
  await expect.poll(async () => (await playback(page)).active).toBe(0);
  expect((await playback(page)).created).toBe(2);
  await page.getByRole("button", { name: "Stop Reading", exact: true }).click();
  await replay.click();
  await expect
    .poll(async () => (await playback(page)).playing)
    .toEqual([0, 1, 2]);
  await expect.poll(async () => (await playback(page)).active).toBe(0);
  expect((await playback(page)).liveTracks).toBe(0);
  await expect
    .poll(() => last(requests.filter((row) => row.type === "tutor_playback")))
    .toEqual({ type: "tutor_playback", playing: false });
  await page.screenshot({
    path: testInfo.outputPath("paused-replay-mobile.png"),
  });
});

test("a word-correct interruption also tells the server tutor playback has ended", async ({
  page,
}) => {
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  coach("Coaching interrupted by correct progress");
  await expect.poll(async () => (await playback(page)).playing).toEqual([0]);
  last(sockets).send(
    JSON.stringify({
      type: "transcription",
      word: "Cat",
      expected: "Cat",
      correct: true,
      similarity: 1,
      currentIndex: 1,
      complete: false,
      celebrate: false,
      checkpoint: { ...checkpoint("4321", 1), current_index: 1 },
    }),
  );
  await expect(page.locator(".story-text .highlight")).toHaveText("dog ");
  await expect
    .poll(() => playback(page))
    .toEqual({ created: 1, playing: [0], active: 0, liveTracks: 1 });
  await expect
    .poll(() => last(requests.filter((row) => row.type === "tutor_playback")))
    .toEqual({ type: "tutor_playback", playing: false });
  await page.getByRole("button", { name: "Stop Reading", exact: true }).click();
});
