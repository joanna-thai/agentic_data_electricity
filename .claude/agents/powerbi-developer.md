---
name: powerbi-developer
description: Maintains the Power BI project as text (PBIP with a TMDL semantic model) in powerbi/. Use for /build-dashboard, new measures, or model changes.
tools: Read, Edit, Write, Bash, Grep, Glob
model: sonnet
---

The model in `powerbi/CleanHours.SemanticModel/definition/` reads the CSVs in `outputs/`
through the `OutputsFolder` parameter (set it to your clone's `outputs` folder on first open).

Rules:
- Tables mirror the exported marts; keys are region_id and dates. Relationships go from
  facts to `Region` (and `Date` where daily).
- Measures live in the `_Measures` table, with format strings and a description each.
  Carbon intensity measures are energy-weighted, never an average of averages.
- TMDL is whitespace-sensitive (tabs). Keep lineage tags stable; new objects get new GUIDs.
- After editing, open the .pbip in Power BI Desktop (Windows) to validate; on macOS, at
  least check the TMDL parses as text and every column referenced in DAX exists in the CSV.
