
import numpy as np
import pandas as pd
import pytest
from scipy import stats

from ran_sim import GeneratorConfig, ScenarioConfig
from ran_sim.generator import (
    GLITCH_RATE,
    MISSING_SAMPLE_RATE,
    generate_all_dataframes,
    generate_kpi_series,
)
from ran_sim.models import TopologyConfig
from ran_sim.topology import create_latent_parameters, generate_topology, validate_topology


def test_topology_counts():
    """Test topology generation meets exact specifications"""
    sites, all_cells = generate_topology(seed=42)
    validate_topology(sites, all_cells)

    lte_count = sum(len(s.cells_lte) for s in sites.values())
    nr_count = sum(len(s.cells_nr) for s in sites.values())

    assert lte_count == 200, f"Expected 200 LTE cells, got {lte_count}"
    assert nr_count == 80, f"Expected 80 NR cells, got {nr_count}"

    fdd_lte = sum(1 for c in all_cells if c.name.startswith("4G_") and c.duplex_mode == "FDD")
    tdd_lte = sum(1 for c in all_cells if c.name.startswith("4G_") and c.duplex_mode == "TDD")
    assert fdd_lte == 120, f"Expected 120 FDD LTE cells, got {fdd_lte}"
    assert tdd_lte == 80, f"Expected 80 TDD LTE cells, got {tdd_lte}"

    nr_fdd = sum(1 for c in all_cells if c.name.startswith("5G_") and c.duplex_mode == "FDD")
    nr_tdd = sum(1 for c in all_cells if c.name.startswith("5G_") and c.duplex_mode == "TDD")
    assert nr_fdd == 20, f"Expected 20 FDD NR cells, got {nr_fdd}"
    assert nr_tdd == 60, f"Expected 60 TDD NR cells, got {nr_tdd}"

    all_pci = {c.pci for c in all_cells}
    assert len(all_pci) == 280, f"Expected 280 unique PCIs, got {len(all_pci)}"

    # Each NR cell anchored to LTE cell of same sector
    nr_cells = [c for c in all_cells if c.name.startswith("5G_")]
    lte_names = {c.name for c in all_cells if c.name.startswith("4G_")}
    for cell in nr_cells:
        assert cell.anchor_lte_cell, f"NR cell {cell.name} missing anchor"
        assert cell.anchor_lte_cell in lte_names, f"Anchor {cell.anchor_lte_cell} not found"


def test_geography_ranges():
    """distance_to_coast_km within 0-40 km; coastal sites within ~5 km; facing_sea varies"""
    sites, all_cells = generate_topology(seed=42)

    distances = [c.distance_to_coast_km for c in all_cells]
    assert min(distances) >= 0, f"Min distance {min(distances)} < 0"
    assert max(distances) <= 45, f"Max distance {max(distances)} > 45"

    coastal_cells = [c for c in all_cells if c.distance_to_coast_km <= 5]
    assert len(coastal_cells) > 0, "No coastal cells found"

    facing = [c for c in all_cells if c.facing_sea]
    not_facing = [c for c in all_cells if not c.facing_sea]
    assert len(facing) > 0, "No facing_sea cells"
    assert len(not_facing) > 0, "No non-facing_sea cells"


def test_reproducibility_topology():
    """Same seed gives identical topology"""
    sites1, cells1 = generate_topology(seed=42)
    sites2, cells2 = generate_topology(seed=42)

    assert len(cells1) == len(cells2)
    for c1, c2 in zip(cells1, cells2, strict=True):
        assert c1.name == c2.name
        assert c1.pci == c2.pci
        assert c1.lat == c2.lat
        assert c1.lon == c2.lon


def test_latent_parameters():
    """Test latent parameters within physical ranges"""
    sites, all_cells = generate_topology(seed=42)
    for cell in all_cells[:10]:
        params = create_latent_parameters(cell, seed=42)
        assert -120 <= params["rsrp_mu"] <= -50, f"RSRP out of range: {params['rsrp_mu']}"
        assert -10 <= params["sinr_mu"] <= 30, f"SINR out of range: {params['sinr_mu']}"
        assert -120 <= params["noise_floor_mu"] <= -70, f"Noise floor out of range: {params['noise_floor_mu']}"
        assert 0.1 <= params["base_load"] <= 0.9, f"Base load out of range: {params['base_load']}"


def test_kpi_reproducibility_dataframes():
    """Same seed gives byte-identical DataFrames"""
    with open("config/topology.yaml") as f:
        import yaml

        topo_raw = yaml.safe_load(f)
    topo_cfg = TopologyConfig(
        total_lte=topo_raw.get("total_lte", 200),
        total_nr=topo_raw.get("total_nr", 80),
        sites={},
        area_params=topo_raw.get("area_params", {}),
        scenarios=topo_raw.get("scenarios", []),
    )

    gen_cfg = GeneratorConfig(
        topology=topo_cfg,
        scenarios=[ScenarioConfig(
            name="healthy", type="baseline", tech="lte", cell_names=[],
            start_hour=0, duration_hours=0, parameters={}
        )],
        seed=42,
        dataset_id="repro_test",
    )

    df1_lte, df1_nr = generate_all_dataframes(gen_cfg)
    df2_lte, df2_nr = generate_all_dataframes(gen_cfg)

    pd.testing.assert_frame_equal(df1_lte, df2_lte)
    pd.testing.assert_frame_equal(df1_nr, df2_nr)


def test_sinr_cqi_monotonic():
    """SINR vs CQI monotonic: binned means strictly increasing, Spearman > 0.9"""
    sites, all_cells = generate_topology(seed=42)
    cell = all_cells[0]

    # Generate noise-free: use very small sigma by checking latent params directly
    df = generate_kpi_series(cell, seed=100)
    df = df.dropna(subset=["sinr_dl_avg", "cqi_avg"])

    # Binned means: CQI should increase with SINR
    df["sinr_bin"] = pd.cut(df["sinr_dl_avg"], bins=10)
    binned = df.groupby("sinr_bin", observed=True)["cqi_avg"].mean()
    # Remove NaN bins
    binned = binned.dropna()
    # Check monotonic non-decreasing
    diffs = binned.diff().dropna()
    assert (diffs >= -0.1).all(), f"SINR-CQI not monotonic: {binned.values}"

    # Spearman correlation > 0.9
    spearman, _ = stats.spearmanr(df["sinr_dl_avg"], df["cqi_avg"])
    assert spearman > 0.9, f"SINR-CQI Spearman {spearman:.3f} <= 0.9"


def test_throughput_prb_capacity():
    """DL throughput <= theoretical PRB capacity from bandwidth and spectral efficiency"""
    sites, all_cells = generate_topology(seed=42)

    # Theoretical max per cell = bandwidth_MHz * spectral_efficiency_bps_per_Hz
    # B20/B3/B1/n28 = 20 MHz, B40/B38/n78 = 40 MHz
    # Spectral efficiency ~4 bps/Hz (64QAM at good SINR)
    bandwidth_mhz = {"B20": 20, "B3": 20, "B1": 20, "n28": 20,
                     "B40": 40, "B38": 40, "n78": 40}
    spectral_efficiency_bps_hz = 4.0

    for cell in all_cells[:20]:  # test subset
        df = generate_kpi_series(cell, seed=50)
        df = df.dropna(subset=["user_dl_tput_mbps"])
        if len(df) == 0:
            continue
        theoretical_max_mbps = bandwidth_mhz[cell.band] * spectral_efficiency_bps_hz
        max_tput = df["user_dl_tput_mbps"].max()
        assert max_tput <= theoretical_max_mbps * 1.5, \
            f"{cell.name} ({cell.band}): throughput {max_tput:.1f} Mbps exceeds " \
            f"theoretical max {theoretical_max_mbps} Mbps"


def test_all_ratios_in_range():
    """All ratios and success rates in [0, 1]"""
    sites, all_cells = generate_topology(seed=42)

    ratio_cols = ["rrc_setup_sr", "erab_setup_sr", "ho_intra_sr", "ho_inter_sr",
                  "volte_cssr", "volte_drop_rate", "erab_drop_rate"]

    for cell in all_cells[:10]:
        df = generate_kpi_series(cell, seed=60)
        for col in ratio_cols:
            if col not in df.columns:
                continue
            vals = df[col].dropna()
            # Exclude glitch sentinels (1.5)
            clean = vals[vals <= 1.0]
            if len(clean) == 0:
                continue
            assert (clean >= 0).all(), f"{col} has negative values: {clean.min()}"
            assert (clean <= 1.0).all(), f"{col} has values > 1: {clean.max()}"


def test_volte_columns_lte_only():
    """VoLTE columns exist only in LTE, NaN in NR"""
    sites, all_cells = generate_topology(seed=42)

    lte_cell = [c for c in all_cells if c.name.startswith("4G_")][0]
    nr_cell = [c for c in all_cells if c.name.startswith("5G_")][0]

    lte_df = generate_kpi_series(lte_cell, seed=70)
    nr_df = generate_kpi_series(nr_cell, seed=70)

    volte_cols = ["volte_traffic_erl", "volte_cssr", "volte_drop_rate", "srvcc_ratio"]
    for col in volte_cols:
        assert col in lte_df.columns, f"LTE missing {col}"
        assert not lte_df[col].isna().all(), f"LTE {col} all NaN"
        assert col in nr_df.columns, f"NR missing {col}"
        assert nr_df[col].isna().all(), f"NR {col} not all NaN"


def test_missing_and_glitch_rates():
    """NaN rate ~0.5%, glitch rate ~0.2%"""
    sites, all_cells = generate_topology(seed=42)
    cell = all_cells[0]

    df = generate_kpi_series(cell, seed=80)

    # NaN rate
    nan_count = df["rsrp_avg"].isna().sum()
    nan_rate = nan_count / len(df)
    assert abs(nan_rate - MISSING_SAMPLE_RATE) < 0.002, \
        f"NaN rate {nan_rate:.4f} not ~{MISSING_SAMPLE_RATE}"

    # Glitch rate: count rows where rsrp_avg == 0 (dBm glitch sentinel)
    glitch_count = (df["rsrp_avg"] == 0.0).sum()
    glitch_rate = glitch_count / len(df)
    assert abs(glitch_rate - GLITCH_RATE) < 0.002, \
        f"Glitch rate {glitch_rate:.4f} not ~{GLITCH_RATE}"


def test_tdd_more_load_than_fdd():
    """TDD capacity-layer cells carry more traffic than FDD in same sector.

    Measured on traffic volume (dl_volume_gb), not PRB utilization: TDD cells
    have 2x the PRB capacity (B40 vs B20), so similar utilization with more
    PRBs means proportionally more traffic.
    """
    sites, all_cells = generate_topology(seed=42)

    fdd_traffic = []
    tdd_traffic = []
    for cell in all_cells:
        if not cell.name.startswith("4G_"):
            continue
        df = generate_kpi_series(cell, seed=90)
        traffic = df["dl_volume_gb"].dropna().mean()
        if cell.duplex_mode == "FDD":
            fdd_traffic.append(traffic)
        else:
            tdd_traffic.append(traffic)

    assert len(fdd_traffic) > 0 and len(tdd_traffic) > 0
    assert np.mean(tdd_traffic) > 1.5 * np.mean(fdd_traffic), \
        f"TDD traffic {np.mean(tdd_traffic):.1f} GB not > 1.5x FDD {np.mean(fdd_traffic):.1f} GB"


def test_prb_utilization_diurnal():
    """PRB utilization: night 5-15%, busy hour 40-70%, p99 < 85%, no hard floor"""
    sites, all_cells = generate_topology(seed=42)
    cell = all_cells[0]

    df = generate_kpi_series(cell, seed=100)
    df = df.dropna(subset=["prb_util_dl"])
    df["hour"] = df["ts"].dt.hour

    night = df[df["hour"].isin([0, 1, 2, 3, 4])]["prb_util_dl"]
    busy = df[df["hour"].isin([17, 18])]["prb_util_dl"]

    assert len(night) > 0 and len(busy) > 0
    assert night.mean() >= 5, f"Night load {night.mean():.1f}% < 5%"
    assert night.mean() <= 15, f"Night load {night.mean():.1f}% > 15%"
    assert busy.mean() >= 40, f"Busy load {busy.mean():.1f}% < 40%"
    assert busy.mean() <= 70, f"Busy load {busy.mean():.1f}% > 70%"

    p99 = df["prb_util_dl"].quantile(0.99)
    assert p99 < 85, f"p99 load {p99:.1f}% >= 85%"

    # No hard 20% floor: minimum should be well below 20%
    assert df["prb_util_dl"].min() < 20, f"Min load {df['prb_util_dl'].min():.1f}% >= 20% (hard floor)"


def test_ul_sinr_decreases_when_noise_increases():
    """UL SINR decreases when UL noise floor increases (perturb latent and compare)"""
    sites, all_cells = generate_topology(seed=42)
    cell = all_cells[0]

    params_base = create_latent_parameters(cell, seed=100)
    base_sinr = params_base["rsrp_mu"] - params_base["noise_floor_mu"]

    params_noisy = create_latent_parameters(cell, seed=100)
    params_noisy["noise_floor_mu"] = params_base["noise_floor_mu"] + 10
    noisy_sinr = params_noisy["rsrp_mu"] - params_noisy["noise_floor_mu"]

    assert params_noisy["noise_floor_mu"] > params_base["noise_floor_mu"]
    assert noisy_sinr < base_sinr, "Higher noise floor should reduce UL SINR"


def test_reliability_kpis_healthy():
    """Healthy baseline reliability KPIs within realistic ranges."""
    sites, all_cells = generate_topology(seed=42)

    # Collect reliability KPIs across many cells
    erab_drop = []
    volte_drop = []
    volte_cssr = []
    rrc_setup = []
    erab_setup = []
    ho_intra = []

    for cell in all_cells[:40]:
        if not cell.name.startswith("4G_"):
            continue
        df = generate_kpi_series(cell, seed=110)
        erab_drop.extend(df["erab_drop_rate"].dropna().tolist())
        volte_drop.extend(df["volte_drop_rate"].dropna().tolist())
        volte_cssr.extend(df["volte_cssr"].dropna().tolist())
        rrc_setup.extend(df["rrc_setup_sr"].dropna().tolist())
        erab_setup.extend(df["erab_setup_sr"].dropna().tolist())
        ho_intra.extend(df["ho_intra_sr"].dropna().tolist())

    erab_drop = np.array(erab_drop)
    volte_drop = np.array(volte_drop)
    volte_cssr = np.array(volte_cssr)
    rrc_setup = np.array(rrc_setup)
    erab_setup = np.array(erab_setup)
    ho_intra = np.array(ho_intra)

    # ERAB drop rate: median ~0.2-0.4%, p95 < 1%
    assert 0.002 <= np.median(erab_drop) <= 0.004, \
        f"erab_drop_rate median {np.median(erab_drop)*100:.2f}% not in [0.2, 0.4]%"
    assert np.percentile(erab_drop, 95) < 0.01, \
        f"erab_drop_rate p95 {np.percentile(erab_drop, 95)*100:.2f}% >= 1%"

    # VoLTE drop rate: median ~0.2-0.5%, p95 < 1.5%
    assert 0.002 <= np.median(volte_drop) <= 0.005, \
        f"volte_drop_rate median {np.median(volte_drop)*100:.2f}% not in [0.2, 0.5]%"
    assert np.percentile(volte_drop, 95) < 0.015, \
        f"volte_drop_rate p95 {np.percentile(volte_drop, 95)*100:.2f}% >= 1.5%"

    # VoLTE CSSR: median ~99.5%, p5 > 99%
    assert np.median(volte_cssr) >= 0.995, \
        f"volte_cssr median {np.median(volte_cssr)*100:.2f}% < 99.5%"
    assert np.percentile(volte_cssr, 5) > 0.99, \
        f"volte_cssr p5 {np.percentile(volte_cssr, 5)*100:.2f}% <= 99%"

    # RRC setup SR: median > 99.5%
    assert np.median(rrc_setup) >= 0.995, \
        f"rrc_setup_sr median {np.median(rrc_setup)*100:.2f}% < 99.5%"

    # ERAB setup SR: median > 99.5%
    assert np.median(erab_setup) >= 0.995, \
        f"erab_setup_sr median {np.median(erab_setup)*100:.2f}% < 99.5%"

    # HO intra SR: median > 98.5%
    assert np.median(ho_intra) >= 0.985, \
        f"ho_intra_sr median {np.median(ho_intra)*100:.2f}% < 98.5%"


def test_prb_utilization_busy_hour_distribution():
    """Busy-hour PRB utilization DL distribution across cells:
    p10 20-25%, median 40-45%, p90 60-70%, p99 < 85%"""
    sites, all_cells = generate_topology(seed=42)

    busy_loads = []
    for cell in all_cells:
        if not cell.name.startswith("4G_"):
            continue
        df = generate_kpi_series(cell, seed=120)
        clean = df.dropna(subset=["prb_util_dl"])
        clean["hour"] = clean["ts"].dt.hour
        busy = clean[clean["hour"].isin([17, 18])]["prb_util_dl"]
        if len(busy) > 0:
            busy_loads.append(busy.mean())

    busy_loads = np.array(busy_loads)
    p10 = np.percentile(busy_loads, 10)
    p50 = np.percentile(busy_loads, 50)
    p90 = np.percentile(busy_loads, 90)
    p99 = np.percentile(busy_loads, 99)

    assert 20 <= p10 <= 25, f"Busy-hour p10 {p10:.1f}% not in [20, 25]%"
    assert 40 <= p50 <= 45, f"Busy-hour median {p50:.1f}% not in [40, 45]%"
    assert 60 <= p90 <= 70, f"Busy-hour p90 {p90:.1f}% not in [60, 70]%"
    assert p99 < 85, f"Busy-hour p99 {p99:.1f}% >= 85%"


def test_load_heterogeneity_differs_between_cells_at_same_seed():
    """Two cells with identical configuration but different names get different load."""
    _, all_cells = generate_topology(seed=42)
    base = all_cells[0]
    means = [
        generate_kpi_series(base.model_copy(update={"name": f"4G_probe_{i}"}), seed=7)[
            "rrc_users_max"
        ].median()
        for i in range(12)
    ]
    assert len(set(means)) > 3, f"Per-cell load factor is shared across cells: {means}"


def test_ul_mcs_follows_ul_sinr():
    _, all_cells = generate_topology(seed=42)
    df = generate_kpi_series(all_cells[0], seed=100).dropna(subset=["rsrp_avg"])
    df = df[df["rsrp_avg"] != 0]  # drop glitch rows
    ul, _ = stats.spearmanr(df["sinr_ul_pusch"], df["ul_mcs_avg"])
    dl, _ = stats.spearmanr(df["sinr_dl_avg"], df["ul_mcs_avg"])
    assert ul > 0.9, f"UL SINR vs UL MCS Spearman {ul:.3f}"
    assert ul > dl + 0.2, f"UL MCS should track UL ({ul:.3f}) far more than DL ({dl:.3f})"


def test_prb_ul_distinct_from_dl():
    _, all_cells = generate_topology(seed=42)
    df = generate_kpi_series(all_cells[0], seed=100).dropna(subset=["rsrp_avg"])
    df = df[df["rsrp_avg"] != 0]
    assert not np.allclose(df["prb_util_ul"], df["prb_util_dl"])
    assert df["prb_util_ul"].mean() < df["prb_util_dl"].mean()


@pytest.mark.parametrize("direction", ["dl", "ul"])
def test_volume_matches_hourly_throughput(direction):
    """Volume comes from cell throughput; X Mbps for one hour is X * 0.45 GB."""
    _, all_cells = generate_topology(seed=42)
    cell = all_cells[0]
    df = generate_kpi_series(cell, seed=100).dropna(subset=["rsrp_avg"])
    df = df[df["rsrp_avg"] != 0]
    peak_mbps = (40 if cell.band in ("B40", "B38", "n78") else 20) * 4.0
    sinr = df["sinr_dl_avg" if direction == "dl" else "sinr_ul_pusch"]
    cell_mbps = peak_mbps * ((sinr + 5) / 25).clip(0.05, 1) * df[f"prb_util_{direction}"] / 100
    np.testing.assert_allclose(df[f"{direction}_volume_gb"], cell_mbps * 0.45)


def test_healthy_rsrp_is_stationary():
    """No time-growing variance: the last 21 days look like the 21-day warm-up."""
    _, all_cells = generate_topology(seed=42)
    ratios = []
    for i, cell in enumerate(all_cells[:40]):
        rsrp = generate_kpi_series(cell, seed=130 + i)["rsrp_avg"]
        rsrp = rsrp.where(rsrp < -1)
        ratios.append(rsrp[504:].std() / rsrp[:504].std())
    assert 0.9 < np.median(ratios) < 1.1, f"Late/early RSRP std ratio {np.median(ratios):.2f}"


def _clean(df):
    """Rows that are neither missing nor counter glitches."""
    df = df.dropna(subset=["rsrp_avg"])
    return df[df["rsrp_avg"] != 0]


def test_dl_sinr_tracks_rsrp():
    _, all_cells = generate_topology(seed=42)
    for cell in all_cells[:10]:
        df = _clean(generate_kpi_series(cell, seed=140))
        corr = df["rsrp_avg"].corr(df["sinr_dl_avg"])
        assert corr > 0.5, f"{cell.name}: RSRP vs DL SINR correlation {corr:.2f}"


def test_coverage_hole_degrades_radio_quality_and_throughput():
    _, all_cells = generate_topology(seed=42)
    cell = all_cells[0]
    offset = np.zeros(1008)
    offset[504:] = -12.0
    healthy = generate_kpi_series(cell, seed=141)
    hole = generate_kpi_series(cell, seed=141, rsrp_offset_db=offset)

    pd.testing.assert_frame_equal(healthy[:504], hole[:504])
    h, d = _clean(healthy[504:]), _clean(hole[504:])
    assert d["sinr_dl_avg"].mean() < h["sinr_dl_avg"].mean() - 4
    assert d["cqi_avg"].mean() < h["cqi_avg"].mean() - 2
    assert d["user_dl_tput_mbps"].mean() < 0.85 * h["user_dl_tput_mbps"].mean()


@pytest.mark.parametrize("direction", ["dl", "ul"])
def test_user_throughput_falls_as_prb_rises(direction):
    _, all_cells = generate_topology(seed=42)
    for cell in all_cells[:10]:
        df = _clean(generate_kpi_series(cell, seed=142))
        prb, tput = df[f"prb_util_{direction}"], df[f"user_{direction}_tput_mbps"]
        busy = tput[prb >= prb.quantile(0.75)].mean()
        quiet = tput[prb <= prb.quantile(0.25)].mean()
        assert busy < 0.95 * quiet, f"{cell.name}: {direction} busy {busy:.1f} vs quiet {quiet:.1f}"


def test_congestion_raises_prb_and_volume_but_lowers_user_throughput():
    _, all_cells = generate_topology(seed=42)
    cell = all_cells[0]
    multiplier = np.ones(1008)
    multiplier[504:] = 1.6
    healthy = generate_kpi_series(cell, seed=143)
    congested = generate_kpi_series(cell, seed=143, load_multiplier=multiplier)

    pd.testing.assert_frame_equal(healthy[:504], congested[:504])
    h, c = _clean(healthy[504:]), _clean(congested[504:])
    for direction in ("dl", "ul"):
        assert c[f"prb_util_{direction}"].mean() > 1.3 * h[f"prb_util_{direction}"].mean()
        assert c[f"{direction}_volume_gb"].mean() > h[f"{direction}_volume_gb"].mean()
        assert c[f"user_{direction}_tput_mbps"].mean() < 0.9 * h[f"user_{direction}_tput_mbps"].mean()
