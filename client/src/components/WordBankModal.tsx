import { useState } from "react";
import "./WordBankModal.css";

interface WordBankModalProps {
  newWords: string[];
  onComplete: (selectedWords: string[]) => void;
  onSkip: () => void;
}

export function WordBankModal({
  newWords,
  onComplete,
  onSkip,
}: WordBankModalProps) {
  const [selectedWords, setSelectedWords] = useState<Set<string>>(
    new Set(newWords)
  );

  const toggleWord = (word: string) => {
    setSelectedWords((prev) => {
      const next = new Set(prev);
      if (next.has(word)) {
        next.delete(word);
      } else {
        next.add(word);
      }
      return next;
    });
  };

  const handleSelectAll = () => {
    setSelectedWords(new Set(newWords));
  };

  const handleSelectNone = () => {
    setSelectedWords(new Set());
  };

  const handleComplete = () => {
    onComplete(Array.from(selectedWords));
  };

  return (
    <div className="modal-overlay">
      <div className="modal-container">
        <div className="modal-header">
          <h2>Great Job!</h2>
          <p>You finished reading the story!</p>
        </div>

        {newWords.length > 0 ? (
          <>
            <div className="modal-body">
              <p className="modal-prompt">
                Would you like to add these new words to your word bank?
              </p>
              <div className="words-selection">
                {newWords.map((word) => (
                  <label key={word} className="word-checkbox">
                    <input
                      type="checkbox"
                      checked={selectedWords.has(word)}
                      onChange={() => toggleWord(word)}
                    />
                    <span className="word-label">{word}</span>
                  </label>
                ))}
              </div>
              <div className="selection-controls">
                <button
                  type="button"
                  className="link-button"
                  onClick={handleSelectAll}
                >
                  Select All
                </button>
                <button
                  type="button"
                  className="link-button"
                  onClick={handleSelectNone}
                >
                  Select None
                </button>
              </div>
            </div>

            <div className="modal-footer">
              <button type="button" className="btn-skip" onClick={onSkip}>
                Skip
              </button>
              <button
                type="button"
                className="btn-add-words"
                onClick={handleComplete}
              >
                Add {selectedWords.size > 0 ? `(${selectedWords.size})` : ""} to
                Word Bank
              </button>
            </div>
          </>
        ) : (
          <div className="modal-footer">
            <button
              type="button"
              className="btn-add-words"
              onClick={() => onComplete([])}
            >
              Continue
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
