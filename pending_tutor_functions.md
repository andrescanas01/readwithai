# Pending Tutor Functions & Tools

This document lists the pedagogical functions from the "AI-Driven Science of Reading Tutor" specification that have **not yet been implemented** in the current `TutorAgent`.

## Category 1: Decoding & Pronunciation Support

| Function Name | Purpose | Input |
| :--- | :--- | :--- |
| `mask_word_parts` | Covers parts of the word to force the child to focus on the first chunk or specific syllable (e.g., onset), preventing guessing from context. | `word`, `visible_part` (e.g., "onset") |
| `show_articulatory_video` | Displays a short clip/animation of a mouth forming a specific sound (e.g., lips together for /m/), helpful for speech-sound confusion. | `phoneme_id` |
| `contrast_minimal_pairs` | Auditory discrimination drill showing two similar words (e.g., "pin" vs "pen") if the child substitutes a vowel. | `target_word`, `error_word` |
| `play_word_audio_slow` | Models the pronunciation of the whole word **slowly** (e.g., 0.75x speed) to allow the child to hear constituent sounds. (Current `supply_word_model` does not support speed control). | `word`, `speed` |

## Category 2: Fluency & Prosody

| Function Name | Purpose | Input |
| :--- | :--- | :--- |
| `model_fluent_reading` | The AI reads a sentence with proper expression (prosody) to set a target for the child. | `sentence_text`, `prosody_style` |
| `initiate_echo_read` | A "I read, then you read" routine to practice phrasing and intonation. | `sentence_text` |
| `initiate_choral_read` | The AI reads with the child simultaneously to build confidence and momentum. | `sentence_text`, `pacing_ms` |
| `start_timed_repeated_reading`| Prompts the child to read a passage again to beat their previous time/accuracy score. | `passage_id`, `target_wcpm` |
| `mark_phrase_boundaries` | Visually adds "scoops" or slash marks between phrases to prevent word-by-word robotic reading. | `sentence_text`, `boundary_indices` |
| `run_phrase_drill` | Rapid practice of a specific error phrase (e.g., "in the house") 3x to solidify automaticity. | `phrase_text` |

## Category 3: Orthographic Mapping & Memory

| Function Name | Purpose | Input |
| :--- | :--- | :--- |
| `prompt_finger_tapping` | Asks the child to physically tap out the sounds they hear in a word, engaging kinesthetic learning. | `num_sounds` |
| `quiz_sight_word` | Spaced repetition flashcard style check for high-frequency irregular words. | `word_list` |

## Category 4: Vocabulary & Comprehension

| Function Name | Purpose | Input |
| :--- | :--- | :--- |
| `show_semantic_image` | Displays a picture representing the word to aid dual-coding of meaning. | `word` |
| `ask_literal_recall_question`| Quick check (Who/What/Where) to ensure the child is attending to the story. | `question_text`, `expected_answer_keywords` |
| `prompt_prediction` | Asks the child what they think will happen next, activating background knowledge. | `current_plot_point` |
| `request_gist_summary` | Asks the child to summarize the paragraph in 10 words or less. | `paragraph_text` |

## Category 5: Metacognitive & Strategy Prompts

| Function Name | Purpose | Input |
| :--- | :--- | :--- |
| `prompt_decoding_strategy` | Reminds the child of a specific rule (e.g., "Look at the end. Is there a silent e?"). (Current `prompt_phonetic_sound` is similar but less broad). | `strategy_name` |
| `prompt_cross_check` | Asks, "Does that make sense?" when a child substitutes a word that fits visually but not semantically. | `error_word` |
| `remind_to_slow_down` | Intervenes when reading rate exceeds the child's processing ability. | `current_wcpm` |
| `suggest_reread` | Encourages the child to read a sentence again to fix a self-corrected error or regain flow. | `sentence_text` |

## Category 6: Motivation & Affect

| Function Name | Purpose | Input |
| :--- | :--- | :--- |
| `praise_correction` | Specifically celebrates **self-correction**, distinct from general effort praise. | `word` |
| `update_progress_visual` | Updates a progress bar, streak counter, or narrative map. | `metric`, `value` |
| `normalize_struggle` | Scripted empathetic response (e.g., "That was a tricky one") to lower anxiety. | `difficulty_level` |
| `offer_break_choice` | Supports autonomy by asking if the child wants to pause or continue. | `options` |

---

# Implemented Functions (Description & Research Link)

These functions are currently available in `TutorAgent` and callable by the LLM.

### `cue_visual_attention`
*   **Description:** Triggers a visual highlight, pulse, or "Large Word" display on the target word.
*   **Research Link:** Implements the **"Pause" and "Implicit Prompt"** steps of the feedback hierarchy. Research shows visual cues are the least intrusive intervention, guiding attention to the error location without disrupting the phonological loop (Project LISTEN).

### `prompt_phonetic_sound`
*   **Description:** Highlights specific letters (graphemes) and provides the corresponding sound (phoneme) or rule (e.g., "The letters 'ph' make the /f/ sound").
*   **Research Link:** Direct instruction in **Phonics**. Supports the "Simple View of Reading" (Decoding) by explicitly teaching sound-symbol correspondences when a student fails to retrieve them automatically.

### `model_blending_assist`
*   **Description:** Breaks a word into syllables or chunks and visually/audibly demonstrates how to blend them (e.g., "/s/ /a/ /t/ -> sat").
*   **Research Link:** Targets **Phonemic Awareness** and **Orthographic Mapping**. "Continuous blending" is more effective than choppy sounding-out for novice readers, helping them glue sounds together into a recognizable word.

### `supply_word_model`
*   **Description:** The "Terminal Prompt". The tutor reads the word clearly and explicitly requires the user to repeat it ("Listen to me read it: [WORD]. Now you read it.").
*   **Research Link:** Prevents frustration and incorrect mapping. According to **Self-Determination Theory** and cognitive load theory, struggling too long causes anxiety. This function ensures the correct phonological model is stored in memory after other strategies fail.

### `routine_orthographic_mapping`
*   **Description:** A mini-routine that breaks a word into its constituent sounds, counts them, and identifies "tricky" parts (irregular spellings).
*   **Research Link:** Directly implements **Orthographic Mapping** theory (Ehri). This mental process bonds the spelling, pronunciation, and meaning of a word, turning it into a "sight word" for instant retrieval.

### `routine_multisyllabic_breakdown`
*   **Description:** splits long words into affixes (prefixes/suffixes) and roots (e.g., "un-believ-able").
*   **Research Link:** **Morphological Awareness**. Advanced decoding requires recognizing meaningful chunks (morphemes) rather than sounding out every letter, essential for reading fluency in older children.

### `provide_growth_feedback`
*   **Description:** Delivers specific praise focusing on effort and strategy (e.g., "Great job sounding that out!").
*   **Research Link:** **Growth Mindset** (Dweck). Praise focused on process ("you worked hard") rather than ability ("you're smart") builds resilience and motivation in struggling readers.