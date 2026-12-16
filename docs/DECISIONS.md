# Design Decisions

## Milestone 0 Decisions
- Repository structure: Docker-first with clear separation of concerns
- Database: MongoDB 7 time-series collections
- Config: Pydantic models for type safety
- Testing: pytest with smoke test
- CI: GitHub Actions lint and tests

## Milestone 1 Decisions
- **Latent Variable Model**: All KPIs derived from shared physical latent variables (users, path loss, noise floor, DL interference, diurnal load) rather than independent sampling. Ensures physically plausible KPI relationships.
- **Vectorization**: NumPy operations across all 1,008 hourly samples at once per cell; no per-row Python loops over the full dataset.
- **Parameter Storage**: All baseline parameters (RSRP/SINR/noise base & std, load factor, diurnal shape, TDD multiplier, coastal interference) in config/topology.yaml.
- **Determinism**: Single seed controls all random processes via `np.random.default_rng(seed)`.
- **Topology Generation**: Exact counts enforced: 40 sites, 200 LTE (120 FDD/80 TDD), 80 NR (20 FDD/60 TDD), collision-free PCIs, NR anchor linkage to same-sector LTE cell.
- **Missing samples & counter glitches**: ~0.5% missing samples + ~0.2% counter glitches (implausible sentinel values) injected for realism.
- **VoLTE KPIs**: Only on LTE cells (`volte_traffic_erl`, `volte_cssr`, `volte_drop_rate`, `srvcc_ratio`). NaN on NR cells.
- **NR-specific KPIs**: `ss_rsrp_avg`, `ul_bler`, `sgnb_addition_sr`, `scg_drop_rate`, `ue_tx_power_avg_dbm` on NR cells only.
- **Coastal geometry**: `facing_sea` computed from circular distance between cell azimuth and coast bearing (~26.6° toward Sicily). `distance_to_coast_km` via Haversine.
- **DL interference**: Separate latent variable from UL noise floor.
- **Counter glitch sentinels**: rates→1.5, dBm→0 dBm, counts→-1 (clearly invalid values for detection).
- **Load calibration**: Per-area `user_scale` and `cell_load_sigma` live in config/topology.yaml. The per-cell load factor is a clipped normal keyed by seed and cell name (a lognormal tail cannot hold busy-hour p90 60-70% and p99 < 85% together). Targets hold on average across seeds; any single seed can fall slightly outside a band, and the distribution test pins seed 120.
- **Path loss variation**: Stationary AR(1) (phi 0.9, std 2 dB), so the warm-up and the scenario window share the same healthy statistics.
- **Uplink KPIs**: UL PRB utilization is DL times a noisy ~0.55 ratio; UL MCS is derived from UL SINR.
- **Volumes**: GB per hour = average Mbps x 0.45.
- **Cell vs user throughput**: Volume is derived from cell throughput (link rate x PRB utilization, rises with load). `user_*_tput_mbps` is link rate x free PRB share (floored at 5%, falls with load), so congestion shows as PRB up and user throughput down.
- **Injection hooks**: `generate_kpi_series` takes `rsrp_offset_db` and `load_multiplier` (scalar or per hour). Injectors should perturb these latent inputs rather than edit output KPIs, so dependent KPIs move together. An RSRP offset reaches DL SINR at 0.5 dB per dB.

## Assumptions
- MongoDB available in CI as a service container, and locally through Docker Compose
- 42-day dataset ~201,600 LTE docs + 80,640 NR docs fits memory
- Linear relationship between SINR and CQI for simplicity
- TDD cells carry ~2x traffic of FDD in same sector (per spec)
- Coastal interference modeled as UL noise floor increase for facing_sea cells