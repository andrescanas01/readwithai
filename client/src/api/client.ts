const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

interface ApiOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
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
}

export interface StoryDetail {
  id: number;
  title: string;
  content: string;
  new_words: string[];
  completed: boolean;
  created_at: string;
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

export const userApi = {
  updateProfile: (data: { birthday?: string; gender?: string }) =>
    apiRequest<{ success: boolean }>("/users/me/profile", {
      method: "PUT",
      body: data,
    }),

  addKnownWords: (words: string[]) =>
    apiRequest<{ success: boolean; count: number }>("/users/me/known-words", {
      method: "POST",
      body: { words },
    }),

  getKnownWords: () =>
    apiRequest<{ words: string[] }>("/users/me/known-words"),

  completeOnboarding: () =>
    apiRequest<{ success: boolean }>("/users/me/onboarding/complete", {
      method: "POST",
    }),

  getStories: () =>
    apiRequest<{ stories: StoryItem[] }>("/users/me/stories"),

  generateStory: (options?: {
    max_new_words?: number;
    target_length?: number;
    topic?: string;
  }) =>
    apiRequest<GeneratedStory>("/users/me/stories/generate", {
      method: "POST",
      body: options || {},
    }),

  getStory: (storyId: number) =>
    apiRequest<StoryDetail>(`/users/me/stories/${storyId}`),

  completeStory: (storyId: number, addWords: string[] = []) =>
    apiRequest<{ success: boolean; words_added: number }>(
      `/users/me/stories/${storyId}/complete`,
      {
        method: "POST",
        body: { add_words: addWords },
      }
    ),
};
