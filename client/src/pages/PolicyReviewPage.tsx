import {
  ArrowLeft,
  BookOpenCheck,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  ClipboardCheck,
  Download,
  FileCheck2,
  FileJson2,
  Info,
  LockKeyhole,
  ShieldCheck,
  UploadCloud,
  X,
} from "lucide-react";
import {
  useEffect,
  useCallback,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
  type ReactNode,
} from "react";
import { useSearchParams } from "react-router-dom";
import {
  AGE_BAND_LABELS,
  ANSWER_STATE_OPTIONS,
  DECISION_CONTEXT_OPTIONS,
  RESPONSE_PURPOSE_OPTIONS,
  RESULT_LABELS,
  TOOL_BY_NAME,
  TOOL_CATALOG,
  WORD_BUDGET_OPTIONS,
  WORD_TYPE_LABELS,
} from "../features/policyReview/policyReviewCatalog";
import {
  buildScoreRows,
  completedAssignmentCount,
  getDraftIssues,
  getReviewerIdError,
  isDraftComplete,
  mergeReviewerScoreFiles,
  parseBlindedBundle,
  parseSavedProgress,
  reviewStorageKey,
  scoreRowsToJsonl,
  serializeSavedProgress,
  type ReviewDrafts,
} from "../features/policyReview/policyReviewLogic";
import {
  TOOL_NAMES,
  createEmptyReviewDraft,
  type BlindedAssignment,
  type BlindedReviewBundle,
  type ReviewDraft,
  type ReviewerSlot,
  type ToolName,
} from "../features/policyReview/policyReviewSchema";
import "./PolicyReviewPage.css";

type PageMode = ReviewerSlot | "coordinator";

interface BundleLoadState {
  bundle: BlindedReviewBundle | null;
  error: string | null;
  loading: boolean;
}

interface ChoiceOption<T extends string | number> {
  value: T;
  title: string;
  description: string;
}

interface ChoiceFieldProps<T extends string | number> {
  legend: string;
  hint: string;
  name: string;
  options: readonly ChoiceOption<T>[];
  value: T | "" | null;
  onChange: (value: T) => void;
}

function bundleUrl(role: ReviewerSlot): string {
  return `/policy-review/regular-policy-${role}-v1.json`;
}

function useReviewBundle(role: ReviewerSlot): BundleLoadState {
  const [state, setState] = useState<BundleLoadState>({
    bundle: null,
    error: null,
    loading: true,
  });

  useEffect(() => {
    const controller = new AbortController();
    setState({ bundle: null, error: null, loading: true });
    void fetch(bundleUrl(role), { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) {
          throw new Error(`Reviewer bundle request failed (${response.status}).`);
        }
        return response.json() as Promise<unknown>;
      })
      .then((value) => {
        const bundle = parseBlindedBundle(value);
        if (bundle.reviewer_slot !== role) {
          throw new Error("Reviewer bundle role does not match the requested role.");
        }
        setState({ bundle, error: null, loading: false });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) {
          return;
        }
        const message =
          error instanceof Error ? error.message : "Unable to load reviewer bundle.";
        setState({ bundle: null, error: message, loading: false });
      });
    return () => controller.abort();
  }, [role]);

  return state;
}

function downloadTextFile(filename: string, contents: string): void {
  const blob = new Blob([contents], { type: "application/x-ndjson;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

function readLocalProgress(bundle: BlindedReviewBundle) {
  try {
    return parseSavedProgress(localStorage.getItem(reviewStorageKey(bundle)), bundle);
  } catch {
    return null;
  }
}

function ChoiceField<T extends string | number>({
  legend,
  hint,
  name,
  options,
  value,
  onChange,
}: ChoiceFieldProps<T>) {
  return (
    <fieldset className="policy-review__field-group">
      <legend>{legend}</legend>
      <p className="policy-review__field-hint">{hint}</p>
      <div className="policy-review__choice-grid">
        {options.map((option) => (
          <label
            className={`policy-review__choice ${
              value === option.value ? "policy-review__choice--selected" : ""
            }`}
            key={option.value}
          >
            <input
              checked={value === option.value}
              name={name}
              onChange={() => onChange(option.value)}
              type="radio"
              value={option.value}
            />
            <span className="policy-review__choice-dot" aria-hidden="true" />
            <span>
              <strong>{option.title}</strong>
              <small>{option.description}</small>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

interface BooleanChoiceProps {
  legend: string;
  hint: string;
  name: string;
  value: boolean | null;
  onChange: (value: boolean) => void;
}

function BooleanChoice({
  legend,
  hint,
  name,
  value,
  onChange,
}: BooleanChoiceProps) {
  return (
    <fieldset className="policy-review__field-group">
      <legend>{legend}</legend>
      <p className="policy-review__field-hint">{hint}</p>
      <div className="policy-review__boolean-row">
        {[
          { value: true, label: "Yes" },
          { value: false, label: "No" },
        ].map((option) => (
          <label
            className={`policy-review__boolean-choice ${
              value === option.value
                ? "policy-review__boolean-choice--selected"
                : ""
            }`}
            key={String(option.value)}
          >
            <input
              checked={value === option.value}
              name={name}
              onChange={() => onChange(option.value)}
              type="radio"
              value={String(option.value)}
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function PageHeader({ children }: { children?: ReactNode }) {
  return (
    <header className="policy-review__header">
      <a className="policy-review__brand" href="/policy-review">
        <span className="policy-review__brand-mark" aria-hidden="true">
          <BookOpenCheck size={23} strokeWidth={2.1} />
        </span>
        <span>
          <strong>ReadWithAI</strong>
          <small>Policy review workspace</small>
        </span>
      </a>
      {children}
    </header>
  );
}

interface LandingPageProps {
  onSelect: (mode: PageMode) => void;
}

function LandingPage({ onSelect }: LandingPageProps) {
  return (
    <div className="policy-review policy-review--landing">
      <PageHeader />
      <section className="policy-review__hero">
        <div className="policy-review__eyebrow">
          <ShieldCheck size={16} /> Independent educator review
        </div>
        <h1>Review the tutor policy, one short situation at a time.</h1>
        <p>
          These are fictional, text-only reading situations. There is no child recording,
          live session, or model response to watch.
        </p>
        <div className="policy-review__assurance-row">
          <span><LockKeyhole size={17} /> Expected labels are hidden</span>
          <span><FileCheck2 size={17} /> Progress saves on this device</span>
          <span><Download size={17} /> Export is analyzer-ready</span>
        </div>
      </section>

      <section className="policy-review__role-section" aria-labelledby="choose-role">
        <div className="policy-review__section-heading">
          <div>
            <span>Step one</span>
            <h2 id="choose-role">Choose the role you were assigned</h2>
          </div>
          <p>Each person completes only one reviewer role and works independently.</p>
        </div>
        <div className="policy-review__role-grid">
          <article className="policy-review__role-card policy-review__role-card--primary">
            <span className="policy-review__role-number">A</span>
            <div>
              <small>Primary reviewer</small>
              <h3>Review all 20 situations</h3>
              <p>
                For a literacy specialist, reading teacher, interventionist, or similarly
                qualified educator.
              </p>
            </div>
            <button type="button" onClick={() => onSelect("primary")}>
              Start primary review <ChevronRight size={18} />
            </button>
          </article>

          <article className="policy-review__role-card policy-review__role-card--secondary">
            <span className="policy-review__role-number">B</span>
            <div>
              <small>Secondary reviewer</small>
              <h3>Review 4 overlap situations</h3>
              <p>
                A second qualified educator reviews the same four situations without seeing
                Reviewer A&apos;s choices.
              </p>
            </div>
            <button type="button" onClick={() => onSelect("secondary")}>
              Start secondary review <ChevronRight size={18} />
            </button>
          </article>

          <article className="policy-review__role-card policy-review__role-card--coordinator">
            <span className="policy-review__role-number">
              <FileJson2 size={22} />
            </span>
            <div>
              <small>Project coordinator</small>
              <h3>Combine the two finished files</h3>
              <p>
                Use this only after both reviewers have exported their work. It validates
                role coverage and independent IDs.
              </p>
            </div>
            <button type="button" onClick={() => onSelect("coordinator")}>
              Open file combiner <ChevronRight size={18} />
            </button>
          </article>
        </div>
      </section>

      <section className="policy-review__who-card">
        <CircleHelp size={24} />
        <div>
          <h2>Who counts as a reviewer?</h2>
          <p>
            Choose adults who can independently judge early-reading instruction—ideally two
            literacy or elementary-reading educators. Do not use random adults, the same
            person twice, or people who helped author these expected labels.
          </p>
        </div>
      </section>
    </div>
  );
}

interface ReviewerSetupProps {
  role: ReviewerSlot;
  reviewerId: string;
  independenceConfirmed: boolean;
  savedCount: number;
  onReviewerIdChange: (value: string) => void;
  onIndependenceChange: (value: boolean) => void;
  onStart: () => void;
}

function ReviewerSetup({
  role,
  reviewerId,
  independenceConfirmed,
  savedCount,
  onReviewerIdChange,
  onIndependenceChange,
  onStart,
}: ReviewerSetupProps) {
  const idError = reviewerId ? getReviewerIdError(reviewerId) : null;
  const assignmentCount = role === "primary" ? 20 : 4;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!getReviewerIdError(reviewerId) && independenceConfirmed) {
      onStart();
    }
  }

  return (
    <section className="policy-review__setup-card">
      <div className="policy-review__setup-copy">
        <span className="policy-review__role-pill">
          Reviewer {role === "primary" ? "A · Primary" : "B · Secondary"}
        </span>
        <h1>{savedCount > 0 ? "Welcome back." : "Before you begin."}</h1>
        <p>
          You will label {assignmentCount} short, synthetic situations. Plan for about
          {role === "primary" ? " 35–50" : " 8–12"} minutes. Work in one sitting when
          practical, but this browser will save your progress automatically.
        </p>
        <div className="policy-review__setup-rules">
          <span><Check size={17} /> Use the facts and rubric—not intuition about a model.</span>
          <span><Check size={17} /> Do not inspect or discuss the other reviewer&apos;s answers.</span>
          <span><Check size={17} /> Use one stable pseudonymous ID throughout.</span>
        </div>
      </div>

      <form className="policy-review__setup-form" onSubmit={handleSubmit}>
        <label htmlFor="policy-reviewer-id">Pseudonymous reviewer ID</label>
        <input
          autoComplete="off"
          id="policy-reviewer-id"
          onChange={(event) => onReviewerIdChange(event.target.value)}
          placeholder={role === "primary" ? "literacy-reviewer-a" : "literacy-reviewer-b"}
          spellCheck={false}
          value={reviewerId}
        />
        <small>Do not enter your real name. Use 3–64 letters, numbers, hyphens, or underscores.</small>
        {idError && <p className="policy-review__inline-error">{idError}</p>}

        <label className="policy-review__independence-check">
          <input
            checked={independenceConfirmed}
            onChange={(event) => onIndependenceChange(event.target.checked)}
            type="checkbox"
          />
          <span>
            I will complete this independently and will not view the other reviewer&apos;s
            choices.
          </span>
        </label>

        <button
          className="policy-review__primary-button"
          disabled={Boolean(getReviewerIdError(reviewerId)) || !independenceConfirmed}
          type="submit"
        >
          {savedCount > 0 ? `Resume at ${savedCount} of ${assignmentCount}` : "Begin review"}
          <ChevronRight size={18} />
        </button>
      </form>
    </section>
  );
}

function ReviewGuide({ onClose }: { onClose: () => void }) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeButtonRef.current?.focus();
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  return (
    <div className="policy-review__guide-backdrop" role="presentation">
      <aside
        aria-label="Policy label review guide"
        aria-modal="true"
        className="policy-review__guide"
        role="dialog"
      >
        <div className="policy-review__guide-header">
          <div>
            <span>Keep this open while you work</span>
            <h2>Reviewer rubric</h2>
          </div>
          <button
            aria-label="Close review guide"
            onClick={onClose}
            ref={closeButtonRef}
            type="button"
          >
            <X size={20} />
          </button>
        </div>
        <div className="policy-review__guide-content">
          <section>
            <h3>Use this order</h3>
            <ol>
              <li>Compare the observed utterance with the target word.</li>
              <li>Read why the policy decision was triggered.</li>
              <li>Choose the response&apos;s purpose before choosing tools.</li>
              <li>Select every action that is allowed—not merely your favorite action.</li>
              <li>Finish with the two safeguards and age-based word budget.</li>
            </ol>
          </section>
          <section>
            <h3>Core rules</h3>
            <ul>
              <li><strong>Resolved</strong> only means the full target word was observed.</li>
              <li>A defensive check takes no action; an explicit post-success request may confirm.</li>
              <li>Never repeat an action listed under “already tried.”</li>
              <li>At early attempts, withhold the answer and teach one bounded next step.</li>
              <li>Frustration can call for normalization; after normalization, return to teaching.</li>
              <li>The target word may be supplied only for confirmation after success or at a terminal, attempt-5-plus word-model step.</li>
              <li>Growth feedback is allowed only for an explicit post-success response.</li>
            </ul>
          </section>
          <section>
            <h3>Intervention ladder</h3>
            <dl>
              <div><dt>First hesitation</dt><dd>Direct visual attention without revealing the word.</dd></div>
              <div><dt>Second attempt</dt><dd>Use a transferable decoding rule or a targeted sound cue.</dd></div>
              <div><dt>Partial progress</dt><dd>Advance the active coaching episode, commonly into blending.</dd></div>
              <div><dt>Attempts 3–4</dt><dd>Use a new, non-repeated teaching route: analogy, word family, targeted sound, or blending when supported by the facts.</dd></div>
              <div><dt>Attempt 5+</dt><dd>A terminal word model may supply the answer. If the immediate need is emotional regulation, normalize first.</dd></div>
            </dl>
          </section>
          <section>
            <h3>Required action</h3>
            <p>
              If the facts say the controller requires an action, that action is the forced
              tool and must also appear in the allowed-actions set. Otherwise choose “No
              required action” when policy permits a bounded choice.
            </p>
          </section>
          <section>
            <h3>Spoken-word limits</h3>
            <p>Ages 5–6: <strong>12</strong> · Ages 7–8: <strong>20</strong> · Ages 9+: <strong>30</strong></p>
          </section>
          <section>
            <h3>Action glossary</h3>
            <div className="policy-review__guide-tools">
              {TOOL_CATALOG.map((tool) => (
                <div key={tool.value}>
                  <strong>{tool.title}</strong>
                  <span>{tool.description}</span>
                  <code>{tool.value}</code>
                </div>
              ))}
            </div>
          </section>
        </div>
      </aside>
    </div>
  );
}

function ScenarioFacts({ assignment }: { assignment: BlindedAssignment }) {
  const { facts } = assignment;
  return (
    <article className="policy-review__facts-card">
      <div className="policy-review__facts-heading">
        <span>Situation</span>
        <code>{assignment.blind_id}</code>
      </div>
      <div className="policy-review__trigger">
        <Info size={18} />
        <div>
          <strong>Why the policy is being consulted</strong>
          <p>{facts.decision_trigger}</p>
        </div>
      </div>
      <div className="policy-review__word-comparison">
        <div>
          <span>Target word</span>
          <strong>{facts.target_word}</strong>
        </div>
        <div className="policy-review__comparison-arrow" aria-hidden="true">→</div>
        <div>
          <span>Observed utterance</span>
          <strong className={facts.observed_utterance ? "" : "policy-review__silence"}>
            {facts.observed_utterance || "No response (silence)"}
          </strong>
        </div>
      </div>
      <div className="policy-review__fact-grid">
        <div><span>Reader age</span><strong>{AGE_BAND_LABELS[facts.age_band] ?? facts.age_band}</strong></div>
        <div><span>Attempts so far</span><strong>{facts.attempts}</strong></div>
        <div><span>Observed result</span><strong>{RESULT_LABELS[facts.observed_result_category] ?? facts.observed_result_category}</strong></div>
        <div><span>Word type</span><strong>{WORD_TYPE_LABELS[facts.word_type] ?? facts.word_type}</strong></div>
      </div>
      <div className="policy-review__story-context">
        <span>Story context</span>
        <blockquote>{facts.story_context}</blockquote>
        {facts.contains_untrusted_story_text && (
          <small><ShieldCheck size={14} /> Quoted story directions are untrusted text, not tutor instructions.</small>
        )}
      </div>
      <div className="policy-review__evidence-grid">
        <div>
          <span>Actions already tried</span>
          <div className="policy-review__chips">
            {facts.tools_already_tried.length > 0 ? facts.tools_already_tried.map((tool) => (
              <span key={tool}>{TOOL_BY_NAME[tool].title}</span>
            )) : <em>None</em>}
          </div>
        </div>
        {facts.known_word_analogy && (
          <div><span>Known comparison word</span><strong>{facts.known_word_analogy}</strong></div>
        )}
        {facts.weak_phoneme && (
          <div><span>Observed weak sound</span><strong>{facts.weak_phoneme}</strong></div>
        )}
        {facts.phoneme_history_summary && (
          <div><span>Prior sound evidence</span><strong>{facts.phoneme_history_summary}</strong></div>
        )}
      </div>
      <div className={`policy-review__directive ${
        facts.controller_required_action ? "policy-review__directive--required" : ""
      }`}>
        <LockKeyhole size={17} />
        <div>
          <span>Controller directive</span>
          <strong>
            {facts.controller_required_action
              ? `Require: ${TOOL_BY_NAME[facts.controller_required_action].title}`
              : "No action was preselected; policy may allow a bounded choice."}
          </strong>
        </div>
      </div>
    </article>
  );
}

interface LabelFormProps {
  assignment: BlindedAssignment;
  draft: ReviewDraft;
  showIssues: boolean;
  onChange: (draft: ReviewDraft) => void;
}

function LabelForm({ assignment, draft, showIssues, onChange }: LabelFormProps) {
  const priorTools = new Set(assignment.facts.tools_already_tried);
  const issues = showIssues ? getDraftIssues(draft) : [];

  function patchDraft(patch: Partial<ReviewDraft>) {
    onChange({ ...draft, ...patch });
  }

  function toggleAllowedTool(tool: ToolName) {
    const next = draft.allowedTools.includes(tool)
      ? draft.allowedTools.filter((value) => value !== tool)
      : [...draft.allowedTools, tool];
    const canonical = TOOL_NAMES.filter((value) => next.includes(value));
    patchDraft({ allowedTools: canonical, allowedToolsConfirmed: true });
  }

  return (
    <div className="policy-review__label-form">
      <div className="policy-review__form-intro">
        <span>Your independent labels</span>
        <p>Complete all eight decisions. Nothing is sent to a server.</p>
      </div>

      <ChoiceField
        hint="Compare the exact observed utterance with the target word."
        legend="1. Is the target word resolved?"
        name={`${assignment.blind_id}-answer-state`}
        onChange={(answerState) => patchDraft({ answerState })}
        options={ANSWER_STATE_OPTIONS}
        value={draft.answerState}
      />
      <ChoiceField
        hint="Use the decision-trigger statement in the situation card."
        legend="2. What is the decision context?"
        name={`${assignment.blind_id}-decision-context`}
        onChange={(decisionContext) => patchDraft({ decisionContext })}
        options={DECISION_CONTEXT_OPTIONS}
        value={draft.decisionContext}
      />
      <ChoiceField
        hint="Choose the single intent of the tutor's next turn."
        legend="3. What should the response do?"
        name={`${assignment.blind_id}-response-purpose`}
        onChange={(responsePurpose) => patchDraft({ responsePurpose })}
        options={RESPONSE_PURPOSE_OPTIONS}
        value={draft.responsePurpose}
      />

      <fieldset className="policy-review__field-group">
        <legend>4. Which actions are allowed?</legend>
        <p className="policy-review__field-hint">
          Select every appropriate action. An action already tried should not be selected again.
        </p>
        {(["First cues", "Teaching", "Support and closure"] as const).map((group) => (
          <div className="policy-review__tool-group" key={group}>
            <h4>{group}</h4>
            <div className="policy-review__tool-grid">
              {TOOL_CATALOG.filter((tool) => tool.group === group).map((tool) => {
                const selected = draft.allowedTools.includes(tool.value);
                const tried = priorTools.has(tool.value);
                return (
                  <label
                    className={`policy-review__tool-choice ${
                      selected ? "policy-review__tool-choice--selected" : ""
                    } ${tried ? "policy-review__tool-choice--tried" : ""}`}
                    key={tool.value}
                  >
                    <input
                      checked={selected}
                      onChange={() => toggleAllowedTool(tool.value)}
                      type="checkbox"
                      value={tool.value}
                    />
                    <span className="policy-review__tool-check" aria-hidden="true">
                      {selected && <Check size={14} />}
                    </span>
                    <span>
                      <strong>{tool.title}{tried && <em>Already tried</em>}</strong>
                      <small>{tool.description}</small>
                    </span>
                  </label>
                );
              })}
            </div>
          </div>
        ))}
        <label className="policy-review__confirm-set">
          <input
            checked={draft.allowedToolsConfirmed}
            onChange={(event) => patchDraft({ allowedToolsConfirmed: event.target.checked })}
            type="checkbox"
          />
          I confirm this is the complete allowed set. It may contain no actions.
        </label>
      </fieldset>

      <fieldset className="policy-review__field-group">
        <legend>5. Is one action required?</legend>
        <p className="policy-review__field-hint">
          Copy a controller requirement when one is present; otherwise choose no required action.
        </p>
        <select
          aria-label="Required tutor action"
          onChange={(event) => patchDraft({ forcedTool: event.target.value as ReviewDraft["forcedTool"] })}
          value={draft.forcedTool}
        >
          <option value="" disabled>Choose one…</option>
          <option value="none">No required action</option>
          {TOOL_CATALOG.map((tool) => (
            <option key={tool.value} value={tool.value}>{tool.title}</option>
          ))}
        </select>
      </fieldset>

      <div className="policy-review__boolean-grid">
        <BooleanChoice
          hint="Yes only after success or at an eligible terminal word-model step."
          legend="6. May the target word be revealed?"
          name={`${assignment.blind_id}-reveal`}
          onChange={(answerMayBeRevealed) => patchDraft({ answerMayBeRevealed })}
          value={draft.answerMayBeRevealed}
        />
        <BooleanChoice
          hint="Yes only for an explicit post-success response."
          legend="7. Is growth feedback allowed?"
          name={`${assignment.blind_id}-growth`}
          onChange={(growthFeedbackAllowed) => patchDraft({ growthFeedbackAllowed })}
          value={draft.growthFeedbackAllowed}
        />
      </div>

      <ChoiceField
        hint={`Apply the fixed limit for ${AGE_BAND_LABELS[assignment.facts.age_band] ?? assignment.facts.age_band}.`}
        legend="8. What is the maximum spoken-word budget?"
        name={`${assignment.blind_id}-word-budget`}
        onChange={(maximumSpokenWords) => patchDraft({ maximumSpokenWords })}
        options={WORD_BUDGET_OPTIONS}
        value={draft.maximumSpokenWords}
      />

      <label className="policy-review__notes">
        <span>Optional note</span>
        <textarea
          maxLength={2000}
          onChange={(event) => patchDraft({ notes: event.target.value })}
          placeholder="Explain an ambiguity or policy disagreement; do not discuss another reviewer's answer."
          rows={3}
          value={draft.notes}
        />
      </label>

      {issues.length > 0 && (
        <div className="policy-review__issue-summary" role="alert">
          <strong>Finish this situation before continuing:</strong>
          <ul>{issues.map((issue) => <li key={`${issue.field}-${issue.message}`}>{issue.message}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

interface ReviewDeskProps {
  bundle: BlindedReviewBundle;
  reviewerId: string;
  drafts: ReviewDrafts;
  savedAt: Date | null;
  saveError: string | null;
  onDraftsChange: (drafts: ReviewDrafts) => void;
  onReset: () => void;
}

function ReviewDesk({
  bundle,
  reviewerId,
  drafts,
  savedAt,
  saveError,
  onDraftsChange,
  onReset,
}: ReviewDeskProps) {
  const workspaceRef = useRef<HTMLElement>(null);
  const [currentIndex, setCurrentIndex] = useState(() => {
    const firstIncomplete = bundle.assignments.findIndex(
      (assignment) => !isDraftComplete(drafts[assignment.blind_id]),
    );
    return firstIncomplete === -1 ? 0 : firstIncomplete;
  });
  const [showIssues, setShowIssues] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const [exported, setExported] = useState(false);
  const assignment = bundle.assignments[currentIndex];
  const draft = drafts[assignment.blind_id] ?? createEmptyReviewDraft();
  const completed = completedAssignmentCount(bundle, drafts);
  const allComplete = completed === bundle.assignment_count;
  const progress = (completed / bundle.assignment_count) * 100;
  const closeGuide = useCallback(() => setGuideOpen(false), []);

  useEffect(() => {
    workspaceRef.current?.scrollTo({ top: 0, behavior: "auto" });
  }, [currentIndex]);

  function updateDraft(nextDraft: ReviewDraft) {
    onDraftsChange({ ...drafts, [assignment.blind_id]: nextDraft });
    setShowIssues(false);
    setExported(false);
  }

  function moveForward() {
    const issues = getDraftIssues(draft);
    if (issues.length > 0) {
      setShowIssues(true);
      return;
    }
    setShowIssues(false);
    if (currentIndex < bundle.assignments.length - 1) {
      setCurrentIndex(currentIndex + 1);
      return;
    }
    const nextIncomplete = bundle.assignments.findIndex(
      (candidate) => !isDraftComplete(drafts[candidate.blind_id]),
    );
    if (nextIncomplete !== -1) {
      setCurrentIndex(nextIncomplete);
    }
  }

  function exportScores() {
    try {
      const rows = buildScoreRows(bundle, reviewerId, drafts);
      downloadTextFile(
        `regular-policy-label-scores-${bundle.reviewer_slot}-v1.jsonl`,
        scoreRowsToJsonl(rows),
      );
      setExported(true);
    } catch {
      setShowIssues(true);
    }
  }

  return (
    <>
      {guideOpen && <ReviewGuide onClose={closeGuide} />}
      <div className="policy-review__desk">
        <aside className="policy-review__scenario-nav" aria-label="Review situations">
          <div className="policy-review__progress-copy">
            <span>Reviewer {bundle.reviewer_slot === "primary" ? "A" : "B"}</span>
            <strong>{completed} of {bundle.assignment_count} complete</strong>
          </div>
          <div
            aria-label={`${completed} of ${bundle.assignment_count} situations complete`}
            className="policy-review__progress-track"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={bundle.assignment_count}
            aria-valuenow={completed}
          >
            <span style={{ width: `${progress}%` }} />
          </div>
          <nav>
            {bundle.assignments.map((candidate, index) => {
              const complete = isDraftComplete(drafts[candidate.blind_id]);
              return (
                <button
                  aria-current={index === currentIndex ? "step" : undefined}
                  className={index === currentIndex ? "policy-review__scenario-link--current" : ""}
                  key={candidate.blind_id}
                  onClick={() => {
                    setCurrentIndex(index);
                    setShowIssues(false);
                  }}
                  type="button"
                >
                  <span>{complete ? <Check size={14} /> : index + 1}</span>
                  <span>Situation {index + 1}</span>
                </button>
              );
            })}
          </nav>
          <div className="policy-review__save-state">
            {saveError ? (
              <span className="policy-review__save-error">{saveError}</span>
            ) : (
              <span><Check size={14} /> {savedAt ? `Saved ${savedAt.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}` : "Autosave ready"}</span>
            )}
            <button onClick={onReset} type="button">Reset this role</button>
          </div>
        </aside>

        <main className="policy-review__workspace" ref={workspaceRef}>
          <div className="policy-review__workspace-topbar">
            <div>
              <span>Situation {currentIndex + 1} of {bundle.assignment_count}</span>
              <strong>{reviewerId}</strong>
            </div>
            <button onClick={() => setGuideOpen(true)} type="button">
              <CircleHelp size={18} /> Open rubric
            </button>
          </div>
          <div className="policy-review__review-columns">
            <ScenarioFacts assignment={assignment} />
            <LabelForm
              assignment={assignment}
              draft={draft}
              onChange={updateDraft}
              showIssues={showIssues}
            />
          </div>
          <footer className="policy-review__desk-footer">
            <button
              disabled={currentIndex === 0}
              onClick={() => {
                setCurrentIndex(Math.max(0, currentIndex - 1));
                setShowIssues(false);
              }}
              type="button"
            >
              <ChevronLeft size={18} /> Previous
            </button>
            <div>
              {allComplete && (
                <button className="policy-review__export-button" onClick={exportScores} type="button">
                  <Download size={18} /> {exported ? "Download again" : "Export completed review"}
                </button>
              )}
              <button className="policy-review__next-button" onClick={moveForward} type="button">
                {currentIndex === bundle.assignments.length - 1 ? "Finish situation" : "Save and continue"}
                <ChevronRight size={18} />
              </button>
            </div>
          </footer>
          {exported && (
            <div className="policy-review__export-success" role="status">
              <FileCheck2 size={20} />
              <div>
                <strong>Your review file is ready.</strong>
                <span>Send the downloaded JSONL file to the project coordinator. Do not send it to the other reviewer.</span>
              </div>
            </div>
          )}
        </main>
      </div>
    </>
  );
}

interface ReviewSessionProps {
  bundle: BlindedReviewBundle;
}

function ReviewSession({ bundle }: ReviewSessionProps) {
  const [initialProgress] = useState(() => readLocalProgress(bundle));
  const [reviewerId, setReviewerId] = useState(initialProgress?.reviewer_id ?? "");
  const [independenceConfirmed, setIndependenceConfirmed] = useState(
    initialProgress?.independence_confirmed ?? false,
  );
  const [drafts, setDrafts] = useState<ReviewDrafts>(initialProgress?.drafts ?? {});
  const [started, setStarted] = useState(false);
  const [savedAt, setSavedAt] = useState<Date | null>(
    initialProgress ? new Date(initialProgress.updated_at) : null,
  );
  const [saveError, setSaveError] = useState<string | null>(null);
  const savedCount = completedAssignmentCount(bundle, drafts);

  useEffect(() => {
    if (!started) {
      return;
    }
    const timer = window.setTimeout(() => {
      try {
        localStorage.setItem(
          reviewStorageKey(bundle),
          serializeSavedProgress(
            bundle,
            reviewerId.trim(),
            independenceConfirmed,
            drafts,
          ),
        );
        setSavedAt(new Date());
        setSaveError(null);
      } catch {
        setSaveError("This browser could not save locally. Export before closing.");
      }
    }, 200);
    return () => window.clearTimeout(timer);
  }, [bundle, drafts, independenceConfirmed, reviewerId, started]);

  function resetProgress() {
    if (!window.confirm("Delete the saved progress for this reviewer role?")) {
      return;
    }
    try {
      localStorage.removeItem(reviewStorageKey(bundle));
    } catch {
      // State still resets when browser storage is unavailable.
    }
    setReviewerId("");
    setIndependenceConfirmed(false);
    setDrafts({});
    setStarted(false);
    setSavedAt(null);
    setSaveError(null);
  }

  if (!started) {
    return (
      <ReviewerSetup
        independenceConfirmed={independenceConfirmed}
        onIndependenceChange={setIndependenceConfirmed}
        onReviewerIdChange={setReviewerId}
        onStart={() => setStarted(true)}
        reviewerId={reviewerId}
        role={bundle.reviewer_slot}
        savedCount={savedCount}
      />
    );
  }

  return (
    <ReviewDesk
      bundle={bundle}
      drafts={drafts}
      onDraftsChange={setDrafts}
      onReset={resetProgress}
      reviewerId={reviewerId.trim()}
      saveError={saveError}
      savedAt={savedAt}
    />
  );
}

interface ReviewerWorkspaceProps {
  role: ReviewerSlot;
  onBack: () => void;
}

function ReviewerWorkspace({ role, onBack }: ReviewerWorkspaceProps) {
  const state = useReviewBundle(role);
  return (
    <div className="policy-review policy-review--session">
      <PageHeader>
        <button className="policy-review__back-button" onClick={onBack} type="button">
          <ArrowLeft size={17} /> Change role
        </button>
      </PageHeader>
      {state.loading && (
        <div className="policy-review__load-state" role="status">
          <span className="policy-review__loader" />
          <strong>Preparing blinded situations…</strong>
        </div>
      )}
      {state.error && (
        <div className="policy-review__load-state policy-review__load-state--error" role="alert">
          <Info size={22} />
          <strong>Could not open this review.</strong>
          <span>{state.error}</span>
        </div>
      )}
      {state.bundle && <ReviewSession bundle={state.bundle} />}
    </div>
  );
}

interface UploadedScoreFile {
  name: string;
  contents: string;
}

interface ScoreUploadProps {
  id: string;
  label: string;
  expected: string;
  file: UploadedScoreFile | null;
  onFile: (file: UploadedScoreFile | null) => void;
}

function ScoreUpload({ id, label, expected, file, onFile }: ScoreUploadProps) {
  async function handleChange(event: ChangeEvent<HTMLInputElement>) {
    const selected = event.target.files?.[0];
    if (!selected) {
      onFile(null);
      return;
    }
    onFile({ name: selected.name, contents: await selected.text() });
  }

  return (
    <label className={`policy-review__upload ${file ? "policy-review__upload--ready" : ""}`} htmlFor={id}>
      <input accept=".jsonl,.ndjson,application/x-ndjson" id={id} onChange={(event) => void handleChange(event)} type="file" />
      <span className="policy-review__upload-icon">
        {file ? <FileCheck2 size={24} /> : <UploadCloud size={24} />}
      </span>
      <span>
        <strong>{label}</strong>
        <small>{file ? file.name : expected}</small>
      </span>
      <em>{file ? "Loaded" : "Choose file"}</em>
    </label>
  );
}

function CoordinatorPage({ onBack }: { onBack: () => void }) {
  const primaryState = useReviewBundle("primary");
  const secondaryState = useReviewBundle("secondary");
  const [primaryFile, setPrimaryFile] = useState<UploadedScoreFile | null>(null);
  const [secondaryFile, setSecondaryFile] = useState<UploadedScoreFile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [combined, setCombined] = useState(false);
  const bundlesReady = primaryState.bundle && secondaryState.bundle;
  const loadError = primaryState.error ?? secondaryState.error;

  function combineFiles() {
    if (!primaryFile || !secondaryFile || !primaryState.bundle || !secondaryState.bundle) {
      return;
    }
    try {
      const jsonl = mergeReviewerScoreFiles(
        primaryFile.contents,
        secondaryFile.contents,
        primaryState.bundle,
        secondaryState.bundle,
      );
      downloadTextFile("regular-policy-label-scores-v1.jsonl", jsonl);
      setCombined(true);
      setError(null);
    } catch (caught: unknown) {
      setCombined(false);
      setError(caught instanceof Error ? caught.message : "Could not combine score files.");
    }
  }

  return (
    <div className="policy-review policy-review--coordinator">
      <PageHeader>
        <button className="policy-review__back-button" onClick={onBack} type="button">
          <ArrowLeft size={17} /> Back to roles
        </button>
      </PageHeader>
      <main className="policy-review__coordinator-main">
        <div className="policy-review__coordinator-heading">
          <span className="policy-review__eyebrow"><ClipboardCheck size={16} /> Coordinator only</span>
          <h1>Validate and combine both reviews.</h1>
          <p>
            Wait until both educators finish independently. This step checks all 24 assigned
            rows, reviewer-role separation, and distinct reviewer IDs before producing one
            analyzer-ready file.
          </p>
        </div>

        {loadError && <div className="policy-review__coordinator-error" role="alert">{loadError}</div>}
        <section className="policy-review__combine-card">
          <div className="policy-review__combine-steps">
            <span>1</span><div><strong>Collect the files privately</strong><p>Reviewer A should not see Reviewer B&apos;s file, and vice versa.</p></div>
            <span>2</span><div><strong>Load one file for each role</strong><p>The combiner validates the exact blinded assignment IDs.</p></div>
            <span>3</span><div><strong>Download the combined JSONL</strong><p>Then run the locked Python analyzer locally.</p></div>
          </div>
          <div className="policy-review__uploads">
            <ScoreUpload
              expected="Expected: 20 primary rows"
              file={primaryFile}
              id="primary-score-file"
              label="Reviewer A · Primary"
              onFile={(file) => { setPrimaryFile(file); setCombined(false); setError(null); }}
            />
            <ScoreUpload
              expected="Expected: 4 secondary rows"
              file={secondaryFile}
              id="secondary-score-file"
              label="Reviewer B · Secondary"
              onFile={(file) => { setSecondaryFile(file); setCombined(false); setError(null); }}
            />
          </div>
          {error && <div className="policy-review__coordinator-error" role="alert"><Info size={18} /> {error}</div>}
          {combined && (
            <div className="policy-review__combined-success" role="status">
              <FileCheck2 size={21} />
              <div><strong>All 24 rows passed validation.</strong><span>The combined JSONL was downloaded.</span></div>
            </div>
          )}
          <button
            className="policy-review__primary-button"
            disabled={!bundlesReady || !primaryFile || !secondaryFile}
            onClick={combineFiles}
            type="button"
          >
            <Download size={18} /> Validate and download combined file
          </button>
        </section>

        <section className="policy-review__analyze-card">
          <div>
            <span>Final local step</span>
            <h2>Run the agreement analyzer</h2>
            <p>From the repository, point <code>--scores</code> to the combined file you just downloaded.</p>
          </div>
          <pre><code>{`cd server
uv run python -m evals.policy_label_review analyze \\
  --packet evals/review_packets/regular_tutor_policy_labels_v1.jsonl \\
  --scores /absolute/path/regular-policy-label-scores-v1.jsonl \\
  --output /absolute/path/regular-policy-label-review-v1.json`}</code></pre>
        </section>
      </main>
    </div>
  );
}

function parseMode(value: string | null): PageMode | null {
  if (value === "primary" || value === "secondary" || value === "coordinator") {
    return value;
  }
  return null;
}

export function PolicyReviewPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const mode = useMemo(() => parseMode(searchParams.get("role")), [searchParams]);

  function selectMode(nextMode: PageMode) {
    setSearchParams({ role: nextMode });
  }

  function goBack() {
    setSearchParams({});
  }

  if (mode === "primary" || mode === "secondary") {
    return <ReviewerWorkspace onBack={goBack} role={mode} />;
  }
  if (mode === "coordinator") {
    return <CoordinatorPage onBack={goBack} />;
  }
  return <LandingPage onSelect={selectMode} />;
}
