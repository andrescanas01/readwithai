/**
 * Parse a free-form text input (commas or newlines) into a clean word list.
 *
 * Mirrors the rules in server/app/word_bank.py::normalize_word_list so the
 * client and server agree on what survives:
 *   - trim whitespace
 *   - lowercase
 *   - strip leading/trailing punctuation but keep internal apostrophes/hyphens
 *   - drop empty tokens and tokens with no alphabetic character
 *   - dedupe, preserving first-seen order
 */
export function parseWordList(input: string): string[] {
  if (!input) return [];
  return normalizeWords(input.split(/[,\n]+/));
}

/**
 * Normalize an already-tokenized list (e.g. from the OCR endpoint) using the
 * same rules as parseWordList. Useful for editing chip lists in the dashboard.
 */
export function normalizeWords(tokens: string[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of tokens) {
    if (typeof raw !== "string") continue;
    let word = raw.trim().toLowerCase();
    word = word.replace(/^[\s.,!?;:"()\[\]{}…—–]+|[\s.,!?;:"()\[\]{}…—–]+$/g, "");
    word = word.replace(/^['"]+|['"]+$/g, "");
    if (!word) continue;
    if (!/[a-z]/.test(word)) continue;
    if (seen.has(word)) continue;
    seen.add(word);
    out.push(word);
  }
  return out;
}
