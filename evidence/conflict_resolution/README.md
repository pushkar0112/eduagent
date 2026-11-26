# Conflict resolution evidence (pending Phase 6)

Two scenarios must be demonstrated with real workflow runs:

## Scenario A - unsupported question

- `unsupported_question/` - the generated question, the reviewer finding
  ("no supporting passage"), specialist verdict, revision request, regenerated
  question, and final outcome (accepted with evidence or escalated).

## Scenario B - conflicting evidence

- `conflicting_answers/` - both contradictory passages with citations, reviewer
  contradiction finding, specialist verdict, and escalation record showing that
  neither answer was arbitrarily selected.

Every record includes request ID, workflow run ID, timestamps, and the actual
reviewer/specialist decisions. Do not fabricate screenshots or logs.
