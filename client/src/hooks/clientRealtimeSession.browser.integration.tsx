import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { SessionResponse, TutoringContext } from "./clientRealtimeSession";
import { useClientRealtimeTutor } from "./useClientRealtimeTutor";

interface AuthResponse {
  user_id: number;
  token: string;
}

const apiBase = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";
const liveEnabled = import.meta.env.VITE_RUN_REALTIME_BROWSER_INTEGRATION === "1";

const context: TutoringContext = {
  word: "ship",
  wordIndex: 0,
  attempts: 2,
  storyTitle: "Synthetic browser smoke",
  storyContext: "Synthetic test context with no personal data.",
};

async function fetchJson<T>(path: string, init: RequestInit): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, init);
  if (!response.ok) {
    throw new Error(`Local smoke endpoint failed with HTTP ${response.status}`);
  }
  return response.json() as Promise<T>;
}

describe.skipIf(!liveEnabled)("live browser Realtime WebRTC", () => {
  it("connects with a backend-issued secret, receives audio, and closes once", async () => {
    const username = `realtime-browser-${Date.now()}-${crypto.randomUUID().slice(0, 8)}`;
    const auth = await fetchJson<AuthResponse>("/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password: "synthetic-smoke-password" }),
    });
    localStorage.setItem("auth_token", auth.token);

    const onSessionStart = vi.fn();
    const onSessionEnd = vi.fn();
    const onSpeakingChange = vi.fn();
    const { result, unmount } = renderHook(() => useClientRealtimeTutor({
      onSessionStart,
      onSessionEnd,
      onSpeakingChange,
    }));

    try {
      await act(async () => result.current.startSession(context));

      expect(result.current.error).toBeNull();
      expect(result.current.isActive).toBe(true);
      expect(onSessionStart).toHaveBeenCalledOnce();
      await waitFor(
        () => expect(onSpeakingChange).toHaveBeenCalledWith(true),
        { timeout: 20_000 },
      );

      act(() => result.current.interruptForSuccess());
      await waitFor(() => expect(onSessionEnd).toHaveBeenCalledOnce());
      expect(onSessionEnd).toHaveBeenCalledWith(
        true,
        "asr_detected_correct",
        "local_asr",
        expect.objectContaining({
          connectionSuccess: true,
          sessionConfigurationSuccess: true,
          clientSetupMs: expect.any(Number),
          firstAudioMs: expect.any(Number),
          interruptionStopMs: expect.any(Number),
          errorCategory: "",
        }),
      );
      expect(result.current.isActive).toBe(false);
    } finally {
      unmount();
      localStorage.removeItem("auth_token");
      await fetch(`${apiBase}/auth/logout`, {
        method: "POST",
        headers: { Authorization: `Bearer ${auth.token}` },
      });
    }
  });

  it("receives the backend-owned GA model contract before connecting", async () => {
    const username = `realtime-contract-${Date.now()}-${crypto.randomUUID().slice(0, 8)}`;
    const auth = await fetchJson<AuthResponse>("/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password: "synthetic-smoke-password" }),
    });
    try {
      const response = await fetchJson<SessionResponse>("/api/realtime/session", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${auth.token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          word: context.word,
          word_index: context.wordIndex,
          attempts: context.attempts,
          story_title: context.storyTitle,
          story_context: context.storyContext,
        }),
      });

      expect(response.client_secret).toBeTruthy();
      expect(response.model).toBe("gpt-realtime-2.1");
      expect(response.protocol_version).toBe("openai_realtime_ga_2026_05");
      expect(response.session_config.audio.input.format).toEqual({
        type: "audio/pcm",
        rate: 24000,
      });
      expect(response.session_config.audio.output.voice).toBe(response.voice);
    } finally {
      await fetch(`${apiBase}/auth/logout`, {
        method: "POST",
        headers: { Authorization: `Bearer ${auth.token}` },
      });
    }
  });
});
