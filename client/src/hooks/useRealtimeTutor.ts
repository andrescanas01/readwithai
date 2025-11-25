import { useCallback, useEffect, useMemo, useRef, useState } from "react";

type TutorMessage = {
  type: "tutor";
  helperType: string;
  message: string;
};

type TranscriptionMessage = {
  type: "transcription";
  word: string;
  expected: string;
  correct: boolean;
  similarity: number;
  currentIndex: number;
  complete: boolean;
};

type TranscriptionDeltaMessage = {
  type: "transcription_delta";
  delta: string;
};

type TranscriptionCompletedMessage = {
  type: "transcription_completed";
  transcript: string;
};

type ServerMessage = TutorMessage | TranscriptionMessage | TranscriptionDeltaMessage | TranscriptionCompletedMessage;

type UseRealtimeTutorOptions = {
  storyId: string;
};

export function useRealtimeTutor({ storyId }: UseRealtimeTutorOptions) {
  const [messages, setMessages] = useState<ServerMessage[]>([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [isConnected, setIsConnected] = useState(false);
  const [processingState, setProcessingState] = useState<"idle" | "listening" | "processing" | "transcribing">("idle");
  const [partialTranscript, setPartialTranscript] = useState("");
  const wsRef = useRef<WebSocket | null>(null);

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
      } else if (data.type === "transcription_delta") {
        setProcessingState("transcribing");
        setPartialTranscript((prev) => prev + data.delta);
      } else if (data.type === "transcription_completed") {
        setProcessingState("processing");
        setPartialTranscript(data.transcript);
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

  const commitAudio = useCallback(() => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      return;
    }
    setProcessingState("processing");
    wsRef.current.send(JSON.stringify({ type: "audio_commit" }));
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
  const transcriptionEvents = useMemo(
    () => messages.filter((msg): msg is TranscriptionMessage => msg.type === "transcription"),
    [messages]
  );

  return {
    sendAudioChunk,
    commitAudio,
    resetSession,
    tutorMessages,
    transcriptionEvents,
    currentIndex,
    isConnected,
    processingState,
    partialTranscript
  };
}
