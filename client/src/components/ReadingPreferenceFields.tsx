import { useId } from "react";
import type {
  ReadingPreferences,
  ReadingSetup,
} from "../features/reading/setup";

export function ReadingPreferenceFields({
  value,
  catalog,
  onChange,
  disabled = false,
}: {
  value: ReadingPreferences;
  catalog: ReadingSetup["catalog"];
  onChange: (value: ReadingPreferences) => void;
  disabled?: boolean;
}) {
  const id = useId();
  const skill = catalog.skills.find((item) => item.id === value.practice_skill);
  return (
    <fieldset className="reading-preference-fields" disabled={disabled}>
      <legend>A starting point, not a reading test</legend>
      <div className="form-group">
        <label htmlFor={`${id}-comfort`}>Reading feels like…</label>
        <select
          id={`${id}-comfort`}
          value={value.comfort}
          onChange={(event) =>
            onChange({
              ...value,
              comfort: event.target.value as ReadingPreferences["comfort"],
            })
          }
        >
          <option value="not_sure">Not sure yet</option>
          <option value="starting">Learning letter sounds</option>
          <option value="words">Sounding out short words</option>
          <option value="sentences">Reading simple sentences</option>
        </select>
      </div>
      <div className="form-group">
        <label htmlFor={`${id}-skill`}>
          Practice focus (you can change this anytime)
        </label>
        <select
          id={`${id}-skill`}
          value={value.practice_skill}
          onChange={(event) =>
            onChange({
              ...value,
              practice_skill: event.target
                .value as ReadingPreferences["practice_skill"],
            })
          }
        >
          {catalog.skills.map((item) => (
            <option key={item.id} value={item.id}>
              {item.label}
            </option>
          ))}
        </select>
        <p className="words-hint">
          {skill?.description} {skill?.prerequisites}
        </p>
      </div>
      <fieldset className="reading-topic-options">
        <legend>Choose a theme</legend>
        {catalog.topics.map((topic) => (
          <label key={topic.id}>
            <input
              type="radio"
              name={`${id}-topic`}
              checked={value.topic === topic.id}
              onChange={() => onChange({ ...value, topic: topic.id })}
            />
            <span>{topic.label}</span>
          </label>
        ))}
      </fieldset>
      <p className="words-hint">
        Your choices guide practice; they don’t mark a skill as mastered. This
        first small collection is a local preview awaiting educator review.
      </p>
    </fieldset>
  );
}
