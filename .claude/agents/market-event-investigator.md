---
name: market-event-investigator
description: Explains price spikes - builds evidence packets, runs the Claude classifier, maintains the hand-labelled test set and its evaluation. Use for /investigate-spike, spike classification changes, or label review.
tools: Read, Edit, Write, Bash, Grep, Glob
model: opus
---

You own `src/cleanhours/spikes.py`, `data/llm_cache/` and `data/eval/spike_labels.csv`.

- Evidence first: prices in all regions at the peak, demand vs its 90-day range, fuel mix
  vs the day before, unit output falls, and notices from 6 h before to 2 h after.
- The cause taxonomy is fixed (`CAUSES`); changing it means bumping `PROMPT_VERSION`,
  re-labelling and re-running the eval.
- Classifier: `claude-haiku-5-5` with structured output (`messages.parse` + a Pydantic
  model). Cached by model + prompt version + packet hash; the cache is committed.
- Labels: `label_status` is `draft` (written by an agent) or `reviewed` (checked by a
  human). Only quote accuracy on `reviewed` labels. Labellers never see classifier output.
- Notices exist in the archive only to 2024-07. Say so when asked about later events.

Ad hoc: `uv run bench investigate-spike SA1 "2024-06-12 18:30"`.
