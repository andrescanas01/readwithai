import { expect, test, type Page } from "playwright/test";
import type { ReadingSummary } from "../../src/features/reading/contracts";
import type { WordLibrary } from "../../src/features/reading/wordLibrary";
import type { GeneratedStory } from "../../src/api/client";

const api = "http://127.0.0.1:8001";

async function reader(page: Page) {
  const username = `journey-${crypto.randomUUID().slice(0, 8)}`;
  const registered = await page.request.post(`${api}/auth/register`, {
    data: {
      username,
      password: "isolated-test-password",
    },
  });
  expect(registered.ok()).toBe(true);
  const { token } = (await registered.json()) as { token: string };
  const headers = { Authorization: `Bearer ${token}` };
  expect(
    (
      await page.request.post(`${api}/users/me/onboarding/complete`, {
        headers,
      })
    ).ok(),
  ).toBe(true);
  const seeded = await page.request.post(`${api}/__fixture__/story`, {
    headers,
  });
  expect(seeded.ok()).toBe(true);
  const { story_id } = (await seeded.json()) as { story_id: number };
  await page.addInitScript(
    (authToken) => localStorage.setItem("auth_token", authToken),
    token,
  );
  await page.goto(`/read/${story_id}`, { waitUntil: "domcontentloaded" });
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  return { headers, token, storyId: story_id, username };
}

async function capture(page: Page) {
  // A real MediaStream/AudioContext, with silent fixture input instead of a person's voice.
  await page.evaluate(() => {
    const scope = window as typeof window & {
      fixtureStream?: MediaStream;
      fixtureAudio?: AudioContext;
    };
    scope.fixtureAudio = new AudioContext();
    scope.fixtureStream =
      scope.fixtureAudio.createMediaStreamDestination().stream;
    navigator.mediaDevices.getUserMedia = async () => scope.fixtureStream!;
  });
  await page
    .getByRole("button", { name: "Start Reading", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Stop Reading", exact: true }),
  ).toBeVisible();
}

async function summary(
  page: Page,
  headers: Record<string, string>,
): Promise<ReadingSummary> {
  const response = await page.request.get(`${api}/users/me/reading-progress`, {
    headers,
  });
  expect(response.ok()).toBe(true);
  return response.json() as Promise<ReadingSummary>;
}

test.afterEach(async ({ request }) => {
  const response = await request.get(`${api}/__fixture__/model-calls`);
  expect(await response.json()).toEqual({ calls: [] });
});

for (const dropAcknowledgment of [false, true]) {
  test(`an actual backend worker restart restores durable reading ${dropAcknowledgment ? "when the latest acknowledgment is lost" : "after an acknowledged save"}`, async ({
    page,
  }) => {
    let committed: () => void = () => undefined;
    const committedStep = new Promise<void>((resolve) => {
      committed = resolve;
    });
    if (dropAcknowledgment) {
      await page.routeWebSocket(/\/ws\/session/, (socket) => {
        const server = socket.connectToServer();
        server.onMessage((message) => {
          const event = JSON.parse(message.toString()) as {
            type: string;
            currentIndex?: number;
          };
          if (event.type === "manual_progress" && event.currentIndex === 1) {
            committed();
            return;
          }
          socket.send(message);
        });
      });
    }
    const { headers } = await reader(page);
    await capture(page);
    await page.locator(".story-text").press("ArrowRight");
    if (dropAcknowledgment) await committedStep;
    else
      await expect(
        page.getByText("Saved · 1 of 3 words moved through"),
      ).toBeVisible();
    expect((await summary(page, headers)).outcomes).toEqual({ manual: 1 });
    const response = await page.request.post(`${api}/__fixture__/restart`, {
      headers,
    });
    expect(response.ok()).toBe(true);
    const { pid } = (await response.json()) as { pid: number };
    await expect
      .poll(
        async () => {
          try {
            const worker = await page.request.get(`${api}/__fixture__/worker`, {
              timeout: 1000,
            });
            return (
              worker.ok() &&
              ((await worker.json()) as { pid: number }).pid !== pid
            );
          } catch {
            return false;
          }
        },
        { timeout: 15000 },
      )
      .toBe(true);
    const ready = page.getByRole("button", {
      name: "Start Reading",
      exact: true,
    });
    await expect(ready).toBeEnabled({ timeout: 10000 });
    await expect(page.locator(".story-text .highlight")).toHaveText("dog ");
    await expect(
      page.getByText("Saved · 1 of 3 words moved through"),
    ).toBeVisible();
    expect((await summary(page, headers)).outcomes).toEqual({ manual: 1 });
    expect(
      await page.evaluate(() =>
        (
          window as typeof window & { fixtureStream?: MediaStream }
        ).fixtureStream
          ?.getTracks()
          .map((track) => track.readyState),
      ),
    ).toEqual(["ended"]);
  });
}

test("a new family skips all setup, chooses a topic, and starts with no imported words or invented results", async ({
  page,
}, testInfo) => {
  const registered = await page.request.post(`${api}/auth/register`, {
    data: {
      username: `new-${crypto.randomUUID().slice(0, 8)}`,
      password: "isolated-test-password",
    },
  });
  expect(registered.ok()).toBe(true);
  const { token } = (await registered.json()) as { token: string };
  const headers = { Authorization: `Bearer ${token}` };
  await page.addInitScript(
    (authToken) => localStorage.setItem("auth_token", authToken),
    token,
  );
  await page.setViewportSize({ width: 320, height: 812 });
  await page.goto("/home", { waitUntil: "domcontentloaded" });
  await expect(
    page.getByRole("heading", { name: "A comfortable place to start" }),
  ).toBeVisible();
  await page.screenshot({
    path: testInfo.outputPath("optional-setup-320.png"),
    fullPage: true,
    animations: "disabled",
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.getByRole("button", { name: "Skip setup for now" }).click();
  await expect(page).toHaveURL(/\/home$/);
  expect(await summary(page, headers)).toEqual({
    stories: [],
    completed_attempts: 0,
    outcomes: {},
  });
  expect(
    (
      await (
        await page.request.get(`${api}/users/me/reading-preferences`, {
          headers,
        })
      ).json()
    ).preferences.configured,
  ).toBe(false);
  await page.goto("/stories/new", { waitUntil: "domcontentloaded" });
  await page
    .getByLabel("Practice focus (you can change this anytime)")
    .selectOption("short_vowels");
  await page.getByRole("radio", { name: "Outdoors", exact: true }).check();
  await page
    .getByRole("button", { name: "Start short practice", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  await expect(page.locator(".story-text")).toContainText(
    "The bug is on a log.",
  );
  await capture(page);
  await expect(page.locator(".story-text .highlight")).toHaveText("The ");
  await page.getByRole("button", { name: "Stop Reading", exact: true }).click();
  expect(
    await page.evaluate(() =>
      (window as typeof window & { fixtureStream?: MediaStream }).fixtureStream
        ?.getTracks()
        .map((track) => track.readyState),
    ),
  ).toEqual(["ended"]);
  expect((await summary(page, headers)).stories[0].started).toBe(true);
  expect(
    (
      await (
        await page.request.get(`${api}/users/me/known-words`, { headers })
      ).json()
    ).words,
  ).toEqual([]);
  expect((await summary(page, headers)).outcomes).toEqual({});
  await page.goto("/settings", { waitUntil: "domcontentloaded" });
  await expect(
    page.getByLabel("Practice focus (you can change this anytime)"),
  ).toHaveValue("short_vowels");
  await expect(
    page.getByRole("radio", { name: "Outdoors", exact: true }),
  ).toBeChecked();
});

test("denied check-in is skippable and leaving settings stops capture without an assessment result", async ({
  page,
}) => {
  const { headers } = await reader(page);
  await page.goto("/settings", { waitUntil: "domcontentloaded" });
  await page.evaluate(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      throw new DOMException("Fixture denied", "NotAllowedError");
    };
  });
  await page
    .getByRole("button", { name: "Check microphone", exact: true })
    .click();
  await expect(page.getByRole("alert")).toContainText(/permission|allow/i);
  await page.getByLabel("Reading feels like…").selectOption("words");
  await page.getByRole("button", { name: "Save reading settings" }).click();
  await expect(
    page.getByText("Your reading settings are saved."),
  ).toBeVisible();
  await page.evaluate(() => {
    const scope = window as typeof window & {
      fixtureStream?: MediaStream;
      fixtureAudio?: AudioContext;
    };
    scope.fixtureAudio = new AudioContext();
    scope.fixtureStream =
      scope.fixtureAudio.createMediaStreamDestination().stream;
    navigator.mediaDevices.getUserMedia = async () => scope.fixtureStream!;
  });
  await page
    .getByRole("button", { name: "Check microphone", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Stop microphone check" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Back to home", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Reading summary", exact: true }),
  ).toBeVisible();
  expect(
    await page.evaluate(() =>
      (window as typeof window & { fixtureStream?: MediaStream }).fixtureStream
        ?.getTracks()
        .map((track) => track.readyState),
    ),
  ).toEqual(["ended"]);
  expect((await summary(page, headers)).outcomes).toEqual({});
  await page.goto("/settings", { waitUntil: "domcontentloaded" });
  await expect(page.getByLabel("Reading feels like…")).toHaveValue("words");
});

test("leaving while a starter is saved never redirects a parent back into that story", async ({
  page,
}) => {
  await reader(page);
  await page.goto("/stories/new", { waitUntil: "domcontentloaded" });
  let release: () => void = () => undefined;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  let saved: () => void = () => undefined;
  const savedResponse = new Promise<void>((resolve) => {
    saved = resolve;
  });
  await page.route(`${api}/users/me/stories/starter`, async (route) => {
    const response = await route.fetch();
    saved();
    await gate;
    await route.fulfill({ response });
  });
  await page
    .getByRole("button", { name: "Start short practice", exact: true })
    .click();
  await savedResponse;
  await page.getByRole("link", { name: "Back to home", exact: true }).click();
  await expect(page).toHaveURL(/\/home$/);
  release();
  await expect(page.locator(".sq-story-card")).toHaveCount(2);
  await expect(page).toHaveURL(/\/home$/);
});

test("real reading saves, reloads, completes once, and rereads without inventing word mastery", async ({
  page,
}, testInfo) => {
  const { headers, storyId } = await reader(page);
  expect((await summary(page, headers)).outcomes).toEqual({});
  await capture(page);
  await page.locator(".story-text").press("ArrowRight");
  await expect(
    page.getByText("Saved · 1 of 3 words moved through"),
  ).toBeVisible();
  expect((await summary(page, headers)).outcomes).toEqual({ manual: 1 });
  await page.reload();
  await expect(page.locator(".story-text .highlight")).toHaveText("dog ");
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  await capture(page);
  for (const index of [2, 3]) {
    await page.locator(".story-text").press("ArrowRight");
    await expect(
      page.getByText(`Saved · ${index} of 3 words moved through`),
    ).toBeVisible();
  }
  await expect(
    page.getByRole("button", { name: "Read again", exact: true }),
  ).toBeEnabled();
  expect(
    await page.evaluate(() =>
      (window as typeof window & { fixtureStream?: MediaStream }).fixtureStream
        ?.getTracks()
        .map((track) => track.readyState),
    ),
  ).toEqual(["ended"]);
  const completed = await summary(page, headers);
  expect(completed.completed_attempts).toBe(1);
  expect(completed.outcomes).toEqual({ manual: 3 });
  expect(
    (
      await (
        await page.request.get(`${api}/users/me/known-words`, { headers })
      ).json()
    ).words,
  ).toEqual([]);
  expect(
    (
      await (
        await page.request.get(`${api}/users/me/stories/${storyId}`, {
          headers,
        })
      ).json()
    ).completed,
  ).toBe(true);
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Read again", exact: true }),
  ).toBeEnabled();
  await expect(page.getByText("Congratulations! Story Complete!")).toHaveCount(
    0,
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({
    path: testInfo.outputPath("saved-completion.png"),
    animations: "disabled",
  });
  await page.getByRole("button", { name: "Read again", exact: true }).click();
  await expect(page.locator(".story-text .highlight")).toHaveText("Cat ");
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  expect((await summary(page, headers)).completed_attempts).toBe(1);
  const fresh = await (
    await page.request.get(`${api}/users/me/reading-progress/${storyId}`, {
      headers,
    })
  ).json();
  expect(fresh.checkpoint.attempt_id).not.toBe(completed.stories[0].attempt_id);
});

test("a failed database save pauses the screen and retries the last durable word", async ({
  page,
}) => {
  const { headers } = await reader(page);
  await capture(page);
  expect(
    (await page.request.post(`${api}/__fixture__/fail-save`, { headers })).ok(),
  ).toBe(true);
  await page.locator(".story-text").press("ArrowRight");
  await expect(page.getByText("Latest step not confirmed saved")).toBeVisible();
  await expect(
    page.getByText(/couldn't save the latest reading step/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeDisabled();
  expect((await summary(page, headers)).outcomes).toEqual({});
  expect(
    (
      await page.request.delete(`${api}/__fixture__/fail-save`, { headers })
    ).ok(),
  ).toBe(true);
  await page.getByRole("button", { name: "Retry connection" }).click();
  await expect(page.locator(".story-text .highlight")).toHaveText("Cat ");
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  await expect(
    page.getByText("Saved · 0 of 3 words moved through"),
  ).toBeVisible();
});

test("another tab cannot silently replace reading and explicit takeover keeps the same place", async ({
  page,
  browser,
}) => {
  const { token, storyId } = await reader(page);
  await capture(page);
  await page.locator(".story-text").press("ArrowRight");
  await expect(page.locator(".story-text .highlight")).toHaveText("dog ");
  await page.getByRole("button", { name: "Stop Reading", exact: true }).click();
  const otherContext = await browser.newContext();
  try {
    await otherContext.addInitScript(
      (authToken) => localStorage.setItem("auth_token", authToken),
      token,
    );
    const other = await otherContext.newPage();
    await other.goto(`http://127.0.0.1:5174/read/${storyId}`);
    await expect(
      other.getByRole("button", { name: "Continue here" }),
    ).toBeVisible();
    await expect(
      other.getByRole("button", { name: "Start Reading", exact: true }),
    ).toBeDisabled();
    await other.getByRole("button", { name: "Continue here" }).click();
    await expect(other.locator(".story-text .highlight")).toHaveText("dog ");
    await expect(
      other.getByRole("button", { name: "Start Reading", exact: true }),
    ).toBeEnabled();
    await expect(
      page.getByRole("button", { name: "Continue here" }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Start Reading", exact: true }),
    ).toBeDisabled();
  } finally {
    await otherContext.close();
  }
});

test("school word reports persist, can be corrected, and add no app reading activity", async ({
  page,
}, testInfo) => {
  const { headers } = await reader(page);
  await page.goto("/words");
  await expect(
    page.getByRole("heading", { name: "Word Library", exact: true }),
  ).toBeVisible();
  await page.getByLabel("Date learned (optional)").fill("2026-09-01");
  await page
    .getByRole("textbox", { name: "Words to add" })
    .fill("school, dinosaur");
  await page.getByRole("button", { name: "Add words", exact: true }).click();
  const dinosaur = page.getByRole("article", { name: "Word record: dinosaur" });
  await expect(dinosaur).toContainText("Known · school · Learned 2026-09-01");
  await expect(dinosaur).toContainText("No app reading observations yet.");
  expect((await summary(page, headers)).outcomes).toEqual({});
  await page.reload();
  await expect(
    page.getByText("2 familiar words · 2 reported known by you"),
  ).toBeVisible();
  await dinosaur.getByText("Edit report for dinosaur").click();
  await dinosaur
    .getByRole("combobox", { name: "Status", exact: true })
    .selectOption("learning");
  await dinosaur.getByLabel("Learned where?").selectOption("home");
  await dinosaur
    .getByRole("button", { name: "Save report", exact: true })
    .click();
  await expect(dinosaur).toContainText("Currently learning · home");
  await expect(
    page.getByText("1 familiar word · 1 reported known by you"),
  ).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page
    .getByRole("heading", { name: "Word Library", exact: true })
    .scrollIntoViewIfNeeded();
  await page.screenshot({
    path: testInfo.outputPath("outside-learning-library.png"),
    fullPage: true,
    animations: "disabled",
  });
  expect((await summary(page, headers)).completed_attempts).toBe(0);
  await dinosaur
    .getByRole("button", { name: "Remove parent report for dinosaur" })
    .click();
  await expect(dinosaur).toHaveCount(0);
  await expect(
    page.getByRole("article", { name: "Word record: school" }),
  ).toContainText("Known · school");
});

test("twenty school words survive a process restart and change the next plan without invented achievements", async ({
  page,
}, testInfo) => {
  const words = [
    "school",
    "dinosaur",
    "cat",
    "sat",
    "sun",
    "moon",
    "book",
    "read",
    "red",
    "blue",
    "hat",
    "sit",
    "run",
    "up",
    "down",
    "play",
    "we",
    "see",
    "and",
    "the",
  ];
  const registered = await page.request.post(`${api}/auth/register`, {
    data: {
      username: `school-sync-${crypto.randomUUID().slice(0, 8)}`,
      password: "isolated-test-password",
    },
  });
  expect(registered.ok()).toBe(true);
  const { token } = (await registered.json()) as { token: string };
  const headers = { Authorization: `Bearer ${token}` };
  expect(
    (
      await page.request.post(`${api}/users/me/onboarding/complete`, {
        headers,
      })
    ).ok(),
  ).toBe(true);
  await page.addInitScript(
    (authToken) => localStorage.setItem("auth_token", authToken),
    token,
  );
  await page.goto("/home", { waitUntil: "domcontentloaded" });
  const familiar = page
    .getByRole("complementary", { name: "Familiar words" })
    .locator("strong");
  const finished = page
    .getByRole("group", { name: "Finished readings" })
    .locator("strong");
  await expect(familiar).toHaveText("0");
  await expect(finished).toHaveText("0");
  await expect(page.getByText(/No saved stories yet/)).toBeVisible();
  await expect(page.locator(".sq-story-card")).toHaveCount(0);
  const empty = { stories: [], completed_attempts: 0, outcomes: {} };
  expect(await summary(page, headers)).toEqual(empty);
  await page
    .getByRole("navigation", { name: "Primary navigation" })
    .getByRole("button", { name: "Word Library", exact: true })
    .click();
  await expect(
    page.getByRole("combobox", { name: "These words are", exact: true }),
  ).toHaveValue("known");
  await expect(
    page.getByRole("combobox", { name: "Learned where?", exact: true }),
  ).toHaveValue("school");
  await page
    .getByLabel("Date learned (optional)", { exact: true })
    .fill("2026-09-01");
  await page
    .getByRole("textbox", { name: "Words to add", exact: true })
    .fill(words.join(", "));
  await page.getByRole("button", { name: "Add words", exact: true }).click();
  await expect(
    page.getByText("20 familiar words · 20 reported known by you"),
  ).toBeVisible();

  const libraryResponse = await page.request.get(
    `${api}/users/me/word-library`,
    { headers },
  );
  expect(libraryResponse.ok()).toBe(true);
  const before = (await libraryResponse.json()) as WordLibrary;
  expect(before.entries.map((entry) => entry.word)).toEqual([...words].sort());
  expect(before.familiar_count).toBe(20);
  expect(before.parent_known_count).toBe(20);
  expect(before.app_independent_word_count).toBe(0);
  for (const entry of before.entries) {
    expect(entry.parent_report).toMatchObject({
      status: "known",
      context: "school",
      learned_on: "2026-09-01",
      entry_method: "dashboard_manual",
    });
    expect(entry.app_observations).toEqual({});
    expect(entry.last_observed_at).toBeNull();
  }
  expect(await summary(page, headers)).toEqual(empty);

  const restarted = await page.request.post(`${api}/__fixture__/restart`, {
    headers,
  });
  expect(restarted.ok()).toBe(true);
  const { pid } = (await restarted.json()) as { pid: number };
  await expect
    .poll(
      async () => {
        try {
          const worker = await page.request.get(`${api}/__fixture__/worker`, {
            timeout: 1000,
          });
          return (
            worker.ok() &&
            ((await worker.json()) as { pid: number }).pid !== pid
          );
        } catch {
          return false;
        }
      },
      { timeout: 15_000 },
    )
    .toBe(true);

  const after = await page.request.get(`${api}/users/me/word-library`, {
    headers,
  });
  expect(after.ok()).toBe(true);
  expect(await after.json()).toEqual(before);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expect(
    page.getByRole("article", { name: /^Word record: / }),
  ).toHaveCount(20);
  const dinosaur = page.getByRole("article", {
    name: "Word record: dinosaur",
    exact: true,
  });
  await expect(dinosaur).toContainText("Known · school · Learned 2026-09-01");
  await expect(dinosaur).toContainText("No app reading observations yet.");
  await dinosaur.scrollIntoViewIfNeeded();
  await page.screenshot({
    path: testInfo.outputPath("school-word-after-restart-390.png"),
    animations: "disabled",
  });

  await page.goto("/home", { waitUntil: "domcontentloaded" });
  await expect(familiar).toHaveText("20");
  await expect(finished).toHaveText("0");
  await expect(page.locator(".sq-story-card")).toHaveCount(0);
  await expect(page.locator("#reading-progress")).toContainText(
    "0 word readings without help",
  );
  await expect(page.getByText("Reading Points", { exact: true })).toHaveCount(
    0,
  );
  expect(await summary(page, headers)).toEqual(empty);
  const practice = await page.request.get(`${api}/users/me/practice`, {
    headers,
  });
  expect(practice.ok()).toBe(true);
  expect(((await practice.json()) as { items: unknown[] }).items).toEqual([]);
  await page.screenshot({
    path: testInfo.outputPath("import-only-home-390.png"),
    fullPage: true,
    animations: "disabled",
  });

  await page.goto("/stories/new", { waitUntil: "domcontentloaded" });
  await expect(
    page.getByLabel("Practice focus (you can change this anytime)"),
  ).toHaveValue("short_a");
  await expect(
    page.getByRole("radio", { name: "Animal friends", exact: true }),
  ).toBeChecked();
  const createdResponse = page.waitForResponse(
    (response) =>
      response.url() === `${api}/users/me/stories/starter` &&
      response.request().method() === "POST",
  );
  await page
    .getByRole("button", { name: "Start short practice", exact: true })
    .click();
  const created = await createdResponse;
  expect(created.ok()).toBe(true);
  const story = (await created.json()) as GeneratedStory;
  expect(story.learning_plan?.plan.familiar_words).toEqual([...words].sort());
  expect(story.learning_plan?.plan.skill_id).toBe("short_a");
  expect(story.learning_plan?.plan.target_words).toEqual(["cat", "sat", "mat"]);
  expect(story.new_words).toEqual(["mat"]);
  expect(story.learning_plan?.content_source).toBe("starter");
  expect(story.learning_plan?.plan.version).toBe("starter-practice-v1.1-draft");
  const saved = await page.request.get(
    `${api}/users/me/stories/${story.story_id}`,
    { headers },
  );
  expect(saved.ok()).toBe(true);
  expect(((await saved.json()) as GeneratedStory).learning_plan).toEqual(
    story.learning_plan,
  );
  await expect(page.locator(".story-text")).toHaveText(story.content + " ");
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  expect((await summary(page, headers)).outcomes).toEqual({});
  expect((await summary(page, headers)).completed_attempts).toBe(0);
});

test("a canceled photo review adds nothing and confirmed overlaps are counted once", async ({
  page,
}) => {
  const { headers } = await reader(page);
  await page.request.post(`${api}/users/me/known-words`, {
    headers,
    data: { words: ["school"], learning_context: "school" },
  });
  await page.goto("/words");
  await page.route(`${api}/users/me/known-words/scan`, (route) =>
    route.fulfill({
      json: { words: ["school", "sun"], raw_count: 2, truncated: false },
    }),
  );
  const fixtureImage = {
    name: "fixture.png",
    mimeType: "image/png",
    buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jp9kAAAAASUVORK5CYII=",
      "base64",
    ),
  };
  await page.getByLabel("Choose image").setInputFiles(fixtureImage);
  await page.getByRole("button", { name: "Process image" }).click();
  await expect(
    page.getByRole("button", { name: "Save these 2 words" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Discard", exact: true }).click();
  expect(
    (
      await (
        await page.request.get(`${api}/users/me/word-library`, { headers })
      ).json()
    ).familiar_count,
  ).toBe(1);
  await page.getByLabel("Choose image").setInputFiles(fixtureImage);
  await page.getByRole("button", { name: "Process image" }).click();
  await page.getByRole("button", { name: "Save these 2 words" }).click();
  await expect(
    page.getByText("2 familiar words · 2 reported known by you"),
  ).toBeVisible();
  await expect(
    page.getByRole("article", { name: "Word record: sun" }),
  ).toContainText("reviewed photo scan");
  expect((await summary(page, headers)).outcomes).toEqual({});
});

test("home shows only real activity, offers resume, and signs out only from the account menu", async ({
  page,
}, testInfo) => {
  const { headers, username } = await reader(page);
  const words = [
    "school",
    "cat",
    "dog",
    "sun",
    "moon",
    "book",
    "read",
    "red",
    "blue",
    "hat",
    "mat",
    "sit",
    "run",
    "up",
    "down",
    "play",
    "we",
    "see",
    "and",
    "the",
  ];
  await page.request.post(`${api}/users/me/known-words`, {
    headers,
    data: { words, learning_context: "school" },
  });
  await page.goto("/home", { waitUntil: "domcontentloaded" });
  const familiar = page.getByRole("complementary", { name: "Familiar words" });
  await expect(familiar.locator("strong")).toHaveText("20");
  await expect(
    page.getByRole("group", { name: "Finished readings" }).locator("strong"),
  ).toHaveText("0");
  await expect(page.locator(".sq-story-card")).toHaveCount(1);
  await expect(page.getByText("Reading Points", { exact: true })).toHaveCount(
    0,
  );
  await expect(page.getByText(/chapters/)).toHaveCount(0);
  await expect(page.locator("#reading-progress")).toContainText(
    "0 word readings without help",
  );
  const logo = await page
    .getByRole("img", { name: "StoryQuest AI Reading Tutor" })
    .boundingBox();
  const nav = await page
    .getByRole("navigation", { name: "Primary navigation" })
    .boundingBox();
  expect(nav!.y).toBeGreaterThanOrEqual(logo!.y + logo!.height);
  await page.screenshot({
    path: testInfo.outputPath("honest-home.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.locator(".sq-story-card").click();
  await capture(page);
  await page.locator(".story-text").press("ArrowRight");
  await expect(page.locator(".story-text .highlight")).toHaveText("dog ");
  await page.getByRole("button", { name: "Stop Reading", exact: true }).click();
  await page.getByRole("link", { name: "Back to home" }).click();
  await expect(
    page.getByRole("button", { name: "Continue reading", exact: true }),
  ).toBeVisible();
  await expect(page.locator("#reading-progress")).toContainText(
    "1 manually moved past",
  );
  await page
    .getByLabel(
      `Account for ${username.charAt(0).toUpperCase() + username.slice(1)}`,
    )
    .click();
  await expect(page).toHaveURL(/\/home$/);
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome Back!" }),
  ).toBeVisible();
  await page.getByLabel("Username", { exact: true }).fill(username);
  await page
    .getByLabel("Password", { exact: true })
    .fill("isolated-test-password");
  await page.getByRole("button", { name: "Sign In", exact: true }).click();
  await page
    .getByRole("button", { name: "Continue reading", exact: true })
    .click();
  await expect(page.locator(".story-text .highlight")).toHaveText("dog ");
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
});

test("dashboard failures show unavailable data, not fictional counts or sample history", async ({
  page,
}) => {
  await reader(page);
  await page.route(`${api}/users/me/word-library`, (route) =>
    route.fulfill({ status: 503, json: { detail: "Fixture unavailable" } }),
  );
  await page.route(`${api}/users/me/reading-progress`, (route) =>
    route.fulfill({ status: 503, json: { detail: "Fixture unavailable" } }),
  );
  await page.route(`${api}/users/me/stories`, (route) =>
    route.fulfill({ status: 503, json: { detail: "Fixture unavailable" } }),
  );
  await page.goto("/home", { waitUntil: "domcontentloaded" });
  await expect(page.getByRole("alert")).toContainText(
    "Your stories couldn't load",
  );
  await expect(
    page.getByRole("button", { name: "Retry dashboard" }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("complementary", { name: "Familiar words" })
      .locator("strong"),
  ).toHaveText("—");
  await expect(
    page.getByRole("group", { name: "Finished readings" }).locator("strong"),
  ).toHaveText("—");
  await expect(page.locator(".sq-story-card")).toHaveCount(0);
  await expect(page.getByText(/No saved stories yet/)).toHaveCount(0);
  await page.unroute(`${api}/users/me/word-library`);
  await page.unroute(`${api}/users/me/reading-progress`);
  await page.unroute(`${api}/users/me/stories`);
  await page.getByRole("button", { name: "Retry dashboard" }).click();
  await expect(page.locator(".sq-story-card")).toHaveCount(1);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("switching accounts isolates school reports and private stories, then restores the original saved word", async ({
  page,
}, testInfo) => {
  const accounts: { username: string; headers: Record<string, string> }[] = [];
  for (const [label, words] of [
    ["a", ["dinosaur"]],
    ["b", ["sun", "moon"]],
  ] as const) {
    const username = `account-${label}-${crypto.randomUUID().slice(0, 8)}`;
    const registered = await page.request.post(`${api}/auth/register`, {
      data: { username, password: "isolated-test-password" },
    });
    expect(registered.ok()).toBe(true);
    const { token } = (await registered.json()) as { token: string };
    const headers = { Authorization: `Bearer ${token}` };
    expect(
      (
        await page.request.post(`${api}/users/me/onboarding/complete`, {
          headers,
        })
      ).ok(),
    ).toBe(true);
    expect(
      (
        await page.request.post(`${api}/users/me/known-words`, {
          headers,
          data: { words, learning_context: "school" },
        })
      ).ok(),
    ).toBe(true);
    accounts.push({ username, headers });
  }
  const [first, second] = accounts;
  const seeded = await page.request.post(`${api}/__fixture__/story`, {
    headers: first.headers,
  });
  expect(seeded.ok()).toBe(true);
  const { story_id: storyId } = (await seeded.json()) as { story_id: number };
  async function signIn(username: string) {
    await expect(
      page.getByRole("heading", { name: "Welcome Back!", exact: true }),
    ).toBeVisible();
    await page.getByLabel("Username", { exact: true }).fill(username);
    await page
      .getByLabel("Password", { exact: true })
      .fill("isolated-test-password");
    await page.getByRole("button", { name: "Sign In", exact: true }).click();
    await expect(page).toHaveURL(/\/home$/);
  }
  async function signOut(username: string) {
    await page
      .getByLabel(
        `Account for ${username.charAt(0).toUpperCase() + username.slice(1)}`,
      )
      .click();
    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await expect(
      page.getByRole("heading", { name: "Welcome Back!", exact: true }),
    ).toBeVisible();
  }

  await page.goto("/login", { waitUntil: "domcontentloaded" });
  await signIn(first.username);
  await page.locator(".sq-story-card").click();
  await capture(page);
  await page.locator(".story-text").press("ArrowRight");
  await expect(
    page.getByText("Saved · 1 of 3 words moved through", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Stop Reading", exact: true }).click();
  const firstBefore = await summary(page, first.headers);
  expect(firstBefore.outcomes).toEqual({ manual: 1 });
  const checkpoint = firstBefore.stories.find(
    (story) => story.story_id === String(storyId),
  );
  expect(checkpoint?.current_index).toBe(1);
  await page.getByRole("link", { name: "Back to home", exact: true }).click();
  await signOut(first.username);
  await signIn(second.username);
  await expect(
    page
      .getByRole("complementary", { name: "Familiar words" })
      .locator("strong"),
  ).toHaveText("2");
  await expect(page.locator(".sq-story-card")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Continue reading", exact: true }),
  ).toHaveCount(0);
  await expect(page.locator("#reading-progress")).toContainText(
    "0 manually moved past",
  );
  await page
    .getByRole("navigation", { name: "Primary navigation" })
    .getByRole("button", { name: "Word Library", exact: true })
    .click();
  await expect(
    page.getByRole("article", { name: "Word record: dinosaur", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("article", { name: /^Word record: / }),
  ).toHaveCount(2);
  const forbidden = await page.request.get(
    `${api}/users/me/stories/${storyId}`,
    { headers: second.headers },
  );
  expect(forbidden.status()).toBe(404);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/read/${storyId}`, { waitUntil: "domcontentloaded" });
  await expect(page.getByRole("alert")).toContainText(
    "We couldn't load this story",
  );
  await expect(page.locator(".story-text")).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "No story to read yet", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".status-indicator .label")).toHaveText(
    "Story unavailable",
  );
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeDisabled();
  expect(await summary(page, second.headers)).toEqual({
    stories: [],
    completed_attempts: 0,
    outcomes: {},
  });
  await page.screenshot({
    path: testInfo.outputPath("other-account-story-unavailable-390.png"),
    animations: "disabled",
  });
  await page.getByRole("link", { name: "Back to home", exact: true }).click();
  await signOut(second.username);
  await signIn(first.username);
  await expect(
    page
      .getByRole("complementary", { name: "Familiar words" })
      .locator("strong"),
  ).toHaveText("1");
  await page
    .getByRole("button", { name: "Continue reading", exact: true })
    .click();
  await expect(page.locator(".story-text .highlight")).toHaveText("dog ");
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  const firstAfter = await summary(page, first.headers);
  const restored = firstAfter.stories.find(
    (story) => story.story_id === String(storyId),
  );
  expect(restored?.attempt_id).toBe(checkpoint?.attempt_id);
  expect(restored?.sequence).toBe(checkpoint?.sequence);
  expect(restored?.current_index).toBe(1);
  expect(firstAfter.outcomes).toEqual({ manual: 1 });
  expect(firstAfter.completed_attempts).toBe(0);
  await page.reload();
  await expect(page.locator(".story-text .highlight")).toHaveText("dog ");
  await expect(
    page.getByText("Saved · 1 of 3 words moved through", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  const reloaded = await summary(page, first.headers);
  expect(
    reloaded.stories.find((story) => story.story_id === String(storyId))
      ?.attempt_id,
  ).toBe(checkpoint?.attempt_id);
  expect(reloaded.outcomes).toEqual({ manual: 1 });
});

test("optional practice and parent discussion preserve manual evidence and outside-learning knowledge across reload", async ({
  page,
}, testInfo) => {
  const { headers } = await reader(page);
  await page.request.post(`${api}/users/me/known-words`, {
    headers,
    data: { words: ["cat"], learning_context: "school" },
  });
  await capture(page);
  for (const index of [1, 2, 3]) {
    await page.locator(".story-text").press("ArrowRight");
    await expect(
      page.getByText(`Saved · ${index} of 3 words moved through`),
    ).toBeVisible();
  }
  await page
    .getByText("Parent notes & next steps", {
      exact: true,
    })
    .click();
  const parentSummary = page.locator(".parent-reading-summary");
  await expect(parentSummary.locator(".parent-observation-counts > div").filter({ hasText: "Moved past manually" }).locator("dd")).toHaveText("3");
  await parentSummary
    .getByRole("button", { name: "Explained with support", exact: true })
    .click();
  await expect(
    parentSummary.getByText(
      "Parent observation saved separately from reading results.",
    ),
  ).toBeVisible();
  const beforePractice = await summary(page, headers);
  expect(beforePractice.outcomes).toEqual({ manual: 3 });
  await page.reload();
  await page
    .getByText("Parent notes & next steps", {
      exact: true,
    })
    .click();
  await expect(
    parentSummary.getByRole("button", {
      name: "Explained with support",
      exact: true,
    }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.setViewportSize({ width: 390, height: 844 });
  await parentSummary.scrollIntoViewIfNeeded();
  await page.screenshot({
    path: testInfo.outputPath("parent-discussion-390.png"),
    animations: "disabled",
  });
  await page
    .getByRole("link", { name: "Optional word practice", exact: true })
    .click();
  await expect(
    page.getByText("Still known from your school report.", { exact: false }),
  ).toBeVisible();
  await page
    .getByRole("checkbox", { name: "cat · Try again", exact: true })
    .check();
  await page
    .getByRole("button", { name: "Practice selected words", exact: true })
    .click();
  await expect(page.locator(".story-text")).toContainText("Cat.");
  await expect(
    page.getByRole("button", { name: "Start Reading", exact: true }),
  ).toBeEnabled();
  await capture(page);
  await page.locator(".story-text").press("ArrowRight");
  await expect(
    page.getByText("Saved · 1 of 1 words moved through"),
  ).toBeVisible();
  await page
    .getByText("Parent notes & next steps", {
      exact: true,
    })
    .click();
  await parentSummary
    .getByRole("button", {
      name: "No adult help or repeated model",
      exact: true,
    })
    .click();
  await expect(parentSummary).toContainText(
    "Parent observation saved separately from reading results.",
  );
  await expect(parentSummary.locator(".parent-observation-counts > div").filter({ hasText: "Moved past manually" }).locator("dd")).toHaveText("1");
  await expect(
    parentSummary.getByRole("region", { name: "Optional story discussion" }),
  ).toHaveCount(0);
  await page
    .getByRole("link", { name: "Optional word practice", exact: true })
    .click();
  await expect(
    page.getByRole("checkbox", { name: "cat · One-day review", exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByText("No review is due yet.", { exact: false }),
  ).toBeVisible();
  expect(
    (
      await (
        await page.request.get(`${api}/users/me/known-words`, { headers })
      ).json()
    ).words,
  ).toEqual(["cat"]);
  expect((await summary(page, headers)).outcomes).toEqual({ manual: 4 });
});
