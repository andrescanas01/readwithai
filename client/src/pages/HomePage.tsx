import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { userApi, mediaApi, StoryItem } from "../api/client";
import "./AuthPages.css";

export function HomePage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [stories, setStories] = useState<StoryItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isGenerating, setIsGenerating] = useState(false);

  useEffect(() => {
    loadStories();
  }, []);

  const loadStories = async () => {
    try {
      const response = await userApi.getStories();
      setStories(response.stories);
    } catch {
      // Ignore errors for now
    } finally {
      setIsLoading(false);
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  const handleGenerateStory = async () => {
    setIsGenerating(true);
    try {
      const story = await userApi.generateStory();
      // Add the new story to the list and navigate to read it
      setStories((prev) => [
        {
          id: story.story_id,
          title: story.title,
          completed: false,
          created_at: new Date().toISOString(),
        },
        ...prev,
      ]);
      navigate(`/read/${story.story_id}`);
    } catch (err) {
      alert(err instanceof Error ? err.message : "Failed to generate story");
    } finally {
      setIsGenerating(false);
    }
  };

  const handleReadStory = (storyId: number | string) => {
    // Trigger background illustration generation (fire and forget)
    // This starts generating illustrations for all pages while the user begins reading
    mediaApi.generateIllustrations(storyId);

    // Navigate to the reading session immediately (don't wait for illustrations)
    navigate(`/read/${storyId}`);
  };

  const formatDate = (dateStr: string) => {
    const date = new Date(dateStr);
    return date.toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  };

  return (
    <div className="home-page">
      <header className="home-header">
        <div className="home-greeting">
          <h1>Welcome, {user?.username}!</h1>
          <p>Ready to read today?</p>
        </div>
        <button onClick={handleLogout} className="logout-btn">
          Sign Out
        </button>
      </header>

      <main className="home-content">
        <button
          onClick={handleGenerateStory}
          className="generate-story-btn"
          disabled={isGenerating}
        >
          {isGenerating ? "Generating..." : "Generate New Story"}
        </button>

        <section className="stories-section">
          <h2>Your Stories</h2>

          {isLoading ? (
            <div className="loading-screen" style={{ minHeight: "200px" }}>
              <div className="loading-spinner"></div>
            </div>
          ) : stories.length > 0 ? (
            <div className="stories-list">
              {stories.map((story) => (
                <div
                  key={story.id}
                  className="story-card"
                  onClick={() => handleReadStory(story.id)}
                >
                  <div className="story-info">
                    <h3>{story.title}</h3>
                    <span className="story-date">{formatDate(story.created_at)}</span>
                  </div>
                  <span className={`story-status ${story.completed ? "completed" : "in-progress"}`}>
                    {story.completed ? "Completed" : "In Progress"}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-stories">
              <span style={{ fontSize: "3rem" }}>📚</span>
              <p>No stories yet! Generate your first story above.</p>
            </div>
          )}
        </section>

        {/* Demo stories for testing reading session */}
        <section className="demo-section">
          <h3>Demo Stories (for testing)</h3>
          <div className="demo-stories">
            <button
              className="demo-story-btn"
              onClick={() => handleReadStory("flopsy")}
            >
              Flopsy's Garden Adventure
            </button>
            <button
              className="demo-story-btn"
              onClick={() => handleReadStory("river")}
            >
              River of Sparkles
            </button>
          </div>
        </section>
      </main>
    </div>
  );
}
