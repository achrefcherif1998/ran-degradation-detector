# Milestone 5b results and misses

Single run of the frozen code on seeds 101-110, 40 datasets, output in `docs/m5b/validate.json`
(run at `94fb61d`). Marks and definitions: [`M5B_PROTOCOL.md`](M5B_PROTOCOL.md). **38 of 41 pass.**

## The run

The first attempt stopped before any metric: `m4_mixed` on seed 109 could not place its eighth
coverage hole without sharing cells. The fix lets that event type place as many as fit; seed 109
has seven (79 coverage-hole events in total instead of 80), and every seed where all eight fit
resolves as before. Nothing else was changed. Unit tests have generated topologies for seeds 51-129
since Milestone 1, and the crash diagnosis resolved scenario files (no KPIs, no detector output) for
seeds 101-110.

## Misses

| Mark | Value | 95% interval | `rules_v1` |
|---|---|---|---|
| `step_change` median delay to alert <= 24h | 25h | 19-32h | 27.5h |
| `interference_drift` median delay to alert <= 96h | 125.5h | 87.5-154h | 103h |
| `interference_drift` detected, events from 2 dB >= 0.90 | 0.868 (53 events) | | 0.868 |

- **Step delay** misses by one window end. The interval contains the mark, and `rules_v2` is
  faster than `rules_v1` (27.5h); it was 22h on seeds 1-10.
- **Drift** is the real finding. The afternoon-UL fix that lifted detection from 0.94 to 0.95 on
  tuning seeds did nothing on new seeds (0.868 for both versions), and delay is longer than
  `rules_v1`, not shorter: 125.5h against 103h, and time to worklist 131h against 103h. Of all 80
  drift events, 0.64 are detected and 0.48 typed (`rules_v1`: 0.66 and 0.46). The drift fix was
  chosen by looking at the same ten datasets it was scored on, and it did not carry over. Typing
  from 4 dB (0.875) passes.

## What the run also shows

Seeds 101-110 are spent for `rules_v2` (see `DECISIONS.md`).


- False-episode marks pass with little room: healthy 1.26 against 1.30 (interval 0.93-1.67), low
  density 1.25 against 1.30. Another ten seeds could land on either side.
- `watch` costs time: NR duct time to worklist is 74h against 56.5h, step 38h against 33h. About
  0.89 false episodes per 100 cells per week (healthy, low density and mixed alike) sit in `watch`
  and never reach the worklist; those are the alerts the mark counts as avoided.
- Decoys: the X2 faults are never typed as handover (0/27); target-side coverage holes are
  (5/30, 17% of that kind). The overall mark (8.8%) passes on the pooled count.
- `rules_v1` is clearly worse on handover typing (0.63 against 1.00) and NR coverage-hole typing
  (0.82 against 1.00), as the diagnosis said.
- Severity correlates weakly with injected severity (Spearman 0.17).
