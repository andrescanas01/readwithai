// @vitest-environment jsdom

import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useRealtimeTutor } from "./useRealtimeTutor";

class Socket extends EventTarget {
  static OPEN = 1;
  static instances: Socket[] = [];
  readyState = 0;
  sent: Record<string, unknown>[] = [];
  constructor(public url: string) {
    super();
    Socket.instances.push(this);
  }
  send(text: string) {
    this.sent.push(JSON.parse(text) as Record<string, unknown>);
  }
  open() {
    this.readyState = 1;
    this.dispatchEvent(new Event("open"));
  }
  close(code = 1006) {
    this.readyState = 3;
    this.dispatchEvent(new CloseEvent("close", { code }));
  }
  message(data: Record<string, unknown>) {
    this.dispatchEvent(
      new MessageEvent("message", { data: JSON.stringify(data) }),
    );
  }
  configure(content = "cat dog") {
    this.message({
      type: "session_config",
      story_id: "story",
      story_content: content,
      realtime_tutoring_enabled: false,
    });
  }
}

function latestSocket() {
  return Socket.instances[Socket.instances.length - 1];
}

beforeEach(() => {
  Socket.instances = [];
  sessionStorage.clear();
  vi.useFakeTimers();
  vi.stubGlobal("WebSocket", Socket);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("does not connect until story loading has succeeded", () => {
  const { result, rerender } = renderHook(
    ({ enabled }) => useRealtimeTutor({ storyId: "story", enabled }),
    { initialProps: { enabled: false } },
  );
  expect(Socket.instances).toHaveLength(0);
  expect(result.current.isConnected).toBe(false);
  rerender({ enabled: true });
  expect(Socket.instances).toHaveLength(1);
});

it("requires matching server story content before enabling reading", () => {
  const { result } = renderHook(() =>
    useRealtimeTutor({ storyId: "story", expectedStory: "cat dog" }),
  );
  const socket = Socket.instances[0];
  act(() => socket.open());
  expect(result.current.isConnected).toBe(false);
  act(() => socket.configure("unrelated story"));
  expect(result.current.connectionState).toBe("failed");
  expect(socket.readyState).toBe(3);
  act(() => vi.advanceTimersByTime(60_000));
  expect(Socket.instances).toHaveLength(1);
});

it("bounds failed reconnections and offers an explicit fresh retry", () => {
  const { result } = renderHook(() => useRealtimeTutor({ storyId: "story" }));
  for (const delay of [500, 1000, 2000]) {
    act(() => latestSocket().close());
    expect(result.current.connectionState).toBe("reconnecting");
    act(() => vi.advanceTimersByTime(delay));
  }
  act(() => latestSocket().close());
  expect(result.current.connectionState).toBe("failed");
  expect(result.current.connectionError).toContain("Retry connection");
  act(() => vi.advanceTimersByTime(60_000));
  expect(Socket.instances).toHaveLength(4);
  act(() => result.current.retryConnection());
  expect(Socket.instances).toHaveLength(5);
  act(() => Socket.instances[4].open());
  expect(result.current.isConnected).toBe(true);
});

it("times out connections that never become ready", () => {
  const { result } = renderHook(() =>
    useRealtimeTutor({ storyId: "story", expectedStory: "cat dog" }),
  );
  act(() => Socket.instances[0].open());
  act(() => vi.advanceTimersByTime(5000));
  expect(Socket.instances[0].readyState).toBe(3);
  expect(result.current.connectionState).toBe("reconnecting");
});

it("ignores stale socket events and rejects audio or progress after pausing", () => {
  const onAudio = vi.fn();
  const { result } = renderHook(() =>
    useRealtimeTutor({ storyId: "story", onRealtimeAudio: onAudio }),
  );
  const old = Socket.instances[0];
  act(() => {
    old.open();
    result.current.startRecordingSignal();
  });
  act(() => old.close());
  act(() => {
    old.open();
    old.message({
      type: "transcription",
      currentIndex: 1,
      correct: true,
      complete: false,
    });
    old.message({ type: "realtime_audio", audio: "AAAA" });
  });
  expect(result.current.isConnected).toBe(false);
  expect(result.current.currentIndex).toBe(0);
  expect(onAudio).not.toHaveBeenCalled();
  act(() => vi.advanceTimersByTime(500));
  const current = Socket.instances[1];
  act(() => {
    current.open();
    result.current.startRecordingSignal();
    result.current.stopRecordingSignal();
  });
  act(() => {
    current.message({
      type: "transcription",
      currentIndex: 2,
      correct: true,
      complete: false,
    });
    current.message({ type: "realtime_audio", audio: "AAAA" });
    result.current.sendAudioChunk("AAAA");
  });
  expect(result.current.currentIndex).toBe(0);
  expect(onAudio).not.toHaveBeenCalled();
  expect(current.sent.map((message) => message.type)).toEqual([
    "start_recording",
    "stop_recording",
  ]);
});

it("does not retry expired authentication or reconnect after unmount", () => {
  const { result, unmount } = renderHook(() =>
    useRealtimeTutor({ storyId: "story" }),
  );
  act(() => Socket.instances[0].close(4401));
  expect(result.current.connectionError).toContain("sign-in expired");
  act(() => vi.advanceTimersByTime(60_000));
  expect(Socket.instances).toHaveLength(1);
  act(() => result.current.retryConnection());
  act(() => Socket.instances[1].close());
  unmount();
  act(() => vi.advanceTimersByTime(60_000));
  expect(Socket.instances).toHaveLength(2);
});

it("sends Help only for an active reading attempt without pretending it is a word advance", () => {
  const { result } = renderHook(() => useRealtimeTutor({ storyId: "story" }));
  const socket = Socket.instances[0];
  act(() => {
    socket.open();
    result.current.requestHelp();
  });
  expect(socket.sent).toEqual([]);
  act(() => {
    result.current.startRecordingSignal();
    result.current.requestHelp();
  });
  expect(socket.sent).toEqual([
    { type: "start_recording" },
    { type: "request_help", currentIndex: 0 },
  ]);
  expect(result.current.currentIndex).toBe(0);
});

const checkpoint = (overrides: Record<string, unknown> = {}) => ({
  attempt_id: "2a5615e1-1288-42d8-b0c2-cc19c3fd36c2",
  story_id: "story",
  story_version: "a".repeat(64),
  word_count: 2,
  current_index: 1,
  sequence: 1,
  complete: false,
  started: true,
  saved_at: "2026-09-07T12:00:00+00:00",
  ...overrides,
});
function persistentConfig(
  socket: Socket,
  overrides: Record<string, unknown> = {},
) {
  socket.message({
    type: "session_config",
    story_id: "story",
    story_content: "cat dog",
    realtime_tutoring_enabled: false,
    resume_token: "test-credential-for-this-attempt",
    checkpoint: checkpoint(overrides),
  });
}
const persistentOptions = {
  storyId: "story",
  expectedStory: "cat dog",
  learnerId: 900001,
};

it("restores only the server checkpoint after reload and scopes reconnect credentials to the learner", () => {
  const first = renderHook(() => useRealtimeTutor(persistentOptions));
  act(() => {
    latestSocket().open();
    persistentConfig(latestSocket());
  });
  expect(first.result.current.currentIndex).toBe(1);
  first.unmount();
  const second = renderHook(() => useRealtimeTutor(persistentOptions));
  const query = new URL(latestSocket().url).searchParams;
  expect(query.get("progress_version")).toBe("1");
  expect(query.get("resume_attempt_id")).toBe(checkpoint().attempt_id);
  expect(query.get("resume_token")).toBe("test-credential-for-this-attempt");
  expect(second.result.current.currentIndex).toBe(0);
  expect(second.result.current.isConnected).toBe(false);
  act(() => {
    latestSocket().open();
    persistentConfig(latestSocket());
  });
  expect(second.result.current.currentIndex).toBe(1);
  second.unmount();
  renderHook(() =>
    useRealtimeTutor({ ...persistentOptions, learnerId: 900002 }),
  );
  expect(new URL(latestSocket().url).searchParams.has("resume_token")).toBe(
    false,
  );
});

it("never uploads buffered audio automatically when a saved session reconnects", () => {
  const { result } = renderHook(() => useRealtimeTutor(persistentOptions));
  act(() => {
    latestSocket().open();
    persistentConfig(latestSocket());
    result.current.startRecordingSignal();
  });
  act(() => latestSocket().close());
  act(() => vi.advanceTimersByTime(500));
  act(() => {
    latestSocket().open();
    persistentConfig(latestSocket());
    result.current.sendAudioChunk("stale-pcm");
  });
  expect(result.current.currentIndex).toBe(1);
  expect(result.current.connectionError).toContain("saved place");
  expect(latestSocket().sent).toEqual([]);
  act(() => {
    result.current.startRecordingSignal();
    result.current.sendAudioChunk("fresh-pcm");
  });
  expect(latestSocket().sent).toEqual([
    { type: "start_recording" },
    { type: "audio_chunk", data: "fresh-pcm" },
  ]);
});

it("accepts an in-flight durable acknowledgment after pause without replaying tutor audio", () => {
  const audio = vi.fn();
  const { result } = renderHook(() =>
    useRealtimeTutor({ ...persistentOptions, onRealtimeAudio: audio }),
  );
  act(() => {
    latestSocket().open();
    persistentConfig(latestSocket());
    result.current.startRecordingSignal();
  });
  act(() => {
    result.current.advanceCurrentWord();
    result.current.stopRecordingSignal();
  });
  expect(result.current.isAdvancingManually).toBe(true);
  act(() => {
    latestSocket().message({
      type: "manual_progress",
      currentIndex: 2,
      complete: true,
      advanced: true,
      checkpoint: checkpoint({ current_index: 2, sequence: 2, complete: true }),
    });
    latestSocket().message({ type: "realtime_audio", audio: "stale" });
  });
  expect(result.current.checkpoint?.complete).toBe(true);
  expect(result.current.currentIndex).toBe(2);
  expect(result.current.isAdvancingManually).toBe(false);
  expect(audio).not.toHaveBeenCalled();
});

it("ignores old sequence frames but fails closed for another attempt's progress", () => {
  const { result } = renderHook(() => useRealtimeTutor(persistentOptions));
  act(() => {
    latestSocket().open();
    persistentConfig(latestSocket());
  });
  act(() =>
    latestSocket().message({
      type: "checkpoint",
      checkpoint: checkpoint({ sequence: 0, current_index: 0 }),
    }),
  );
  expect(result.current.currentIndex).toBe(1);
  expect(result.current.isConnected).toBe(true);
  act(() =>
    latestSocket().message({
      type: "checkpoint",
      checkpoint: checkpoint({
        attempt_id: "9f851234-c166-4a82-8773-d9560337bd3f",
      }),
    }),
  );
  expect(result.current.connectionIssue).toBe("invalid_checkpoint");
  expect(result.current.isConnected).toBe(false);
  expect(result.current.checkpoint?.current_index).toBe(1);
});

it.each([
  { current_index: 3 },
  { complete: true },
  { current_index: 0.5 },
  { word_count: 3 },
  { sequence: -1 },
])("does not enable reading for an invalid checkpoint %j", (invalid) => {
  const { result } = renderHook(() => useRealtimeTutor(persistentOptions));
  act(() => {
    latestSocket().open();
    persistentConfig(latestSocket(), invalid);
  });
  expect(result.current.isConnected).toBe(false);
  expect(result.current.connectionIssue).toBe("invalid_checkpoint");
  expect(result.current.currentIndex).toBe(0);
  expect(result.current.checkpoint).toBeNull();
});

it("requires an explicit takeover action and preserves a save-failure explanation", () => {
  const { result } = renderHook(() => useRealtimeTutor(persistentOptions));
  act(() => {
    latestSocket().open();
    latestSocket().message({ type: "error", code: "session_in_use" });
  });
  expect(result.current.connectionError).toContain("Continue here");
  act(() => vi.advanceTimersByTime(60_000));
  expect(Socket.instances).toHaveLength(1);
  act(() => result.current.takeOverReading());
  expect(new URL(latestSocket().url).searchParams.get("take_over")).toBe(
    "true",
  );
  act(() => {
    latestSocket().open();
    persistentConfig(latestSocket());
  });
  act(() => latestSocket().message({ type: "error", code: "save_failed" }));
  expect(result.current.connectionError).toContain("couldn't save");
  expect(result.current.checkpoint?.current_index).toBe(1);
  expect(result.current.isConnected).toBe(false);
});

it("keeps one reread intent across a lost acknowledgment and resets only on server confirmation", () => {
  const { result } = renderHook(() => useRealtimeTutor(persistentOptions));
  act(() => {
    latestSocket().open();
    persistentConfig(latestSocket(), {
      complete: true,
      current_index: 2,
      sequence: 2,
    });
  });
  expect(result.current.resumedComplete).toBe(true);
  act(() => result.current.rereadStory());
  const firstQuery = new URL(latestSocket().url).searchParams;
  expect(firstQuery.get("reread")).toBe("true");
  act(() => latestSocket().close());
  act(() => vi.advanceTimersByTime(500));
  expect(new URL(latestSocket().url).searchParams.get("start_request_id")).toBe(
    firstQuery.get("start_request_id"),
  );
  expect(result.current.checkpoint?.complete).toBe(true);
  act(() => {
    latestSocket().open();
    persistentConfig(latestSocket(), {
      attempt_id: "9f851234-c166-4a82-8773-d9560337bd3f",
      current_index: 0,
      sequence: 0,
      started: false,
    });
  });
  expect(result.current.currentIndex).toBe(0);
  expect(result.current.checkpoint?.complete).toBe(false);
  expect(result.current.resumedComplete).toBe(false);
});
