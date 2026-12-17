# Milestone 5b: NR faults and cross-technology checks (planned)

Runs after Milestone 5 and before Milestone 6. This is scope only. It gets its own plan for review
and its own pre-registered marks before any code.

## Why

`m4_mixed` injects faults on LTE cells only. Milestone 5 therefore says nothing about NR recall,
and `also_affects` is only ever exercised by coincidence.

## Scope

1. **Duct on n78 TDD cells.** UL interference rise on coastal, sea-facing NR TDD cells with the NR
   signature: `ul_bler` up, `ue_tx_power_avg_dbm` up under power control, `ul_mcs_avg` and UL
   throughput down, RSRP stable. Check first that the generator propagates a UL noise offset into
   UE tx power; if it does not, that is a simulator change with its own physics tests.
2. **NR coverage hole.** Tilt-induced `ss_rsrp_avg` loss with DL SINR down, `sgnb_addition_sr` down
   and `scg_drop_rate` up, neighbors absorbing load.
3. **Cross-technology checks.**
   - Co-sited duct on LTE TDD and n78 at once: both detected, each listing the other in
     `also_affects`.
   - NR-only fault: the LTE anchor stays off the worklist.
   - LTE-only fault on an anchor cell: decide and document what the NR cell should show.
   - FDD cells at a ducted site stay off the worklist.
4. **Rules.** NR variants of the drift and coverage-hole evidence (BLER, UE tx power, SCG drops)
   in the rules config. LTE results must not regress on the Milestone 5 validation metrics.

## Evaluation

- New scenario file with LTE and NR events. Tuning and validation seed ranges are chosen and
  pre-registered in the 5b protocol; 101-110 stays reserved for Milestone 5 and 1001-1030 stays
  locked.
- Marks to propose: NR event recall and typed recall per type, false episodes per 100 NR cells per
  week, share of co-sited events with correct `also_affects`, date-matched as in Milestone 5.
- Note for the 5b plan: there are 60 n78 cells and only some are coastal and sea-facing, so count
  the eligible targets per seed before fixing the number of duct events.
