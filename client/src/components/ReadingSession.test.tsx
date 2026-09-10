// @vitest-environment jsdom

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ReadingSession from "./ReadingSession";

const audio = vi.hoisted(() => ({
  start: vi.fn(async () => true), stop: vi.fn(), resetPendingAudio: vi.fn(),
  stopTutor: vi.fn(), stopRealtime: vi.fn(), endRealtime: vi.fn(), celebrate: vi.fn(),
  noop: vi.fn(), clientActive: false,
}));

vi.mock("../hooks/useAudioStream", () => ({
  useAudioStream: () => ({ ...audio, audioLevel: 0.5, isMicActive: true }),
}));
vi.mock("../hooks/useTutorAudio", () => ({
  useTutorAudio: () => ({
    stop: audio.stopTutor, playSequence: audio.noop, queueAction: audio.noop,
    isSpeaking: false, currentSegmentIndex: null,
  }),
}));
vi.mock("../hooks/useRealtimeAudio", () => ({
  useRealtimeAudio: () => ({
    stop: audio.stopRealtime, initialize: audio.noop, playChunk: audio.noop,
    markEnded: audio.noop, isPlaying: false,
  }),
}));
vi.mock("../hooks/useCelebration", () => ({
  useCelebration: () => ({ playCelebration: audio.celebrate }),
}));
vi.mock("../hooks/useClientRealtimeTutor", () => ({
  useClientRealtimeTutor: () => ({
    isActive: audio.clientActive, isConnecting: false, isTutorSpeaking: false,
    startSession: audio.noop, endSession: audio.endRealtime, interruptForSuccess: audio.noop,
  }),
}));
vi.mock("../api/client", () => ({
  API_BASE_URL: "http://localhost:8000",
  userApi: { getStory: vi.fn() },
  mediaApi: { getMediaStatus: vi.fn(async () => ({ illustration_status: "failed", animation_status: "failed" })) },
}));

class FakeWebSocket extends EventTarget {
  static OPEN = 1;
  static instances: FakeWebSocket[] = [];
  readyState = 0;
  sent: Record<string, unknown>[] = [];
  constructor(public url: string) {
    super();
    FakeWebSocket.instances.push(this);
  }
  send(message: string) { this.sent.push(JSON.parse(message) as Record<string, unknown>); }
  open() {
    this.readyState = 1;
    this.dispatchEvent(new Event("open"));
    this.receive({ type: "session_config", story_id: new URL(this.url).searchParams.get("story_id"),
      story_content: document.querySelector(".story-text")?.textContent?.trim(), realtime_tutoring_enabled: false });
  }
  close() { this.readyState = 3; this.dispatchEvent(new Event("close")); }
  receive(message: Record<string, unknown>) {
    this.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(message) }));
  }
}

let socket: FakeWebSocket;
let view: ReturnType<typeof render>;
function requests() { return socket.sent.filter(message => message.type === "manual_advance"); }
function highlightedWord() { return document.querySelector(".story-text .highlight")?.textContent?.trim(); }
function acknowledge(index: number, advanced = true, complete = false) {
  act(() => socket.receive({ type: "manual_progress", currentIndex: index, advanced, complete }));
}
async function startReading() {
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Start Reading" })); });
}

beforeEach(() => {
  vi.clearAllMocks();
  audio.clientActive = false;
  FakeWebSocket.instances = [];
  vi.stubGlobal("WebSocket", FakeWebSocket);
  Element.prototype.scrollIntoView = vi.fn();
  view = render(<ReadingSession storyId="flopsy" setStoryId={vi.fn()} stories={[
    { id: "flopsy", title: "Flopsy's Garden Adventure" }, { id: "river", title: "River of Sparkles" },
  ]} />);
  socket = FakeWebSocket.instances[0];
  act(() => socket.open());
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("manual word progress", () => {
  it.each([" ", "ArrowRight"])("advances one word with %j while keeping the microphone running", async key => {
    await startReading();
    expect(document.activeElement).toBe(document.querySelector(".story-text"));
    fireEvent.keyDown(document.activeElement!, { key });
    expect(requests()).toEqual([{ type: "manual_advance", currentIndex: 0 }]);
    expect(highlightedWord()).toBe("Once");
    expect(audio.resetPendingAudio).toHaveBeenCalledTimes(1);
    expect(audio.stopTutor).toHaveBeenCalledTimes(1);
    expect(audio.stopRealtime).toHaveBeenCalledTimes(1);
    expect(socket.sent.slice(-1)[0]).toEqual({ type: "tutor_playback", playing: false });
    acknowledge(1);
    expect(highlightedWord()).toBe("upon");
    expect(screen.getByRole("button", { name: "Stop Reading" })).toBeTruthy();
    expect(audio.stop).not.toHaveBeenCalled();
    expect(audio.start).toHaveBeenCalledTimes(1);
    expect(audio.celebrate).not.toHaveBeenCalled();
    expect(document.querySelector(".attempt-pill")).toBeNull();
  });

  it("clears coaching for the previous word after a keyboard advance", async () => {
    await startReading();
    act(() => socket.receive({ type: "tutor", helperType: "hint", message: "Try the first sound" }));
    expect(screen.getByText("Try the first sound")).toBeTruthy();
    fireEvent.keyDown(document, { key: "ArrowRight" });
    expect(requests()).toHaveLength(1);
    acknowledge(1);
    expect(screen.queryByText("Try the first sound")).toBeNull();
    expect(highlightedWord()).toBe("upon");
  });

  it("ignores repeated keys and overlapping requests, then accepts the next discrete press", async () => {
    await startReading();
    fireEvent.keyDown(document, { key: " ", repeat: true });
    expect(requests()).toHaveLength(0);
    fireEvent.keyDown(document, { key: " " });
    fireEvent.keyDown(document, { key: "ArrowRight" });
    expect(requests()).toHaveLength(1);
    acknowledge(1);
    fireEvent.keyDown(document, { key: " ", repeat: true });
    expect(requests()).toHaveLength(1);
    fireEvent.keyDown(document, { key: "ArrowRight" });
    expect(requests().slice(-1)[0]).toEqual({ type: "manual_advance", currentIndex: 1 });
    acknowledge(2);
    expect(highlightedWord()).toBe("a");
  });

  it.each(["input", "textarea", "select", "button", "a", "contenteditable", "slider"])(
    "preserves normal keyboard behavior in %s", async kind => {
      await startReading();
      const element = document.createElement(kind === "contenteditable" || kind === "slider" ? "div" : kind);
      if (kind === "contenteditable") element.setAttribute("contenteditable", "true");
      if (kind === "slider") element.setAttribute("role", "slider");
      if (kind === "a") element.setAttribute("href", "/home");
      document.body.append(element);
      for (const key of [" ", "ArrowRight"]) {
        const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
        fireEvent(element, event);
        expect(event.defaultPrevented).toBe(false);
      }
      expect(requests()).toHaveLength(0);
      element.remove();
    },
  );

  it("ignores modifiers, composition, and shortcuts another control already handled", async () => {
    await startReading();
    for (const modifier of ["altKey", "ctrlKey", "metaKey", "shiftKey", "isComposing"]) {
      fireEvent.keyDown(document, { key: "ArrowRight", [modifier]: true });
    }
    const event = new KeyboardEvent("keydown", { key: " ", bubbles: true, cancelable: true });
    event.preventDefault();
    fireEvent(document, event);
    expect(requests()).toHaveLength(0);
  });

  it("requires active recording and a live connection", async () => {
    fireEvent.keyDown(document, { key: " " });
    expect(requests()).toHaveLength(0);
    await startReading();
    fireEvent.click(screen.getByRole("button", { name: "Stop Reading" }));
    fireEvent.keyDown(document, { key: "ArrowRight" });
    expect(requests()).toHaveLength(0);
    await startReading();
    act(() => socket.close());
    fireEvent.keyDown(document, { key: " " });
    expect(requests()).toHaveLength(0);
  });

  it("uses the server position when automatic progress wins the race", async () => {
    await startReading();
    fireEvent.keyDown(document, { key: "ArrowRight" });
    act(() => socket.receive({
      type: "transcription", currentIndex: 1, word: "once", expected: "Once", correct: true,
      complete: false, similarity: 1,
    }));
    acknowledge(1, false);
    expect(highlightedWord()).toBe("upon");
    fireEvent.keyDown(document, { key: "ArrowRight" });
    expect(requests().slice(-1)[0]).toEqual({ type: "manual_advance", currentIndex: 1 });
  });

  it("finishes the story and disables further manual steps", async () => {
    await startReading();
    const wordCount = document.querySelectorAll(".story-text span").length;
    await act(async () => { acknowledge(wordCount, true, true); });
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "The end." }));
    expect(screen.queryByText("Congratulations! Story Complete!")).toBeNull();
    expect(document.querySelector(".story-text .highlight")).toBeNull();
    fireEvent.keyDown(document, { key: " " });
    expect(requests()).toHaveLength(0);
  });

  it("stops an active browser realtime tutor without claiming speech success", async () => {
    audio.clientActive = true;
    await startReading();
    fireEvent.keyDown(document, { key: "ArrowRight" });
    expect(audio.endRealtime).toHaveBeenCalledWith("manual");
    expect(audio.celebrate).not.toHaveBeenCalled();
  });

  it("removes the shortcut listener when the reading view closes", async () => {
    await startReading();
    cleanup();
    fireEvent.keyDown(document, { key: "ArrowRight" });
    expect(requests()).toHaveLength(0);
  });

  it("honors a server manual interrupt without reporting an ASR success", async () => {
    audio.clientActive = true;
    await startReading();
    audio.noop.mockClear();
    act(() => socket.receive({ type: "client_realtime_interrupt", reason: "manual" }));
    expect(audio.endRealtime).toHaveBeenCalledWith("manual");
    expect(audio.noop).not.toHaveBeenCalled();
    expect(audio.celebrate).not.toHaveBeenCalled();
  });

  it("resets recording and keyboard progress when switching stories", async () => {
    await startReading();
    fireEvent.keyDown(document, { key: "ArrowRight" });
    acknowledge(1);
    view.rerender(<ReadingSession storyId="river" setStoryId={vi.fn()} stories={[
      { id: "river", title: "River of Sparkles" },
    ]} />);
    expect(audio.stop).toHaveBeenCalledTimes(1);
    expect(socket.readyState).toBe(3);
    socket = FakeWebSocket.instances[1];
    act(() => socket.open());
    expect(highlightedWord()).toBe("Milo");
    fireEvent.keyDown(document, { key: "ArrowRight" });
    expect(requests()).toHaveLength(0);
    await startReading();
    fireEvent.keyDown(document, { key: "ArrowRight" });
    expect(requests()).toEqual([{ type: "manual_advance", currentIndex: 0 }]);
  });
});
