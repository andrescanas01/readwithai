import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ClientRealtimeSessionMetrics } from "./useClientRealtimeTutor";
import {
  progressErrors,
  readResume,
  readingCheckpointSchema,
  storeResume,
  type ReadingCheckpoint,
  type ResumeCredentials,
} from "../features/reading/contracts";

type TutorMessage = {
  type: "tutor";
  helperType: string;
  message: string;
};

type TutorActionMessage = {
  type: "tutor_action";
  action: string;
  payload: any;
};

type TranscriptionMessage = {
  type: "transcription";
  word: string;
  expected: string;
  correct: boolean;
  similarity: number;
  currentIndex: number;
  complete: boolean;
  celebrate?: boolean;
  checkpoint?: unknown;
};

type ManualProgressMessage = {
  type: "manual_progress";
  currentIndex: number;
  complete: boolean;
  advanced: boolean;
  checkpoint?: unknown;
};

type TranscriptionDeltaMessage = {
  type: "transcription_delta";
  delta: string;
};

type TranscriptionUpdateMessage = {
  type: "transcription_update";
  text: string;
};

type TranscriptionCompletedMessage = {
  type: "transcription_completed";
  transcript: string;
};

type RealtimeModeStartMessage = {
  type: "realtime_mode_start";
  client_side?: boolean;
  word: string;
  word_index: number;
  attempts?: number;
  phoneme_history_summary?: string;
  tools_already_tried?: string[];
  story_title?: string;
  story_context?: string;
};

type RealtimeModeEndMessage = {
  type: "realtime_mode_end";
  success: boolean;
  reason: string;
};

type RealtimeAudioMessage = {
  type: "realtime_audio";
  audio: string;
  format: string;
};

type RealtimeAudioDoneMessage = {
  type: "realtime_audio_done";
};

type ClientRealtimeInterruptMessage = {
  type: "client_realtime_interrupt";
  reason: string;
};

type SessionConfigMessage = {
  type: "session_config";
  realtime_tutoring_enabled: boolean;
  azure_pronunciation_enabled: boolean;
  realtime_client_side: boolean;
  story_id?: string;
  story_content?: string;
  checkpoint?: unknown;
  resume_token?: string;
};

type ServerErrorMessage = { type: "error"; message: string; code?: string };
type ServerMessage =
  | { type: "checkpoint"; checkpoint: unknown }
  | TutorMessage
  | TutorActionMessage
  | TranscriptionMessage
  | ManualProgressMessage
  | TranscriptionDeltaMessage
  | TranscriptionUpdateMessage
  | TranscriptionCompletedMessage
  | RealtimeModeStartMessage
  | RealtimeModeEndMessage
  | RealtimeAudioMessage
  | RealtimeAudioDoneMessage
  | ClientRealtimeInterruptMessage
  | SessionConfigMessage
  | ServerErrorMessage;

export type ClientRealtimeStartContext = {
  word: string;
  wordIndex: number;
  attempts: number;
  phonemeHistorySummary?: string;
  toolsAlreadyTried?: string[];
  storyTitle: string;
  storyContext: string;
};

export type RealtimeModeState = {
  active: boolean;
  word: string;
  wordIndex: number;
};

export type SessionConfig = {
  realtimeTutoringEnabled: boolean;
  azurePronunciationEnabled: boolean;
  realtimeClientSide: boolean;
};

type UseRealtimeTutorOptions = {
  storyId: string;
  enabled?: boolean;
  expectedStory?: string;
  learnerId?: number;
  onRealtimeAudio?: (base64Audio: string) => void;
  onRealtimeAudioDone?: () => void;
};

export function useRealtimeTutor({
  storyId,
  enabled = true,
  expectedStory,
  learnerId,
  onRealtimeAudio,
  onRealtimeAudioDone,
}: UseRealtimeTutorOptions) {
  const [messages, setMessages] = useState<ServerMessage[]>([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [isConnected, setIsConnected] = useState(false);
  const [connectionState, setConnectionState] = useState<
    "idle" | "connecting" | "connected" | "reconnecting" | "failed"
  >("idle");
  const [connectionError, setConnectionError] = useState<string | null>(null);
  const [connectionAttempt, setConnectionAttempt] = useState(0);
  const [connectionIssue, setConnectionIssue] = useState<string | null>(null);
  const [checkpoint, setCheckpoint] = useState<ReadingCheckpoint | null>(null);
  const [resumedComplete, setResumedComplete] = useState(false);
  const checkpointRef = useRef<ReadingCheckpoint | null>(null);
  const resumeRef = useRef<ResumeCredentials | null>(null);
  const scopeRef = useRef("");
  const intentRef = useRef<{
    reread?: boolean;
    takeOver?: boolean;
    requestId: string;
  } | null>(null);
  const recordingRef = useRef(false);
  const [isAdvancingManually, setIsAdvancingManually] = useState(false);
  const currentIndexRef = useRef(0);
  const completeRef = useRef(false);
  const manualAdvancePendingRef = useRef(false);
  const [processingState, setProcessingState] = useState<
    "idle" | "listening" | "processing" | "transcribing"
  >("idle");
  const [partialTranscript, setPartialTranscript] = useState("");
  const [realtimeMode, setRealtimeMode] = useState<RealtimeModeState>({
    active: false,
    word: "",
    wordIndex: -1,
  });
  const [sessionConfig, setSessionConfig] = useState<SessionConfig>({
    realtimeTutoringEnabled: false,
    azurePronunciationEnabled: false,
    realtimeClientSide: false,
  });
  const [clientRealtimeStart, setClientRealtimeStart] =
    useState<ClientRealtimeStartContext | null>(null);
  const [clientRealtimeInterruptToken, setClientRealtimeInterruptToken] =
    useState(0);
  const [clientRealtimeInterruptReason, setClientRealtimeInterruptReason] =
    useState("");
  const wsRef = useRef<WebSocket | null>(null);
  const onRealtimeAudioRef = useRef(onRealtimeAudio);
  const onRealtimeAudioDoneRef = useRef(onRealtimeAudioDone);

  // Keep callback refs up to date
  useEffect(() => {
    onRealtimeAudioRef.current = onRealtimeAudio;
  }, [onRealtimeAudio]);

  useEffect(() => {
    onRealtimeAudioDoneRef.current = onRealtimeAudioDone;
  }, [onRealtimeAudioDone]);

  useEffect(() => {
    const scope = `${learnerId}:${storyId}`;
    if (scopeRef.current !== scope) {
      scopeRef.current = scope;
      checkpointRef.current = null;
      setCheckpoint(null);
      setResumedComplete(false);
      resumeRef.current =
        learnerId === undefined ? null : readResume(learnerId, storyId);
      intentRef.current = { requestId: crypto.randomUUID() };
    }
    if (!enabled) {
      setConnectionState("idle");
      return;
    }
    let disposed = false;
    let retries = 0;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let connectionTimer: ReturnType<typeof setTimeout> | undefined;
    setConnectionError(null);
    setConnectionIssue(null);
    const baseUrl =
      import.meta.env.VITE_SERVER_WS_URL ?? "http://localhost:8000";
    const normalized = baseUrl.replace(/\/$/, "");
    const wsProtocol = normalized.startsWith("https") ? "wss" : "ws";
    function connect() {
      if (disposed) return;
      const query = new URLSearchParams({ story_id: storyId });
      const authToken = localStorage.getItem("auth_token");
      if (authToken) query.set("token", authToken);
      if (learnerId !== undefined) {
        query.set("progress_version", "1");
        if (resumeRef.current) {
          query.set("resume_attempt_id", resumeRef.current.attempt_id);
          query.set("resume_token", resumeRef.current.resume_token);
        }
        const intent = intentRef.current;
        if (intent) {
          query.set("start_request_id", intent.requestId);
          if (intent.reread) query.set("reread", "true");
          if (intent.takeOver) query.set("take_over", "true");
        }
      }
      const wsUrl = `${normalized.replace(/^https?/, wsProtocol)}/ws/session?${query.toString()}`;
      setConnectionState(retries ? "reconnecting" : "connecting");
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;
      let terminalIssue: string | null = null;
      let configured = false;
      const rejectCheckpoint = () => {
        terminalIssue = "invalid_checkpoint";
        setConnectionIssue(terminalIssue);
        setConnectionError(progressErrors[terminalIssue]);
        ws.close(4409);
      };
      const acceptCheckpoint = (raw: unknown, initial = false): boolean => {
        const parsed = readingCheckpointSchema.safeParse(raw);
        if (
          !parsed.success ||
          parsed.data.story_id !== storyId ||
          (expectedStory !== undefined &&
            parsed.data.word_count !== expectedStory.trim().split(/\s+/).length)
        ) {
          rejectCheckpoint();
          return false;
        }
        const next = parsed.data;
        const previous = checkpointRef.current;
        if (!initial && previous) {
          if (
            next.attempt_id !== previous.attempt_id ||
            next.story_version !== previous.story_version
          ) {
            rejectCheckpoint();
            return false;
          }
          if (next.sequence < previous.sequence) return false;
          if (
            next.current_index < previous.current_index ||
            (next.sequence === previous.sequence &&
              next.current_index !== previous.current_index)
          ) {
            rejectCheckpoint();
            return false;
          }
        }
        checkpointRef.current = next;
        setCheckpoint(next);
        currentIndexRef.current = next.current_index;
        completeRef.current = next.complete;
        setCurrentIndex(next.current_index);
        return true;
      };
      connectionTimer = setTimeout(() => {
        if (disposed || wsRef.current !== ws) return;
        setConnectionError(
          "The reading connection took too long. Trying again…",
        );
        ws.close();
      }, 5000);

      ws.addEventListener("open", () => {
        if (disposed || wsRef.current !== ws) return;
        if (expectedStory === undefined && learnerId === undefined) {
          configured = true;
          clearTimeout(connectionTimer);
          setIsConnected(true);
          setConnectionState("connected");
        }
      });
      ws.addEventListener("close", (event) => {
        if (disposed || wsRef.current !== ws) return;
        clearTimeout(connectionTimer);
        wsRef.current = null;
        recordingRef.current = false;
        setIsConnected(false);
        setMessages([]);
        setProcessingState("idle");
        setPartialTranscript("");
        setRealtimeMode({ active: false, word: "", wordIndex: -1 });
        setClientRealtimeStart(null);
        manualAdvancePendingRef.current = false;
        setIsAdvancingManually(false);
        if ([4401, 4403, 4404, 4409].includes(event.code)) {
          setConnectionState("failed");
          setConnectionError(
            terminalIssue
              ? (progressErrors[terminalIssue] ??
                  "This reading session needs attention. Retry connection or go back home.")
              : event.code === 4401
                ? "Your sign-in expired. Go back home and sign in again."
                : "This reading session is unavailable or has changed. Reload the story or go back home.",
          );
          return;
        }
        if (retries >= 3) {
          setConnectionState("failed");
          setConnectionError(
            "We couldn't reconnect. Check the connection, then choose Retry connection.",
          );
          return;
        }
        setConnectionState("reconnecting");
        setConnectionError(
          "The connection was interrupted. Reconnecting; reading is paused.",
        );
        retryTimer = setTimeout(connect, 500 * 2 ** retries++);
      });
      ws.addEventListener("message", (event) => {
        if (disposed || wsRef.current !== ws) return;
        let data: ServerMessage;
        try {
          data = JSON.parse(event.data) as ServerMessage;
          if (
            !data ||
            typeof data !== "object" ||
            typeof data.type !== "string"
          )
            return;
        } catch {
          return;
        }
        if (data.type === "error") {
          terminalIssue = data.code ?? "session_unavailable";
          setConnectionIssue(terminalIssue);
          setConnectionError(
            progressErrors[terminalIssue] ??
              "The reading session couldn't continue. Reload the story or go back home.",
          );
          ws.close(4409);
          return;
        }
        if (data.type !== "session_config" && !configured) return;
        if (
          learnerId !== undefined &&
          (data.type === "checkpoint" ||
            data.type === "transcription" ||
            data.type === "manual_progress")
        ) {
          if (!acceptCheckpoint(data.checkpoint)) return;
          if (data.type === "manual_progress") {
            manualAdvancePendingRef.current = false;
            setIsAdvancingManually(false);
          }
        }
        if (
          !recordingRef.current &&
          [
            "tutor",
            "tutor_action",
            "transcription",
            "manual_progress",
            "realtime_audio",
            "realtime_mode_start",
          ].includes(data.type)
        )
          return;
        if (
          (data.type === "transcription" || data.type === "manual_progress") &&
          (!Number.isInteger(data.currentIndex) ||
            data.currentIndex < 0 ||
            typeof data.complete !== "boolean")
        )
          return;
        setMessages((prev) => [...prev, data]);

        if (data.type === "transcription" || data.type === "manual_progress") {
          if (learnerId === undefined) {
            currentIndexRef.current = data.currentIndex;
            completeRef.current = data.complete;
            setCurrentIndex(data.currentIndex);
          }
          setProcessingState("idle");
          setPartialTranscript("");

          if (data.type === "manual_progress") {
            manualAdvancePendingRef.current = false;
            setIsAdvancingManually(false);
            setRealtimeMode({ active: false, word: "", wordIndex: -1 });
            setClientRealtimeStart(null);
          }

          // If the word was read correctly (or we advanced), clear previous tutor messages/actions
          // so the coach corner feels fresh for the new word.
          if (data.type === "manual_progress" || data.correct) {
            setMessages((prev) =>
              prev.filter(
                (m) =>
                  m.type === "transcription" ||
                  m.type === "transcription_completed",
              ),
            );
          }
        } else if (data.type === "transcription_delta") {
          setProcessingState("transcribing");
          setPartialTranscript((prev) => prev + data.delta);
        } else if (data.type === "transcription_update") {
          setProcessingState("transcribing");
          setPartialTranscript(data.text);
        } else if (data.type === "transcription_completed") {
          setProcessingState("processing");
          setPartialTranscript(data.transcript);
        } else if (data.type === "realtime_mode_start") {
          setRealtimeMode({
            active: true,
            word: data.word,
            wordIndex: data.word_index,
          });
          setClientRealtimeStart(
            data.client_side
              ? {
                  word: data.word,
                  wordIndex: data.word_index,
                  attempts: data.attempts ?? 0,
                  phonemeHistorySummary: data.phoneme_history_summary,
                  toolsAlreadyTried: data.tools_already_tried,
                  storyTitle: data.story_title ?? "",
                  storyContext: data.story_context ?? "",
                }
              : null,
          );
          setProcessingState("listening");
        } else if (data.type === "realtime_mode_end") {
          setRealtimeMode({
            active: false,
            word: "",
            wordIndex: -1,
          });
          setClientRealtimeStart(null);
          setProcessingState("idle");
        } else if (data.type === "client_realtime_interrupt") {
          setClientRealtimeInterruptReason(data.reason);
          setClientRealtimeInterruptToken((value) => value + 1);
        } else if (data.type === "realtime_audio") {
          // Forward audio to the callback for playback
          console.log(
            `[RealtimeTutor] Received realtime_audio: ${data.audio.length} chars`,
          );
          if (onRealtimeAudioRef.current) {
            onRealtimeAudioRef.current(data.audio);
          } else {
            console.warn("[RealtimeTutor] No audio callback registered!");
          }
        } else if (data.type === "realtime_audio_done") {
          // Tutor finished speaking - signal frontend to resume audio capture
          console.log(
            "[RealtimeTutor] Received realtime_audio_done - tutor finished speaking",
          );
          if (onRealtimeAudioDoneRef.current) {
            onRealtimeAudioDoneRef.current();
          }
        } else if (data.type === "session_config") {
          if (
            expectedStory !== undefined &&
            (data.story_id !== storyId ||
              typeof data.story_content !== "string" ||
              data.story_content.trim().split(/\s+/).join(" ") !==
                expectedStory.trim().split(/\s+/).join(" "))
          ) {
            terminalIssue = "story_changed";
            setConnectionIssue(terminalIssue);
            ws.close(4409);
            return;
          }
          if (learnerId !== undefined) {
            if (
              typeof data.resume_token !== "string" ||
              data.resume_token.length < 16 ||
              !acceptCheckpoint(data.checkpoint, true)
            ) {
              rejectCheckpoint();
              return;
            }
            const saved = checkpointRef.current!;
            resumeRef.current = {
              attempt_id: saved.attempt_id,
              resume_token: data.resume_token,
            };
            storeResume(learnerId, storyId, resumeRef.current);
            setResumedComplete(saved.complete);
            intentRef.current = null;
          } else {
            currentIndexRef.current = 0;
            completeRef.current = false;
            setCurrentIndex(0);
          }
          configured = true;
          clearTimeout(connectionTimer);
          setIsConnected(true);
          setConnectionState("connected");
          setConnectionError(
            retries
              ? learnerId !== undefined
                ? "Connected again. Your saved place is ready. Choose Start Reading to continue."
                : "Connected again. Choose Start Reading to restart this story."
              : null,
          );
          setConnectionIssue(null);
          setSessionConfig({
            realtimeTutoringEnabled: data.realtime_tutoring_enabled,
            azurePronunciationEnabled: data.azure_pronunciation_enabled,
            realtimeClientSide: data.realtime_client_side ?? false,
          });
        }
      });
    }
    connect();

    return () => {
      disposed = true;
      clearTimeout(retryTimer);
      clearTimeout(connectionTimer);
      recordingRef.current = false;
      const ws = wsRef.current;
      wsRef.current = null;
      if (ws?.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "end_session" }));
      }
      ws?.close();
      setMessages([]);
      setCurrentIndex(0);
      setIsConnected(false);
      currentIndexRef.current = 0;
      completeRef.current = false;
      manualAdvancePendingRef.current = false;
      setIsAdvancingManually(false);
    };
  }, [storyId, enabled, expectedStory, learnerId, connectionAttempt]);

  const retryConnection = useCallback(
    () => setConnectionAttempt((value) => value + 1),
    [],
  );

  const takeOverReading = useCallback(() => {
    resumeRef.current = null;
    if (learnerId !== undefined) storeResume(learnerId, storyId, null);
    intentRef.current = { takeOver: true, requestId: crypto.randomUUID() };
    setConnectionAttempt((value) => value + 1);
  }, [learnerId, storyId]);

  const rereadStory = useCallback(() => {
    intentRef.current = { reread: true, requestId: crypto.randomUUID() };
    setResumedComplete(false);
    setConnectionAttempt((value) => value + 1);
  }, []);

  const advanceCurrentWord = useCallback((): boolean => {
    const ws = wsRef.current;
    if (
      ws?.readyState !== WebSocket.OPEN ||
      manualAdvancePendingRef.current ||
      completeRef.current
    ) {
      return false;
    }
    manualAdvancePendingRef.current = true;
    setIsAdvancingManually(true);
    ws.send(
      JSON.stringify({
        type: "manual_advance",
        currentIndex: currentIndexRef.current,
      }),
    );
    return true;
  }, []);

  const sendAudioChunk = useCallback((base64: string) => {
    if (
      !recordingRef.current ||
      !wsRef.current ||
      wsRef.current.readyState !== WebSocket.OPEN
    ) {
      return;
    }
    setProcessingState("listening");
    wsRef.current.send(JSON.stringify({ type: "audio_chunk", data: base64 }));
  }, []);

  const sendTutorPlaybackState = useCallback((playing: boolean) => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      return;
    }
    wsRef.current.send(JSON.stringify({ type: "tutor_playback", playing }));
  }, []);

  const sendClientRealtimeStarted = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "client_realtime_started" }));
    }
  }, []);

  const sendClientRealtimeTool = useCallback(
    (name: string, args: Record<string, unknown>) => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(
          JSON.stringify({ type: "client_realtime_tool", name, args }),
        );
      }
    },
    [],
  );

  const sendClientRealtimeEnd = useCallback(
    (
      success: boolean,
      reason: string,
      successSource: string,
      metrics: ClientRealtimeSessionMetrics,
    ) => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(
          JSON.stringify({
            type: "client_realtime_end",
            success,
            reason,
            success_source: successSource,
            metrics: {
              connection_success: metrics.connectionSuccess,
              session_configuration_success:
                metrics.sessionConfigurationSuccess,
              client_setup_ms: metrics.clientSetupMs,
              first_audio_ms: metrics.firstAudioMs,
              interruption_stop_ms: metrics.interruptionStopMs,
              input_tokens: metrics.inputTokens,
              cached_tokens: metrics.cachedTokens,
              reasoning_tokens: metrics.reasoningTokens,
              output_tokens: metrics.outputTokens,
              input_audio_tokens: metrics.inputAudioTokens,
              cached_audio_tokens: metrics.cachedAudioTokens,
              output_audio_tokens: metrics.outputAudioTokens,
              tool_calls: metrics.toolCalls,
              valid_tool_calls: metrics.validToolCalls,
              semantic_tool_calls: metrics.semanticToolCalls,
              duplicate_tool_calls: metrics.duplicateToolCalls,
              premature_word_supply: metrics.prematureWordSupply,
              error_category: metrics.errorCategory,
            },
          }),
        );
      }
    },
    [],
  );

  const commitAudio = useCallback(() => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      return;
    }
    setProcessingState("processing");
    wsRef.current.send(JSON.stringify({ type: "audio_commit" }));
  }, []);

  const startRecordingSignal = useCallback(() => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      return;
    }
    recordingRef.current = true;
    wsRef.current.send(JSON.stringify({ type: "start_recording" }));
  }, []);

  const stopRecordingSignal = useCallback(() => {
    recordingRef.current = false;
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      return;
    }
    wsRef.current.send(JSON.stringify({ type: "stop_recording" }));
  }, []);

  const requestHelp = useCallback(() => {
    if (
      !recordingRef.current ||
      completeRef.current ||
      wsRef.current?.readyState !== WebSocket.OPEN
    )
      return;
    wsRef.current.send(
      JSON.stringify({
        type: "request_help",
        currentIndex: currentIndexRef.current,
      }),
    );
    setProcessingState("processing");
  }, []);

  const resetSession = useCallback(() => {
    if (learnerId !== undefined) {
      retryConnection();
      return;
    }
    setMessages([]);
    setCurrentIndex(0);
    setProcessingState("idle");
    setPartialTranscript("");
    currentIndexRef.current = 0;
    completeRef.current = false;
    manualAdvancePendingRef.current = false;
    setIsAdvancingManually(false);
  }, [learnerId, retryConnection]);

  const tutorMessages = useMemo(
    () => messages.filter((msg): msg is TutorMessage => msg.type === "tutor"),
    [messages],
  );

  const tutorActions = useMemo(
    () =>
      messages.filter(
        (msg): msg is TutorActionMessage => msg.type === "tutor_action",
      ),
    [messages],
  );

  const transcriptionEvents = useMemo(
    () =>
      messages.filter(
        (msg): msg is TranscriptionMessage => msg.type === "transcription",
      ),
    [messages],
  );

  return {
    sendAudioChunk,
    advanceCurrentWord,
    isAdvancingManually,
    commitAudio,
    startRecordingSignal,
    stopRecordingSignal,
    sendTutorPlaybackState,
    sendClientRealtimeStarted,
    sendClientRealtimeTool,
    sendClientRealtimeEnd,
    resetSession,
    tutorMessages,
    tutorActions,
    transcriptionEvents,
    currentIndex,
    isConnected,
    connectionState,
    connectionError,
    connectionIssue,
    checkpoint,
    resumedComplete,
    takeOverReading,
    rereadStory,
    retryConnection,
    requestHelp,
    processingState,
    partialTranscript,
    realtimeMode,
    sessionConfig,
    clientRealtimeStart,
    clientRealtimeInterruptToken,
    clientRealtimeInterruptReason,
  };
}
