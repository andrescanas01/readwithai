import { useEffect, useMemo, useState, type SyntheticEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { API_BASE_URL, userApi, readingApi, StoryItem } from "../api/client";
import type { ReadingCheckpoint, ReadingSummary } from "../features/reading/contracts";
import { StoryQuestIcon, type StoryQuestIconName } from "../components/icons/StoryQuestIcon";
import { StorybookAtmosphere } from "../components/motion/StorybookAtmosphere";
import { useStorybookMotionSurface } from "../components/motion/useStorybookMotionSurface";
import "../styles/storyquest-home.css";

type StoryStatus = "In Progress" | "Completed" | "Draft";
type StoryScene = "dog-cat" | "river" | "treehouse";
type DemoScene = "bunny" | "sparkles" | "dragon";
interface HomeStoryCard {
  id: string | number;
  title: string;
  dateLabel: string;
  status: StoryStatus;
  progressLabel: string;
  progressPercent: number;
  scene: StoryScene;
  coverUrl?: string;
}

interface DemoStoryCard {
  id?: string;
  title: string;
  description: string;
  readTimeLabel: string;
  scene: DemoScene;
  imageUrl?: string;
}

interface QuickAction {
  label: string;
  description: string;
  icon: StoryQuestIconName;
  tone: "purple" | "gold" | "mint" | "pink";
  to?: string;
}

const storyScenes: StoryScene[] = ["dog-cat", "river", "treehouse"];

function firstIllustrationUrl(storyId: string | number) {
  return `${API_BASE_URL}/api/illustrations/${encodeURIComponent(String(storyId))}/1`;
}

const demoStories: DemoStoryCard[] = [
  {
    id: "flopsy",
    title: "Flopsy's Garden Adventure",
    description: "A curious bunny discovers the wonder of growing things.",
    readTimeLabel: "Sample story",
    scene: "bunny",
    imageUrl: firstIllustrationUrl("flopsy"),
  },
  {
    id: "river",
    title: "River of Sparkles",
    description: "Follow the shimmering river to a magical surprise.",
    readTimeLabel: "Sample story",
    scene: "sparkles",
    imageUrl: firstIllustrationUrl("river"),
  },
];

const quickActions: QuickAction[] = [
  { label: "Word Library", description: "Explore new words", icon: "bookOpen", tone: "purple", to: "/words" },
  { label: "Your Stories", description: "Find your saved reading", icon: "journey", tone: "gold", to: "#sq-your-stories-title" },
  { label: "Reading Summary", description: "See observed app activity", icon: "star", tone: "mint", to: "#reading-progress" },
  { label: "Parent Settings", description: "Adjust the practice focus", icon: "settings", tone: "pink", to: "/settings" },
  { label: "Word Practice", description: "Optional words to revisit", icon: "bookOpen", tone: "mint", to: "/practice" },
];

function formatDate(dateStr: string) {
  const date = new Date(dateStr);
  if (Number.isNaN(date.getTime())) return "Date unavailable";
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function toDisplayName(username?: string) {
  if (!username) return "Reader";
  const clean = username.trim();
  if (!clean) return "Reader";
  return clean.charAt(0).toUpperCase() + clean.slice(1);
}

function mapStory(story: StoryItem, index: number, checkpoint?: ReadingCheckpoint, progressAvailable = true): HomeStoryCard {
  const completed = checkpoint?.complete ?? story.completed;
  return {
    id: story.id,
    title: story.title,
    dateLabel: formatDate(story.created_at),
    status: completed ? "Completed" : checkpoint?.started ? "In Progress" : "Draft",
    progressLabel: checkpoint ? `${checkpoint.current_index}/${checkpoint.word_count} words moved through`
      : !progressAvailable ? "Saved progress unavailable" : completed ? "Finished previously · detailed progress unavailable" : "Ready to start",
    progressPercent: checkpoint ? 100 * checkpoint.current_index / checkpoint.word_count : 0,
    scene: storyScenes[index % storyScenes.length],
    coverUrl: firstIllustrationUrl(story.id),
  };
}

function StoryQuestLogo() {
  return (
    <div className="storyquest-logo" role="img" aria-label="StoryQuest AI Reading Tutor">
      <div className="storyquest-logo__mark" aria-hidden="true">
        <span className="storyquest-logo__aura" />
        <img
          src="/storyquest/brand-v2/storyquest-emblem-v2.png"
          alt=""
          width={384}
          height={384}
          draggable={false}
        />
        <span className="storyquest-logo__story-spark storyquest-logo__story-spark--one" />
        <span className="storyquest-logo__story-spark storyquest-logo__story-spark--two" />
      </div>
      <div>
        <div className="storyquest-logo__title">StoryQuest</div>
        <div className="storyquest-logo__subtitle">AI Reading Tutor</div>
      </div>
    </div>
  );
}

function HeaderNav({
  displayName,
  onLogout,
  onNavigate,
  completedReadings,
}: {
  displayName: string;
  onLogout: () => void;
  onNavigate: (to: string) => void;
  completedReadings: number | null;
}) {
  const initial = displayName.charAt(0).toUpperCase();
  const useAthenaPortrait = displayName.trim().toLowerCase() === "athena";
  return (
    <header className="storyquest-header">
      <StoryQuestLogo />
      <nav className="storyquest-nav" aria-label="Primary navigation">
        <button className="storyquest-nav__item storyquest-nav__item--active" onClick={() => onNavigate("/home")}>
          <StoryQuestIcon name="home" className="sq-nav-icon sq-nav-icon--home" /> Home
        </button>
        <button className="storyquest-nav__item" onClick={() => onNavigate("#sq-your-stories-title")} type="button">
          <StoryQuestIcon name="journey" className="sq-nav-icon sq-nav-icon--journey" /> My Journey
        </button>
        <button className="storyquest-nav__item" onClick={() => onNavigate("/words")} type="button">
          <StoryQuestIcon name="bookOpen" className="sq-nav-icon sq-nav-icon--library" /> Word Library
        </button>
        <button className="storyquest-nav__item" onClick={() => onNavigate("#reading-progress")} type="button">
          <StoryQuestIcon name="star" className="sq-nav-icon sq-nav-icon--progress" /> Progress
        </button>
      </nav>
      <div className="storyquest-userbar">
        <div className="storyquest-points" role="group" aria-label="Finished readings">
          <StoryQuestIcon name="star" className="sq-points-icon" size={24} />
          <strong>{completedReadings ?? "—"}</strong>
          <span>Finished Readings</span>
        </div>
        <div className="storyquest-divider" aria-hidden="true" />
        <details className="storyquest-profile-menu">
        <summary className="storyquest-profile" aria-label={`Account for ${displayName}`}>
          <span className={`storyquest-avatar ${useAthenaPortrait ? "storyquest-avatar--illustrated" : ""}`} aria-hidden="true">
            {useAthenaPortrait ? (
              <img
                className="storyquest-avatar__portrait"
                src="/storyquest/brand-v2/athena-avatar-v2.png"
                alt=""
                width={256}
                height={256}
                draggable={false}
              />
            ) : initial}
            <i className="storyquest-avatar__booklight" />
          </span>
          <span>{displayName}</span>
          <StoryQuestIcon name="chevronDown" className="sq-profile-chevron" size={16} />
        </summary>
        <button type="button" className="sq-text-link" onClick={onLogout}>Sign out</button>
        </details>
      </div>
    </header>
  );
}

function MasteredWordsCard({ count, onManage }: { count: number | null; onManage: () => void }) {
  return (
    <aside className="sq-mastered-card" aria-label="Familiar words">
      <h2>
        <StoryQuestIcon name="sparkles" className="sq-heading-flourish" size={18} />
        Familiar Words
        <StoryQuestIcon name="sparkles" className="sq-heading-flourish sq-heading-flourish--mirror" size={18} />
      </h2>
      <div className="sq-mastered-card__body">
        <div className="sq-mastery-relic" aria-hidden="true">
          <span className="sq-mastery-relic__aura" />
          <img
            className="sq-mastery-relic__art"
            src="/storyquest/brand-v2/mastery-relic-v2.png"
            alt=""
            width={384}
            height={384}
            draggable={false}
          />
          <span className="sq-mastery-relic__glint" />
        </div>
        <div>
          <strong>{count ?? "—"}</strong>
          <span>{count === null ? "Count unavailable" : "parent reports + app observations"}</span>
        </div>
      </div>
      <button className="sq-manage-words" onClick={onManage}>
        <StoryQuestIcon name="bookOpen" size={21} /> Manage Word Library <StoryQuestIcon name="chevronRight" size={20} />
      </button>
    </aside>
  );
}

function HeroDashboard({
  displayName,
  masteredWordsCount,
  isGenerating,
  onGenerate,
  onManageWords,
}: {
  displayName: string;
  masteredWordsCount: number | null;
  isGenerating: boolean;
  onGenerate: () => void;
  onManageWords: () => void;
}) {
  const motionSurfaceRef = useStorybookMotionSurface();

  return (
    <section
      ref={motionSurfaceRef}
      className="sq-hero"
      aria-labelledby="sq-hero-title"
      data-motion-active="false"
    >
      <img className="sq-hero__image" src="/storyquest/header-homepage.png" alt="" aria-hidden="true" />
      <StorybookAtmosphere />
      <div className="sq-hero__copy">
        <h1 id="sq-hero-title">
          Welcome, {displayName}! <StoryQuestIcon name="sparkles" className="sq-hero-sparkles" size={30} />
        </h1>
        <p>Ready for a new adventure?</p>
        <p>Let&apos;s create a magical story together.</p>
        <button className="sq-primary-cta" onClick={onGenerate} disabled={isGenerating}>
          <StoryQuestIcon name="wand" size={24} />
          <span>{isGenerating ? "Creating Magic..." : "Generate New Story"}</span>
          <i className="sq-primary-cta__glint" aria-hidden="true" />
        </button>
      </div>
      <MasteredWordsCard count={masteredWordsCount} onManage={onManageWords} />
    </section>
  );
}

function SceneThumbnail({
  scene,
  compact = false,
  imageUrl,
}: {
  scene: StoryScene | DemoScene;
  compact?: boolean;
  imageUrl?: string;
}) {
  const handleImageError = (event: SyntheticEvent<HTMLImageElement>) => {
    event.currentTarget.parentElement?.classList.remove("sq-scene--has-image");
    event.currentTarget.remove();
  };

  return (
    <div className={`sq-scene sq-scene--${scene} ${compact ? "sq-scene--compact" : ""} ${imageUrl ? "sq-scene--has-image" : ""}`} aria-hidden="true">
      {imageUrl ? <img className="sq-scene__image" src={imageUrl} alt="" onError={handleImageError} /> : null}
      <span className="sq-scene__sun" />
      <span className="sq-scene__moon" />
      <span className="sq-scene__subject" />
      <span className="sq-scene__sparkles" />
    </div>
  );
}

function statusIconName(status: StoryStatus): StoryQuestIconName {
  if (status === "Completed") return "checkCircle";
  if (status === "Draft") return "draft";
  return "clock";
}

function StoryCard({ story, onOpen }: { story: HomeStoryCard; onOpen: (id: string | number) => void }) {
  const statusClass = story.status.toLowerCase().replace(/\s+/g, "-");
  return (
    <button className="sq-story-card" onClick={() => onOpen(story.id)}>
      <SceneThumbnail scene={story.scene} imageUrl={story.coverUrl} />
      <span className={`sq-status sq-status--${statusClass}`}>
        <StoryQuestIcon name={statusIconName(story.status)} size={14} strokeWidth={2} />
        {story.status}
      </span>
      <div className="sq-story-card__body">
        <h3>{story.title}</h3>
        <p className="sq-story-date">
          <StoryQuestIcon name="calendarDays" size={14} strokeWidth={2} />
          {story.dateLabel}
        </p>
        <p className="sq-story-progress">{story.progressLabel}</p>
        <div className="sq-progress-track" aria-hidden="true">
          <span
            className={`sq-progress-fill sq-progress-fill--${statusClass}`}
            style={{ width: `${story.progressPercent}%` }}
          />
        </div>
        <span className="sq-card-arrow" aria-hidden="true">
          <StoryQuestIcon name="arrowRight" size={23} />
        </span>
      </div>
    </button>
  );
}

function YourStories({
  stories,
  isLoading,
  onOpenStory,
  failed,
}: {
  stories: HomeStoryCard[];
  isLoading: boolean;
  onOpenStory: (id: string | number) => void;
  failed: boolean;
}) {
  const [showAll, setShowAll] = useState(false);
  return (
    <section className="sq-panel sq-your-stories" aria-labelledby="sq-your-stories-title">
      <div className="sq-section-heading">
        <h2 id="sq-your-stories-title">
          <StoryQuestIcon name="sparkles" className="sq-heading-flourish" size={20} />
          Your Stories
          <StoryQuestIcon name="sparkles" className="sq-heading-flourish sq-heading-flourish--mirror" size={20} />
        </h2>
        {stories.length > 3 && <button className="sq-text-link" type="button" onClick={() => setShowAll(value => !value)}>{showAll ? "Show fewer" : "View All Stories"}</button>}
      </div>
      {isLoading ? (
        <div className="sq-loading">Gathering your stories...</div>
      ) : failed ? <p>Your stories are unavailable. Use Retry dashboard above to load them.</p> : stories.length === 0 ? <p>No saved stories yet. Choose a sample below or create your first story.</p> : (
        <div className="sq-story-grid">
          {(showAll ? stories : stories.slice(0, 3)).map((story, index) => (
            <StoryCard key={`${story.id}-${index}`} story={story} onOpen={onOpenStory} />
          ))}
        </div>
      )}
    </section>
  );
}

function DemoStoryCardView({ demo, onOpen }: { demo: DemoStoryCard; onOpen: (id: string) => void }) {
  const demoId = demo.id;
  const content = (
    <>
      <SceneThumbnail scene={demo.scene} compact imageUrl={demo.imageUrl} />
      <div className="sq-demo-card__copy">
        <h3>{demo.title}</h3>
        <p>{demo.description}</p>
        <span>
          <StoryQuestIcon name="clock" size={13} strokeWidth={2} />
          {demo.readTimeLabel}
        </span>
      </div>
      <span className="sq-demo-arrow" aria-hidden="true">
        <StoryQuestIcon name="arrowRight" size={21} />
      </span>
    </>
  );
  if (!demoId) {
    return <div className="sq-demo-card sq-demo-card--disabled">{content}</div>;
  }
  return <button className="sq-demo-card" onClick={() => onOpen(demoId)}>{content}</button>;
}

function DemoStories({ onOpenStory }: { onOpenStory: (id: string) => void }) {
  return (
    <section className="sq-demo-strip" aria-labelledby="sq-demo-title">
      <div className="sq-demo-heading">
        <h2 id="sq-demo-title">
          <StoryQuestIcon name="wand" className="sq-demo-heading-icon" size={22} />
          Demo Stories
        </h2>
        <p>Try these sample adventures!</p>
      </div>
      <div className="sq-demo-grid">
        {demoStories.map((demo) => (
          <DemoStoryCardView key={demo.title} demo={demo} onOpen={onOpenStory} />
        ))}
      </div>
    </section>
  );
}

function QuickActions({ onNavigate }: { onNavigate: (to: string) => void }) {
  return (
    <aside className="sq-panel sq-quick-actions" aria-labelledby="sq-actions-title">
      <h2 id="sq-actions-title">
        <StoryQuestIcon name="sparkles" className="sq-heading-flourish" size={20} />
        Quick Actions
        <StoryQuestIcon name="sparkles" className="sq-heading-flourish sq-heading-flourish--mirror" size={20} />
      </h2>
      <div className="sq-action-list">
        {quickActions.map((action) => {
          const tile = (
            <>
              <span className={`sq-action-icon sq-action-icon--${action.tone}`} aria-hidden="true">
                <StoryQuestIcon name={action.icon} size={27} />
              </span>
              <span className="sq-action-copy">
                <strong>{action.label}</strong>
                <span>{action.description}</span>
              </span>
              <StoryQuestIcon name="chevronRight" className="sq-action-chevron" size={26} />
            </>
          );
          if (action.to) {
            return <button key={action.label} className="sq-action-tile" onClick={() => onNavigate(action.to!)}>{tile}</button>;
          }
          return <button key={action.label} className="sq-action-tile" type="button" aria-disabled="true">{tile}</button>;
        })}
      </div>
    </aside>
  );
}

export function HomePage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [stories, setStories] = useState<StoryItem[]>([]);
  const [masteredWordsCount, setMasteredWordsCount] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [progress, setProgress] = useState<ReadingSummary | null>(null);
  const [loadErrors, setLoadErrors] = useState<string[]>([]);
  const [loadAttempt, setLoadAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    async function loadHomeData() {
      setIsLoading(true);
      const [storyResult, wordsResult, progressResult] = await Promise.allSettled([
        userApi.getStories(),
        userApi.getWordLibrary(),
        readingApi.summary(),
      ]);
      if (!active) return;
      if (storyResult.status === "fulfilled") {
        setStories(storyResult.value.stories);
      }
      if (wordsResult.status === "fulfilled") {
        setMasteredWordsCount(wordsResult.value.familiar_count);
      }
      if (progressResult.status === "fulfilled") setProgress(progressResult.value);
      setLoadErrors([
        ...(storyResult.status === "rejected" ? ["Your stories couldn't load."] : []),
        ...(wordsResult.status === "rejected" ? ["Your word count couldn't load."] : []),
        ...(progressResult.status === "rejected" ? ["Your reading progress couldn't load."] : []),
      ]);
      setIsLoading(false);
    }
    void loadHomeData();
    return () => {
      active = false;
    };
  }, [loadAttempt]);

  const displayName = useMemo(() => toDisplayName(user?.username), [user?.username]);
  const storyCards = useMemo(() => {
    return stories.map((story, index) => mapStory(story, index,
      progress?.stories.find(checkpoint => checkpoint.story_id === String(story.id)), progress !== null));
  }, [stories, progress]);
  const continueReading = progress?.stories.find(story => !story.complete);
  const handleNavigate = (to: string) => {
    if (to.startsWith("#")) document.getElementById(to.slice(1))?.scrollIntoView({ behavior: "smooth", block: "start" });
    else navigate(to);
  };

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  const handleGenerateStory = () => navigate("/stories/new");

  const handleReadStory = (storyId: number | string) => {
    navigate(`/read/${storyId}`);
  };

  return (
    <main className="storyquest-home">
      <div className="storyquest-shell">
        <div className="sq-page-constellation" aria-hidden="true">
          <svg viewBox="0 0 1480 1180" preserveAspectRatio="none" focusable="false">
            <path d="M34 190C132 128 194 197 276 164c85-34 92-112 190-105M1428 478c-106-48-174 33-259-4-69-30-76-94-167-93M70 1053c122-69 184 9 284-29 70-27 94-82 181-70" />
            <circle cx="276" cy="164" r="5" />
            <circle cx="1002" cy="381" r="4" />
            <circle cx="535" cy="954" r="4" />
          </svg>
        </div>
        <HeaderNav displayName={displayName} onLogout={handleLogout} onNavigate={handleNavigate} completedReadings={progress?.completed_attempts ?? null} />
        {loadErrors.length > 0 && <div className="reading-notice" role="alert">
          <p>{loadErrors.join(" ")}</p><button type="button" onClick={() => setLoadAttempt(value => value + 1)}>Retry dashboard</button>
        </div>}
        <HeroDashboard
          displayName={displayName}
          masteredWordsCount={masteredWordsCount}
          isGenerating={false}
          onGenerate={handleGenerateStory}
          onManageWords={() => navigate("/words")}
        />
        {continueReading && <section className="sq-panel sq-return-reading">
          <h2>Continue {continueReading.title}</h2>
          <p>Your place is saved at {continueReading.current_index} of {continueReading.word_count} words.</p>
          <button className="sq-text-link" type="button" onClick={() => handleReadStory(continueReading.story_id)}>Continue reading</button>
        </section>}
        <section className="sq-panel sq-reading-summary" id="reading-progress" aria-labelledby="reading-progress-title">
          <h2 id="reading-progress-title">Reading summary</h2>
          {progress ? <>
            <p>{progress.completed_attempts} finished readings · {progress.outcomes.independent ?? 0} word readings without help · {progress.outcomes.assisted ?? 0} with help · {progress.outcomes.manual ?? 0} manually moved past</p>
            <p>These are app observations, not a mastery score. Adding school or home words does not add reading activity.</p>
          </> : <p>{isLoading ? "Loading saved activity…" : "Saved activity is unavailable. Retry the dashboard to check it."}</p>}
        </section>
        <section className="storyquest-content-grid">
          <YourStories stories={storyCards} isLoading={isLoading} onOpenStory={handleReadStory} failed={loadErrors.includes("Your stories couldn't load.")} />
          <QuickActions onNavigate={handleNavigate} />
          <DemoStories onOpenStory={handleReadStory} />
        </section>
        <img className="sq-page-corner-nook" src="/storyquest/corner-nook-trimmed.png" alt="" aria-hidden="true" />
      </div>
    </main>
  );
}
