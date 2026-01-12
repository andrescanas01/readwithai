import { BrowserRouter, Routes, Route, Navigate, useParams, useNavigate } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { LoginPage } from "./pages/LoginPage";
import { RegisterPage } from "./pages/RegisterPage";
import { OnboardingFlow } from "./pages/OnboardingFlow";
import { HomePage } from "./pages/HomePage";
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

  // Get the story ID from the URL params
  const currentStoryId = storyId || "flopsy";

  return (
    <div className="app">
      <ReadingSession
        storyId={currentStoryId}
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
