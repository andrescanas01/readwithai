/**
 * Client-side Realtime Tutor using OpenAI Agents SDK
 *
 * This hook manages a direct WebRTC connection to OpenAI's Realtime API
 * for low-latency conversational tutoring. It replaces the server-side
 * Gemini implementation with a client-side OpenAI Agents SDK approach.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { RealtimeAgent, RealtimeSession, tool } from "@openai/agents/realtime";
import { z } from "zod";

// API client for backend
const API_BASE = import.meta.env.VITE_SERVER_URL ?? "http://localhost:8000";

export interface TutoringContext {
  word: string;
  wordIndex: number;
  attempts: number;
  weakPhonemes?: string[];
  phonemeHistorySummary?: string;
  toolsAlreadyTried?: string[];
  storyTitle: string;
  storyContext: string;
}

export interface ToolCallEvent {
  name: string;
  args: Record<string, unknown>;
}

export interface ClientRealtimeTutorState {
  isActive: boolean;
  isConnecting: boolean;
  isTutorSpeaking: boolean;
  currentWord: string;
  error: string | null;
}

export interface UseClientRealtimeTutorOptions {
  onToolCall?: (event: ToolCallEvent) => void;
  onSessionEnd?: (success: boolean, reason: string) => void;
  onTranscript?: (text: string, isFinal: boolean) => void;
}

interface SessionResponse {
  client_secret: string;
  session_id: string;
  instructions: string;
  tools: Array<{
    type: string;
    name: string;
    description: string;
    parameters: Record<string, unknown>;
  }>;
  voice: string;
}

const INITIAL_STATE: ClientRealtimeTutorState = {
  isActive: false,
  isConnecting: false,
  isTutorSpeaking: false,
  currentWord: "",
  error: null,
};

/**
 * Hook for client-side realtime tutoring using OpenAI Agents SDK
 */
export function useClientRealtimeTutor(options: UseClientRealtimeTutorOptions = {}) {
  const { onToolCall, onSessionEnd, onTranscript } = options;

  const [state, setState] = useState<ClientRealtimeTutorState>(INITIAL_STATE);

  const sessionRef = useRef<RealtimeSession | null>(null);
  const onToolCallRef = useRef(onToolCall);
  const onSessionEndRef = useRef(onSessionEnd);
  const onTranscriptRef = useRef(onTranscript);

  // Keep callback refs up to date
  useEffect(() => {
    onToolCallRef.current = onToolCall;
    onSessionEndRef.current = onSessionEnd;
    onTranscriptRef.current = onTranscript;
  }, [onToolCall, onSessionEnd, onTranscript]);

  // Helper to close session and clear ref
  const closeSession = useCallback((interrupt = false) => {
    if (sessionRef.current) {
      if (interrupt) sessionRef.current.interrupt();
      sessionRef.current.close();
      sessionRef.current = null;
    }
  }, []);

  /**
   * Create the RealtimeAgent with tutoring tools
   */
  const createAgent = useCallback((context: TutoringContext, instructions: string) => {
    // Define tools that will be executed in the browser
    const cueVisualAttention = tool({
      name: "cue_visual_attention",
      description: "Highlight/pulse the word on screen to draw the child's attention",
      parameters: z.object({
        style: z.enum(["pulse", "highlight", "bounce"]).describe("Visual animation style"),
      }),
      execute: async ({ style }) => {
        console.log("[RealtimeTutor] cue_visual_attention:", style);
        onToolCallRef.current?.({
          name: "cue_visual_attention",
          args: { style, word: context.word },
        });
        return { status: "displayed_to_child", style };
      },
    });

    const promptPhoneticSound = tool({
      name: "prompt_phonetic_sound",
      description: "Focus attention on a specific sound/grapheme in the word with visual highlight",
      parameters: z.object({
        grapheme: z.string().describe("The letter(s) to highlight"),
        sound_description: z.string().optional().describe("How to pronounce it"),
      }),
      execute: async ({ grapheme, sound_description }) => {
        console.log("[RealtimeTutor] prompt_phonetic_sound:", grapheme, sound_description);
        onToolCallRef.current?.({
          name: "prompt_phonetic_sound",
          args: { grapheme, sound_description, word: context.word },
        });
        return { status: "displayed_to_child", grapheme };
      },
    });

    const modelBlendingAssist = tool({
      name: "model_blending_assist",
      description: "Sound out the word in segments with visual display",
      parameters: z.object({
        segments: z.array(z.string()).describe("Word broken into blendable segments"),
      }),
      execute: async ({ segments }) => {
        console.log("[RealtimeTutor] model_blending_assist:", segments);
        onToolCallRef.current?.({
          name: "model_blending_assist",
          args: { segments, word: context.word },
        });
        return { status: "displayed_to_child", segments };
      },
    });

    const supplyWordModel = tool({
      name: "supply_word_model",
      description: "Give the child the word (last resort)",
      parameters: z.object({
        message: z.string().optional().describe("Encouraging message"),
      }),
      execute: async ({ message }) => {
        console.log("[RealtimeTutor] supply_word_model:", message);
        onToolCallRef.current?.({
          name: "supply_word_model",
          args: { message, word: context.word },
        });
        return { status: "displayed_to_child", action: "gave_word" };
      },
    });

    const endTutoringSession = tool({
      name: "end_tutoring_session",
      description: "End the tutoring session",
      parameters: z.object({
        success: z.boolean().describe("True if child read the word correctly"),
        reason: z.enum(["word_correct", "child_skip", "max_turns", "tutor_decision"])
          .describe("Why the session is ending"),
      }),
      execute: async ({ success, reason }) => {
        console.log("[RealtimeTutor] end_tutoring_session:", success, reason);

        // Signal session end
        onSessionEndRef.current?.(success, reason);

        // Close the session
        closeSession();

        setState((prev) => ({
          ...prev,
          isActive: false,
          isTutorSpeaking: false,
        }));

        return { success, reason, end_session: true };
      },
    });

    return new RealtimeAgent({
      name: "Spark",
      instructions,
      tools: [
        cueVisualAttention,
        promptPhoneticSound,
        modelBlendingAssist,
        supplyWordModel,
        endTutoringSession,
      ],
      voice: "coral", // Warm, friendly voice for children
    });
  }, [closeSession]);

  /**
   * Start a new realtime tutoring session
   */
  const startSession = useCallback(async (context: TutoringContext) => {
    // Clean up any existing session
    closeSession();

    setState({
      ...INITIAL_STATE,
      isConnecting: true,
      currentWord: context.word,
    });

    try {
      // Get ephemeral client secret from our backend
      const response = await fetch(`${API_BASE}/api/realtime/session`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          word: context.word,
          word_index: context.wordIndex,
          attempts: context.attempts,
          weak_phonemes: context.weakPhonemes,
          phoneme_history_summary: context.phonemeHistorySummary,
          tools_already_tried: context.toolsAlreadyTried,
          story_title: context.storyTitle,
          story_context: context.storyContext,
        }),
      });

      if (!response.ok) {
        const errorText = await response.text();
        throw new Error(`Failed to create session: ${errorText}`);
      }

      const sessionData: SessionResponse = await response.json();
      console.log("[RealtimeTutor] Got client secret, creating session...");

      // Create agent with tools
      const agent = createAgent(context, sessionData.instructions);

      // Create RealtimeSession
      const session = new RealtimeSession(agent, {
        model: "gpt-realtime",
        config: {
          inputAudioFormat: "pcm16",
          outputAudioFormat: "pcm16",
          turnDetection: {
            type: "server_vad",
            threshold: 0.5,
            silenceDurationMs: 1200, // Give children time
            prefixPaddingMs: 300,
          },
        },
      });

      sessionRef.current = session;

      // Set up event handlers
      session.on("audio_start", () => {
        console.log("[RealtimeTutor] Tutor started speaking");
        setState((prev) => ({ ...prev, isTutorSpeaking: true }));
      });

      session.on("audio_stopped", () => {
        console.log("[RealtimeTutor] Tutor stopped speaking");
        setState((prev) => ({ ...prev, isTutorSpeaking: false }));
      });

      session.on("history_updated", (history) => {
        // Extract transcripts from history for child's speech
        // RealtimeItem can be message, function_call, or function_call_output
        const lastItem = history[history.length - 1];
        if (lastItem && "type" in lastItem && lastItem.type === "message") {
          // Cast to message type to access role and content
          const msgItem = lastItem as { type: "message"; role: string; content?: Array<{ type: string; transcript?: string }> };
          if (msgItem.role === "user" && msgItem.content) {
            const text = msgItem.content
              .filter((c) => c.type === "input_audio")
              .map((c) => c.transcript || "")
              .join(" ");
            if (text) {
              onTranscriptRef.current?.(text, true);
            }
          }
        }
      });

      session.on("error", (error) => {
        console.error("[RealtimeTutor] Session error:", error);
        const errorMessage = error instanceof Error ? error.message : "Session error";
        setState((prev) => ({
          ...prev,
          error: errorMessage,
          isActive: false,
          isConnecting: false,
        }));
      });

      // Connect using the ephemeral client secret
      await session.connect({ apiKey: sessionData.client_secret });
      console.log("[RealtimeTutor] Connected to OpenAI Realtime API");

      setState((prev) => ({
        ...prev,
        isActive: true,
        isConnecting: false,
      }));

      // Send initial message to trigger tutor to speak first
      session.sendMessage(
        `Please help the child read the word "${context.word}". Start by greeting them warmly and drawing attention to the word.`
      );

    } catch (error) {
      console.error("[RealtimeTutor] Failed to start session:", error);
      setState({
        ...INITIAL_STATE,
        currentWord: context.word,
        error: error instanceof Error ? error.message : "Unknown error",
      });
    }
  }, [createAgent, closeSession]);

  /**
   * End the current session
   */
  const endSession = useCallback((reason: string = "manual") => {
    closeSession();
    setState(INITIAL_STATE);
    onSessionEndRef.current?.(false, reason);
  }, [closeSession]);

  /**
   * Interrupt the session because local ASR detected correct word
   */
  const interruptForSuccess = useCallback(() => {
    console.log("[RealtimeTutor] ASR detected correct word - interrupting");
    closeSession(true);
    setState(INITIAL_STATE);
    onSessionEndRef.current?.(true, "asr_detected_correct");
  }, [closeSession]);

  /**
   * Mute/unmute the microphone
   */
  const setMuted = useCallback((muted: boolean) => {
    if (sessionRef.current) {
      sessionRef.current.mute(muted);
    }
  }, []);

  // Cleanup on unmount
  useEffect(() => {
    return () => closeSession();
  }, [closeSession]);

  return {
    ...state,
    startSession,
    endSession,
    interruptForSuccess,
    setMuted,
  };
}

export default useClientRealtimeTutor;
