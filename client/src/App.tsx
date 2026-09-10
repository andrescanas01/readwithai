import { BrowserRouter, Routes, Route, Navigate, useParams, useNavigate } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { LoginPage } from "./pages/LoginPage";
import { RegisterPage } from "./pages/RegisterPage";
import { OnboardingFlow } from "./pages/OnboardingFlow";
import { HomePage } from "./pages/HomePage";
import { MasteredWordsPage } from "./pages/MasteredWordsPage";
import { PolicyReviewPage } from "./pages/PolicyReviewPage";
import { ReadingSetupPage } from "./pages/ReadingSetupPage";
import { PracticePage } from "./pages/PracticePage";
import ReadingSession from "./components/ReadingSession";

function RootRedirect() {
  const { isAuthenticated, isLoading, user } = useAuth();

  if (isLoading) {
    return (
      <div className="loading-screen">
        <div className="loading-spinner"></div>
        <p>Loading...</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  if (user && !user.onboarding_completed) {
    return <Navigate to="/onboarding" replace />;
  }

  return <Navigate to="/home" replace />;
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<RootRedirect />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/policy-review" element={<PolicyReviewPage />} />
      <Route path="/settings" element={<ProtectedRoute><ReadingSetupPage /></ProtectedRoute>} />
      <Route path="/practice" element={<ProtectedRoute><PracticePage /></ProtectedRoute>} />
      <Route path="/stories/new" element={<ProtectedRoute><ReadingSetupPage createStory /></ProtectedRoute>} />
      <Route
        path="/onboarding"
        element={
          <ProtectedRoute>
            <OnboardingFlow />
          </ProtectedRoute>
        }
      />
      <Route
        path="/home"
        element={
          <ProtectedRoute>
            <HomePage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/words"
        element={
          <ProtectedRoute>
            <MasteredWordsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/read/:storyId"
        element={
          <ProtectedRoute>
            <ReadingSessionWrapper />
          </ProtectedRoute>
        }
      />
      {/* Fallback for unknown routes */}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

function ReadingSessionWrapper() {
  const { storyId } = useParams<{ storyId: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();

  // Get the story ID from the URL params
  const currentStoryId = storyId || "flopsy";

  return (
    <div className="app">
      <ReadingSession
        storyId={currentStoryId}
        learnerId={user?.user_id}
        setStoryId={(id) => navigate(`/read/${id}`)}
        stories={[
          { id: "flopsy", title: "Flopsy's Garden Adventure" },
          { id: "river", title: "River of Sparkles" },
        ]}
      />
    </div>
  );
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
