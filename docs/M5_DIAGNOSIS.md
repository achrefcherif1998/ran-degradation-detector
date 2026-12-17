# Milestone 5: diagnosis of the misses

Done after Milestone 5 was accepted and before any rule change. **Seeds 1-10 only** (`m4_mixed`,
`m5_healthy`, `m5_low`); no data or results from seeds 11-20, 101-110 or 1001-1030 were opened.
Detector as frozen in `8fb1fba`, static features off. Metrics and definitions are those of
[`M5_PROTOCOL.md`](M5_PROTOCOL.md). No rules, features or evaluation code were changed; the
counterfactuals were run outside the package.

## Summary

| Miss | Cause | What a fix has to change |
|---|---|---|
| False episodes on healthy data, worst on NR | A 72h all-hours median of UL interference deviation is used as alert evidence. It is responsible for about 40% of false episodes. A further share are short alerts that match no fault type. | Measure UL interference in the afternoon over 7 days, and require an alert that matches no type to persist before it reaches the worklist |
| Drift not detected or not typed | Effective interference at the cell. Under 1 dB nothing is visible; 1-4 dB is visible in the afternoon and diluted by the other hours. | Afternoon statistics help detection moderately. Typing weak events is not fixable by thresholds; marks should be stated by effective dB |
| Handover events untyped | The gate requires a PCI conflict from the change log, on a relation with at least 9% of traffic | Gate on failures isolated to one or two relations with healthy radio; PCI conflict becomes support |
| Step median delay 28h | The holiday clause of the benign guard tests "radio is healthy" on a 72h median, which has not moved yet in the first day after a step | The clause must not apply to a cell that already has a long run of bad hours |

## 1. False episodes

106 false episodes on `m4_mixed` (1.78 per 100 cells per week) and 140 on `m5_healthy` (1.92).

### By technology, area and duplex

False episodes per 100 cells per week:

| | Healthy | Mixed |
|---|---|---|
| LTE | 1.55 | 1.43 |
| NR | **2.83** | **2.45** |
| LTE FDD | 1.60 | 1.52 |
| LTE TDD | 1.49 | 1.28 |
| NR FDD | 2.11 | 1.53 |
| NR TDD | **3.07** | **2.75** |
| Coastal | 2.27 | 2.32 |
| Urban | 2.34 | 1.77 |
| Suburban | 1.65 | 1.61 |
| Rural | 1.13 | 0.97 |

| Healthy, by technology and area | Urban | Suburban | Rural | Coastal |
|---|---|---|---|---|
| LTE | 2.21 | 1.04 | 0.99 | 1.86 |
| NR | 2.69 | 3.11 | 1.45 | 3.34 |

TDD is not the problem in itself (LTE TDD is no worse than LTE FDD). NR is worse in every area
type, most in suburban (3x LTE).

### By time of day

There is no dominant hour. Of the 246 episodes, 72 start at the 00:00 window end, 74 at 06:00, 53
at 12:00 and 47 at 18:00. The part of the day with the largest deviation is night in 73, morning
66, evening 56, afternoon 51. On NR it is night in 46 of 110. A duct-like afternoon concentration
is absent, which is what makes the afternoon fix below work.

### By length

| Windows (6h each) | 1 | 2 | 3-4 | 5-8 | 9+ |
|---|---|---|---|---|---|
| Episodes | 72 | 20 | 66 | 40 | 48 |

29% last a single window. The 20% that last 9 windows or more contain 54% of all false
worklist time.

### By KPI and by evidence

KPI with the worst 24h stretch (the "primary" KPI), at the episode's most severe window:

| `sinr_ul_pusch` | `ul_interference_dbm` | `user_dl_tput_mbps` | `sinr_dl_avg` | RSRP | `prb_util_dl` |
|---|---|---|---|---|---|
| 112 (46%) | 52 (21%) | 48 (20%) | 16 (7%) | 12 (5%) | 6 (2%) |

236 of 246 episodes (96%) never reach a match score of 0.5 for any fault type.

The strongest evidence item is not necessarily a necessary one, so each item was removed in turn
and everything rescored:

| Removed from the alert rule | FA healthy | FA healthy, NR | FA mixed | Drift detected | Drift delay | Step delay |
|---|---|---|---|---|---|---|
| nothing | 1.92 | 2.83 | 1.78 | 0.81 | 91h | 28h |
| `z_med__ul_interference_dbm` (magnitude) | **1.16** | **1.73** | **1.14** | **0.60** | 124h | 28h |
| `z_med__ul_interference_dbm` (persistence) | **1.18** | **1.73** | **1.16** | **0.61** | 125h | 28h |
| `longest_run_h` (magnitude) | 1.58 | 2.25 | 1.36 | 0.81 | 91h | **35h** |
| `share_hours_beyond` (persistence) | 1.62 | 2.40 | 1.45 | 0.81 | 91h | 28h |
| any other single item | 1.85-1.92 | 2.68-2.83 | 1.72-1.80 | 0.81 | 91h | 28h |

One path carries about 40% of the false episodes, and it is also what buys 20 points of drift
recall. It cannot be deleted; it has to be made more specific (section 2). `longest_run_h` is what
makes step detection fast and should stay.

### NR in particular

NR cell-windows go on the worklist 1.7x as often as LTE (0.52% against 0.30%). Two measured
differences:

- Runs of 8 or more bad hours are 2.6x as common on NR (0.31% of cell-windows against 0.12%), and
  61% of them are on UL SINR.
- What is left after common-mode removal is noisier on NR: the standard deviation of the
  area-median UL interference deviation is 0.043-0.058 on NR against 0.028-0.038 on LTE. NR has
  7-32 cells per area type where LTE has 30-70, so the median that is subtracted is itself noisier.

Per-cell baseline error is not the explanation: it is the same on both (0.055 and 0.056). The
small-group explanation fits but is not proven (NR rural has the fewest cells and a low rate), so
the 5b plan tests it before building on it.

## 2. Missed and untyped drift events

All 80 drift events are on coastal LTE TDD cells by construction, so **area and duplex cannot
explain anything here**.

| Outcome | Events | Median effective dB |
|---|---|---|
| Typed | 42 | 9.2 |
| On the worklist at the end, drift score < 0.5 | 8 | 3.1 |
| Detected, but off the worklist again by the last window | 15 | 3.3 |
| Never on the worklist | 15 | 0.9 |

No event was lost to an incompatible type.

### By effective dB

`peak_db` (the scenario's `max_db`) is multiplied by how far the cell faces the sea and by distance
to the coast. The result is what matters:

| Effective dB | 0-1 | 1-2 | 2-4 | 4-7 | 7-10 | 10+ |
|---|---|---|---|---|---|---|
| Events | 8 | 8 | 15 | 20 | 12 | 17 |
| Detected | 0.00 | 0.50 | 0.80 | 1.00 | 1.00 | 1.00 |
| Typed | 0.00 | 0.00 | 0.07 | 0.60 | 1.00 | 1.00 |

From 2 dB up, detection is already 0.95. From 4 dB up, typing is 0.84.

### By the other parameters

| `max_db` | 12-13.3 | 13.3-14.7 | 14.7-16 |
|---|---|---|---|
| Detected / typed | 0.71 / 0.46 | 0.82 / 0.52 | 0.91 / 0.61 |

| `ramp_days` | 3-4 | 5-6 | 7-8 |
|---|---|---|---|
| Detected / typed | 0.93 / 0.63 | 0.85 / 0.50 | 0.70 / 0.45 |

| Target load (traffic percentile) | bottom half | 50-75 | top quarter |
|---|---|---|---|
| Detected / typed | 0.85 / 0.55 | 0.77 / 0.42 | 0.82 / 0.59 |

| Facing the sea (0-1) | 0-0.25 | 0.25-0.5 | 0.5-0.75 | 0.75-1 |
|---|---|---|---|---|
| Detected / typed | 0.45 / 0.00 | 0.80 / 0.27 | 1.00 / 0.73 | 1.00 / 0.96 |

`max_db` matters a little, `ramp_days` matters (a slow ramp is partly learned by the rolling
baseline before it is large), target load does not matter, orientation matters most because it
scales the effective dB.

### Per-hour profile

![UL interference deviation by hour of day for three missed events and one typed event](figures/m5_drift_profiles.png)

- Top left, 0.0 dB: there is nothing to find.
- Top right, 2.0 dB: a faint afternoon lift, around +0.9 sigma, inside the hour-to-hour noise.
- Bottom left, 3.7 dB: **an obvious duct that was never alerted.** +2.1 sigma in the afternoon,
  peaking at +3, but the all-hours median is +0.62 because two thirds of the day is normal. The
  dashed line also shows the rolling baseline having absorbed part of it (+5 against the warm-up
  baseline at 18:00).
- Bottom right, 8.2 dB, typed, for scale.

### Does persistence over all hours explain the misses?

Partly. Each statistic was given the threshold that produces the same number of false episodes on
healthy data (10), then asked how many drift events it finds:

| Statistic on UL interference deviation | All 80 | 1-4 dB | 4+ dB |
|---|---|---|---|
| Median of all hours, 72h (current) | 0.82 | 0.74 | 1.00 |
| Median of 12:00-18:00, 72h | 0.86 | 0.83 | 1.00 |
| Median of 12:00-18:00, 7 days | **0.88** | **0.91** | 1.00 |
| Afternoon minus night, 72h | 0.78 | 0.52 | 1.00 |

Restricting to the afternoon helps, and lengthening to 7 days helps again. Subtracting the night
hours hurts (it adds the noise of a second median). The 7-day version is slower, so it needs the
72h afternoon median next to it for strong events.

## 3. Handover events without a logged PCI change

| | Events | Detected | Typed | Median delay |
|---|---|---|---|---|
| PCI change logged | 60 | 1.00 | 0.90 | 9.5h |
| Not logged | 20 | 1.00 | **0.00** | 8.5h |

Both kinds are detected equally fast. **All of the signal remains except the conflict itself.** On
the source cells at the event's last window (medians):

| | Logged | Not logged |
|---|---|---|
| Failure rate on the worst relation | 34% | 37% |
| Handover success deviation, intra / inter | +13.5 / +11.5 sigma | +13.5 / +12.6 sigma |
| Failure rate on a *conflicting* relation | 32% | 0% (no conflict is visible) |
| `handover_cluster` score | 0.86 | 0.00 |
| `step_change` score | 0.56 | 0.56 |

So unlogged events are typed as a step, and only as a step (17 of 20).

The 6 logged events that are untyped fail for a related reason: the PCI change is in the log, but
the confused relations carry less than 9% of the source cells' handovers, so the conflict feature
is 0.

**Would the proposed gate recover them? Yes.** Gate: failure rate above 10-18% on one or two
relations, the cell's other relations healthy (third-worst under 7%), RSRP and DL SINR within
normal. PCI conflict moved to support.

| Typed | PCI conflict required (current) | Isolated pair failure, healthy radio |
|---|---|---|
| All 80 | 0.68 | **0.99** |
| Logged (60) | 0.90 | 0.98 |
| Unlogged (20) | 0.00 | **1.00** |
| Events of other fault types scoring handover >= 0.5 | 0 | 0 |
| Healthy worklist windows scoring handover >= 0.5 | 0 | 0 |

One caveat decides how much this is worth. **The simulator has no other reason for a single
relation to fail.** No healthy cell-window has a relation failing above 15%, and the radio check
made no difference to any number above. In a real network an X2 problem, a stale neighbor entry or
a coverage problem on the target side looks the same. The gate should not be validated until the
simulator can produce those.

## 4. Step delay

Median 28h on these seeds against a mark of 24h.

| Alerting by | 12h | 18h | 24h | 30h | 36h | 48h | 72h |
|---|---|---|---|---|---|---|---|
| Share of the 80 events | 25% | 35% | 47% | 54% | 64% | 81% | 94% |

Two things limit it:

1. **Window length.** Most features are medians over 72h, which cannot move until about half the
   window is after the onset. The median RSRP deviation on the target is +0.3 sigma at 18h, +0.6 at
   24h and +1.8 at 36h. What alerts early is `longest_run_h` (first to fire in 59 of 80 events).
   Size matters accordingly: median delay is 44h for a 6-7 dB cut and 16h for a 9-10 dB cut. Area
   and whether the change was logged make little difference.
2. **The holiday clause of the benign guard.** On 7 events the alert threshold was crossed and the
   alert was hidden, all 7 by "network-wide load shift, radio healthy". A holiday was inside the
   window, and "radio healthy" is tested on the 72h RSRP median, which was still 0.1-1.0 sigma
   because the step was 7-32h old. **Without these the median is 21h and the mark is met.**

Deleting the clause is not an option (holiday cells on the worklist go from 0.4% to 7.1%). Adding
one condition is: the clause stops applying as the cell's longest run of bad hours grows from 11h
to 16h. Together with the persistence requirement in section 5 this gives a 22h median with 0.57%
of holiday cells on the worklist.

## 5. The fixes together, on seeds 1-10

**These are in-sample.** The fixes were chosen by looking at these datasets, so the numbers show
that the causes are right and size the targets. They are not an estimate for new seeds.

Four changes: (a) UL interference evidence from afternoon medians, 7 days plus a faster 72h path;
(b) the run-length condition on the holiday clause; (c) the isolated-pair handover gate; (d) an
alert that matches no fault type at 0.5 reaches the worklist only from its 4th consecutive window.

| | Milestone 5 as frozen | With (a)-(d) |
|---|---|---|
| False episodes /100 cells/week, healthy | 1.92 | **0.97** |
| of which NR | 2.83 | **1.49** |
| False episodes /100 cells/week, low density | 1.98 | **0.95** |
| Episode precision, low density | 0.40 | **0.57** |
| False episodes /100 cells/week, mixed | 1.78 | 1.06 |
| Episode precision, mixed | 0.88 | 0.92 |
| Drift detected / typed / delay | 0.81 / 0.52 / 91h | 0.81 / 0.54 / 80.5h |
| Congestion detected / typed / delay | 1.00 / 0.91 / 75h | 1.00 / 0.91 / 75h |
| Coverage hole detected / typed / delay | 1.00 / 0.85 / 14.5h | 1.00 / 0.85 / 14h |
| Step detected / typed / delay | 1.00 / 0.80 / 28h | 1.00 / 0.80 / **22h** |
| Handover detected / typed / delay | 1.00 / 0.68 / 9h | 1.00 / **0.99** / 9h |
| precision@10 | 0.99 | 0.98 |
| Stadium events kept off | 1.00 | 1.00 |
| Holiday cells on the worklist | 0.40% | 0.34% |

(With the persistence requirement at 3 windows instead of 4: healthy 1.11, low density 1.09, mixed
1.21, holiday 0.57%.)

(d) has a cost that the delay column does not show, because delay counts an alert from the moment
it is raised. Median time until a fault is **on the worklist**, with (a)-(d) at 3 windows: coverage
hole 27h to 39h, step 33h to 44h, handover 27h to 29h, drift 99h to about 110h, congestion
unchanged.
