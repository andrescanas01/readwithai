/** Browser-side OpenAI Realtime tutor using an authenticated WebRTC secret. */

import { useCallback, useEffect, useRef, useState } from "react";
import type { RealtimeSession } from "@openai/agents/realtime";
import { apiRequest } from "../api/client";
import {
  createClientRealtimeSession,
  readClientRealtimeRuntimeMetrics,
  type ClientRealtimeRuntimeMetrics,
  type SessionResponse,
  type ToolCallEvent,
  type TutoringContext,
} from "./clientRealtimeSession";

export type { ToolCallEvent, TutoringContext } from "./clientRealtimeSession";

export interface ClientRealtimeTutorState {
  isActive: boolean;
  isConnecting: boolean;
  isTutorSpeaking: boolean;
  currentWord: string;
  error: string | null;
}

export interface UseClientRealtimeTutorOptions {
  onSessionStart?: () => void;
  onToolCall?: (event: ToolCallEvent) => void;
  onSessionEnd?: (
    success: boolean,
    reason: string,
    successSource: string,
    metrics: ClientRealtimeSessionMetrics,
  ) => void;
  onSpeakingChange?: (speaking: boolean) => void;
  onTranscript?: (text: string, isFinal: boolean) => void;
}

/** Bounded, content-free measurements returned to the trusted backend. */
export interface ClientRealtimeSessionMetrics extends ClientRealtimeRuntimeMetrics {
  connectionSuccess: boolean;
  sessionConfigurationSuccess: boolean;
  clientSetupMs?: number;
  firstAudioMs?: number;
  interruptionStopMs?: number;
  errorCategory: "" | "client_start_failed" | "client_transport_error";
}

const INITIAL_STATE: ClientRealtimeTutorState = {
  isActive: false,
  isConnecting: false,
  isTutorSpeaking: false,
  currentWord: "",
  error: null,
};

function initialMetrics(): ClientRealtimeSessionMetrics {
  return {
    ...readClientRealtimeRuntimeMetrics(null),
    connectionSuccess: false,
    sessionConfigurationSuccess: false,
    errorCategory: "",
  };
}

function monotonicNowMs(): number {
  return globalThis.performance?.now() ?? Date.now();
}

export function useClientRealtimeTutor(options: UseClientRealtimeTutorOptions = {}) {
  const { onSessionStart, onToolCall, onSessionEnd, onSpeakingChange, onTranscript } = options;
  const [state, setState] = useState<ClientRealtimeTutorState>(INITIAL_STATE);
  const sessionRef = useRef<RealtimeSession | null>(null);
  const closedSessionsRef = useRef(new WeakSet<RealtimeSession>());
  const mountedRef = useRef(true);
  const lifecycleEpochRef = useRef(0);
  const connectingRef = useRef(false);
  const requestAbortRef = useRef<AbortController | null>(null);
  const endNotifiedRef = useRef(false);
  const speakingRef = useRef(false);
  const metricsRef = useRef<ClientRealtimeSessionMetrics>(initialMetrics());
  const setupStartedAtRef = useRef<number | null>(null);
  const responseRequestedAtRef = useRef<number | null>(null);
  const interruptionRequestedAtRef = useRef<number | null>(null);
  const onSessionStartRef = useRef(onSessionStart);
  const onToolCallRef = useRef(onToolCall);
  const onSessionEndRef = useRef(onSessionEnd);
  const onSpeakingChangeRef = useRef(onSpeakingChange);
  const onTranscriptRef = useRef(onTranscript);

  useEffect(() => {
    onSessionStartRef.current = onSessionStart;
    onToolCallRef.current = onToolCall;
    onSessionEndRef.current = onSessionEnd;
    onSpeakingChangeRef.current = onSpeakingChange;
    onTranscriptRef.current = onTranscript;
  }, [onSessionStart, onToolCall, onSessionEnd, onSpeakingChange, onTranscript]);

  const captureRuntimeMetrics = useCallback((session: RealtimeSession | null) => {
    if (!session) return;
    metricsRef.current = {
      ...metricsRef.current,
      ...readClientRealtimeRuntimeMetrics(session),
    };
  }, []);

  const closeExactSession = useCallback((session: RealtimeSession, interrupt = false) => {
    if (closedSessionsRef.current.has(session)) return;
    closedSessionsRef.current.add(session);
    captureRuntimeMetrics(session);
    if (interrupt) {
      try {
        session.interrupt();
      } catch {
        console.error("[RealtimeTutor] Session interrupt failed");
      }
    }
    try {
      session.close();
    } catch {
      console.error("[RealtimeTutor] Session close failed");
    }
  }, [captureRuntimeMetrics]);

  const closeSession = useCallback((interrupt = false) => {
    const session = sessionRef.current;
    sessionRef.current = null;
    if (session) closeExactSession(session, interrupt);
  }, [closeExactSession]);

  const invalidateLifecycle = useCallback(() => {
    lifecycleEpochRef.current += 1;
    connectingRef.current = false;
    requestAbortRef.current?.abort();
    requestAbortRef.current = null;
  }, []);

  const notifySessionEnd = useCallback((success: boolean, reason: string, successSource: string) => {
    if (endNotifiedRef.current) return;
    endNotifiedRef.current = true;
    captureRuntimeMetrics(sessionRef.current);
    onSessionEndRef.current?.(
      success,
      reason,
      successSource,
      { ...metricsRef.current },
    );
  }, [captureRuntimeMetrics]);

  const updateSpeaking = useCallback((speaking: boolean) => {
    if (speakingRef.current === speaking) return;
    speakingRef.current = speaking;
    const now = monotonicNowMs();
    if (
      speaking
      && metricsRef.current.firstAudioMs === undefined
      && responseRequestedAtRef.current !== null
    ) {
      metricsRef.current.firstAudioMs = Math.max(
        0,
        now - responseRequestedAtRef.current,
      );
    }
    if (!speaking && interruptionRequestedAtRef.current !== null) {
      metricsRef.current.interruptionStopMs = Math.max(
        0,
        now - interruptionRequestedAtRef.current,
      );
      interruptionRequestedAtRef.current = null;
    }
    setState((previous) => ({ ...previous, isTutorSpeaking: speaking }));
    onSpeakingChangeRef.current?.(speaking);
  }, []);

  const startSession = useCallback(
    async (context: TutoringContext) => {
      if ((sessionRef.current || connectingRef.current) && !endNotifiedRef.current) {
        notifySessionEnd(false, "new_session", "none");
      }
      invalidateLifecycle();
      closeSession();
      updateSpeaking(false);
      endNotifiedRef.current = false;
      metricsRef.current = initialMetrics();
      setupStartedAtRef.current = monotonicNowMs();
      responseRequestedAtRef.current = null;
      interruptionRequestedAtRef.current = null;
      setState({ ...INITIAL_STATE, isConnecting: true, currentWord: context.word });
      const lifecycleEpoch = lifecycleEpochRef.current;
      const requestController = new AbortController();
      requestAbortRef.current = requestController;
      connectingRef.current = true;
      let session: RealtimeSession | null = null;
      const isCurrentLifecycle = () => (
        mountedRef.current && lifecycleEpochRef.current === lifecycleEpoch
      );

      try {
        const sessionData = await apiRequest<SessionResponse>("/api/realtime/session", {
          method: "POST",
          signal: requestController.signal,
          body: {
            word: context.word,
            word_index: context.wordIndex,
            attempts: context.attempts,
            weak_phonemes: context.weakPhonemes,
            phoneme_history_summary: context.phonemeHistorySummary,
            tools_already_tried: context.toolsAlreadyTried,
            story_title: context.storyTitle,
            story_context: context.storyContext,
          },
        });
        if (!isCurrentLifecycle()) return;
        session = createClientRealtimeSession(context, sessionData, {
          onToolCall: (event) => {
            if (isCurrentLifecycle()) onToolCallRef.current?.(event);
          },
          onEndTool: (success, reason, successSource) => {
            if (!isCurrentLifecycle()) return;
            notifySessionEnd(success, reason, successSource);
            invalidateLifecycle();
            closeSession();
            updateSpeaking(false);
            setState((previous) => ({ ...previous, isActive: false, isTutorSpeaking: false }));
          },
          onSpeakingChange: (speaking) => {
            if (isCurrentLifecycle()) updateSpeaking(speaking);
          },
          onTranscript: (text, isFinal) => {
            if (isCurrentLifecycle()) onTranscriptRef.current?.(text, isFinal);
          },
          onTransportError: () => {
            if (!isCurrentLifecycle()) return;
            metricsRef.current.errorCategory = "client_transport_error";
            console.error("[RealtimeTutor] Session transport error");
            closeSession();
            invalidateLifecycle();
            updateSpeaking(false);
            setState((previous) => ({
              ...previous,
              error: "Realtime session error",
              isActive: false,
              isConnecting: false,
              isTutorSpeaking: false,
            }));
            notifySessionEnd(false, "client_transport_error", "none");
          },
        });
        sessionRef.current = session;

        await session.connect({ apiKey: sessionData.client_secret, model: sessionData.model });
        if (!isCurrentLifecycle()) {
          if (sessionRef.current === session) sessionRef.current = null;
          closeExactSession(session);
          return;
        }
        metricsRef.current.connectionSuccess = true;
        const requestResponse = session.transport.requestResponse;
        if (!requestResponse) throw new Error("Realtime transport cannot request a response");
        responseRequestedAtRef.current = monotonicNowMs();
        requestResponse.call(session.transport, {
          output_modalities: sessionData.session_config.output_modalities,
        });
        metricsRef.current.sessionConfigurationSuccess = true;
        if (setupStartedAtRef.current !== null) {
          metricsRef.current.clientSetupMs = Math.max(
            0,
            monotonicNowMs() - setupStartedAtRef.current,
          );
        }
        connectingRef.current = false;
        requestAbortRef.current = null;
        setState((previous) => ({ ...previous, isActive: true, isConnecting: false }));
        onSessionStartRef.current?.();
      } catch (error) {
        if (!isCurrentLifecycle()) {
          if (session && sessionRef.current === session) sessionRef.current = null;
          if (session) closeExactSession(session);
          return;
        }
        connectingRef.current = false;
        requestAbortRef.current = null;
        metricsRef.current.errorCategory = "client_start_failed";
        console.error("[RealtimeTutor] Session startup failed");
        closeSession();
        updateSpeaking(false);
        setState({
          ...INITIAL_STATE,
          currentWord: context.word,
          error: error instanceof Error && error.name === "AbortError"
            ? "Realtime session cancelled"
            : "Unable to start Realtime tutoring",
        });
        notifySessionEnd(false, "client_start_failed", "none");
      }
    },
    [
      closeExactSession,
      closeSession,
      invalidateLifecycle,
      notifySessionEnd,
      updateSpeaking,
    ],
  );

  const endSession = useCallback(
    (reason = "manual") => {
      invalidateLifecycle();
      closeSession();
      updateSpeaking(false);
      setState(INITIAL_STATE);
      notifySessionEnd(false, reason, "none");
    },
    [closeSession, invalidateLifecycle, notifySessionEnd, updateSpeaking],
  );

  const interruptForSuccess = useCallback(() => {
    if (speakingRef.current) {
      interruptionRequestedAtRef.current = monotonicNowMs();
    }
    invalidateLifecycle();
    closeSession(true);
    updateSpeaking(false);
    setState(INITIAL_STATE);
    notifySessionEnd(true, "asr_detected_correct", "local_asr");
  }, [closeSession, invalidateLifecycle, notifySessionEnd, updateSpeaking]);

  const setMuted = useCallback((muted: boolean) => {
    sessionRef.current?.mute(muted);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      if ((sessionRef.current || connectingRef.current) && !endNotifiedRef.current) {
        notifySessionEnd(false, "browser_unmount", "none");
      }
      mountedRef.current = false;
      invalidateLifecycle();
      closeSession();
    };
  }, [closeSession, invalidateLifecycle, notifySessionEnd]);

  return { ...state, startSession, endSession, interruptForSuccess, setMuted };
}

export default useClientRealtimeTutor;
