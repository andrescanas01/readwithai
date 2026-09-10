export type PracticeSkillId = "short_a" | "short_vowels" | "sh_digraph";
export type ReadingTopicId = "pets" | "home" | "outdoors";
export interface ReadingPreferences {
  comfort: "starting" | "words" | "sentences" | "not_sure";
  practice_skill: PracticeSkillId;
  topic: ReadingTopicId;
}
export interface ReadingSetup {
  preferences: ReadingPreferences & {
    configured: boolean;
    updated_at: string | null;
  };
  catalog: {
    version: string;
    review_status: string;
    skills: {
      id: PracticeSkillId;
      label: string;
      description: string;
      prerequisites: string;
    }[];
    topics: { id: ReadingTopicId; label: string }[];
  };
}
export const defaultReadingPreferences: ReadingPreferences = {
  comfort: "not_sure",
  practice_skill: "short_a",
  topic: "pets",
};
export interface StoryLearningPlan {
  content_source: "starter" | "generated" | "fallback";
  plan: {
    version: string;
    review_status: string;
    skill_id: PracticeSkillId;
    topic: ReadingTopicId;
    target_words: string[];
    familiar_words: string[];
    support_words: string[];
    max_new_words: number;
    min_length: number;
    max_length: number;
    target_length: number;
  };
  comprehension: {
    question: string;
    choices: string[];
    answer: number;
    evidence: string;
  } | null;
}
