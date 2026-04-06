import { useCallback, useEffect, useMemo, useRef, useState } from "react";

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
  word: string;
  word_index: number;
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

type SessionConfigMessage = {
  type: "session_config";
  realtime_tutoring_enabled: boolean;
  azure_pronunciation_enabled: boolean;
  realtime_client_side: boolean;
};

type ServerMessage = TutorMessage | TutorActionMessage | TranscriptionMessage | TranscriptionDeltaMessage | TranscriptionUpdateMessage | TranscriptionCompletedMessage | RealtimeModeStartMessage | RealtimeModeEndMessage | RealtimeAudioMessage | RealtimeAudioDoneMessage | SessionConfigMessage;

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
  onRealtimeAudio?: (base64Audio: string) => void;
  onRealtimeAudioDone?: () => void;
};

export function useRealtimeTutor({ storyId, onRealtimeAudio, onRealtimeAudioDone }: UseRealtimeTutorOptions) {
  const [messages, setMessages] = useState<ServerMessage[]>([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [isConnected, setIsConnected] = useState(false);
  const [processingState, setProcessingState] = useState<"idle" | "listening" | "processing" | "transcribing">("idle");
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
    const baseUrl = import.meta.env.VITE_SERVER_WS_URL ?? "http://localhost:8000";
    const normalized = baseUrl.replace(/\/$/, "");
    const wsProtocol = normalized.startsWith("https") ? "wss" : "ws";
    const wsUrl = `${normalized.replace(/^https?/, wsProtocol)}/ws/session?story_id=${storyId}`;
    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.addEventListener("open", () => setIsConnected(true));
    ws.addEventListener("close", () => setIsConnected(false));
    ws.addEventListener("message", (event) => {
      const data = JSON.parse(event.data) as ServerMessage;
      setMessages((prev) => [...prev, data]);

      if (data.type === "transcription") {
        setCurrentIndex(data.currentIndex);
        setProcessingState("idle");
        setPartialTranscript("");
        
        // If the word was read correctly (or we advanced), clear previous tutor messages/actions
        // so the coach corner feels fresh for the new word.
        if (data.correct) {
             setMessages(prev => prev.filter(m => m.type === "transcription" || m.type === "transcription_completed"));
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
        setProcessingState("listening");
      } else if (data.type === "realtime_mode_end") {
        setRealtimeMode({
          active: false,
          word: "",
          wordIndex: -1,
        });
        setProcessingState("idle");
      } else if (data.type === "realtime_audio") {
        // Forward audio to the callback for playback
        console.log(`[RealtimeTutor] Received realtime_audio: ${data.audio.length} chars`);
        if (onRealtimeAudioRef.current) {
          onRealtimeAudioRef.current(data.audio);
        } else {
          console.warn("[RealtimeTutor] No audio callback registered!");
        }
      } else if (data.type === "realtime_audio_done") {
        // Tutor finished speaking - signal frontend to resume audio capture
        console.log("[RealtimeTutor] Received realtime_audio_done - tutor finished speaking");
        if (onRealtimeAudioDoneRef.current) {
          onRealtimeAudioDoneRef.current();
        }
      } else if (data.type === "session_config") {
        console.log("📡 Session config received:", data);
        setSessionConfig({
          realtimeTutoringEnabled: data.realtime_tutoring_enabled,
          azurePronunciationEnabled: data.azure_pronunciation_enabled,
          realtimeClientSide: data.realtime_client_side ?? false,
        });
      }
    });

    return () => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "end_session" }));
      }
      ws.close();
      wsRef.current = null;
      setMessages([]);
      setCurrentIndex(0);
    };
  }, [storyId]);

  const sendAudioChunk = useCallback((base64: string) => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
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
    wsRef.current.send(JSON.stringify({ type: "start_recording" }));
  }, []);

  const stopRecordingSignal = useCallback(() => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      return;
    }
    wsRef.current.send(JSON.stringify({ type: "stop_recording" }));
  }, []);

  const resetSession = useCallback(() => {
    setMessages([]);
    setCurrentIndex(0);
    setProcessingState("idle");
    setPartialTranscript("");
  }, []);

  const tutorMessages = useMemo(() => messages.filter((msg): msg is TutorMessage => msg.type === "tutor"), [
    messages
  ]);
  
  const tutorActions = useMemo(() => messages.filter((msg): msg is TutorActionMessage => msg.type === "tutor_action"), [
    messages
  ]);

  const transcriptionEvents = useMemo(
    () => messages.filter((msg): msg is TranscriptionMessage => msg.type === "transcription"),
    [messages]
  );

  return {
    sendAudioChunk,
    commitAudio,
    startRecordingSignal,
    stopRecordingSignal,
    sendTutorPlaybackState,
    resetSession,
    tutorMessages,
    tutorActions,
    transcriptionEvents,
    currentIndex,
    isConnected,
    processingState,
    partialTranscript,
    realtimeMode,
    sessionConfig,
  };
}
