"""Care Transition Efficiency & Placement Outcome Analytics - Streamlit dashboard."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import pipeline as p

st.set_page_config(page_title="Care Transition Analytics", page_icon=":material/route:", layout="wide")

INK, MUTED, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
st.html("""<style>
  h1 {font-size: 2rem !important}
  .block-container {padding-top: 3rem}
  [data-testid="stMetricLabel"] * {white-space: normal !important; overflow: visible !important}
  [data-testid="stMetricValue"] {font-size: 1.7rem}
</style>""")
# One fixed colour per measure, on every chart
C = {"transfers": "#257de0", "discharges": "#f47230", "intake": "#00b894", "hhs": "#6a4ce2"}
CRITICAL = "#dc3c3d"

# key: (label, formula, column, KPI key, is a percentage, which side of the threshold is bad)
METRICS = {
    "transfer": ("Transfer efficiency", "Transfers ÷ children in CBP custody", "transfer_eff_r", "transfer_eff", True, "low"),
    "discharge": ("Discharge effectiveness", "Discharges ÷ children in HHS care", "discharge_eff_r", "discharge_eff", True, "low"),
    "throughput": ("Pipeline throughput", "Discharges ÷ CBP intake", "throughput_r", "throughput", True, "low"),
    "backlog": ("Backlog accumulation", "Change in HHS care per calendar day", "backlog_r", "backlog_rate", False, "high"),
    "stability": ("Outcome stability", "100 ÷ (1 + variation in daily discharge rate)", "stability_r", "stability", False, "low"),
}


@st.cache_data
def get_data(file):
    return p.load_data(file) if file is not None else p.load_data()


def fmt(key, v):
    if pd.isna(v):
        return "No data"
    if key == "discharge":
        return f"{v:.2%}"
    if key == "backlog":
        return f"{v:+.1f}/day"
    return f"{v:.0%}" if METRICS[key][4] else f"{v:.0f}/100"


def style(fig, height=320, pct=None, title=None):
    fig.update_layout(
        height=height, margin=dict(l=8, r=16, t=44 if title else 16, b=8),
        paper_bgcolor="#ffffff", plot_bgcolor="#ffffff", hovermode="x unified",
        font=dict(family="system-ui, Segoe UI, sans-serif", color=INK, size=13),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, font_color=MUTED),
        title=dict(text=title, font_size=15, x=0, xanchor="left") if title else None,
    )
    fig.update_xaxes(showgrid=False, linecolor=AXIS, tickfont_color=MUTED)
    fig.update_yaxes(gridcolor=GRID, zerolinecolor=AXIS, tickfont_color=MUTED, tickformat=pct)
    return fig


def line(fig, d, col, name, color, hover):
    fig.add_scatter(x=d["date"], y=d[col], name=name, mode="lines",
                    line=dict(color=color, width=2), hovertemplate=hover)


def show(fig, key):
    st.plotly_chart(fig, width="stretch", key=key, config={"displayModeBar": False})


def shade(fig, table):
    for _, r in table.iterrows():
        fig.add_vrect(x0=r["start"], x1=r["end"], fillcolor=CRITICAL, opacity=0.10, line_width=0)


def episode_table(t):
    st.dataframe(
        t, hide_index=True, width="stretch",
        column_order=["start", "end", "reports", "hhs_start", "hhs_end", "hhs_change", "avg_discharge_eff"],
        column_config={
            "start": st.column_config.DateColumn("Start", format="D MMM YYYY"),
            "end": st.column_config.DateColumn("End", format="D MMM YYYY"),
            "reports": "Reports",
            "hhs_start": st.column_config.NumberColumn("HHS care at start", format="%,d"),
            "hhs_end": st.column_config.NumberColumn("HHS care at end", format="%,d"),
            "hhs_change": st.column_config.NumberColumn("Change", format="%+d"),
            "avg_discharge_eff": st.column_config.NumberColumn("Discharge effectiveness", format="percent"),
        })


# ---------- header and controls ----------
st.title("Care transition efficiency and placement outcomes")
st.caption("HHS Unaccompanied Alien Children Program: CBP custody → HHS care → discharge")

with st.sidebar:
    st.header("Alert thresholds")
    st.caption("Alerts compare the latest rolling value in the selected dates with these limits.")
    limits = {
        "transfer": st.slider("Transfer efficiency below (%)", 0, 100, 50) / 100,
        "discharge": st.slider("Discharge effectiveness below (%)", 0.0, 5.0, 1.0, 0.1) / 100,
        "throughput": st.slider("Pipeline throughput below (%)", 0, 300, 100, 10) / 100,
        "backlog": st.slider("Backlog growth above (children / day)", -20, 60, 5),
        "stability": st.slider("Outcome stability below", 0, 100, 70),
    }
    min_reports = st.slider("Shortest period to flag (reports)", 3, 30, 10)
    st.header("Data")
    upload = st.file_uploader("Use a newer HHS export (CSV)", type="csv")

try:
    data = get_data(upload)
except Exception as e:  # any bad upload should explain itself, not crash the page
    st.error(f"This file could not be read. {e}")
    st.stop()

first, last = data["date"].min().date(), data["date"].max().date()
verified = max(p.CBP_VERIFIED_FROM.date(), first)
PRESETS = {
    "Verified period": (verified, last),
    "All dates": (first, last),
    "Last 90 days": (max(first, last - pd.Timedelta(days=90)), last),
    "2024": (max(first, pd.Timestamp("2024-01-01").date()), min(last, pd.Timestamp("2024-12-31").date())),
    "2025": (max(first, pd.Timestamp("2025-01-01").date()), min(last, pd.Timestamp("2025-12-31").date())),
}
c1, c2 = st.columns([3, 2], vertical_alignment="bottom")
preset = c1.segmented_control("Period", list(PRESETS) + ["Custom"], default="Verified period", required=True)
if preset == "Custom":
    picked = c2.date_input("Dates", (verified, last), min_value=first, max_value=last)
    if len(picked) != 2:
        st.info("Choose an end date.")
        st.stop()
    start, end = picked
else:
    start, end = PRESETS[preset]

df = data[data["date"].between(pd.Timestamp(start), pd.Timestamp(end))].reset_index(drop=True)
if len(df) < 2:
    st.warning("Fewer than two reports in these dates. Choose a wider range.")
    st.stop()
k = p.kpis(df)
st.caption(f"{start:%d %b %Y} to {end:%d %b %Y} · {len(df)} reports")
if pd.Timestamp(start) < p.CBP_VERIFIED_FROM:
    st.info(f"CBP figures before {p.CBP_VERIFIED_FROM:%d %b %Y} repeat later data in the source file, so transfer and "
            "throughput metrics skip them. HHS care and discharges cover all dates. See the Data quality tab.",
            icon=":material/info:")

# ---------- KPI row and alerts ----------
for col, key in zip(st.columns(5), METRICS):
    label, formula, *_ = METRICS[key]
    col.metric(label, fmt(key, k[METRICS[key][3]]), help=formula, border=True, height="stretch")

alerts = []
for key, (label, _, column, _, _, bad) in METRICS.items():
    series = df[column].dropna()
    if series.empty:
        continue
    now = series.iloc[-1]
    if (now < limits[key]) if bad == "low" else (now > limits[key]):
        side = "below" if bad == "low" else "above"
        alerts.append(f"**{label}** is {fmt(key, now)}, {side} your limit of {fmt(key, limits[key])}")
if alerts:
    st.error("On the latest date selected:\n\n" + "\n".join(f"- {a}" for a in alerts), icon=":material/warning:")
else:
    st.success("All rolling metrics are within your limits on the latest date selected.", icon=":material/check_circle:")

tabs = st.tabs(["Pipeline flow", "Efficiency", "Bottlenecks", "Outcome trends", "What if", "Data quality"])

# ---------- pipeline flow ----------
with tabs[0]:
    v = df.dropna(subset=p.CBP_COLS)
    if v.empty:
        st.info("No verified CBP figures in these dates, so the flow between stages cannot be drawn.")
    else:
        st.subheader("Average children moving per reported day")
        a = v[["intake", "transfers", "discharges"]].mean()
        nodes = ["Apprehended", f"CBP custody<br>{v['cbp'].mean():,.0f} in care",
                 f"HHS care<br>{v['hhs'].mean():,.0f} in care", "Discharged"]
        fig = go.Figure(go.Sankey(
            arrangement="snap",
            node=dict(label=nodes, color=AXIS, pad=24, thickness=14, line_width=0,
                      hovertemplate="%{label}<extra></extra>"),
            link=dict(source=[0, 1, 2], target=[1, 2, 3], value=a.tolist(),
                      color=["rgba(0,184,148,.45)", "rgba(37,125,224,.45)", "rgba(244,114,48,.45)"],
                      hovertemplate="%{value:.1f} children per reported day<extra></extra>")))
        style(fig, 280)
        show(fig, "sankey")
        for col, (name, val) in zip(st.columns(3), [("Into CBP custody", a["intake"]),
                                                    ("CBP → HHS", a["transfers"]), ("Out of HHS", a["discharges"])]):
            col.metric(name, f"{val:,.1f} per day")
        st.caption("Transfers are higher than recorded apprehensions in most reports, so the intake column does not "
                   "cover every child entering HHS care. Read pipeline throughput as a trend, not as a share of children.")

    st.subheader("Children in HHS care")
    fig = go.Figure()
    line(fig, df, "hhs", "HHS care", C["hhs"], "%{y:,.0f}<extra></extra>")
    show(style(fig, pct=","), "census")

# ---------- efficiency ----------
with tabs[1]:
    chosen = st.pills("Metrics", list(METRICS), selection_mode="multi", default=["transfer", "discharge"],
                      format_func=lambda x: METRICS[x][0])
    if not chosen:
        st.info("Choose at least one metric.")
    for key in chosen:
        label, formula, column, _, is_pct, _ = METRICS[key]
        if df[column].notna().sum() == 0:
            st.info(f"{label}: no verified data in these dates.")
            continue
        fig = go.Figure()
        num = "%{y:.2%}" if is_pct else "%{y:.1f}"
        color = {"transfer": C["transfers"], "backlog": C["hhs"]}.get(key, C["discharges"])
        line(fig, df, column, label, color, num + "<extra></extra>")
        fig.add_hline(y=limits[key], line=dict(color=CRITICAL, width=1),
                      annotation=dict(text=f"Alert limit {fmt(key, limits[key])}", font_color=MUTED),
                      annotation_position="top left")
        show(style(fig, 280, ".0%" if is_pct and key != "discharge" else (".1%" if is_pct else None), label), f"m_{key}")
        window = p.STABILITY_WINDOW if key == "stability" else p.WINDOW
        st.caption(f"{formula}. Rolling {window} reports.")

    st.subheader("By quarter")
    q = p.by_period(df)
    st.dataframe(q, width="stretch",
                 column_order=["reports", "transfer_eff", "discharge_eff", "throughput", "backlog_rate", "stability", "implied_stay"],
                 column_config={
                     "_index": "Quarter", "reports": "Reports",
                     "transfer_eff": st.column_config.NumberColumn("Transfer efficiency", format="percent"),
                     "discharge_eff": st.column_config.NumberColumn("Discharge effectiveness", format="percent"),
                     "throughput": st.column_config.NumberColumn("Throughput", format="percent"),
                     "backlog_rate": st.column_config.NumberColumn("Backlog / day", format="%+.1f"),
                     "stability": st.column_config.NumberColumn("Stability", format="%.0f"),
                     "implied_stay": st.column_config.NumberColumn(
                         "Implied stay (days)", format="%.0f",
                         help="Children in care ÷ daily discharges. An estimate, not a measured stay."),
                 })

# ---------- bottlenecks ----------
with tabs[2]:
    st.subheader("Children entering and leaving HHS care")
    flow = df.assign(t=df["transfers"].rolling(p.WINDOW).mean(), x=df["discharges"].rolling(p.WINDOW).mean())
    fig = go.Figure()
    line(fig, flow, "t", "Transferred in", C["transfers"], "%{y:.1f}")
    line(fig, flow, "x", "Discharged", C["discharges"], "%{y:.1f}")
    show(style(fig), "flow")
    st.caption("Average per reported day, rolling 7 reports.")

    st.subheader("When the backlog grew")
    grow = p.imbalance_periods(df, min_reports)
    fig = go.Figure()
    line(fig, df, "hhs", "HHS care", C["hhs"], "%{y:,.0f}<extra></extra>")
    shade(fig, grow)
    show(style(fig, pct=","), "backlog")
    st.caption(f"Shaded: HHS care grew for at least {min_reports} reports in a row, on a rolling 7-report view.")
    if grow.empty:
        st.info("No sustained growth in these dates.")
    else:
        episode_table(grow)

    st.subheader("When discharges stagnated")
    stag = p.stagnation_periods(df, limits["discharge"], min_reports)
    if stag.empty:
        st.info(f"Discharge effectiveness never stayed below {limits['discharge']:.1%} for {min_reports} reports in a row.")
    else:
        st.caption(f"Discharge effectiveness below {limits['discharge']:.1%} for at least {min_reports} reports in a row.")
        episode_table(stag)

# ---------- outcomes ----------
with tabs[3]:
    st.subheader("Discharge effectiveness by month")
    m = p.by_period(df, "M")
    fig = go.Figure(go.Bar(x=pd.PeriodIndex(m.index, freq="M").to_timestamp(), y=m["discharge_eff"],
                           marker=dict(color=C["discharges"], cornerradius=4),
                           hovertemplate="%{x|%b %Y}: %{y:.2%}<extra></extra>"))
    style(fig, pct=".1%")
    fig.update_layout(hovermode="closest", bargap=0.25)
    show(fig, "monthly")

    left, right = st.columns(2)
    with left:
        st.subheader("Sunday compared with weekdays")
        w = p.by_weekday(df)
        w = w[w["reports"] >= 5]
        fig = go.Figure()
        for col, name, color in [("transfer_index", "Transfer efficiency", C["transfers"]),
                                 ("discharge_index", "Discharge effectiveness", C["discharges"])]:
            if w[col].notna().any():
                fig.add_bar(x=w.index, y=w[col] * 100, name=name, marker=dict(color=color, cornerradius=4),
                            hovertemplate="%{y:.0f}")
        fig.add_hline(y=100, line=dict(color=AXIS, width=1))
        style(fig)
        fig.update_layout(bargroupgap=0.08)
        show(fig, "weekday")
        st.caption("100 = that week's own average. Saturday is never reported and Friday almost never, so Sunday "
                   "is the only weekend day that can be compared.")
    with right:
        st.subheader("Outcome stability")
        fig = go.Figure()
        line(fig, df, "stability_r", "Stability", C["discharges"], "%{y:.0f}<extra></extra>")
        style(fig)
        fig.update_yaxes(range=[0, 100])
        show(fig, "stability")
        st.caption("100 means the same discharge rate every day. Rolling 30 reports.")

    st.subheader("Sudden drops in discharges")
    drops = p.sudden_drops(df)
    if drops.empty:
        st.info("No sudden drops in these dates.")
    else:
        st.caption("Discharge effectiveness at least 30% below the 28 reports before it, for 3 or more reports.")
        episode_table(drops)

# ---------- what if ----------
with tabs[4]:
    st.subheader("What if children were discharged faster?")
    latest = df.tail(30)
    now_rate = latest["discharges"].sum() / latest["hhs"].sum()
    now_in = latest["transfers"].mean()
    now_in = 0.0 if pd.isna(now_in) else float(now_in)
    a, b = st.columns(2)
    new_rate = a.slider("Discharge effectiveness (%)", 0.1, 5.0, 1.0, 0.1) / 100
    new_in = b.slider("Transfers into HHS per reported day", 0, 400, round(now_in))
    base = p.what_if(df["hhs"].iloc[-1], new_in, now_rate)
    plan = p.what_if(df["hhs"].iloc[-1], new_in, new_rate)
    fig = go.Figure()
    for s, name, color in [(base, f"Current rate, {now_rate:.2%}", AXIS), (plan, f"Your rate, {new_rate:.1%}", C["hhs"])]:
        fig.add_scatter(x=s.index, y=s, name=name, mode="lines", line=dict(color=color, width=2),
                        hovertemplate="%{y:,.0f}")
    style(fig, pct=",")
    fig.update_xaxes(title=dict(text="Reported days from the latest date selected", font_color=MUTED))
    fig.update_yaxes(rangemode="tozero")
    show(fig, "whatif")
    st.markdown(f"After 250 reported days, about **{plan.iloc[-1]:,.0f}** children would be in HHS care at your rate, "
                f"compared with **{base.iloc[-1]:,.0f}** at the current rate.")
    st.caption("The current rate is the average of the last 30 reports selected. This compares two steady scenarios. "
               "It is not a forecast: real arrivals change, and Friday and Saturday movements are not reported.")

# ---------- data quality ----------
with tabs[5]:
    st.subheader("Does the change in HHS care match the reported flows?")
    rec = p.reconciliation(data)
    fig = go.Figure()
    fig.add_scatter(x=rec["date"], y=rec["error"], mode="markers", marker=dict(color=C["transfers"], size=6, opacity=.6),
                    hovertemplate="%{x|%d %b %Y}: %{y:+.0f} children<extra></extra>")
    fig.add_vline(x=p.CBP_VERIFIED_FROM, line=dict(color=CRITICAL, width=1))
    fig.add_annotation(x=p.CBP_VERIFIED_FROM, y=1, yref="paper", text="CBP data verified from here", showarrow=False,
                       xanchor="left", xshift=6, font_color=MUTED)
    style(fig, pct=",")
    fig.update_layout(hovermode="closest")
    show(fig, "reconcile")
    med = rec.assign(e=rec["error"].abs()).groupby("verified")["e"].median()
    if False in med.index and True in med.index:
        st.markdown(f"HHS care should change each day by transfers in minus discharges out. The typical gap is "
                    f"**{med[False]:.0f} children** before {p.CBP_VERIFIED_FROM:%d %b %Y} and **{med[True]:.0f}** after.")
    st.subheader("Repeated blocks in the CBP columns")
    st.markdown("Intake, CBP custody and transfers in these blocks are identical, value for value, to another block.")
    st.dataframe(p.repeated_blocks(data), hide_index=True, width="stretch", column_config={
        "reports": "Reports",
        **{c: st.column_config.DateColumn(n, format="D MMM YYYY") for c, n in [
            ("block_start", "Block start"), ("block_end", "Block end"),
            ("repeats_start", "Same as, start"), ("repeats_end", "Same as, end")]}})
    with st.expander("Data for the selected dates"):
        st.dataframe(df[["date", "intake", "cbp", "transfers", "hhs", "discharges"]], hide_index=True, width="stretch")
        st.download_button("Download with metrics (CSV)", df.to_csv(index=False), "care_transition_metrics.csv", "text/csv")
