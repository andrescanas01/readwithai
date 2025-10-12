import { useMemo, useState } from "react";
import ReadingSession from "./components/ReadingSession";

function App() {
  const [storyId, setStoryId] = useState("flopsy");

  const stories = useMemo(
    () => [
      { id: "flopsy", title: "Flopsy's Garden Adventure" },
      { id: "river", title: "River of Sparkles" }
    ],
    []
  );

  return (
    <div className="app">
      <header>
        <h1>ReadWithAI</h1>
        <p className="tagline">A real-time reading buddy that listens, cheers, and helps.</p>
      </header>
      <section className="story-picker">
        <label htmlFor="story">Choose a story:</label>
        <select
          id="story"
          value={storyId}
          onChange={(event) => setStoryId(event.target.value)}
        >
          {stories.map((story) => (
            <option key={story.id} value={story.id}>
              {story.title}
            </option>
          ))}
        </select>
      </section>
      <ReadingSession storyId={storyId} />
      <footer>
        <small>Signed in as guest. Supabase auth integration ready for future expansion.</small>
      </footer>
    </div>
  );
}

export default App;
