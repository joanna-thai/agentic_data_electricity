---
name: investigate-spike
description: Explain a price spike at a given region and time - pulls prices, generation, unit output and AEMO notices, then classifies the cause. Use for /investigate-spike <region> <datetime>.
---

# /investigate-spike <region> <datetime>

Example: `/investigate-spike SA1 2024-06-12 18:30` (NEM time, UTC+10).

1. Run `uv run bench investigate-spike <region> "<datetime>"`. It finds the price event
   around that time (or uses a +/- 30 minute window), builds the evidence packet and
   classifies it (Claude if `ANTHROPIC_API_KEY` is set and no cache entry exists; otherwise the
   cache or the rule-based fallback, which it names).
2. Read the packet yourself and check the explanation against it: do neighbouring regions'
   prices support a network story? Is demand above its 98th percentile? Which unit fell?
3. Notices exist only up to 2024-07 in AEMO's archive. For later events, say so and rely on
   the data signals.
4. Answer in plain English: what happened, the evidence, the notice IDs, the confidence.
Delegate to the `market-event-investigator` agent for label or classifier changes.
