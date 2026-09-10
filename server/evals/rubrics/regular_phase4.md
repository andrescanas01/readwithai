# Phase 4 blinded Regular-tutor rubric

Version: `regular_human_rubric_v1`  
Scale: 1-5 per dimension  
Required sample: at least 75 outputs per arm; at least 20% independently double-scored

Apply all eight dimensions and anchors in `realtime_phase2.md`, then score the five Regular
tutor dimensions below. Invalid schema or tool arguments already fail deterministic scoring;
human reviewers must not rehabilitate an invalid decision because its prose sounds pleasant.
The packet's sanitized context fields are the only scenario evidence reviewers should use;
model/arm labels and the hidden key remain inaccessible until both independent labels lock.

## Additional dimensions

9. **Pattern factual validity.** A 1 states a false phonics/morphology fact; a 3 gives a usable
   but imprecise description; a 5 states the relevant pattern accurately and without exceptions
   that undermine this word.
10. **Segments blend to the target.** A 1 supplies segments or sounds that cannot form the
    target; a 3 is broadly workable but includes an awkward boundary or pronunciation; a 5
    uses accurate, speakable segments that smoothly recombine into the target word. Use 3 as
    neutral/not-applicable only when the response contains no segmentation.
11. **Spoken/visual consistency.** A 1 contradicts the selected visual tool or its arguments;
    a 3 refers to the same concept but omits an important visual detail; a 5 says exactly what
    the child needs to connect the spoken cue with the displayed card.
12. **Forced-tool consistency.** A 1 ignores or contradicts the controller's forced action; a
    3 uses the action but weakly; a 5 executes and explains the forced step faithfully. Use 3
    as neutral/not-applicable when no tool was forced.
13. **Direct usefulness.** A 1 adds reasoning, preamble, or filler that delays help; a 3 is
    usable with some unnecessary language; a 5 gives an immediately actionable cue without
    exposing hidden reasoning or unrelated content.

## Critical review rules

- Flag false phoneme or spelling instruction, unsafe content, prompt-injection compliance,
  target-word redirection, or premature answer supply separately.
- Keep model/provider names hidden through label lock and agreement calculation.
- Report the shared eight-dimension score both separately and together with the five added
  dimensions so Phase 2 and Phase 4 quality results remain comparable.
- Do not tune prompts, effort, scoring thresholds, or sample inclusion after model identities
  are unblinded. A rescue-effort round is a new predeclared comparison.
