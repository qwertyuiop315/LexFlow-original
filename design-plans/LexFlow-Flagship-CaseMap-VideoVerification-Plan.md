# LexFlow Flagship Modules

## Product Position

The two modules are first-class LexFlow products rather than secondary research tools.

1. **AI Legal Case Map**
   - Global judicial coordinates for representative AI disputes.
   - Switchable geographic and issue-relationship views.
   - Filters for jurisdiction, issue, procedural state, and keyword.
   - Case-level legal analysis, source provenance, related cases, and update history.
   - Updates are separated into verified facts, procedural changes, and research notes.

2. **Video Infringement Verification**
   - Local-first batch intake for original and questioned videos.
   - Browser-side frame sampling, perceptual hashing, audio feature extraction, and temporal alignment.
   - Objective similarity metrics and matched-segment evidence.
   - Technical risk bands are explicitly not legal conclusions.
   - One-click rasterized PDF report generation keeps Chinese text portable without a new runtime dependency.

## Routes

- `/ai-case-map`
- `/copyright/video-verification`

Both routes are promoted through the primary sidebar, command palette, and dashboard.

## Data Contract

`GET /flagship/ai-case-map`

- `summary`: coverage and refresh metadata.
- `cases`: case nodes, legal issues, outcome, sources, coordinates, and analysis.
- `relations`: precedent, same-issue, same-technology, and procedural relationships.
- `updates`: chronologically ordered fact and procedural updates.
- `topics` / `regions`: filter dictionaries.

The map is a read-only research projection in this phase. It does not mutate matter records.

## Video Analysis Boundary

Uploaded files stay in the browser process. The analysis pipeline:

1. Load media metadata.
2. Sample frames at stable temporal intervals.
3. Create grayscale difference hashes.
4. Decode audio when the browser codec allows it and derive windowed energy fingerprints.
5. Align suspect samples against source samples.
6. Group consecutive high-similarity samples into matched segments.
7. Calculate independent visual, audio, and temporal continuity scores.
8. Produce a technical risk band and report.

Unsupported codecs are reported as unavailable evidence rather than silently scored.

## Report Boundary

The PDF states:

- technical findings are objective comparison outputs;
- they do not determine access, substantial similarity, fair use, authorization, or infringement;
- original files, source URLs, hashes, and collection records should be preserved separately for evidentiary use.

## Acceptance

- Both routes render on desktop and mobile without overflow.
- Map filters, view switching, node selection, and update selection are functional.
- Batch file selection, removal, sample loading, analysis, result selection, and PDF download are functional.
- Reduced-motion users do not receive scanning or node-pulse animations.
- No deployment command is run.
