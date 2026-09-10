// @vitest-environment jsdom

import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useAudioStream } from "./useAudioStream";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function microphoneFixture() {
  class Track extends EventTarget {
    readyState = "live";
    muted = false;
    stop = vi.fn(() => {
      this.readyState = "ended";
    });
  }
  const track = new Track();
  const stream = {
    getTracks: () => [track],
    getAudioTracks: () => [track],
  } as unknown as MediaStream;
  const getUserMedia = vi.fn<() => Promise<MediaStream>>(async () => stream);
  const processor = {
    connect: vi.fn(),
    disconnect: vi.fn(),
    onaudioprocess: null as ((event: AudioProcessingEvent) => void) | null,
  };
  const source = { connect: vi.fn(), disconnect: vi.fn() };
  const contexts: TestContext[] = [];
  class TestContext extends EventTarget {
    state = "running";
    sampleRate = 16000;
    destination = {};
    close = vi.fn(async () => {
      this.state = "closed";
    });
    resume = vi.fn(async () => {
      this.state = "running";
    });
    createMediaStreamSource = vi.fn(() => source);
    createScriptProcessor = vi.fn(() => processor);
    constructor() {
      super();
      contexts.push(this);
    }
  }
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia } });
  vi.stubGlobal("AudioContext", TestContext);
  function capture(level: number) {
    act(() =>
      processor.onaudioprocess!({
        inputBuffer: {
          getChannelData: () => new Float32Array(4096).fill(level),
        },
      } as unknown as AudioProcessingEvent),
    );
  }
  return {
    track,
    stream,
    getUserMedia,
    contexts,
    processor,
    source,
    capture,
    TestContext,
  };
}

it("reports denied permission and allows a later successful start", async () => {
  const fixture = microphoneFixture();
  fixture.getUserMedia.mockRejectedValueOnce(
    new DOMException("Denied", "NotAllowedError"),
  );
  const { result, unmount } = renderHook(() =>
    useAudioStream({ onChunk: vi.fn() }),
  );
  await act(async () => {
    expect(await result.current.start()).toBe(false);
  });
  expect(result.current.error).toContain("Allow microphone permission");
  expect(result.current.isMicActive).toBe(false);
  expect(result.current.isStarting).toBe(false);
  await act(async () => {
    expect(await result.current.start()).toBe(true);
  });
  expect(result.current.error).toBeNull();
  expect(result.current.isMicActive).toBe(true);
  unmount();
  expect(fixture.track.readyState).toBe("ended");
});

it.each(["stop", "unmount"])(
  "releases permission that arrives after %s",
  async (operation) => {
    const fixture = microphoneFixture();
    let allow!: (stream: MediaStream) => void;
    fixture.getUserMedia.mockImplementation(
      () =>
        new Promise((resolve) => {
          allow = resolve;
        }),
    );
    const { result, unmount } = renderHook(() =>
      useAudioStream({ onChunk: vi.fn() }),
    );
    let pending!: Promise<boolean>;
    await act(async () => {
      pending = result.current.start();
    });
    if (operation === "unmount") unmount();
    else act(() => result.current.stop());
    await act(async () => {
      expect(await pending).toBe(false);
      allow(fixture.stream);
    });
    expect(fixture.track.readyState).toBe("ended");
    expect(fixture.contexts).toHaveLength(0);
  },
);

it("coalesces repeated starts and closes each resource once on repeated stops", async () => {
  const fixture = microphoneFixture();
  const { result, unmount } = renderHook(() =>
    useAudioStream({ onChunk: vi.fn() }),
  );
  await act(async () => {
    const first = result.current.start();
    expect(result.current.start()).toBe(first);
    expect(await first).toBe(true);
  });
  expect(fixture.getUserMedia).toHaveBeenCalledTimes(1);
  act(() => {
    result.current.stop();
    result.current.stop();
  });
  unmount();
  expect(fixture.track.stop).toHaveBeenCalledTimes(1);
  expect(fixture.contexts[0].close).toHaveBeenCalledTimes(1);
  expect(fixture.source.disconnect).toHaveBeenCalledTimes(1);
  expect(fixture.processor.disconnect).toHaveBeenCalledTimes(1);
  expect(fixture.processor.onaudioprocess).toBeNull();
});

it("releases an acquired microphone when audio initialization fails", async () => {
  const fixture = microphoneFixture();
  vi.stubGlobal(
    "AudioContext",
    class {
      constructor() {
        throw new Error("No audio output");
      }
    },
  );
  const { result } = renderHook(() => useAudioStream({ onChunk: vi.fn() }));
  await act(async () => {
    expect(await result.current.start()).toBe(false);
  });
  expect(fixture.track.readyState).toBe("ended");
  expect(result.current.error).toContain("couldn't start the microphone");
  expect(result.current.isStarting).toBe(false);
});

it("handles unavailable capture APIs without rejecting or remaining in a starting state", async () => {
  vi.stubGlobal("navigator", {});
  const { result } = renderHook(() => useAudioStream({ onChunk: vi.fn() }));
  await act(async () => {
    expect(await result.current.start()).toBe(false);
  });
  expect(result.current.error).toContain("microphone");
  expect(result.current.isStarting).toBe(false);
});

it("stops capture when the device disappears and ignores its stale processing callback", async () => {
  const fixture = microphoneFixture();
  const onChunk = vi.fn();
  const { result } = renderHook(() => useAudioStream({ onChunk }));
  await act(async () => {
    await result.current.start();
  });
  const oldCallback = fixture.processor.onaudioprocess!;
  act(() => fixture.track.dispatchEvent(new Event("ended")));
  expect(result.current.isMicActive).toBe(false);
  expect(result.current.error).toContain("disconnected");
  oldCallback({
    inputBuffer: { getChannelData: () => new Float32Array(4096).fill(0.2) },
  } as unknown as AudioProcessingEvent);
  expect(onChunk).not.toHaveBeenCalled();
});

it("drops pre-onset audio on manual reset and captures the next onset without reopening the microphone", async () => {
  const fixture = microphoneFixture();
  const onChunk = vi.fn();
  const { result } = renderHook(() => useAudioStream({ onChunk }));
  await act(async () => {
    expect(await result.current.start()).toBe(true);
  });
  fixture.capture(0.001);
  expect(onChunk).not.toHaveBeenCalled();
  act(() => result.current.resetPendingAudio());
  fixture.capture(0.1);

  expect(onChunk).toHaveBeenCalled();
  for (const [encoded] of onChunk.mock.calls) {
    const bytes = Uint8Array.from(atob(encoded as string), (char) =>
      char.charCodeAt(0),
    );
    const pcm = new DataView(bytes.buffer);
    for (let offset = 0; offset < pcm.byteLength; offset += 2) {
      expect(pcm.getInt16(offset, true)).toBe(3276);
    }
  }
  expect(fixture.getUserMedia).toHaveBeenCalledTimes(1);
  expect(fixture.track.stop).not.toHaveBeenCalled();
  expect(fixture.contexts[0].close).not.toHaveBeenCalled();
  expect(result.current.isMicActive).toBe(true);
  act(() => result.current.stop());
});

it("handles synchronous capture failure without an unhandled cancellation rejection", async () => {
  const fixture = microphoneFixture();
  fixture.getUserMedia.mockImplementation(() => {
    throw new DOMException("Unavailable", "NotReadableError");
  });
  const { result } = renderHook(() => useAudioStream({ onChunk: vi.fn() }));
  await act(async () => {
    expect(await result.current.start()).toBe(false);
  });
  expect(result.current.error).toContain("busy or unavailable");
  expect(result.current.isStarting).toBe(false);
  expect(fixture.contexts).toHaveLength(0);
});

it.each(["suspended", "interrupted", "closed"])(
  "stops listening and releases capture if its audio context becomes %s",
  async (state) => {
    const fixture = microphoneFixture();
    const onChunk = vi.fn();
    const { result } = renderHook(() => useAudioStream({ onChunk }));
    await act(async () => {
      expect(await result.current.start()).toBe(true);
    });
    const oldCallback = fixture.processor.onaudioprocess!;
    act(() => {
      fixture.contexts[0].state = state;
      fixture.contexts[0].dispatchEvent(new Event("statechange"));
    });
    expect(result.current.isMicActive).toBe(false);
    expect(result.current.error).toContain("audio was interrupted");
    expect(fixture.track.readyState).toBe("ended");
    expect(fixture.processor.onaudioprocess).toBeNull();
    oldCallback({
      inputBuffer: { getChannelData: () => new Float32Array(4096).fill(0.2) },
    } as unknown as AudioProcessingEvent);
    expect(onChunk).not.toHaveBeenCalled();
  },
);

it("pauses on a source mute and removes its device listeners on cleanup", async () => {
  const fixture = microphoneFixture();
  const { result } = renderHook(() => useAudioStream({ onChunk: vi.fn() }));
  await act(async () => {
    expect(await result.current.start()).toBe(true);
  });
  act(() => {
    fixture.track.muted = true;
    fixture.track.dispatchEvent(new Event("mute"));
  });
  expect(result.current.isMicActive).toBe(false);
  expect(result.current.error).toContain("input was interrupted");
  act(() => fixture.track.dispatchEvent(new Event("ended")));
  expect(result.current.error).toContain("input was interrupted");
  expect(fixture.track.stop).toHaveBeenCalledTimes(1);
});

it("releases a microphone if audio initialization never resumes and ignores a late resume", async () => {
  vi.useFakeTimers();
  const fixture = microphoneFixture();
  let resume!: () => void;
  vi.stubGlobal(
    "AudioContext",
    class extends fixture.TestContext {
      state = "suspended";
      resume = vi.fn(
        () =>
          new Promise<void>((resolve) => {
            resume = () => {
              this.state = "running";
              resolve();
            };
          }),
      );
    },
  );
  const { result } = renderHook(() => useAudioStream({ onChunk: vi.fn() }));
  let pending!: Promise<boolean>;
  await act(async () => {
    pending = result.current.start();
  });
  expect(result.current.isStarting).toBe(true);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(8000);
  });
  expect(await pending).toBe(false);
  expect(result.current.error).toContain("took too long");
  expect(result.current.isStarting).toBe(false);
  expect(fixture.track.readyState).toBe("ended");
  expect(fixture.contexts[0].close).toHaveBeenCalledTimes(1);
  await act(async () => {
    resume();
  });
  expect(result.current.isMicActive).toBe(false);
  expect(fixture.processor.onaudioprocess).toBeNull();
});

it("waits through normal pauses, resets quiet feedback on sound, and excludes tutor time", async () => {
  vi.useFakeTimers({
    toFake: [
      "setInterval",
      "clearInterval",
      "setTimeout",
      "clearTimeout",
      "performance",
    ],
  });
  const fixture = microphoneFixture();
  const { result, rerender } = renderHook(
    ({ monitorInput }) => useAudioStream({ onChunk: vi.fn(), monitorInput }),
    {
      initialProps: { monitorInput: true },
    },
  );
  await act(async () => {
    expect(await result.current.start()).toBe(true);
  });
  act(() => vi.advanceTimersByTime(7500));
  expect(result.current.inputState).toBe("waiting");
  act(() => vi.advanceTimersByTime(500));
  expect(result.current.inputState).toBe("quiet");
  fixture.capture(0.1);
  act(() => vi.advanceTimersByTime(500));
  expect(result.current.inputState).toBe("sound_detected");
  rerender({ monitorInput: false });
  act(() => vi.advanceTimersByTime(20_000));
  expect(result.current.inputState).toBe("waiting");
  rerender({ monitorInput: true });
  act(() => vi.advanceTimersByTime(7500));
  expect(result.current.inputState).toBe("waiting");
  act(() => vi.advanceTimersByTime(500));
  expect(result.current.inputState).toBe("quiet");
  expect(fixture.getUserMedia).toHaveBeenCalledTimes(1);
});
