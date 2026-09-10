import { RealtimeAgent, RealtimeSession, tool } from "@openai/agents/realtime";
import { z } from "zod";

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

/** Content-free counters collected from one browser-owned Realtime session. */
export interface ClientRealtimeRuntimeMetrics {
  inputTokens: number;
  cachedTokens: number;
  reasoningTokens: number;
  outputTokens: number;
  inputAudioTokens: number;
  cachedAudioTokens: number;
  outputAudioTokens: number;
  toolCalls: number;
  validToolCalls: number;
  semanticToolCalls: number;
  duplicateToolCalls: number;
  prematureWordSupply: boolean;
}

type JsonSchemaEntry = Record<string, unknown>;

export interface ServerToolSchema {
  type: "function";
  name: string;
  description: string;
  parameters: {
    type: "object";
    properties: Record<string, JsonSchemaEntry>;
    required: string[];
  };
}

export interface ServerRealtimeSessionConfig {
  output_modalities: Array<"audio" | "text">;
  audio: {
    input: {
      format: { type: "audio/pcm"; rate: number };
      transcription: { model: string };
      noise_reduction: { type: "near_field" | "far_field" };
      turn_detection: {
        type: "server_vad";
        threshold: number;
        prefix_padding_ms: number;
        silence_duration_ms: number;
        create_response: boolean;
        interrupt_response: boolean;
      };
    };
    output: {
      format: { type: "audio/pcm"; rate: number };
      voice: string;
    };
  };
  reasoning: { effort: "minimal" | "low" | "medium" | "high" | "xhigh" };
  tool_choice: "auto";
  max_output_tokens: number;
}

export interface SessionResponse {
  client_secret: string;
  session_id: string;
  expires_at: number;
  model: string;
  protocol_version: string;
  prompt_version: string;
  rollout_id: string;
  rollout_stage: string;
  experiment_id: string;
  experiment_stage: string;
  experiment_arm: string;
  instructions: string;
  tools: ServerToolSchema[];
  voice: string;
  session_config: ServerRealtimeSessionConfig;
}

export interface ClientRealtimeSessionCallbacks {
  onToolCall?: (event: ToolCallEvent) => void;
  onEndTool?: (success: boolean, reason: "word_correct" | "child_skip", successSource: string) => void;
  onSpeakingChange?: (speaking: boolean) => void;
  onTranscript?: (text: string, isFinal: boolean) => void;
  onTransportError?: () => void;
}

const runtimeMetricsBySession = new WeakMap<RealtimeSession, ClientRealtimeRuntimeMetrics>();

function emptyRuntimeMetrics(): ClientRealtimeRuntimeMetrics {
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

/** Return a detached content-free metrics snapshot for a browser Realtime session. */
export function readClientRealtimeRuntimeMetrics(
  session: RealtimeSession | null,
): ClientRealtimeRuntimeMetrics {
  const metrics = session ? runtimeMetricsBySession.get(session) : undefined;
  return { ...(metrics ?? emptyRuntimeMetrics()) };
}

function objectValue(value: unknown): Record<string, unknown> | undefined {
  return typeof value === "object" && value !== null
    ? value as Record<string, unknown>
    : undefined;
}

function usageValue(value: unknown, ...path: string[]): number {
  let current: unknown = value;
  for (const key of path) {
    current = objectValue(current)?.[key];
  }
  return typeof current === "number" && Number.isInteger(current) && current >= 0
    ? current
    : 0;
}

function recordResponseUsage(
  event: unknown,
  metrics: ClientRealtimeRuntimeMetrics,
): void {
  const eventObject = objectValue(event);
  if (eventObject?.type !== "response.done") return;
  const usage = objectValue(objectValue(eventObject.response)?.usage);
  if (!usage) return;

  const inputDetails = objectValue(usage.input_token_details) ?? {};
  const outputDetails = objectValue(usage.output_token_details) ?? {};
  const inputAudio = usageValue(inputDetails, "audio_tokens");
  const outputAudio = usageValue(outputDetails, "audio_tokens");
  const totalInput = usageValue(usage, "input_tokens");
  const totalOutput = usageValue(usage, "output_tokens");

  metrics.inputAudioTokens += inputAudio;
  metrics.inputTokens += usageValue(inputDetails, "text_tokens")
    || Math.max(0, totalInput - inputAudio);
  metrics.cachedTokens += usageValue(
    inputDetails,
    "cached_tokens_details",
    "text_tokens",
  );
  metrics.cachedAudioTokens += usageValue(
    inputDetails,
    "cached_tokens_details",
    "audio_tokens",
  );
  metrics.outputAudioTokens += outputAudio;
  metrics.outputTokens += usageValue(outputDetails, "text_tokens")
    || Math.max(0, totalOutput - outputAudio);
  metrics.reasoningTokens += usageValue(outputDetails, "reasoning_tokens");
  metrics.inputTokens = Math.max(metrics.inputTokens, metrics.cachedTokens);
  metrics.inputAudioTokens = Math.max(
    metrics.inputAudioTokens,
    metrics.cachedAudioTokens,
  );
}

function numericValue(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function stringValues(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

function buildZodValue(definition: JsonSchemaEntry): z.ZodType {
  const type = definition.type;
  let schema: z.ZodType;

  if (type === "string") {
    const values = stringValues(definition.enum);
    schema = values.length > 0
      ? z.enum(values as [string, ...string[]])
      : z.string();
    const minimum = numericValue(definition.minLength);
    const maximum = numericValue(definition.maxLength);
    if (values.length === 0 && minimum !== undefined) schema = (schema as z.ZodString).min(minimum);
    if (values.length === 0 && maximum !== undefined) schema = (schema as z.ZodString).max(maximum);
  } else if (type === "boolean") {
    schema = z.boolean();
  } else if (type === "integer") {
    schema = z.number().int();
  } else if (type === "number") {
    schema = z.number();
  } else if (type === "array") {
    const itemDefinition = definition.items;
    if (typeof itemDefinition !== "object" || itemDefinition === null) {
      throw new Error("Realtime tool array schema is missing an item definition");
    }
    let arraySchema = z.array(buildZodValue(itemDefinition as JsonSchemaEntry));
    const minimum = numericValue(definition.minItems);
    const maximum = numericValue(definition.maxItems);
    if (minimum !== undefined) arraySchema = arraySchema.min(minimum);
    if (maximum !== undefined) arraySchema = arraySchema.max(maximum);
    schema = arraySchema;
  } else if (type === "object") {
    const rawProperties = definition.properties;
    if (typeof rawProperties !== "object" || rawProperties === null) {
      throw new Error("Realtime nested object schema is missing properties");
    }
    const required = new Set(stringValues(definition.required));
    const shape: Record<string, z.ZodType> = {};
    for (const [name, rawDefinition] of Object.entries(rawProperties)) {
      if (typeof rawDefinition !== "object" || rawDefinition === null) {
        throw new Error("Realtime nested object property schema is invalid");
      }
      const valueSchema = buildZodValue(rawDefinition as JsonSchemaEntry);
      shape[name] = required.has(name) ? valueSchema : valueSchema.optional();
    }
    schema = z.strictObject(shape);
  } else {
    throw new Error(`Unsupported Realtime tool schema type: ${String(type)}`);
  }

  if (type === "integer" || type === "number") {
    const minimum = numericValue(definition.minimum);
    const maximum = numericValue(definition.maximum);
    if (minimum !== undefined) schema = (schema as z.ZodNumber).min(minimum);
    if (maximum !== undefined) schema = (schema as z.ZodNumber).max(maximum);
  }

  return typeof definition.description === "string"
    ? schema.describe(definition.description)
    : schema;
}

/** Convert the backend-owned JSON schema to a strict runtime Zod validator. */
export function buildClientToolParameters(schema: ServerToolSchema) {
  const required = new Set(schema.parameters.required);
  const shape: Record<string, z.ZodType> = {};
  for (const [name, definition] of Object.entries(schema.parameters.properties)) {
    const valueSchema = buildZodValue(definition);
    shape[name] = required.has(name) ? valueSchema : valueSchema.optional();
  }
  return z.strictObject(shape);
}

function stringValue(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

function buildToolOutput(name: string, args: Record<string, unknown>, word: string): Record<string, unknown> {
  if (name === "model_blending_assist") {
    const segments = stringList(args.segments);
    return {
      status: "displayed_to_child",
      card_shows: `Segments: ${segments.join(" | ")} → ${word}`,
      you_must_vocalize: `Say each segment slowly: ${segments.join(" ... ")}. Then blend them into “${word}”.`,
    };
  }
  if (name === "prompt_phonetic_sound") {
    const grapheme = stringValue(args.grapheme);
    const sound = stringValue(args.sound_label) || grapheme;
    return {
      status: "displayed_to_child",
      card_shows: `Highlighted letters: “${grapheme}”`,
      you_must_vocalize: `Say “${sound}” clearly, then say “${word}”.`,
    };
  }
  if (name === "prompt_decoding_strategy") {
    return {
      status: "displayed_to_child",
      card_shows: `Rule: ${stringValue(args.strategy)}`,
      you_must_vocalize: `${stringValue(args.explanation)} Then demonstrate “${word}”.`,
    };
  }
  if (name === "teach_by_analogy") {
    return {
      status: "displayed_to_child",
      card_shows: `“${stringValue(args.known_word)}” → “${word}”`,
      you_must_vocalize: `Say the known word, explain ${stringValue(args.shared_pattern)}, then say “${word}”.`,
    };
  }
  if (name === "teach_word_family") {
    const examples = stringList(args.family_examples);
    return {
      status: "displayed_to_child",
      card_shows: `Word family: ${stringValue(args.family_pattern)} — ${examples.join(", ")}`,
      you_must_vocalize: `Say each family word, then say “${word}”.`,
    };
  }
  if (name === "routine_morpheme_breakdown") {
    const parts = [args.prefix, args.root, args.suffix].map(stringValue).filter(Boolean);
    return {
      status: "displayed_to_child",
      card_shows: `${parts.join(" + ")} = ${word}`,
      you_must_vocalize: `Say each word part: ${parts.join(" ... ")}. Then say “${word}”.`,
    };
  }
  if (name === "supply_word_model") {
    return { status: "displayed_to_child", you_must_vocalize: `Say “${word}” clearly and slowly.` };
  }
  return { status: "displayed_to_child" };
}

function lastUserTranscript(history: unknown): string {
  if (!Array.isArray(history)) return "";
  const lastItem = history[history.length - 1];
  if (typeof lastItem !== "object" || lastItem === null) return "";
  const item = lastItem as Record<string, unknown>;
  if (item.type !== "message" || item.role !== "user" || !Array.isArray(item.content)) return "";
  return item.content
    .filter((content): content is Record<string, unknown> => typeof content === "object" && content !== null)
    .filter((content) => content.type === "input_audio")
    .map((content) => stringValue(content.transcript))
    .filter(Boolean)
    .join(" ");
}

/** Build the browser runtime exclusively from the backend-returned effective contract. */
export function createClientRealtimeSession(
  context: TutoringContext,
  sessionData: SessionResponse,
  callbacks: ClientRealtimeSessionCallbacks,
): RealtimeSession {
  const completedCalls = new Map<string, Promise<Record<string, unknown>>>();
  const runtimeMetrics = emptyRuntimeMetrics();

  const localTools = sessionData.tools.map((schema) => {
    const parameters = buildClientToolParameters(schema);
    return tool({
      name: schema.name,
      description: schema.description,
      parameters,
      strict: true,
      execute: async (rawInput, _runContext, details) => {
        runtimeMetrics.toolCalls += 1;
        const executeOnce = async (): Promise<Record<string, unknown>> => {
          const parsed = parameters.parse(rawInput) as Record<string, unknown>;
          runtimeMetrics.validToolCalls += 1;
          const args = { ...parsed };
          if (Object.prototype.hasOwnProperty.call(schema.parameters.properties, "target_word")) {
            args.target_word = context.word;
          }

          if (schema.name === "end_tutoring_session") {
            const success = args.success === true;
            const reason = args.reason;
            const validReason = reason === "word_correct" || reason === "child_skip";
            const consistent = (success && reason === "word_correct") || (!success && reason === "child_skip");
            if (!validReason || !consistent) {
              return { success: false, reason: "invalid_tool_arguments", end_session: false };
            }
            runtimeMetrics.semanticToolCalls += 1;
            callbacks.onEndTool?.(success, reason, success ? "tutor_tool" : "none");
            return { success, reason, end_session: true };
          }

          runtimeMetrics.semanticToolCalls += 1;
          if (schema.name === "supply_word_model" && context.attempts < 5) {
            runtimeMetrics.prematureWordSupply = true;
          }
          callbacks.onToolCall?.({ name: schema.name, args });
          return buildToolOutput(schema.name, args, context.word);
        };

        const callId = details?.toolCall?.callId;
        if (!callId) return executeOnce();
        const existing = completedCalls.get(callId);
        if (existing) {
          runtimeMetrics.duplicateToolCalls += 1;
          return existing;
        }
        const result = executeOnce();
        completedCalls.set(callId, result);
        return result;
      },
    });
  });

  const agent = new RealtimeAgent({
    name: "Spark",
    instructions: sessionData.instructions,
    tools: localTools,
    voice: sessionData.voice,
  });
  const serverConfig = sessionData.session_config;
  const session = new RealtimeSession(agent, {
    model: sessionData.model,
    transport: "webrtc",
    tracingDisabled: true,
    historyStoreAudio: false,
    config: {
      outputModalities: serverConfig.output_modalities,
      audio: {
        input: {
          format: serverConfig.audio.input.format,
          transcription: serverConfig.audio.input.transcription,
          noiseReduction: serverConfig.audio.input.noise_reduction,
          turnDetection: serverConfig.audio.input.turn_detection,
        },
        output: serverConfig.audio.output,
      },
      reasoning: serverConfig.reasoning,
      toolChoice: serverConfig.tool_choice,
      providerData: { max_output_tokens: serverConfig.max_output_tokens },
    },
  });
  runtimeMetricsBySession.set(session, runtimeMetrics);

  let speaking = false;
  let sawOutputBufferLifecycle = false;
  let transportFailed = false;
  const updateSpeaking = (next: boolean) => {
    if (speaking === next) return;
    speaking = next;
    callbacks.onSpeakingChange?.(next);
  };
  session.on("audio_start", () => {
    updateSpeaking(true);
  });
  session.on("audio_stopped", () => {
    // WebRTC reports when browser playback actually stops via the output-buffer
    // lifecycle. The SDK audio_stopped event can arrive earlier, when generation
    // finishes, so use it only as a fallback when that lifecycle is unavailable.
    if (!sawOutputBufferLifecycle) updateSpeaking(false);
  });
  session.on("history_updated", (history) => {
    const transcript = lastUserTranscript(history);
    if (transcript) callbacks.onTranscript?.(transcript, true);
  });
  session.on("transport_event", (event) => {
    recordResponseUsage(event, runtimeMetrics);
    const eventType = objectValue(event)?.type;
    if (eventType === "output_audio_buffer.started") {
      sawOutputBufferLifecycle = true;
      updateSpeaking(true);
    } else if (
      eventType === "output_audio_buffer.stopped"
      || eventType === "output_audio_buffer.cleared"
    ) {
      sawOutputBufferLifecycle = true;
      updateSpeaking(false);
    }
  });
  session.on("error", () => {
    if (transportFailed) return;
    transportFailed = true;
    updateSpeaking(false);
    callbacks.onTransportError?.();
  });

  return session;
}
