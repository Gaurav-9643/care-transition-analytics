"""Data cleaning and KPI logic for the UAC care pipeline.

Stages: CBP custody -> HHS care -> discharge.
The dashboard, the reports and the tests all use this one module, so a number
shown in one place always matches the others.
"""
from pathlib import Path

import numpy as np
import pandas as pd

DATA_FILE = Path(__file__).parent / "data" / "HHS_Unaccompanied_Alien_Children_Program.csv"

# Source column prefix -> short name
COLUMNS = {
    "Date": "date",
    "Children apprehended": "intake",
    "Children in CBP custody": "cbp",
    "Children transferred": "transfers",
    "Children in HHS Care": "hhs",
    "Children discharged": "discharges",
}
CBP_COLS = ["intake", "cbp", "transfers"]

# Before this date the three CBP columns are copies of later blocks of the same
# file (see repeated_blocks and reconciliation), so they are not used in KPIs.
CBP_VERIFIED_FROM = pd.Timestamp("2024-01-31")

WINDOW = 7            # reports in a rolling ratio
STABILITY_WINDOW = 30  # reports in the stability score


def load_data(source=DATA_FILE) -> pd.DataFrame:
    """Read the HHS export. Unverified CBP values move to raw_* columns."""
    raw = pd.read_csv(source).dropna(how="all")
    names = {}
    for col in raw.columns:
        for prefix, short in COLUMNS.items():
            if col.strip().startswith(prefix):
                names[col] = short
    missing = set(COLUMNS.values()) - set(names.values())
    if missing:
        raise ValueError(f"Columns not found in the file: {', '.join(sorted(missing))}")

    df = raw.rename(columns=names)[list(COLUMNS.values())].copy()
    df["date"] = pd.to_datetime(df["date"], format="%B %d, %Y")
    for col in df.columns[1:]:
        df[col] = pd.to_numeric(df[col].astype(str).str.replace(",", "")).astype(float)
    df = df.sort_values("date").drop_duplicates("date").reset_index(drop=True)

    for col in CBP_COLS:
        df[f"raw_{col}"] = df[col]
        df.loc[df["date"] < CBP_VERIFIED_FROM, col] = np.nan
    return add_metrics(df)


def add_metrics(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["gap_days"] = df["date"].diff().dt.days
    df["net_flow"] = df["transfers"] - df["discharges"]
    df["transfer_eff"] = df["transfers"] / df["cbp"]
    df["discharge_eff"] = df["discharges"] / df["hhs"]

    total = lambda c: df[c].rolling(WINDOW).sum()  # noqa: E731
    df["transfer_eff_r"] = total("transfers") / total("cbp")
    df["discharge_eff_r"] = total("discharges") / total("hhs")
    df["throughput_r"] = total("discharges") / total("intake")
    df["hhs_balance_r"] = total("discharges") / total("transfers")
    df["net_flow_r"] = df["net_flow"].rolling(WINDOW).mean()
    # Census change per calendar day. Friday and Saturday are almost never
    # reported, so summing daily flows misses the children who leave then.
    df["backlog_r"] = df["hhs"].diff(WINDOW) / df["date"].diff(WINDOW).dt.days

    roll = df["discharge_eff"].rolling(STABILITY_WINDOW)
    df["stability_r"] = 100 / (1 + roll.std() / roll.mean())
    return df


def kpis(df: pd.DataFrame) -> dict:
    """Headline KPIs for a period. Ratios are sums over sums, not averages of
    daily ratios, so days with very few children do not dominate."""
    v = df.dropna(subset=CBP_COLS)
    ratio = lambda a, b: a / b if b else np.nan  # noqa: E731
    dei = ratio(df["discharges"].sum(), df["hhs"].sum())
    cv = df["discharge_eff"].std() / df["discharge_eff"].mean()
    days = (df["date"].iloc[-1] - df["date"].iloc[0]).days
    return {
        "reports": len(df),
        "verified_reports": len(v),
        "transfer_eff": ratio(v["transfers"].sum(), v["cbp"].sum()),
        "discharge_eff": dei,
        "throughput": ratio(v["discharges"].sum(), v["intake"].sum()),
        "hhs_balance": ratio(v["discharges"].sum(), v["transfers"].sum()),
        "backlog_rate": ratio(df["hhs"].iloc[-1] - df["hhs"].iloc[0], days),
        "reported_net_flow": v["net_flow"].mean(),
        "stability": 100 / (1 + cv),
        # Little's law: average stay = census / exits per day. An estimate only.
        "implied_stay": ratio(1, dei),
        "hhs_start": df["hhs"].iloc[0],
        "hhs_end": df["hhs"].iloc[-1],
    }


def by_period(df: pd.DataFrame, freq: str = "Q") -> pd.DataFrame:
    rows = {str(p): kpis(g) | {
        "avg_discharges": g["discharges"].mean(),
        "avg_transfers": g["transfers"].mean(),
        "avg_intake": g["intake"].mean(),
        "avg_hhs": g["hhs"].mean(),
    } for p, g in df.groupby(df["date"].dt.to_period(freq))}
    return pd.DataFrame(rows).T


def by_weekday(df: pd.DataFrame) -> pd.DataFrame:
    """Weekday comparison, each value relative to its own 7-report average so
    the three-year decline does not distort it."""
    d = df.assign(
        day=df["date"].dt.day_name(),
        transfer_index=df["transfer_eff"] / df["transfer_eff"].rolling(WINDOW, center=True).mean(),
        discharge_index=df["discharge_eff"] / df["discharge_eff"].rolling(WINDOW, center=True).mean(),
    )
    order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    out = d.groupby("day").agg(
        reports=("date", "size"),
        transfer_index=("transfer_index", "median"),
        discharge_index=("discharge_index", "median"),
    )
    return out.reindex([x for x in order if x in out.index])


def episodes(df: pd.DataFrame, mask: pd.Series, min_reports: int) -> pd.DataFrame:
    """Runs of consecutive reports where mask is true."""
    mask = mask.fillna(False).astype(bool)
    group = (mask != mask.shift()).cumsum()
    rows = []
    for _, g in df[mask].groupby(group[mask]):
        if len(g) >= min_reports:
            rows.append({
                "start": g["date"].iloc[0], "end": g["date"].iloc[-1], "reports": len(g),
                "hhs_start": g["hhs"].iloc[0], "hhs_end": g["hhs"].iloc[-1],
                "hhs_change": g["hhs"].iloc[-1] - g["hhs"].iloc[0],
                "avg_net_flow": g["net_flow"].mean(),
                "avg_discharge_eff": g["discharges"].sum() / g["hhs"].sum(),
            })
    cols = ["start", "end", "reports", "hhs_start", "hhs_end", "hhs_change",
            "avg_net_flow", "avg_discharge_eff"]
    return pd.DataFrame(rows, columns=cols)


def imbalance_periods(df, min_reports=10):
    """HHS care growing, on a rolling 7-report view, without a break."""
    return episodes(df, df["backlog_r"] > 0, min_reports)


def stagnation_periods(df, threshold=0.01, min_reports=10):
    """Discharge effectiveness stuck below the threshold."""
    return episodes(df, df["discharge_eff_r"] < threshold, min_reports)


def sudden_drops(df, drop=0.30, min_reports=3):
    """7-report discharge effectiveness well below the 28 reports before it."""
    base = df["discharge_eff"].shift(WINDOW).rolling(28).mean()
    return episodes(df, df["discharge_eff_r"] < (1 - drop) * base, min_reports)


def what_if(start: float, arrivals: float, rate: float, reports: int = 250) -> pd.Series:
    """HHS care if arrivals and discharge effectiveness stayed fixed.
    It moves towards arrivals / rate. A comparison tool, not a forecast."""
    care = [float(start)]
    for _ in range(reports):
        care.append(care[-1] + arrivals - rate * care[-1])
    return pd.Series(care, name="hhs")


# ---------- data quality ----------

def repeated_blocks(df: pd.DataFrame, min_len: int = 4) -> pd.DataFrame:
    """Runs of reports whose three CBP values exactly repeat another run."""
    keys = list(df[[f"raw_{c}" for c in CBP_COLS]].itertuples(index=False, name=None))
    n, rows = len(keys), []
    for i in range(n):
        for j in range(i + 1, n):
            if keys[i] != keys[j] or (i and keys[i - 1] == keys[j - 1]):
                continue
            size = 0
            while j + size < n and keys[i + size] == keys[j + size]:
                size += 1
            if size >= min_len:
                rows.append({"reports": size,
                             "block_start": df["date"][i], "block_end": df["date"][i + size - 1],
                             "repeats_start": df["date"][j], "repeats_end": df["date"][j + size - 1]})
    return pd.DataFrame(rows)


def reconciliation(df: pd.DataFrame) -> pd.DataFrame:
    """Day-to-day change in HHS care should be close to transfers in minus
    discharges out. Only consecutive calendar days are compared."""
    err = df["hhs"].diff() - (df["raw_transfers"] - df["discharges"])
    out = pd.DataFrame({"date": df["date"], "error": err})[df["gap_days"] == 1]
    out["verified"] = out["date"] >= CBP_VERIFIED_FROM
    return out
