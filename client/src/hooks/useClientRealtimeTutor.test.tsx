// @vitest-environment jsdom

import { act, renderHook } from "@testing-library/react";
import type { RealtimeSession } from "@openai/agents/realtime";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({ apiRequest: vi.fn() }));
vi.mock("./clientRealtimeSession", () => ({
  createClientRealtimeSession: vi.fn(),
  readClientRealtimeRuntimeMetrics: vi.fn(() => ({
    inputTokens: 0,
    cachedTokens: 0,
    reasoningTokens: 0,
    outputTokens: 0,
    inputAudioTokens: 0,
    cachedAudioTokens: 0,
    outputAudioTokens: 0,
    toolCalls: 0,
    validToolCalls: 0,
    semanticToolCalls: 0,
    duplicateToolCalls: 0,
    prematureWordSupply: false,
  })),
}));

import { apiRequest } from "../api/client";
import {
  createClientRealtimeSession,
  readClientRealtimeRuntimeMetrics,
  type ClientRealtimeSessionCallbacks,
  type SessionResponse,
  type TutoringContext,
} from "./clientRealtimeSession";
import { useClientRealtimeTutor } from "./useClientRealtimeTutor";

class FakeSession {
  connect = vi.fn(async () => undefined);
  transport = { requestResponse: vi.fn() };
  interrupt = vi.fn();
  close = vi.fn();
  mute = vi.fn();
}

const context: TutoringContext = {
  word: "ship",
  wordIndex: 4,
  attempts: 2,
  storyTitle: "Sanitized title",
  storyContext: "Sanitized context",
};

function sessionResponse(): SessionResponse {
  return {
    client_secret: "ephemeral-secret",
    session_id: "session-fixture",
    expires_at: 1234,
    model: "server-selected-model",
    protocol_version: "protocol-fixture",
    prompt_version: "prompt-fixture",
    rollout_id: "phase1-fixture",
    rollout_stage: "internal",
    experiment_id: "experiment-fixture",
    experiment_stage: "internal",
    experiment_arm: "control",
    instructions: "Server instructions",
    tools: [],
    voice: "coral",
    session_config: {
      output_modalities: ["audio"],
      audio: {
        input: {
          format: { type: "audio/pcm", rate: 24000 },
          transcription: { model: "transcription-fixture" },
          noise_reduction: { type: "near_field" },
          turn_detection: {
            type: "server_vad",
            threshold: 0.5,
            prefix_padding_ms: 300,
            silence_duration_ms: 1200,
            create_response: false,
            interrupt_response: true,
          },
        },
        output: { format: { type: "audio/pcm", rate: 24000 }, voice: "coral" },
      },
      reasoning: { effort: "low" },
      tool_choice: "auto",
      max_output_tokens: 1024,
    },
  };
}

const requestMock = vi.mocked(apiRequest);
const createSessionMock = vi.mocked(createClientRealtimeSession);
const readRuntimeMetricsMock = vi.mocked(readClientRealtimeRuntimeMetrics);
let session: FakeSession;
let callbacks: ClientRealtimeSessionCallbacks;

function zeroRuntimeMetrics() {
  return {
    inputTokens: 0,
    cachedTokens: 0,
    reasoningTokens: 0,
    outputTokens: 0,
    inputAudioTokens: 0,
    cachedAudioTokens: 0,
    outputAudioTokens: 0,
    toolCalls: 0,
    validToolCalls: 0,
    semanticToolCalls: 0,
    duplicateToolCalls: 0,
    prematureWordSupply: false,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  readRuntimeMetricsMock.mockImplementation(zeroRuntimeMetrics);
  session = new FakeSession();
  callbacks = {};
  requestMock.mockResolvedValue(sessionResponse());
  createSessionMock.mockImplementation((_context, _sessionData, configuredCallbacks) => {
    callbacks = configuredCallbacks;
    return session as unknown as RealtimeSession;
  });
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});

describe("useClientRealtimeTutor lifecycle", () => {
  it("connects with the ephemeral secret and sends parent lifecycle signals exactly once", async () => {
    const onSessionStart = vi.fn();
    const onSessionEnd = vi.fn();
    const onSpeakingChange = vi.fn();
    const { result } = renderHook(() => useClientRealtimeTutor({
      onSessionStart,
      onSessionEnd,
      onSpeakingChange,
    }));

    await act(async () => result.current.startSession(context));

    expect(requestMock).toHaveBeenCalledWith("/api/realtime/session", expect.objectContaining({
      method: "POST",
    }));
    expect(session.connect).toHaveBeenCalledWith({
      apiKey: "ephemeral-secret",
      model: "server-selected-model",
    });
    expect(session.transport.requestResponse).toHaveBeenCalledOnce();
    expect(session.transport.requestResponse).toHaveBeenCalledWith({
      output_modalities: ["audio"],
    });
    expect(onSessionStart).toHaveBeenCalledOnce();
    expect(result.current.isActive).toBe(true);

    act(() => {
      callbacks.onSpeakingChange?.(true);
      callbacks.onSpeakingChange?.(true);
    });
    expect(onSpeakingChange).toHaveBeenCalledTimes(1);
    expect(result.current.isTutorSpeaking).toBe(true);

    act(() => {
      callbacks.onEndTool?.(true, "word_correct", "tutor_tool");
      callbacks.onEndTool?.(true, "word_correct", "tutor_tool");
    });
    expect(onSessionEnd).toHaveBeenCalledOnce();
    expect(onSessionEnd).toHaveBeenCalledWith(
      true,
      "word_correct",
      "tutor_tool",
      expect.objectContaining({
        connectionSuccess: true,
        sessionConfigurationSuccess: true,
        clientSetupMs: expect.any(Number),
        firstAudioMs: expect.any(Number),
        errorCategory: "",
      }),
    );
    expect(session.close).toHaveBeenCalledOnce();
    expect(result.current.isActive).toBe(false);
    expect(result.current.isTutorSpeaking).toBe(false);
  });

  it("closes and reports an active session once when the browser component unmounts", async () => {
    const onSessionEnd = vi.fn();
    const { result, unmount } = renderHook(() => useClientRealtimeTutor({ onSessionEnd }));
    await act(async () => result.current.startSession(context));

    unmount();

    expect(session.close).toHaveBeenCalledOnce();
    expect(onSessionEnd).toHaveBeenCalledOnce();
    expect(onSessionEnd).toHaveBeenCalledWith(
      false,
      "browser_unmount",
      "none",
      expect.objectContaining({ connectionSuccess: true }),
    );
  });

  it("cancels an in-flight startup and ignores its late response after unmount", async () => {
    let resolveRequest: ((value: SessionResponse) => void) | undefined;
    requestMock.mockReturnValueOnce(new Promise<SessionResponse>((resolve) => {
      resolveRequest = resolve;
    }));
    const onSessionEnd = vi.fn();
    const { result, unmount } = renderHook(() => useClientRealtimeTutor({ onSessionEnd }));
    let startPromise: Promise<void> | undefined;

    act(() => {
      startPromise = result.current.startSession(context);
    });
    const requestOptions = requestMock.mock.calls[0]?.[1];
    expect(requestOptions?.signal?.aborted).toBe(false);

    unmount();

    expect(requestOptions?.signal?.aborted).toBe(true);
    expect(onSessionEnd).toHaveBeenCalledOnce();
    expect(onSessionEnd).toHaveBeenCalledWith(
      false,
      "browser_unmount",
      "none",
      expect.objectContaining({
        connectionSuccess: false,
        sessionConfigurationSuccess: false,
      }),
    );

    await act(async () => {
      resolveRequest?.(sessionResponse());
      await startPromise;
    });
    expect(createSessionMock).not.toHaveBeenCalled();
    expect(onSessionEnd).toHaveBeenCalledOnce();
  });

  it("closes a connecting media transport once when unmounted", async () => {
    let resolveConnect: (() => void) | undefined;
    session.connect.mockReturnValueOnce(new Promise<undefined>((resolve) => {
      resolveConnect = () => resolve(undefined);
    }));
    const onSessionStart = vi.fn();
    const onSessionEnd = vi.fn();
    const { result, unmount } = renderHook(() => useClientRealtimeTutor({
      onSessionStart,
      onSessionEnd,
    }));
    let startPromise: Promise<void> | undefined;

    await act(async () => {
      startPromise = result.current.startSession(context);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(session.connect).toHaveBeenCalledOnce();

    unmount();
    expect(session.close).toHaveBeenCalledOnce();
    expect(onSessionEnd).toHaveBeenCalledWith(
      false,
      "browser_unmount",
      "none",
      expect.objectContaining({ connectionSuccess: false }),
    );

    await act(async () => {
      resolveConnect?.();
      await startPromise;
    });
    expect(session.close).toHaveBeenCalledOnce();
    expect(onSessionStart).not.toHaveBeenCalled();
    expect(onSessionEnd).toHaveBeenCalledOnce();
  });

  it("closes a partially constructed session and redacts a failed connection", async () => {
    const privateProviderMessage = "private-provider-response-fixture";
    session.connect.mockRejectedValueOnce(new Error(privateProviderMessage));
    const onSessionEnd = vi.fn();
    const { result } = renderHook(() => useClientRealtimeTutor({ onSessionEnd }));

    await act(async () => result.current.startSession(context));

    expect(session.close).toHaveBeenCalledOnce();
    expect(onSessionEnd).toHaveBeenCalledWith(
      false,
      "client_start_failed",
      "none",
      expect.objectContaining({
        connectionSuccess: false,
        sessionConfigurationSuccess: false,
        errorCategory: "client_start_failed",
      }),
    );
    expect(result.current.error).toBe("Unable to start Realtime tutoring");
    expect(result.current.error).not.toContain(privateProviderMessage);
  });

  it("interrupts for local-ASR success without duplicate closure or advancement signals", async () => {
    readRuntimeMetricsMock.mockImplementation((activeSession) => ({
      inputTokens: activeSession ? 18 : 0,
      cachedTokens: activeSession ? 4 : 0,
      reasoningTokens: activeSession ? 2 : 0,
      outputTokens: activeSession ? 6 : 0,
      inputAudioTokens: activeSession ? 11 : 0,
      cachedAudioTokens: activeSession ? 3 : 0,
      outputAudioTokens: activeSession ? 5 : 0,
      toolCalls: activeSession ? 2 : 0,
      validToolCalls: activeSession ? 2 : 0,
      semanticToolCalls: activeSession ? 1 : 0,
      duplicateToolCalls: 0,
      prematureWordSupply: false,
    }));
    const onSessionEnd = vi.fn();
    const { result } = renderHook(() => useClientRealtimeTutor({ onSessionEnd }));
    await act(async () => result.current.startSession(context));

    act(() => {
      callbacks.onSpeakingChange?.(true);
      result.current.interruptForSuccess();
      result.current.interruptForSuccess();
    });

    expect(session.interrupt).toHaveBeenCalledOnce();
    expect(session.close).toHaveBeenCalledOnce();
    expect(onSessionEnd).toHaveBeenCalledOnce();
    expect(onSessionEnd).toHaveBeenCalledWith(
      true,
      "asr_detected_correct",
      "local_asr",
      expect.objectContaining({
        interruptionStopMs: expect.any(Number),
        inputTokens: 18,
        cachedTokens: 4,
        toolCalls: 2,
        semanticToolCalls: 1,
      }),
    );
  });

  it("ends and closes an existing transport before replacing its session", async () => {
    const first = session;
    const replacement = new FakeSession();
    createSessionMock
      .mockReturnValueOnce(first as unknown as RealtimeSession)
      .mockReturnValueOnce(replacement as unknown as RealtimeSession);
    const onSessionEnd = vi.fn();
    const { result } = renderHook(() => useClientRealtimeTutor({ onSessionEnd }));
    await act(async () => result.current.startSession(context));

    await act(async () => result.current.startSession({ ...context, word: "chat", wordIndex: 5 }));

    expect(first.close).toHaveBeenCalledOnce();
    expect(onSessionEnd).toHaveBeenCalledTimes(1);
    expect(onSessionEnd).toHaveBeenCalledWith(
      false,
      "new_session",
      "none",
      expect.objectContaining({ connectionSuccess: true }),
    );
    expect(replacement.connect).toHaveBeenCalledOnce();
  });
});
