---
name: build-dashboard
description: Update the Power BI project (PBIP + TMDL) in powerbi/ - tables, relationships, DAX measures and the report. Use for /build-dashboard or Power BI changes.
---

# /build-dashboard [change]

1. Refresh the data it reads: `uv run bench export` (writes `outputs/*.csv`).
2. Edit TMDL under `powerbi/CleanHours.SemanticModel/definition/`:
   - new table -> `tables/<Name>.tmdl` with a CSV partition using the `OutputsFolder` parameter,
     and add `ref table <Name>` to `model.tmdl`.
   - new measure -> `tables/_Measures.tmdl`, with `formatString` and a `///` description.
   - relationships -> `relationships.tmdl`.
3. Check every column a measure references exists in the CSV header.
4. Tell the user to open `powerbi/CleanHours.pbip` in Power BI Desktop, set `OutputsFolder`
   to their `outputs` path, and refresh. That validation can't run on macOS or in CI.
Delegate to the `powerbi-developer` agent for anything beyond a measure or two.
