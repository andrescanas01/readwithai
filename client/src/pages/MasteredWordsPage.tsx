import { useCallback, useEffect, useRef, useState, FormEvent, ChangeEvent } from "react";
import { useNavigate } from "react-router-dom";
import { userApi } from "../api/client";
import { normalizeWords, parseWordList } from "../utils/words";
import type { LearningContext, ParentWordMetadata, ParentWordStatus, WordLibrary, WordLibraryEntry } from "../features/reading/wordLibrary";
import "./MasteredWordsPage.css";

const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const ALLOWED_MIME = ["image/jpeg", "image/png", "image/webp"];

interface ScanResult {
  words: string[];
  truncated: boolean;
}

function ParentReportEditor({ entry, onChanged }: { entry: WordLibraryEntry; onChanged: () => Promise<void> }) {
  const report = entry.parent_report;
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  if (!report) return null;
  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setSaving(true);
    setError("");
    try {
      await userApi.updateParentWord(entry.word, {
        learning_status: fields.get("status") as ParentWordStatus,
        learning_context: fields.get("context") as LearningContext,
        learned_on: String(fields.get("learned_on") || "") || null,
      });
      await onChanged();
    } catch {
      setError("Couldn't confirm this update. Reload the library before trying again.");
    } finally { setSaving(false); }
  };
  return <details className="word-report-editor">
    <summary>Edit report for {entry.word}</summary>
    <form onSubmit={save}>
      <label>Status<select name="status" defaultValue={report.status}>
        <option value="known">Known</option><option value="learning">Currently learning</option>
      </select></label>
      <label>Learned where?<select name="context" defaultValue={report.context}>
        <option value="school">School</option><option value="home">Home</option>
        <option value="other">Elsewhere</option><option value="unspecified">Not specified</option>
      </select></label>
      <label>Date learned (optional)<input type="date" name="learned_on" defaultValue={report.learned_on ?? ""} /></label>
      <button className="words-btn-secondary" disabled={saving}>{saving ? "Saving…" : "Save report"}</button>
      {error && <p role="alert">{error}</p>}
    </form>
  </details>;
}

export function MasteredWordsPage() {
  const navigate = useNavigate();
  const [library, setLibrary] = useState<WordLibrary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const [textInput, setTextInput] = useState("");
  const [savingManual, setSavingManual] = useState(false);
  const [metadata, setMetadata] = useState<ParentWordMetadata>({ learning_context: "school", learning_status: "known", learned_on: null });
  const [removing, setRemoving] = useState<string | null>(null);
  const loadEpoch = useRef(0);
  const scanEpoch = useRef(0);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [scanResult, setScanResult] = useState<ScanResult | null>(null);
  const [scanning, setScanning] = useState(false);
  const [savingScan, setSavingScan] = useState(false);
  const [scanInputDraft, setScanInputDraft] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Revoke any object URL on unmount so the browser doesn't leak the image.
  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  // Auto-clear info banner after a few seconds.
  useEffect(() => {
    if (!info) return;
    const t = setTimeout(() => setInfo(null), 4000);
    return () => clearTimeout(t);
  }, [info]);

  const loadWords = useCallback(async () => {
    const epoch = ++loadEpoch.current;
    setLoading(true);
    try {
      const resp = await userApi.getWordLibrary();
      if (epoch !== loadEpoch.current) return;
      setLibrary(resp);
      setError(null);
    } catch (err) {
      if (epoch === loadEpoch.current) setError(err instanceof Error ? err.message : "Failed to load words");
    } finally {
      if (epoch === loadEpoch.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadWords();
    return () => { loadEpoch.current += 1; scanEpoch.current += 1; };
  }, [loadWords]);

  const handleAddManual = async (e: FormEvent) => {
    e.preventDefault();
    const newWords = parseWordList(textInput);
    if (newWords.length === 0) {
      setError("Type at least one word");
      return;
    }
    setSavingManual(true);
    try {
      const resp = await userApi.addKnownWords(newWords, "dashboard_manual", metadata);
      setTextInput("");
      setInfo(`Added ${resp.count} parent report${resp.count === 1 ? "" : "s"}. Existing reports are unchanged; use Edit report to correct one.`);
      await loadWords();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add words");
    } finally {
      setSavingManual(false);
    }
  };

  const handleRemove = async (word: string) => {
    setRemoving(word);
    try {
      await userApi.removeKnownWord(word);
      await loadWords();
      setInfo(`Removed your report for ${word}. Any app reading observations are still kept.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove word");
    } finally { setRemoving(null); }
  };

  const resetScan = () => {
    scanEpoch.current += 1;
    setScanning(false);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setSelectedFile(null);
    setPreviewUrl(null);
    setScanResult(null);
    setScanInputDraft("");
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const handleFileSelect = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!ALLOWED_MIME.includes(file.type)) {
      setError("Use a JPEG, PNG, or WebP image.");
      e.target.value = "";
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setError("Image must be 10 MB or smaller.");
      e.target.value = "";
      return;
    }
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    scanEpoch.current += 1;
    setSelectedFile(file);
    setPreviewUrl(URL.createObjectURL(file));
    setScanResult(null);
  };

  const handleProcessImage = async () => {
    if (!selectedFile) return;
    const epoch = ++scanEpoch.current;
    setScanning(true);
    setError(null);
    try {
      const resp = await userApi.scanKnownWords(selectedFile);
      if (epoch !== scanEpoch.current) return;
      setScanResult({ words: resp.words, truncated: resp.truncated });
      if (resp.words.length === 0) {
        setError("We couldn't find any words in that image. Try a clearer photo.");
      }
    } catch (err) {
      if (epoch === scanEpoch.current) setError(err instanceof Error ? err.message : "Couldn't read the image.");
    } finally {
      if (epoch === scanEpoch.current) setScanning(false);
    }
  };

  const handleScanRemove = (word: string) => {
    setScanResult((prev) =>
      prev ? { ...prev, words: prev.words.filter((w) => w !== word) } : prev,
    );
  };

  const handleScanAdd = (e: FormEvent) => {
    e.preventDefault();
    const normalized = normalizeWords([scanInputDraft]);
    if (normalized.length === 0) return;
    setScanResult((prev) => {
      if (!prev) return prev;
      if (prev.words.includes(normalized[0])) return prev;
      return { ...prev, words: [...prev.words, normalized[0]] };
    });
    setScanInputDraft("");
  };

  const handleSaveScan = async () => {
    if (!scanResult || scanResult.words.length === 0) return;
    setSavingScan(true);
    try {
      const resp = await userApi.addKnownWords(scanResult.words, "dashboard_ocr", metadata);
      setInfo(`Added ${resp.count} new word${resp.count === 1 ? "" : "s"} from the scan.`);
      resetScan();
      await loadWords();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save");
    } finally {
      setSavingScan(false);
    }
  };

  return (
    <div className="words-page">
      <header className="words-header">
        <button className="words-back" onClick={() => navigate("/home")} aria-label="Back to home">
          ← Back
        </button>
        <div className="words-title">
          <h1>Word Library</h1>
          <p>{loading ? "Loading…" : library ? `${library.familiar_count} familiar word${library.familiar_count === 1 ? "" : "s"} · ${library.parent_known_count} reported known by you` : "Your library couldn't load."}</p>
        </div>
      </header>

      <main className="words-content">
        {error && <div className="words-banner words-banner-error" role="alert">{error}
          <button type="button" className="words-btn-secondary" onClick={() => void loadWords()}>Reload library</button>
        </div>}
        {info && <div className="words-banner words-banner-info" role="status">{info}</div>}

        <section className="words-section">
          <h2>Keep school and home learning in sync</h2>
          <p>Tell us the words your child already knows outside StoryQuest. We’ll use them as familiar words right away—no app retest needed.</p>
          <p className="words-hint">These details apply to words you type or confirm from a photo. App observations stay separate and never erase your report.</p>
          <div className="word-report-fields">
            <label>These words are<select value={metadata.learning_status} onChange={event => setMetadata(value => ({ ...value, learning_status: event.target.value as ParentWordStatus }))}>
              <option value="known">Known</option><option value="learning">Currently learning</option>
            </select></label>
            <label>Learned where?<select value={metadata.learning_context} onChange={event => setMetadata(value => ({ ...value, learning_context: event.target.value as LearningContext }))}>
              <option value="school">School</option><option value="home">Home</option><option value="other">Elsewhere</option><option value="unspecified">Not specified</option>
            </select></label>
            <label>Date learned (optional)<input type="date" value={metadata.learned_on ?? ""} onChange={event => setMetadata(value => ({ ...value, learned_on: event.target.value || null }))} /></label>
          </div>
        </section>

        <section className="words-section">
          <h2>Add words by typing</h2>
          <form onSubmit={handleAddManual}>
            <textarea
              aria-label="Words to add"
              className="words-textarea"
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              placeholder="Enter words separated by commas or new lines.&#10;&#10;For example:&#10;the, a, is, cat, dog"
              disabled={savingManual}
            />
            <div className="words-actions">
              <button type="submit" className="words-btn-primary" disabled={savingManual || !textInput.trim()}>
                {savingManual ? "Saving…" : "Add words"}
              </button>
            </div>
          </form>
        </section>

        <section className="words-section">
          <h2>Or scan a word sheet</h2>
          <p className="words-hint">
            Take a photo of a teacher's word sheet, sight-word list, or flashcards. Supports JPEG, PNG, WebP up to 10 MB.
          </p>

          {!selectedFile && (
            <label className="words-file-input">
              <input
                ref={fileInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={handleFileSelect}
              />
              <span>Choose image</span>
            </label>
          )}

          {selectedFile && previewUrl && (
            <div className="words-scan">
              <img src={previewUrl} alt="Selected word sheet" className="words-preview" />
              {!scanResult && (
                <div className="words-actions">
                  <button
                    type="button"
                    className="words-btn-primary"
                    onClick={handleProcessImage}
                    disabled={scanning}
                  >
                    {scanning ? "Reading the image…" : "Process image"}
                  </button>
                  <button type="button" className="words-btn-secondary" onClick={resetScan}>
                    Cancel
                  </button>
                </div>
              )}

              {scanResult && (
                <div className="words-scan-result">
                  {scanResult.truncated && (
                    <div className="words-banner words-banner-info">
                      We capped the list at 500 words. Remove extras and re-scan if you have more.
                    </div>
                  )}
                  <p className="words-hint">
                    Review the words below. Remove anything that's wrong, add anything we missed, then save.
                  </p>
                  <div className="words-chips">
                    {scanResult.words.map((w) => (
                      <span key={w} className="words-chip words-chip-pending">
                        <span>{w}</span>
                        <button
                          type="button"
                          className="words-chip-remove"
                          onClick={() => handleScanRemove(w)}
                          aria-label={`Remove ${w}`}
                        >
                          ×
                        </button>
                      </span>
                    ))}
                  </div>
                  <form className="words-scan-add" onSubmit={handleScanAdd}>
                    <input
                      type="text"
                      placeholder="Add a missed word"
                      value={scanInputDraft}
                      onChange={(e) => setScanInputDraft(e.target.value)}
                    />
                    <button type="submit" className="words-btn-secondary" disabled={!scanInputDraft.trim()}>
                      Add
                    </button>
                  </form>
                  <div className="words-actions">
                    <button
                      type="button"
                      className="words-btn-primary"
                      onClick={handleSaveScan}
                      disabled={savingScan || scanResult.words.length === 0}
                    >
                      {savingScan
                        ? "Saving…"
                        : `Save these ${scanResult.words.length} word${scanResult.words.length === 1 ? "" : "s"}`}
                    </button>
                    <button type="button" className="words-btn-secondary" onClick={resetScan} disabled={savingScan}>
                      Discard
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </section>

        <section className="words-section">
          <h2>Your word records</h2>
          <p className="words-hint">Familiar means you reported Known, or the app observed an independent reading. It does not claim long-term mastery. Each word counts once, even when both apply.</p>
          {loading ? (
            <div className="loading-screen" style={{ minHeight: "120px" }}>
              <div className="loading-spinner" />
            </div>
          ) : !library ? null : library.entries.length === 0 ? (
            <p className="words-hint">
              No word records yet. Add school or home words above, or start reading to build app observations.
            </p>
          ) : (
            <div className="word-records">
              {library.entries.map((entry) => (
                <article key={entry.word} className="word-record" aria-label={`Word record: ${entry.word}`}>
                  <h3>{entry.word}</h3>
                  {entry.parent_report && <p>Parent report: {entry.parent_report.status === "known" ? "Known" : "Currently learning"} · {entry.parent_report.context === "unspecified" ? "Where learned not specified" : entry.parent_report.context}
                    {entry.parent_report.learned_on ? ` · Learned ${entry.parent_report.learned_on}` : ""}
                    <small>Entered by {entry.parent_report.entry_method === "dashboard_ocr" ? "reviewed photo scan" : entry.parent_report.entry_method === "dashboard_manual" ? "typing" : "an earlier report"}</small>
                  </p>}
                  <p>{Object.keys(entry.app_observations).length === 0 ? "No app reading observations yet." :
                    `App observations: ${entry.app_observations.independent ?? 0} independent · ${entry.app_observations.assisted ?? 0} with help · ${entry.app_observations.manual ?? 0} manually moved past`}</p>
                  <ParentReportEditor key={`${entry.word}:${entry.parent_report?.updated_at}`} entry={entry} onChanged={loadWords} />
                  {entry.parent_report && <button type="button" className="words-btn-secondary"
                    disabled={removing !== null} onClick={() => void handleRemove(entry.word)} aria-label={`Remove parent report for ${entry.word}`}>
                    {removing === entry.word ? "Removing…" : "Remove parent report"}
                  </button>}
                </article>
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
