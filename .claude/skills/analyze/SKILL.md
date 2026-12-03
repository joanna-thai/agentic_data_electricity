---
name: analyze
description: Answer an analytical question about prices, emissions or household value with numbers, caveats and a recommendation. Use for /analyze or questions like "is SA getting cleaner?" or "when should I run my pool pump in NSW?".
---

# /analyze <question>

1. Restate the question as a metric, a grain, a period and a population (which regions,
   which financial years, local vs NEM clock).
2. Get the numbers with /write-query logic; prefer committed `outputs/*.csv` when they answer it.
3. Sanity-check: units, period, sample size, whether a few spike intervals drive the result
   (compare mean and median).
4. Check domain logic with the `energy-market-domain-expert` agent when the answer depends on
   market rules.
5. Write: a one-line answer, a small table, two or three caveats (rooftop PV not in SCADA,
   wholesale vs retail, perfect foresight is an upper bound), and the query used.
6. Before any number leaves the session (README, chart, resume), ask `qa-auditor` to check it.
