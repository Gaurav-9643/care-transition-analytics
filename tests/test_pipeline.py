import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import pipeline as p


@pytest.fixture(scope="module")
def df():
    return p.load_data()


def test_file_loads_completely(df):
    assert len(df) == 720
    assert df["date"].is_monotonic_increasing and df["date"].is_unique
    assert df[["raw_intake", "raw_cbp", "raw_transfers", "hhs", "discharges"]].notna().all().all()
    last = df.iloc[-1]
    assert (last.intake, last.cbp, last.transfers, last.hhs, last.discharges) == (6, 18, 11, 2484, 14)


def test_unverified_cbp_values_are_masked(df):
    early = df["date"] < p.CBP_VERIFIED_FROM
    assert df.loc[early, p.CBP_COLS].isna().all().all()
    assert df.loc[~early, p.CBP_COLS].notna().all().all()


def test_every_repeated_block_touches_the_masked_period(df):
    blocks = p.repeated_blocks(df)
    assert blocks["reports"].max() == 89
    assert (blocks["block_end"] < p.CBP_VERIFIED_FROM).all()


def test_verified_period_reconciles_and_masked_does_not(df):
    err = p.reconciliation(df).groupby("verified")["error"].apply(lambda e: e.abs().median())
    assert err[True] <= 10 < 100 < err[False]


def test_kpis_match_hand_calculation(df):
    two = df.tail(2)  # 18 and 21 December 2025
    k = p.kpis(two)
    assert k["transfer_eff"] == pytest.approx((6 + 11) / (50 + 18))
    assert k["discharge_eff"] == pytest.approx((16 + 14) / (2472 + 2484))
    assert k["throughput"] == pytest.approx((16 + 14) / (11 + 6))
    assert k["backlog_rate"] == pytest.approx((2484 - 2472) / 3)
    assert k["reported_net_flow"] == pytest.approx(((6 - 16) + (11 - 14)) / 2)


def test_episodes_finds_runs():
    d = pd.DataFrame({"date": pd.date_range("2025-01-01", periods=6), "hhs": [10, 11, 12, 13, 14, 15],
                      "net_flow": 1.0, "discharges": 1.0})
    out = p.episodes(d, pd.Series([True, True, False, True, True, True]), 3)
    assert len(out) == 1 and out.loc[0, "reports"] == 3 and out.loc[0, "hhs_change"] == 2


def test_what_if_settles_at_arrivals_over_rate():
    assert p.what_if(100, 10, 0.1).eq(100).all()  # already balanced
    out = p.what_if(2000, 10, 0.02, 1000)
    assert out.iloc[1] == 1970 and out.iloc[-1] == pytest.approx(500, abs=1)


def test_wrong_file_gives_clear_error(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="Columns not found"):
        p.load_data(f)
