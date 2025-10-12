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

type ServerMessage = TutorMessage | TranscriptionMessage;

type UseRealtimeTutorOptions = {
  storyId: string;
};

export function useRealtimeTutor({ storyId }: UseRealtimeTutorOptions) {
  const [messages, setMessages] = useState<ServerMessage[]>([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [isConnected, setIsConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    const baseUrl = import.meta.env.VITE_SERVER_WS_URL ?? "http://localhost:8000";
    const normalized = baseUrl.replace(/\/$/, "");
    const wsUrl = `${normalized.replace(/^http/, "ws")}/ws/session?story_id=${storyId}`;
    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.addEventListener("open", () => setIsConnected(true));
    ws.addEventListener("close", () => setIsConnected(false));
    ws.addEventListener("message", (event) => {
      const data = JSON.parse(event.data) as ServerMessage;
      setMessages((prev) => [...prev, data]);
      if (data.type === "transcription") {
        setCurrentIndex(data.currentIndex);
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
    wsRef.current.send(JSON.stringify({ type: "audio_chunk", data: base64 }));
  }, []);

  const commitAudio = useCallback(() => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      return;
    }
    wsRef.current.send(JSON.stringify({ type: "audio_commit" }));
  }, []);

  const resetSession = useCallback(() => {
    setMessages([]);
    setCurrentIndex(0);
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
    isConnected
  };
}
