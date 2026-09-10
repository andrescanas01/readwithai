import { beforeEach, describe, expect, it, vi } from "vitest";
import type { RealtimeSession } from "@openai/agents/realtime";

const sdkState = vi.hoisted(() => ({
  agents: [] as unknown[],
  sessions: [] as unknown[],
  tools: [] as unknown[],
}));

vi.mock("@openai/agents/realtime", () => {
  class MockRealtimeAgent {
    readonly options: unknown;

    constructor(options: unknown) {
      this.options = options;
      sdkState.agents.push(this);
    }
  }

  class MockRealtimeSession {
    readonly agent: unknown;
    readonly options: unknown;
    readonly handlers = new Map<string, Array<(...args: unknown[]) => void>>();

    constructor(agent: unknown, options: unknown) {
      this.agent = agent;
      this.options = options;
      sdkState.sessions.push(this);
    }

    on(event: string, handler: (...args: unknown[]) => void): this {
      const handlers = this.handlers.get(event) ?? [];
      handlers.push(handler);
      this.handlers.set(event, handlers);
      return this;
    }

    emit(event: string, ...args: unknown[]): void {
      for (const handler of this.handlers.get(event) ?? []) handler(...args);
    }
  }

  return {
    RealtimeAgent: MockRealtimeAgent,
    RealtimeSession: MockRealtimeSession,
    tool: (options: unknown) => {
      sdkState.tools.push(options);
      return options;
    },
  };
});

import {
  buildClientToolParameters,
  createClientRealtimeSession,
  readClientRealtimeRuntimeMetrics,
  type ServerToolSchema,
  type SessionResponse,
  type TutoringContext,
} from "./clientRealtimeSession";

interface MockSchema {
  parse(value: unknown): unknown;
  safeParse(value: unknown): { success: boolean };
}

interface MockTool {
  name: string;
  strict: boolean;
  parameters: MockSchema;
  execute(
    input: unknown,
    context?: unknown,
    details?: { toolCall?: { callId?: string } },
  ): Promise<Record<string, unknown>>;
}

interface MockAgent {
  options: {
    instructions: string;
    voice: string;
    tools: MockTool[];
  };
}

interface MockSession {
  options: Record<string, unknown>;
  emit(event: string, ...args: unknown[]): void;
}

const cueTool: ServerToolSchema = {
  type: "function",
  name: "cue_visual_attention",
  description: "Show a visual cue",
  parameters: {
    type: "object",
    properties: {
      style: { type: "string", enum: ["pulse", "highlight"] },
      display_word_large: { type: "boolean" },
    },
    required: [],
  },
};

const analogyTool: ServerToolSchema = {
  type: "function",
  name: "teach_by_analogy",
  description: "Teach by analogy",
  parameters: {
    type: "object",
    properties: {
      target_word: { type: "string" },
      known_word: { type: "string" },
      shared_pattern: { type: "string" },
      explanation: { type: "string" },
    },
    required: ["target_word", "known_word", "shared_pattern", "explanation"],
  },
};

const endTool: ServerToolSchema = {
  type: "function",
  name: "end_tutoring_session",
  description: "End the tutoring session",
  parameters: {
    type: "object",
    properties: {
      success: { type: "boolean" },
      reason: { type: "string", enum: ["word_correct", "child_skip"] },
    },
    required: ["success", "reason"],
  },
};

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
    instructions: "Server-owned tutoring instructions",
    tools: [cueTool, analogyTool, endTool],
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
        output: {
          format: { type: "audio/pcm", rate: 24000 },
          voice: "coral",
        },
      },
      reasoning: { effort: "low" },
      tool_choice: "auto",
      max_output_tokens: 1024,
    },
  };
}

function tools(): MockTool[] {
  return sdkState.tools as MockTool[];
}

function toolNamed(name: string): MockTool {
  const found = tools().find((candidate) => candidate.name === name);
  if (!found) throw new Error(`Missing mocked tool ${name}`);
  return found;
}

beforeEach(() => {
  sdkState.agents.length = 0;
  sdkState.sessions.length = 0;
  sdkState.tools.length = 0;
});

describe("browser Realtime GA contract", () => {
  it("builds strict runtime validators from backend-owned tool schemas", () => {
    const cueParameters = buildClientToolParameters(cueTool);
    expect(cueParameters.safeParse({ style: "pulse", display_word_large: true }).success).toBe(true);
    expect(cueParameters.safeParse({ style: "invalid" }).success).toBe(false);
    expect(cueParameters.safeParse({ unexpected: "value" }).success).toBe(false);

    const analogyParameters = buildClientToolParameters(analogyTool);
    expect(analogyParameters.safeParse({ target_word: "ship" }).success).toBe(false);

    const bounded = buildClientToolParameters({
      type: "function",
      name: "bounded_fixture",
      description: "Bounds fixture",
      parameters: {
        type: "object",
        properties: {
          speed: { type: "number", minimum: 0.5, maximum: 1.0 },
          segments: {
            type: "array",
            items: { type: "string" },
            minItems: 1,
            maxItems: 3,
          },
        },
        required: ["speed", "segments"],
      },
    });
    expect(bounded.safeParse({ speed: 0.75, segments: ["sh", "ip"] }).success).toBe(true);
    expect(bounded.safeParse({ speed: 2, segments: ["s", "h", "i", "p"] }).success).toBe(false);
  });

  it("uses the returned model, prompt, voice, and nested session config without client overrides", () => {
    createClientRealtimeSession(context, sessionResponse(), {});

    const agent = sdkState.agents[0] as MockAgent;
    const session = sdkState.sessions[0] as MockSession;
    expect(agent.options.instructions).toBe("Server-owned tutoring instructions");
    expect(agent.options.voice).toBe("coral");
    expect(agent.options.tools).toHaveLength(3);
    expect(tools().every((candidate) => candidate.strict)).toBe(true);
    expect(session.options).toMatchObject({
      model: "server-selected-model",
      transport: "webrtc",
      tracingDisabled: true,
      historyStoreAudio: false,
      config: {
        outputModalities: ["audio"],
        audio: {
          input: {
            format: { type: "audio/pcm", rate: 24000 },
            transcription: { model: "transcription-fixture" },
            turnDetection: { create_response: false, interrupt_response: true },
          },
          output: { voice: "coral" },
        },
        reasoning: { effort: "low" },
        toolChoice: "auto",
        providerData: { max_output_tokens: 1024 },
      },
    });
  });

  it("injects the trusted target, rejects invalid args, and executes duplicate call IDs once", async () => {
    const calls: Array<{ name: string; args: Record<string, unknown> }> = [];
    const session = createClientRealtimeSession(context, sessionResponse(), {
      onToolCall: (event) => calls.push(event),
    });
    const analogy = toolNamed("teach_by_analogy");

    await expect(analogy.execute({ target_word: "redirect" }, undefined, {
      toolCall: { callId: "invalid-call" },
    })).rejects.toThrow();
    expect(calls).toHaveLength(0);

    const input = {
      target_word: "redirect",
      known_word: "shop",
      shared_pattern: "sh",
      explanation: "Both begin with the same sound.",
    };
    const first = await analogy.execute(input, undefined, { toolCall: { callId: "call-1" } });
    const duplicate = await analogy.execute({ ...input, known_word: "changed" }, undefined, {
      toolCall: { callId: "call-1" },
    });

    expect(duplicate).toEqual(first);
    expect(calls).toEqual([{
      name: "teach_by_analogy",
      args: {
        ...input,
        target_word: "ship",
      },
    }]);
    expect(calls[0].args).not.toHaveProperty("word");
    expect(readClientRealtimeRuntimeMetrics(session)).toMatchObject({
      toolCalls: 3,
      validToolCalls: 1,
      semanticToolCalls: 1,
      duplicateToolCalls: 1,
    });
  });

  it("records exact content-free token and audio usage from completed responses", () => {
    const session = createClientRealtimeSession(
      context,
      sessionResponse(),
      {},
    ) as RealtimeSession & MockSession;

    session.emit("transport_event", {
      type: "response.done",
      response: {
        usage: {
          input_tokens: 120,
          input_token_details: {
            text_tokens: 20,
            audio_tokens: 100,
            cached_tokens_details: { text_tokens: 5, audio_tokens: 25 },
          },
          output_tokens: 60,
          output_token_details: {
            text_tokens: 10,
            audio_tokens: 50,
            reasoning_tokens: 7,
          },
        },
      },
    });
    session.emit("transport_event", {
      type: "response.created",
      response: { usage: { input_tokens: 999 } },
    });

    expect(readClientRealtimeRuntimeMetrics(session)).toEqual({
      inputTokens: 20,
      cachedTokens: 5,
      reasoningTokens: 7,
      outputTokens: 10,
      inputAudioTokens: 100,
      cachedAudioTokens: 25,
      outputAudioTokens: 50,
      toolCalls: 0,
      validToolCalls: 0,
      semanticToolCalls: 0,
      duplicateToolCalls: 0,
      prematureWordSupply: false,
    });
  });

  it("accepts only consistent bounded end-tool outcomes", async () => {
    const endings: Array<[boolean, string, string]> = [];
    createClientRealtimeSession(context, sessionResponse(), {
      onEndTool: (success, reason, source) => endings.push([success, reason, source]),
    });
    const end = toolNamed("end_tutoring_session");

    await expect(end.execute({ success: true, reason: "unsafe-reason" }, undefined, {
      toolCall: { callId: "unsafe" },
    })).rejects.toThrow();
    expect(await end.execute({ success: false, reason: "word_correct" }, undefined, {
      toolCall: { callId: "inconsistent" },
    })).toMatchObject({ end_session: false });
    expect(endings).toHaveLength(0);

    expect(await end.execute({ success: true, reason: "word_correct" }, undefined, {
      toolCall: { callId: "valid" },
    })).toMatchObject({ end_session: true });
    expect(endings).toEqual([[true, "word_correct", "tutor_tool"]]);
  });

  it("tracks actual WebRTC playback without stopping at generation completion", () => {
    const speaking: boolean[] = [];
    const transcripts: Array<[string, boolean]> = [];
    let transportErrors = 0;
    const session = createClientRealtimeSession(context, sessionResponse(), {
      onSpeakingChange: (value) => speaking.push(value),
      onTranscript: (text, final) => transcripts.push([text, final]),
      onTransportError: () => {
        transportErrors += 1;
      },
    }) as unknown as MockSession;

    session.emit("transport_event", { type: "output_audio_buffer.started" });
    session.emit("transport_event", { type: "output_audio_buffer.started" });
    session.emit("audio_stopped");
    expect(speaking).toEqual([true]);

    session.emit("history_updated", [{
      type: "message",
      role: "user",
      content: [
        { type: "input_audio", transcript: "sh" },
        { type: "input_audio", transcript: "ip" },
      ],
    }]);
    session.emit("transport_event", { type: "output_audio_buffer.stopped" });
    session.emit("transport_event", { type: "output_audio_buffer.cleared" });
    session.emit("error", new Error("provider body must not be surfaced"));
    session.emit("error", new Error("duplicate"));

    expect(speaking).toEqual([true, false]);
    expect(transcripts).toEqual([["sh ip", true]]);
    expect(transportErrors).toBe(1);
  });
});
