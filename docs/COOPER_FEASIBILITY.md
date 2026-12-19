# COOPER feasibility (arm C)

Studied: [`CelfAI/COOPER`](https://huggingface.co/datasets/CelfAI/COOPER) at revision `f4c05ebb6a6c94fdc8cd3ba908fd2acf6d086901`. Files were downloaded to a scratch folder outside the repository; none of the data is committed. **No detector was run on it.**

## Summary

- **The anomaly labels are empty.** Both label files have the data's shape and every one of their 2,812,320 values is 0. There are no events, types, cells or times. Nothing about accuracy can be measured.
- **Only `step_change` could ever fire.** The radio KPIs, PRB utilisation, interference and per-neighbour handover counts that the other four rules need do not exist.
- **Attempt and success counts exist, for 12 of 84 cells** (the standalone ones).
- **Licence is unclear.** See below.
- **Recommendation:** worth doing only as a small descriptive arm, mainly to see how the pipeline copes with data it was not designed around. It cannot support any claim that the detector works.

## 1. Licence and data notice

| Source | What it says |
|---|---|
| Dataset metadata (README front matter and Hugging Face tag) | `apache-2.0` |
| README, "License" section | Released for research and educational purposes, followed by an unfilled template line asking the authors to put a licence there |
| `LICENSE` or `NOTICE` file | none |

Apache 2.0, if it applies, allows use, modification and redistribution (commercial too), requires keeping the licence and notices and stating changes, grants a patent licence and gives no warranty. The "research and educational" sentence contradicts that breadth, and the placeholder suggests the section was never finished.

**Proposed handling:** treat it as research and educational use only, do not redistribute any of the data, cite the authors, and ask them to fix the licence section before anything beyond that. This is not legal advice.

**Data notice:** the authors say that, because the source data came from a real network, some inconsistent values were deliberately left in, and they recommend preprocessing for outliers, missing values and domain inconsistencies.

**Citation:** Sousa, Cilínio, Saraiva, Mata and Vieira, "COOPER: An Open Dataset of Synthetic Mobile Network Performance Indicators for Reproducible Research", ICT 2026, pp. 107-110, doi 10.1109/ICT70370.2026.11594714.

## 2. What is in it

| Item | Value |
|---|---|
| Cells, sites | 84 cells, 12 sites, about 1.35 km² |
| Technology | 5G NR only. 72 cells non-standalone (Option 3), 12 standalone (Option 2). No LTE cells |
| Bands | N28 700 MHz FDD, 10 MHz (54 cells); N78 3500 MHz TDD, 90 MHz (21) or 100 MHz (9) |
| Time | 31 days, hourly, 744 rows per cell. Days are numbered `day 01` to `day 31`: **no calendar date or weekday** |
| Split | train: day 01 00:00 to day 25 18:00 (49,980 rows); test: day 25 19:00 to day 31 23:00 (12,516 rows) |
| Topology file | yes: relative positions (`distanceX`, `distanceY`), PCI, FDD/TDD, band, bandwidth, azimuth, mechanical and electrical tilt, beamwidth, antenna and ground height, NSA/SA |
| Not in the topology | coastline or area type, neighbour relations, change log |
| Attempt and success counts | yes: RRC setup, UE context setup, handover (preparation and execution). No drop or release counts |
| Per-neighbour handover counts | no |
| Missing values, negatives | none |

### Data quality (of 62,496 cell-hours)

- **Non-standalone cells read 0 for every RRC, UE context and handover counter** (72 cells). This has to be treated as "not recorded", not as 0% success.
- **More successes than attempts** in some cell-hours: RRC setup 912, UE context 972, handover pairs 307 to 842.
- Energy saving is active in 25% of cell-hours. System unavailability appears in 116 cell-hours on 39 cells, never more than 285 s.
- Downlink volume is 0 in about 17% of cell-hours, and 15% have no CQI report.
- There is a clear daily cycle (hourly mean from 0.10 to 1.51 of average) and no visible weekly one.

## 3. Labels and our five fault types

`anomaly/train_anomaly_labels.csv` and `test_anomaly_labels.csv` have the same rows, keys and 45 KPI columns as the data, and hold only zeros. The downloaded files match the checksums the repository publishes, so this is what was released. The README does not say how labels were meant to be made. **There is nothing to map to our five fault types.**

`CellUnavail.System` is the only fault-like signal. Its episodes are at most 285 s of an hour, so it is a weak clue and not a label.

## 4. KPI mapping to `rules_v2`

"Close" means usable as a stand-in with the stated difference. Availability refers to the data, not to a tested adapter.

| Our KPI | COOPER | Note |
|---|---|---|
| `rsrp_avg`, `ss_rsrp_avg` | nothing | |
| `sinr_dl_avg`, `sinr_ul_pusch` | nothing | |
| `ul_interference_dbm` | nothing | |
| `cqi_avg` | close | average CQI index, weighted by the report counts in `CARR.WBCQIDist.Bin0`-`Bin15` |
| `ul_mcs_avg`, `ul_bler`, `ue_tx_power_avg_dbm` | nothing | |
| `prb_util_dl`, `prb_util_ul` | nothing | |
| `rrc_users_avg` | nothing | only a maximum |
| `rrc_users_max` | close | `RRC.ConnMax` |
| `dl_volume_gb`, `ul_volume_gb` | has it | `ThpVolDl`, `ThpVolUl` (kbit) |
| `user_dl_tput_mbps`, `user_ul_tput_mbps` | close | volume / active time (`ThpTimeDl`, `ThpTimeUl`, microseconds) |
| `rrc_setup_sr` | has it, 12 cells | `RRC.ConnEstabSucc` / `RRC.ConnEstabAtt` |
| `erab_setup_sr` | close, weak, 12 cells | `UECNTX.Est.Succ` / `UECNTX.Est.Att`: context setup, not E-RAB setup |
| `erab_drop_rate`, `volte_drop_rate`, `scg_drop_rate` | nothing | no drop counters; `UECNTX.Rem` counts contexts still present |
| `volte_cssr`, `volte_traffic_erl`, `srvcc_ratio` | nothing | |
| `sgnb_addition_sr` | nothing | |
| `ho_intra_sr`, `ho_inter_sr` | has it, 12 cells | `MM.HoExe{Intra,Inter}FreqSuccOut` / `...ReqOut` |
| `ho_attempts` | has it, 12 cells | sum of the `ReqOut` counters |
| Per-neighbour attempts and successes | nothing | |

### Which rules could run

A gate item on a missing KPI scores 0, which closes the gate.

| Rule | On COOPER | Why |
|---|---|---|
| `interference_drift` | cannot | no UL interference or UL SINR |
| `congestion` | cannot | no PRB utilisation |
| `coverage_hole` | cannot | no RSRP or SINR |
| `handover_cluster` | cannot | no per-neighbour counts |
| `step_change` | partly | step detection on the worst of user DL throughput and handover success. Its supporting and contradicting evidence is mostly absent |

Alerts that no rule explains would be listed as `unexplained`.

### What an adapter would have to do (not built, not tested)

- Add all-empty columns for missing KPIs. Feature extraction reads `prb_util_dl` and `rrc_users_avg` directly and would fail without them.
- Turn zero-attempt hours into missing rates, and cap successes at attempts, reporting how often.
- Pick a calendar for `day 01`, since baselines separate weekdays from weekends. Proposed: a Monday, declared in advance, with the six other offsets reported as a sensitivity check.
- Fill `area_type` (all urban) and leave static features off.

With 31 days and our fixed 21-day warm-up, the first window ends on day 24, leaving about 29 window ends over the last week. Delay measures would mean little.

## 5. How it was generated, and independence

The README says the authors compared three families (adversarial, probabilistic and model-based time-series methods) on five similarity and forecasting criteria, and released the output of the most balanced generator. **It does not name the selected model.** The source was 45 indicators from 84 real cells over 31 days. The paper's page returned no readable text, so nothing here relies on it.

**Independence:** it is independent of our simulator in what matters here. It was made by other people, fitted to real network data, with its own counter definitions, correlations and defects. It is still synthetic, we cannot check how faithful it is, and any structure the generator failed to learn is missing from it.

## 6. Proposed arm C protocol

**With labels:** not possible. **None of the 41 marks applies:** each needs injected ground truth, a dataset known to be healthy, or (for the routine-PCI mark) a change log.

**Measurable without labels, all descriptive:**

- Alerts and worklist rows per 100 cells per week. These are not "false" alerts: nobody knows the truth.
- Which types fire, share `unexplained`, share held back, hidden as benign.
- Results for the 12 standalone and 72 non-standalone cells separately.
- `rules_v3` against `rules_v2`: alerts added and removed, and how many attempts were behind each removed one.
- A hand review of every worklist cell if there are 30 or fewer, otherwise the top 30, against its raw counters. Reviewer's reading, not ground truth.
- Overlap of alerts with system-unavailability hours.

**Checks written before the run** (they test the pipeline and the guard, not accuracy):

| Check | Expectation |
|---|---|
| C1 | Both rule sets complete on all 84 cells |
| C2 | The four rules that cannot run score 0 everywhere |
| C3 | `rules_v3` equals `rules_v2` on the 72 cells without counters |
| C4 | On the 12 cells with counters, `rules_v3` raises no more alerts than `rules_v2` |

Injecting faults into COOPER would give labels, but with our own assumptions about what a fault looks like, so it is not proposed.

## Appendix: the 45 KPI columns

| Column | Unit | Group |
|---|---|---|
| `RRC.ConnEstabSucc` | Integer | Radio Resource Control (RRC) Connection |
| `RRC.ConnEstabAtt` | Integer | Radio Resource Control (RRC) Connection |
| `RRC.Setup` | Integer | Radio Resource Control (RRC) Connection |
| `RRC.ConnMax` | Integer | Radio Resource Control (RRC) Connection |
| `MM.HoExeIntraFreqSuccOut` | Integer | Mobility Management |
| `MM.HoExeIntraFreqReqOut` | Integer | Mobility Management |
| `MM.HoExeIntraFreqSucc` | Integer | Mobility Management |
| `MM.HoExeIntraFreqAtt` | Integer | Mobility Management |
| `MM.HoExecInterFreqReqOut.Cov` | Integer | Mobility Management |
| `MM.HoExeInterFreqSuccOut.Cov` | Integer | Mobility Management |
| `MM.HoPrepInterFreqReqOut.Cov` | Integer | Mobility Management |
| `MM.HoExeInterFreqReqOut` | Integer | Mobility Management |
| `MM.HoExeInterFreqSuccOut` | Integer | Mobility Management |
| `MM.HoPrepInterFreqReqOut` | Integer | Mobility Management |
| `MM.HoPrepIntraFreqReqOut` | Integer | Mobility Management |
| `MM.HoFailIn.Admit` | Integer | Mobility Management |
| `MM.HoExeIntraFreqPrepReqIn` | Integer | Mobility Management |
| `MM.Redirection.Blind` | Integer | Mobility Management |
| `MM.Redirection.Cov` | Integer | Mobility Management |
| `CARR.WBCQIDist.Bin0` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin1` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin2` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin3` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin4` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin5` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin6` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin7` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin8` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin9` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin10` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin11` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin12` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin13` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin14` | Integer | Channel Quality Indicator (CQI) |
| `CARR.WBCQIDist.Bin15` | Integer | Channel Quality Indicator (CQI) |
| `ThpVolDl` | kbit | Throughput and Data Volume |
| `ThpVolUl` | kbit | Throughput and Data Volume |
| `ThpTimeDl` | microsecond | Throughput and Data Volume |
| `ThpTimeUl` | microsecond | Throughput and Data Volume |
| `CellUnavail.System` | second | Availabity |
| `CellUnavail.Manual` | second | Availabity |
| `CellUnavail.EnergySaving` | second | Availabity |
| `UECNTX.Est.Att` | Integer | User Equipment (UE) Context |
| `UECNTX.Est.Succ` | Integer | User Equipment (UE) Context |
| `UECNTX.Rem` | Integer | User Equipment (UE) Context |

## Joint section: order of work (identical in `COOPER_FEASIBILITY.md` and `M8_PLAN.md`)

Nothing below starts without approval.

1. **Approve** both documents and the decisions listed in `M8_PLAN.md`.
2. **Build** the attempt-count columns, `rules_v3` and its tests. `rules_v2` output must stay identical.
3. **Tune** on seeds 1-10 only (in-sample).
4. **Write the M8 protocol:** marks, predictions, and the arm C checks and report layout.
5. **Freeze** `rules_v3`: commit, tag, and record the git object ids of `src/ran_detect`, the rule and feature configs and the COOPER adapter, with the COOPER file checksums. This happens **before any detector run on COOPER**.
6. **One validation run** on seeds 2001-2030.
7. **One arm C run** on COOPER: `rules_v2` and `rules_v3` side by side, with the checks already written.
8. **Report**, then update the README.

Rules for both runs:

- **No tuning on COOPER**, and no change to the adapter after its output has been seen. A crash may be fixed if the fix changes no score; the reason is recorded and the run repeated.
- **If marks miss,** they are published as misses next to `rules_v2` on the same data. Nothing is retuned and re-run on 2001-2030, which is then spent. A further attempt needs a new reserved range and approval.
- **If arm C shows nothing useful** (few alerts, or only `unexplained` ones), that is reported as the finding.
- **Disclosure:** this feasibility study read COOPER's values, including how many attempts its counters have, before `rules_v3` was designed. No detector has been run on it.

**README wording to add after the run** (brackets filled with the results, whatever they are):

> `rules_v3` adds a guard for low-volume rate KPIs. It was designed **after** `rules_v2` failed on arm B, so arm B's failure is not an unseen test of it. It was tuned on seeds 1-10 and validated once on fresh seeds 2001-2030: arm A [n] of 41 marks, arm B [n] of 41. On COOPER, a public synthetic dataset without fault labels, only descriptive results are possible.
