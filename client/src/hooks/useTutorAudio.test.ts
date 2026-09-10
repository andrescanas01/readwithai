// @vitest-environment jsdom

import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useTutorAudio, type TutorAudioPayload } from "./useTutorAudio";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function audioFixture() {
  const clips: Clip[] = [];
  class Clip {
    onended: (() => void) | null = null;
    onerror: (() => void) | null = null;
    resolvePlay!: () => void;
    rejectPlay!: (error: Error) => void;
    paused = true;
    play = vi.fn(() => {
      this.paused = false;
      return new Promise<void>((resolve, reject) => {
        this.resolvePlay = resolve;
        this.rejectPlay = reject;
      });
    });
    pause = vi.fn(() => {
      this.paused = true;
    });
    removeAttribute = vi.fn((name: string) => {
      if (name === "src") this.src = "";
    });
    load = vi.fn();
    constructor(public src: string) {
      clips.push(this);
    }
  }
  vi.stubGlobal("Audio", Clip);
  return clips;
}

function sequence(...indices: number[]): TutorAudioPayload {
  return {
    format: "wav",
    sequence: indices.map((segment_index) => ({
      audio_base64: "AAAA",
      segment_index,
    })),
  };
}

it("advances a failed clip once when both its error event and play rejection fire", async () => {
  const clips = audioFixture();
  const started = vi.fn();
  const ended = vi.fn();
  const { result } = renderHook(() => useTutorAudio(started, ended));
  act(() => result.current.queueAction(sequence(0, 1, 2)));
  const firstError = clips[0].onerror!;
  await act(async () => {
    firstError();
    clips[0].rejectPlay(
      new DOMException("Unsupported clip", "NotSupportedError"),
    );
  });
  expect(clips).toHaveLength(2);
  expect(clips.map((clip) => clip.paused)).toEqual([true, false]);
  expect(clips[0].src).toBe("");
  expect(result.current.currentSegmentIndex).toBe(1);
  expect(started).toHaveBeenCalledTimes(1);
  expect(ended).not.toHaveBeenCalled();
  act(() => firstError());
  expect(clips).toHaveLength(2);
  act(() => clips[1].onended!());
  expect(clips).toHaveLength(3);
  expect(result.current.currentSegmentIndex).toBe(2);
  act(() => clips[2].onended!());
  expect(result.current.isSpeaking).toBe(false);
  expect(result.current.isQueueProcessing).toBe(false);
  expect(result.current.currentSegmentIndex).toBeNull();
  expect(ended).toHaveBeenCalledTimes(1);
});

it("keeps actions sequential and synchronizes playback until every clip finishes", () => {
  const clips = audioFixture();
  const changes: boolean[] = [];
  const { result } = renderHook(() =>
    useTutorAudio(
      () => changes.push(true),
      () => changes.push(false),
    ),
  );
  act(() => {
    result.current.queueAction(sequence(0, 1), "first");
    result.current.queueAction(sequence(2), "second");
  });
  expect(clips).toHaveLength(1);
  expect(changes).toEqual([true]);
  act(() => clips[0].onended!());
  expect(result.current.isSpeaking).toBe(true);
  expect(changes).toEqual([true]);
  act(() => clips[1].onended!());
  expect(result.current.isQueueProcessing).toBe(true);
  expect(result.current.currentSegmentIndex).toBe(2);
  expect(changes).toEqual([true, false, true]);
  act(() => clips[2].onended!());
  expect(result.current.isSpeaking).toBe(false);
  expect(changes).toEqual([true, false, true, false]);
  expect(clips.map((clip) => clip.src)).toEqual(["", "", ""]);
});

it.each(["stop", "unmount"])(
  "%s detaches playback and prevents late callbacks or a pending play from starting queued clips",
  async (operation) => {
    const clips = audioFixture();
    const ended = vi.fn();
    const { result, unmount } = renderHook(() =>
      useTutorAudio(undefined, ended),
    );
    act(() => {
      result.current.queueAction(sequence(0, 1));
      result.current.queueAction(sequence(2));
    });
    const staleEnd = clips[0].onended!;
    const staleError = clips[0].onerror!;
    if (operation === "unmount") unmount();
    else
      act(() => {
        result.current.stop();
        result.current.stop();
      });
    await act(async () => {
      staleEnd();
      staleError();
      clips[0].resolvePlay();
    });
    expect(clips).toHaveLength(1);
    expect(clips[0].paused).toBe(true);
    expect(clips[0].onended).toBeNull();
    expect(clips[0].onerror).toBeNull();
    expect(clips[0].removeAttribute).toHaveBeenCalledWith("src");
    expect(clips[0].load).toHaveBeenCalledTimes(1);
    expect(clips[0].pause).toHaveBeenCalledTimes(1);
    expect(ended).toHaveBeenCalledTimes(1);
  },
);

it("manual replay replaces old audio and old failures cannot skip the replacement's first segment", async () => {
  const clips = audioFixture();
  const { result } = renderHook(() => useTutorAudio());
  act(() => result.current.queueAction(sequence(0, 1)));
  const staleError = clips[0].onerror!;
  act(() => {
    void result.current.playSequence(sequence(3, 4));
  });
  await act(async () => {
    staleError();
    clips[0].rejectPlay(new DOMException("Replaced", "AbortError"));
  });
  expect(clips).toHaveLength(2);
  expect(clips.map((clip) => clip.paused)).toEqual([true, false]);
  expect(result.current.currentSegmentIndex).toBe(3);
  act(() => clips[1].onended!());
  expect(result.current.currentSegmentIndex).toBe(4);
  expect(clips).toHaveLength(3);
});

it("an empty manual replacement clears speaking state and cannot leave a queue stuck", async () => {
  const clips = audioFixture();
  const ended = vi.fn();
  const { result } = renderHook(() => useTutorAudio(undefined, ended));
  act(() => result.current.queueAction(sequence(0, 1)));
  const staleEnd = clips[0].onended!;
  await act(async () => {
    await result.current.playSequence({ sequence: [{ audio_base64: "" }] });
  });
  act(() => staleEnd());
  expect(result.current.isSpeaking).toBe(false);
  expect(result.current.isQueueProcessing).toBe(false);
  expect(result.current.currentSegmentIndex).toBeNull();
  expect(ended).toHaveBeenCalledTimes(1);
  act(() => result.current.queueAction(sequence(2)));
  expect(clips).toHaveLength(2);
  expect(result.current.currentSegmentIndex).toBe(2);
  expect(clips.map((clip) => clip.paused)).toEqual([true, false]);
});

it("uses the current playback callback without interrupting an in-flight clip on rerender", () => {
  const clips = audioFixture();
  const previousEnded = vi.fn();
  const currentEnded = vi.fn();
  const { result, rerender } = renderHook(
    ({ onEnd }) => useTutorAudio(undefined, onEnd),
    {
      initialProps: { onEnd: previousEnded },
    },
  );
  act(() => result.current.queueAction(sequence(0)));
  rerender({ onEnd: currentEnded });
  expect(clips[0].pause).not.toHaveBeenCalled();
  act(() => result.current.stop());
  expect(currentEnded).toHaveBeenCalledTimes(1);
  expect(previousEnded).not.toHaveBeenCalled();
});
