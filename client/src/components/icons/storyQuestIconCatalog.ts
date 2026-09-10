export const storyQuestIconNames = [
  "arrowRight",
  "bookOpen",
  "calendarDays",
  "checkCircle",
  "chevronDown",
  "chevronRight",
  "circleArrowRight",
  "clock",
  "draft",
  "home",
  "journey",
  "settings",
  "shield",
  "sparkles",
  "star",
  "target",
  "trophy",
  "userPlus",
  "wand",
] as const;

export type StoryQuestIconName = (typeof storyQuestIconNames)[number];
