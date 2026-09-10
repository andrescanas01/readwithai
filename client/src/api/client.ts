import type { ReadingCheckpoint, ReadingOutcome, ReadingSummary } from "../features/reading/contracts";
import type { ParentWordMetadata, WordLibrary } from "../features/reading/wordLibrary";
import type { ReadingPreferences, ReadingSetup, ReadingTopicId, StoryLearningPlan } from "../features/reading/setup";
import type { LearningSummary, ParentObservation, PracticeQueue, PracticeStage } from "../features/reading/practice";

export const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

interface ApiOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

export async function apiRequest<T>(
  endpoint: string,
  options: ApiOptions = {}
): Promise<T> {
  const token = localStorage.getItem("auth_token");

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...options.headers,
  };

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    method: options.method || "GET",
    headers,
    body: options.body ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: "Request failed" }));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }

  return response.json();
}

export interface AuthResponse {
  user_id: number;
  token: string;
}

export interface UserInfo {
  user_id: number;
  username: string;
  onboarding_completed: boolean;
}

export interface StoryItem {
  id: number;
  title: string;
  completed: boolean;
  created_at: string;
}

export interface GeneratedStory {
  story_id: number;
  title: string;
  content: string;
  new_words: string[];
  learning_plan?: StoryLearningPlan | null;
}

export interface StoryDetail {
  id: number;
  title: string;
  content: string;
  new_words: string[];
  completed: boolean;
  created_at: string;
  learning_plan?: StoryLearningPlan | null;
}

export const authApi = {
  register: (username: string, password: string) =>
    apiRequest<AuthResponse>("/auth/register", {
      method: "POST",
      body: { username, password },
    }),

  login: (username: string, password: string) =>
    apiRequest<AuthResponse>("/auth/login", {
      method: "POST",
      body: { username, password },
    }),

  logout: () =>
    apiRequest<{ success: boolean }>("/auth/logout", { method: "POST" }),

  me: () => apiRequest<UserInfo>("/auth/me"),
};

// Media generation API for illustrations and animations
export const mediaApi = {
  /**
   * Trigger background generation of illustrations for all pages of a story.
   * This is fire-and-forget - it starts the generation but doesn't wait for completion.
   */
  generateIllustrations: (storyId: string | number) =>
    apiRequest<{ story_id: string; total_pages: number; status: string; message: string }>(
      `/api/stories/${storyId}/generate-illustrations`,
      {
        method: "POST",
        body: { words_per_page: 50, style: "children's book cartoon" },
      }
    ).catch((err) => {
      // Non-blocking - log but don't throw
      console.log(`Background illustration generation started for ${storyId}:`, err.message || "started");
    }),

  /**
   * Get the current media status for a page (illustration and animation URLs).
   */
  getMediaStatus: (storyId: string | number, pageNumber: number, signal?: AbortSignal) =>
    apiRequest<{
      story_id: string;
      page_number: number;
      illustration_status: string;
      animation_status: string;
      illustration_url: string | null;
      animation_url: string | null;
    }>(`/api/stories/${storyId}/pages/${pageNumber}/media-status`, { signal }),
};

export const userApi = {
  getPracticeQueue: (signal?: AbortSignal) => apiRequest<PracticeQueue>("/users/me/practice", { signal }),
  startPractice: (words: string[], stage: PracticeStage, requestId: string) =>
    apiRequest<{ story_id: number; stage: PracticeStage }>("/users/me/practice", {
      method: "POST", body: { words, stage, request_id: requestId },
    }),
  getLearningSummary: (attemptId: string, signal?: AbortSignal) =>
    apiRequest<LearningSummary>(`/users/me/reading-attempts/${attemptId}/learning-summary`, { signal }),
  saveParentObservation: (attemptId: string, observation: ParentObservation) =>
    apiRequest<LearningSummary>(`/users/me/reading-attempts/${attemptId}/parent-observation`, {
      method: "PATCH", body: observation,
    }),
  getReadingSetup: () => apiRequest<ReadingSetup>("/users/me/reading-preferences"),
  saveReadingPreferences: (preferences: ReadingPreferences) =>
    apiRequest<ReadingPreferences>("/users/me/reading-preferences", { method: "PUT", body: preferences }),
  createStarterStory: (topic?: ReadingTopicId) =>
    apiRequest<GeneratedStory>("/users/me/stories/starter", { method: "POST", body: { topic } }),
  updateProfile: (data: { birthday?: string; gender?: string }) =>
    apiRequest<{ success: boolean }>("/users/me/profile", {
      method: "PUT",
      body: data,
    }),

  addKnownWords: (words: string[], source?: string, metadata?: ParentWordMetadata) =>
    apiRequest<{ success: boolean; count: number }>("/users/me/known-words", {
      method: "POST",
      body: { words, source, ...metadata },
    }),

  getKnownWords: () =>
    apiRequest<{ words: string[] }>("/users/me/known-words"),

  getWordLibrary: () => apiRequest<WordLibrary>("/users/me/word-library"),

  updateParentWord: (word: string, metadata: ParentWordMetadata) =>
    apiRequest<{ success: boolean }>(`/users/me/known-words/${encodeURIComponent(word)}`, {
      method: "PATCH", body: metadata,
    }),

  removeKnownWord: (word: string) =>
    apiRequest<{ success: boolean }>(
      `/users/me/known-words/${encodeURIComponent(word)}`,
      { method: "DELETE" }
    ),

  scanKnownWords: async (file: File) => {
    const token = localStorage.getItem("auth_token");
    const headers: Record<string, string> = {};
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const formData = new FormData();
    formData.append("file", file);
    const response = await fetch(`${API_BASE_URL}/users/me/known-words/scan`, {
      method: "POST",
      headers,
      body: formData,
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: "Scan failed" }));
      throw new Error(error.detail || `HTTP ${response.status}`);
    }
    return response.json() as Promise<{
      words: string[];
      raw_count: number;
      truncated: boolean;
    }>;
  },

  completeOnboarding: () =>
    apiRequest<{ success: boolean }>("/users/me/onboarding/complete", {
      method: "POST",
    }),

  getStories: () =>
    apiRequest<{ stories: StoryItem[] }>("/users/me/stories"),

  generateStory: (options?: {
    max_new_words?: number;
    target_length?: number;
    topic?: ReadingTopicId;
  }) =>
    apiRequest<GeneratedStory>("/users/me/stories/generate", {
      method: "POST",
      body: options || {},
    }),

  getStory: (storyId: number) =>
    apiRequest<StoryDetail>(`/users/me/stories/${storyId}`),

  completeStory: (storyId: number, addWords: string[] = [], attemptId?: string) =>
    apiRequest<{ success: boolean; words_added: number }>(
      `/users/me/stories/${storyId}/complete`,
      {
        method: "POST",
        body: { add_words: addWords, attempt_id: attemptId },
      }
    ),
};

export const readingApi = {
  summary: () => apiRequest<ReadingSummary>("/users/me/reading-progress"),
  checkpoint: (storyId: string) => apiRequest<{ checkpoint: ReadingCheckpoint | null }>(
    `/users/me/reading-progress/${encodeURIComponent(storyId)}`,
  ),
  events: (attemptId: string) => apiRequest<{ events: ReadingOutcome[] }>(
    `/users/me/reading-attempts/${encodeURIComponent(attemptId)}`,
  ),
};
