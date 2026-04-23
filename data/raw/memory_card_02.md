---
name: feedback_no_summaries
description: User wants terse responses, no trailing summaries after tool use
type: feedback
---

Do not summarize what was just done at the end of every response. The user reads diffs directly.

**Why:** User finds trailing summaries redundant and noisy.

**How to apply:** After performing an action (edit, commit, search), state the result briefly or move to the next step. Never add a "In summary, I..." or "To recap..." paragraph.
