import { useState, FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { userApi } from "../api/client";
import "./AuthPages.css";

type OnboardingStep = 1 | 2 | 3;

export function OnboardingFlow() {
  const [step, setStep] = useState<OnboardingStep>(1);
  const [birthday, setBirthday] = useState("");
  const [gender, setGender] = useState("");
  const [wordsText, setWordsText] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");

  const { refreshUser } = useAuth();
  const navigate = useNavigate();

  const handleNextFromBirthday = async () => {
    if (!birthday) {
      setError("Please enter your birthday");
      return;
    }
    setError("");
    setStep(2);
  };

  const handleNextFromGender = () => {
    setStep(3);
  };

  const handleComplete = async (e: FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);
    setError("");

    try {
      // Save profile (birthday, gender)
      await userApi.updateProfile({
        birthday: birthday || undefined,
        gender: gender || undefined,
      });

      // Parse and save words
      const words = wordsText
        .split(/[,\n]+/)
        .map((w) => w.trim().toLowerCase())
        .filter((w) => w.length > 0);

      if (words.length > 0) {
        await userApi.addKnownWords(words);
      }

      // Mark onboarding as complete
      await userApi.completeOnboarding();

      // Refresh user state and redirect
      await refreshUser();
      navigate("/home", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="onboarding-page">
      <div className="onboarding-container">
        <div className="onboarding-header">
          <h1>Let's Get to Know You!</h1>
          <p>This helps us create stories just for you</p>
        </div>

        <div className="step-indicator">
          <div className={`step-dot ${step >= 1 ? "active" : ""} ${step > 1 ? "completed" : ""}`} />
          <div className={`step-dot ${step >= 2 ? "active" : ""} ${step > 2 ? "completed" : ""}`} />
          <div className={`step-dot ${step >= 3 ? "active" : ""}`} />
        </div>

        {error && <div className="auth-error">{error}</div>}

        {step === 1 && (
          <div className="onboarding-step">
            <h2 className="step-title">When is your birthday?</h2>
            <div className="form-group">
              <input
                type="date"
                value={birthday}
                onChange={(e) => setBirthday(e.target.value)}
                max={new Date().toISOString().split("T")[0]}
                className="words-input"
                style={{ minHeight: "auto" }}
              />
            </div>
            <div className="button-group">
              <button type="button" className="btn-primary" onClick={handleNextFromBirthday}>
                Next
              </button>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="onboarding-step">
            <h2 className="step-title">I am a...</h2>
            <div className="gender-options">
              {["Boy", "Girl", "Prefer not to say"].map((option) => (
                <label
                  key={option}
                  className={`gender-option ${gender === option.toLowerCase() ? "selected" : ""}`}
                >
                  <input
                    type="radio"
                    name="gender"
                    value={option.toLowerCase()}
                    checked={gender === option.toLowerCase()}
                    onChange={(e) => setGender(e.target.value)}
                  />
                  <span>{option}</span>
                </label>
              ))}
            </div>
            <div className="button-group">
              <button type="button" className="btn-secondary" onClick={() => setStep(1)}>
                Back
              </button>
              <button type="button" className="btn-primary" onClick={handleNextFromGender}>
                Next
              </button>
            </div>
          </div>
        )}

        {step === 3 && (
          <form className="onboarding-step" onSubmit={handleComplete}>
            <h2 className="step-title">What words do you already know?</h2>
            <textarea
              className="words-input"
              value={wordsText}
              onChange={(e) => setWordsText(e.target.value)}
              placeholder="Enter words you can read (separated by commas or new lines)&#10;&#10;For example:&#10;the, a, is, cat, dog, run, see, I, you, we"
              disabled={isSubmitting}
            />
            <p className="words-hint">
              Enter simple words your child already knows. We'll use these to create personalized stories!
            </p>
            <div className="button-group">
              <button type="button" className="btn-secondary" onClick={() => setStep(2)} disabled={isSubmitting}>
                Back
              </button>
              <button type="submit" className="btn-primary" disabled={isSubmitting}>
                {isSubmitting ? "Saving..." : "Complete Setup"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
