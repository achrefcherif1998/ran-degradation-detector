"""Milestone 3: per-cell baseline, signed robust deviation, common-mode removal."""
import numpy as np
import pandas as pd
import pytest

from ran_detect.baseline import compute_deviations, load_config, remove_common_mode
from ran_sim.generator import GLITCH_SENTINEL, generate_kpi_series
from ran_sim.topology import generate_topology

CONFIG = load_config()
DAYS = 42
TS = pd.date_range("2024-06-03", periods=DAYS * 24, freq="h")  # a Monday
TARGET = TS[30 * 24 + 15]  # a Wednesday afternoon with plenty of history

# Written out by hand on purpose: this is the specification the config is checked against.
WORSE_WHEN_UP = {
    "ul_interference_dbm", "prb_util_dl", "prb_util_ul", "erab_drop_rate", "volte_drop_rate",
    "srvcc_ratio", "ul_bler", "scg_drop_rate", "ue_tx_power_avg_dbm",
}
WORSE_WHEN_DOWN = {
    "rsrp_avg", "ss_rsrp_avg", "sinr_dl_avg", "sinr_ul_pusch", "cqi_avg", "user_dl_tput_mbps",
    "user_ul_tput_mbps", "ul_mcs_avg", "rrc_setup_sr", "erab_setup_sr", "ho_intra_sr",
    "ho_inter_sr", "volte_cssr", "sgnb_addition_sr",
}
NEUTRAL = {
    "rrc_users_avg", "rrc_users_max", "dl_volume_gb", "ul_volume_gb", "ho_attempts",
    "volte_traffic_erl",
}


def frame(kpi="x", cell="c1", values=None):
    if values is None:
        values = np.random.default_rng(0).normal(100, 5, len(TS))
    return pd.DataFrame({"ts": TS, "cell_name": cell, kpi: values})


def at(result, frame_name, kpi="x", ts=TARGET, cell="c1"):
    return getattr(result, frame_name).loc[(cell, ts), kpi]


def config_for(kpi="x", direction="up", mad_floor=1e-6):
    return CONFIG.with_kpis({kpi: {"direction": direction, "mad_floor": mad_floor}})


# --- direction table and sign convention ---

def test_direction_table_matches_the_specification():
    table = {name: rule.direction for name, rule in CONFIG.kpis.items()}
    expected = {
        **dict.fromkeys(WORSE_WHEN_UP, "up"),
        **dict.fromkeys(WORSE_WHEN_DOWN, "down"),
        **dict.fromkeys(NEUTRAL, "neutral"),
    }
    assert table == expected


def test_every_generated_kpi_has_a_direction():
    _, cells = generate_topology(seed=42)
    for prefix in ("4G_", "5G_"):
        cell = next(c for c in cells if c.name.startswith(prefix))
        columns = set(generate_kpi_series(cell, seed=1).columns) - {"ts", "meta"}
        assert columns <= set(CONFIG.kpis)


@pytest.mark.parametrize("kpi", sorted(WORSE_WHEN_UP))
def test_positive_means_worse_when_up_is_bad(kpi):
    values = np.random.default_rng(1).normal(100, 5, len(TS))
    values[TS == TARGET] = 1000
    assert at(compute_deviations(frame(kpi, values=values), CONFIG), "z", kpi) > 3
    values[TS == TARGET] = -1000
    assert at(compute_deviations(frame(kpi, values=values), CONFIG), "z", kpi) < -3


@pytest.mark.parametrize("kpi", sorted(WORSE_WHEN_DOWN))
def test_positive_means_worse_when_down_is_bad(kpi):
    values = np.random.default_rng(1).normal(100, 5, len(TS))
    values[TS == TARGET] = -1000
    assert at(compute_deviations(frame(kpi, values=values), CONFIG), "z", kpi) > 3
    values[TS == TARGET] = 1000
    assert at(compute_deviations(frame(kpi, values=values), CONFIG), "z", kpi) < -3


@pytest.mark.parametrize("kpi", sorted(NEUTRAL))
def test_neutral_kpis_keep_their_raw_sign(kpi):
    values = np.random.default_rng(1).normal(100, 5, len(TS))
    values[TS == TARGET] = 1000
    assert at(compute_deviations(frame(kpi, values=values), CONFIG), "z", kpi) > 3


# --- baseline and MAD ---

def test_formula():
    result = compute_deviations(frame(), config_for())
    x = frame().set_index("ts").x[TARGET]
    median, mad = at(result, "median"), at(result, "mad")
    assert at(result, "z") == pytest.approx((x - median) / (1.4826 * mad))


def test_median_uses_the_same_hour_and_day_type():
    weekend = TS.day_of_week >= 5
    values = TS.hour.to_numpy(float) + np.where(weekend, 1000, 0)
    result = compute_deviations(frame(values=values), config_for())
    saturday = TS[33 * 24 + 7]
    assert at(result, "median") == 15
    assert at(result, "median", ts=saturday) == 1007


def test_mad_is_pooled_across_day_types():
    """Each day type has its own level; the spread is of residuals, so the gap is not spread."""
    noise = np.random.default_rng(2).normal(0, 5, len(TS))
    shifted = noise + np.where(TS.day_of_week >= 5, 1000, 0)
    assert 2 < at(compute_deviations(frame(values=shifted), config_for()), "mad") < 9


def test_mad_floor_applies_to_a_constant_series():
    values = np.full(len(TS), 50.0)
    values[TS == TARGET] = 53.0
    result = compute_deviations(frame(values=values), config_for(mad_floor=2.0))
    assert at(result, "mad") == 2.0
    assert at(result, "z") == pytest.approx(3 / (1.4826 * 2.0))


def test_mad_floor_does_not_bind_on_a_noisy_series():
    low = compute_deviations(frame(), config_for(mad_floor=1e-6))
    floored = compute_deviations(frame(), config_for(mad_floor=0.5))
    assert at(low, "mad") == at(floored, "mad") > 0.5


def test_no_score_until_14_days_of_history_exist():
    z = compute_deviations(frame(), config_for()).z.loc["c1", "x"]
    assert z[: TS[14 * 24 - 1]].isna().all()
    assert z[TS[14 * 24] :].notna().all()


def test_history_is_at_most_21_days():
    values = np.random.default_rng(3).normal(100, 5, len(TS))
    changed = values.copy()
    changed[: 9 * 24] += 500  # days 0-8 are more than 21 days before day 30
    a = compute_deviations(frame(values=values), config_for())
    b = compute_deviations(frame(values=changed), config_for())
    assert at(a, "median") == at(b, "median") and at(a, "mad") == at(b, "mad")


def test_no_lookahead():
    values = np.random.default_rng(4).normal(100, 5, len(TS))
    changed = values.copy()
    changed[TS >= TS[30 * 24]] += 500  # everything from day 30 on
    a = compute_deviations(frame(values=values), config_for())
    b = compute_deviations(frame(values=changed), config_for())
    through_day_30 = (slice(None), slice(None, TS[31 * 24 - 1]))
    pd.testing.assert_frame_equal(a.median.loc[through_day_30, :], b.median.loc[through_day_30, :])
    pd.testing.assert_frame_equal(a.mad.loc[through_day_30, :], b.mad.loc[through_day_30, :])


# --- flagged windows ---

def contaminated():
    values = np.random.default_rng(5).normal(100, 5, len(TS))
    values[21 * 24 : 35 * 24] += 200
    hours = TS[21 * 24 : 35 * 24]
    return values, pd.DataFrame({"cell_name": "c1", "ts": hours})


def test_without_flags_the_baseline_absorbs_the_degradation():
    values, _ = contaminated()
    result = compute_deviations(frame(values=values), config_for())
    late = TS[36 * 24 + 15]  # a Tuesday with most of its history inside the degradation
    assert at(result, "median", ts=late) > 110


def test_flagged_hours_are_excluded_from_median_and_mad():
    values, flags = contaminated()
    worse = values.copy()
    worse[21 * 24 : 35 * 24] += 5000
    a = compute_deviations(frame(values=values), config_for(), flagged=flags)
    b = compute_deviations(frame(values=worse), config_for(), flagged=flags)
    pd.testing.assert_frame_equal(a.median, b.median)
    pd.testing.assert_frame_equal(a.mad, b.mad)
    assert 95 < at(a, "median") < 105


def test_flagged_hours_are_still_scored():
    values, flags = contaminated()
    result = compute_deviations(frame(values=values), config_for(), flagged=flags)
    assert at(result, "z", ts=TS[28 * 24 + 15]) > 10


def test_history_reaches_further_back_to_replace_flagged_days():
    values = np.random.default_rng(6).normal(100, 5, len(TS))
    flags = pd.DataFrame({"cell_name": "c1", "ts": TS[20 * 24 : 30 * 24]})
    changed = values.copy()
    changed[: 9 * 24] += 500
    a = compute_deviations(frame(values=values), config_for(), flagged=flags)
    b = compute_deviations(frame(values=changed), config_for(), flagged=flags)
    assert at(a, "median") != at(b, "median")


def test_flags_on_one_cell_do_not_affect_another():
    both = pd.concat([frame(cell="c1"), frame(cell="c2")])
    flags = pd.DataFrame({"cell_name": "c1", "ts": TS[21 * 24 : 30 * 24]})
    plain = compute_deviations(both, config_for())
    masked = compute_deviations(both, config_for(), flagged=flags)
    pd.testing.assert_frame_equal(plain.z.loc[["c2"]], masked.z.loc[["c2"]])


# --- input handling ---

def test_glitch_sentinel_is_dropped_before_statistics():
    values = np.random.default_rng(7).normal(100, 5, len(TS))
    glitched, missing = values.copy(), values.copy()
    glitched[20 * 24 : 24 * 24] = GLITCH_SENTINEL
    missing[20 * 24 : 24 * 24] = np.nan
    a = compute_deviations(frame(values=glitched), config_for())
    b = compute_deviations(frame(values=missing), config_for())
    pd.testing.assert_frame_equal(a.z, b.z)
    assert np.isnan(at(a, "z", ts=TS[22 * 24]))


def test_absent_rows_equal_nan_rows():
    values = np.random.default_rng(8).normal(100, 5, len(TS))
    values[500:520] = np.nan
    with_nan = frame(values=values)
    a = compute_deviations(with_nan, config_for())
    b = compute_deviations(with_nan.dropna(), config_for())
    pd.testing.assert_frame_equal(a.z, b.z)


def test_accepts_mongo_shaped_documents_in_any_order():
    flat = frame()
    mongo = flat.drop(columns="cell_name").assign(
        meta=[{"dataset_id": "d", "cell_name": "c1"}] * len(flat), _id=range(len(flat))
    ).sample(frac=1, random_state=0)
    pd.testing.assert_frame_equal(
        compute_deviations(mongo, config_for()).z, compute_deviations(flat, config_for()).z
    )


def test_deterministic():
    a, b = (compute_deviations(frame(), config_for()) for _ in range(2))
    pd.testing.assert_frame_equal(a.z, b.z, check_exact=True)


# --- common-mode removal ---

def network(shift=0.0):
    rng = np.random.default_rng(9)
    cells = pd.DataFrame({
        "cell_name": [f"c{i:02d}" for i in range(40)],
        "tech": np.repeat(["lte", "nr"], 20),
        "area_type": np.tile(np.repeat(["urban", "rural"], 10), 2),
    })
    index = pd.MultiIndex.from_product([cells.cell_name, TS], names=["cell_name", "ts"])
    z = pd.DataFrame({"x": rng.normal(0, 1, len(index))}, index=index)
    z["x"] += np.where(index.get_level_values("ts") == TARGET, shift, 0)
    return z, cells


def test_common_mode_cancels_a_network_wide_shift():
    plain, cells = network()
    shifted, _ = network(shift=6.0)
    pd.testing.assert_frame_equal(
        remove_common_mode(shifted, cells), remove_common_mode(plain, cells), atol=1e-9
    )


def test_common_mode_is_per_technology_and_area_type():
    z, cells = network()
    urban_lte = cells.query("tech == 'lte' and area_type == 'urban'").cell_name
    names = z.index.get_level_values("cell_name")
    z.loc[names.isin(urban_lte), "x"] += 8
    out = remove_common_mode(z, cells)
    medians = out.join(cells.set_index("cell_name")).groupby(
        ["tech", "area_type", out.index.get_level_values("ts")]
    ).x.median()
    np.testing.assert_allclose(medians.to_numpy(), 0, atol=1e-9)


def test_one_bad_cell_survives_common_mode_removal():
    z, cells = network()
    z.loc[("c00", TARGET), "x"] = 12
    assert remove_common_mode(z, cells).loc[("c00", TARGET), "x"] > 9


def test_flagged_cells_are_left_out_of_the_median():
    z, cells = network()
    bad = cells.cell_name[:6]  # 6 of the 10 urban LTE cells: enough to own the median
    for name in bad:
        z.loc[(name, TARGET), "x"] = 12
    flags = pd.DataFrame({"cell_name": bad, "ts": TARGET})
    assert remove_common_mode(z, cells).loc[("c00", TARGET), "x"] < 3
    assert remove_common_mode(z, cells, flagged=flags).loc[("c00", TARGET), "x"] > 9


def test_group_with_every_cell_flagged_is_left_unchanged():
    z, cells = network()
    flags = pd.DataFrame({"cell_name": cells.cell_name[:10], "ts": TARGET})
    out = remove_common_mode(z, cells, flagged=flags)
    assert out.loc[("c00", TARGET), "x"] == z.loc[("c00", TARGET), "x"]


def test_cell_missing_from_the_cell_table_is_an_error():
    z, cells = network()
    with pytest.raises(ValueError, match="c00"):
        remove_common_mode(z, cells.iloc[1:])
