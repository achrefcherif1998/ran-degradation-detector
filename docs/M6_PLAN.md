# Milestone 6 plan: API and dashboard

For approval. No code until approved. Milestone 6 changes no rule, feature, threshold or
definition: `rules_v2` stays as frozen, and seeds 101-110 are not touched
([`DECISIONS.md`](DECISIONS.md)). From this milestone on every change carries a dashboard
screenshot ([`CLAUDE.md`](../CLAUDE.md)).

## What exists, and what the dashboard cannot yet get

The `detections` collection (one document per alert, with scores, status, `hidden`, evidence and
`also_affects`), `cells_*`, `kpis_*`, `ho_relations_lte`, `change_log` and `ground_truth`. Missing:

1. **The baseline band.** The detector's rolling baseline excludes flagged days and is
   common-mode corrected; recomputing it per request would show a band the detector never used.
   The detector job will store it (decision 1).
2. **Evaluation results.** Today they are JSON files in `docs/`, with per-event outcomes
   not stored. The evaluation page and the drift view need per-event data (decision 2).
3. **A running NR story.** The default dataset has no NR faults. Compose will also generate
   `m5b_nr` (decision 3).

## API (`src/ran_api`, FastAPI, reads MongoDB only)

All endpoints take `dataset_id`; none writes. Ground truth is served only by `/ground_truth` and
`/eval/*`, never mixed into detector endpoints.

| Endpoint | Returns |
|---|---|
| `GET /datasets` | id, seed, date range, counts, scorers present |
| `GET /cells/{tech}` | cells with site, area, duplex, lat/lon, `facing_sea`, `anchor_lte_cell`, and their latest severity, top type and status |
| `GET /kpis/{tech}/{cell_name}` | selected KPIs over a time range, with the stored baseline band (median, +-3 sigma) and the hours flagged |
| `GET /detections` | alerts filtered by tech, window, status, hidden, minimum severity |
| `GET /worklist` | the worklist at a window end: typed, not hidden, ranked by severity, with `also_affects`. `include=watch,pending` adds the held-back alerts, marked as such |
| `GET /correlation/{cell_name}` | the same-site other-technology cell (or the NR cell's anchor), both KPI series on one axis, and whether both are on the worklist |
| `GET /changes/{cell_name}` | the cell's `change_log` entries |
| `GET /ground_truth` | events with type, cells, onset, end, severity and, for drift, effective dB |
| `GET /eval/runs`, `GET /eval/runs/{id}` | marks table (value, mark, interval, pass or miss), per type metrics, confusion matrix, delay distribution |
| `GET /eval/events` | per-event outcomes: type, effective dB, detected, typed, delay, time to worklist |
| `GET /health` | database reachable |

The worklist rule is the one the evaluation uses (`status == typed`, not hidden), shared from
`ran_eval.detection.on_worklist` so the dashboard and the marks cannot disagree.

## Dashboard (Streamlit + Plotly, reads through the API only)

Sidebar: dataset, window end, severity threshold, ground-truth overlay (off by default),
"show held-back alerts" (off by default).

| Page | Content |
|---|---|
| **Worklist** | Ranked cells: technology badge, severity, top type and score, evidence string, `also_affects`. A banner states how many alerts are `cause_pending` or `watch` and hidden by the benign guard, so the list is never silently shorter than the alerts. |
| **4G** and **5G** tabs | Cell table with filters; drill-down: KPI series with baseline band and flagged window shaded, bar chart of the five scores, evidence list, the cell's changes. The 5G tab shows the NR-specific KPIs (UL BLER, UE tx power, SCG drops, SgNB addition). |
| **Correlation** | The cell and its same-site other-technology cell (or anchor) on one time axis, a flag when both are on the worklist, and the "no PCI change on record" style evidence strings. |
| **Map** | The peninsula, cells coloured by severity and shaped by technology, OpenStreetMap tiles (no token). With the overlay on, ground-truth cells get a ring. |
| **Evaluation** | The marks tables for Milestones 5 and 5b with passes and misses, intervals and the thin ones flagged; confusion matrix; delay distribution; calibration curve and Brier score (spec section 9). |
| **Drift: detection against effective dB** | See below. |

### Drift: detection against effective dB

The page that shows the limitation. Built from the per-event outcomes of tuning seeds 1-10,
`rules_v1` validation seeds 11-20 and `rules_v2` validation seeds 101-110, selectable.

- Binned detection and typing rates by effective dB (0-1, 1-2, 2-4, 4-7, 7-10, 10+) with counts
  and 95% intervals, the 2 dB and 4 dB mark thresholds drawn on the axis.
- Every drift event as a dot (effective dB against detection delay, colour by outcome), so the
  undetected ones below 2 dB are visible individually.
- A fixed panel with the all-event numbers (0.64 detected, 0.48 typed) next to the marked
  subsets (0.868 from 2 dB, 0.875 typed from 4 dB), and the one-sentence reason: under about 1 dB
  nothing is visible, and 1-4 dB is diluted by the other hours of the day.
- The same view for any dataset in the database whose ground truth is loaded, when the overlay
  is on.

## Decisions for you

1. **Baseline band: stored by the detector job** (recommended) as a `baselines` collection, one
   document per cell and KPI with hourly median and MAD for about 12 display KPIs (about 3,400
   documents). This adds a write to `ran_detect.runner`, not a change to any score; a test checks
   `detections` are byte-identical with and without it. The alternative, recomputing in the API,
   shows a band that differs from what the detector used.
2. **Evaluation data: an `eval_runs` and `eval_events` collection filled by a publish step**
   (`python -m ran_eval.publish`) from the feature caches and the committed JSON. The step
   re-scores with the frozen rules and fails if its numbers differ from `validate.json`. It does
   not run any new validation. The alternative is serving the JSON files without per-event data,
   which cannot draw the drift view.
3. **Compose generates and scores two datasets**, `m4_mixed` and `m5b_nr` (seed 1), so the NR tab
   and the correlation view have faults to show. Seeds 101-110 are never defaults; the guard
   stays on.
4. **Map tiles need internet.** Offline, the map falls back to a plain latitude/longitude plot with
   the same colouring.

## Order of work

1. Branch `feat/m6-api`. API tests first against an isolated MongoDB (the `ran-m5` pattern):
   every endpoint, filters, the worklist equals `on_worklist`, ground truth never in detector
   endpoints, unknown dataset and cell give 404.
2. Detector job writes `baselines`; test for unchanged `detections`.
3. `ran_eval.publish` and its reproduction check against `validate.json` and `tune.json`.
4. API implementation, Dockerfile, Compose (`api`, `dashboard` out of the `later` profile).
5. Dashboard, one page at a time. Data preparation lives in plain functions with unit tests;
   each page is smoke-tested with Streamlit's `AppTest` against a stubbed API.
6. Screenshot of every page in `docs/dashboard/`, taken from the running Compose stack in the
   browser pane, linked from the README; README usage section updated.
7. Full checks (`pytest`, `ruff`, `mypy`), Compose end to end, report. Milestone 7 is not started.

## Acceptance

No detection marks: nothing in Milestone 6 may change a score. Checks:

- `detections` identical before and after the detector-job change (test).
- Publish reproduces every number in `validate.json` and `tune.json` (test, skipped without the
  caches, and run once for the report).
- On the default datasets, `GET /worklist` and `GET /kpis` answer in under 1 second (measured and
  reported), and the dashboard's first page loads without error from `docker compose up`.
- Each of the seven pages has a screenshot, and the drift page shows the 0.64 / 0.48 figures.
