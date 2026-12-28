"""Builds the research paper and executive summary (Word) from the data.

Every number in the text is computed here, so rerun this after a data update
and check that the wording still fits the new figures.
"""
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

import pipeline as p

AUTHOR = "Gaurav Kumar Yadav"
TITLE = "Care Transition Efficiency & Placement Outcome Analytics"
OUT = Path(__file__).parent / "reports"
FIG = OUT / "figures"
BLUE, ORANGE, VIOLET, RED = "#257de0", "#f47230", "#6a4ce2", "#dc3c3d"
MUTED, GRID = "#666666", "#e7e7e7"

# ---------- numbers ----------
df = p.load_data()
ver = df[df["date"] >= p.CBP_VERIFIED_FROM].reset_index(drop=True)
kv, q = p.kpis(ver), p.by_period(df)
grow, stag, drops = p.imbalance_periods(df), p.stagnation_periods(df), p.sudden_drops(df)
wd, blocks = p.by_weekday(df), p.repeated_blocks(df)
err = p.reconciliation(df).assign(e=lambda x: x["error"].abs()).groupby("verified")["e"].median()
peak, low, end = df.loc[df["hhs"].idxmax()], df.loc[df["hhs"].idxmin()], df.iloc[-1]
big = grow.loc[grow["hhs_change"].idxmax()]
first_low = df.loc[df["discharge_eff_r"] < 0.01, "date"].iloc[0]
masked = int((df["date"] < p.CBP_VERIFIED_FROM).sum())
q4_24, q4_25, q1_25 = q.loc["2024Q4"], q.loc["2025Q4"], q.loc["2025Q1"]
step = ver["hhs"].diff()
on_report, on_gap = step[ver["gap_days"] == 1].sum(), step[ver["gap_days"] > 1].sum()
over = (ver["transfers"] > ver["intake"]).mean()

pct = lambda x, n=1: f"{x:.{n}%}"  # noqa: E731
num = lambda x: f"{x:,.0f}"  # noqa: E731
day = lambda d: f"{d.day} {d:%B %Y}"  # noqa: E731


# ---------- figures ----------
plt.rcParams.update({"font.family": "Segoe UI", "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#c2c2c2", "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID,
                     "axes.axisbelow": True, "xtick.color": MUTED, "ytick.color": MUTED, "legend.frameon": False})


def save(fig, name):
    ax = fig.axes[0]
    if name != "weekday":
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    FIG.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG / f"{name}.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def figures():
    comma = matplotlib.ticker.StrMethodFormatter("{x:,.0f}")

    fig, ax = plt.subplots(figsize=(6.5, 2.8))
    ax.plot(df["date"], df["hhs"], color=VIOLET, lw=1.6)
    for _, r in grow.iterrows():
        ax.axvspan(r["start"], r["end"], color=RED, alpha=.10, lw=0)
    ax.annotate(f"Peak {num(peak.hhs)}", (peak.date, peak.hhs), xytext=(8, 0), textcoords="offset points", color=MUTED)
    ax.annotate(f"Low {num(low.hhs)}", (low.date, low.hhs), xytext=(0, -14), textcoords="offset points", ha="center", color=MUTED)
    ax.set_ylim(0, 12500)
    ax.yaxis.set_major_formatter(comma)
    save(fig, "census")

    fig, ax = plt.subplots(figsize=(6.5, 2.6))
    ax.plot(df["date"], df["discharge_eff_r"] * 100, color=ORANGE, lw=1.6)
    ax.axhline(1, color=RED, lw=.8)
    ax.text(df["date"].iloc[0], 1.06, "1% alert limit", color=MUTED, va="bottom")
    ax.set_ylim(0)
    ax.yaxis.set_major_formatter("{x:.0f}%")
    save(fig, "discharge")

    fig, ax = plt.subplots(figsize=(6.5, 2.6))
    for c, name, color in [("transfers", "Transferred into HHS", BLUE), ("discharges", "Discharged from HHS", ORANGE)]:
        ax.plot(ver["date"], ver[c].rolling(p.WINDOW).mean(), color=color, lw=1.6, label=name)
    ax.legend(loc="upper right")
    ax.set_ylim(0)
    save(fig, "flows")

    w = wd[wd["reports"] >= 5]
    fig, ax = plt.subplots(figsize=(6.5, 2.6))
    for off, c, name, color in [(-.2, "transfer_index", "Transfer efficiency", BLUE), (.2, "discharge_index", "Discharge effectiveness", ORANGE)]:
        bars = ax.bar([i + off for i in range(len(w))], w[c] * 100, .37, color=color, label=name)
        ax.bar_label(bars, fmt="%.0f", color=MUTED, fontsize=9)
    ax.axhline(100, color="#c2c2c2", lw=.8)
    ax.set_xticks(range(len(w)), w.index)
    ax.set_ylim(0, 150)
    ax.legend(loc="upper left", ncols=2)
    save(fig, "weekday")

    r = p.reconciliation(df)
    fig, ax = plt.subplots(figsize=(6.5, 2.6))
    ax.scatter(r["date"], r["error"], s=9, color=BLUE, alpha=.6, lw=0)
    ax.axvline(p.CBP_VERIFIED_FROM, color=RED, lw=.8)
    ax.text(p.CBP_VERIFIED_FROM + pd.Timedelta(days=8), r["error"].max() * .92, "CBP data verified from here", color=MUTED)
    save(fig, "quality")


# ---------- Word helpers ----------
class Doc:
    def __init__(self, subtitle):
        d = self.d = Document()
        self.fig_no = self.tab_no = 0
        s = d.sections[0]
        s.page_width, s.page_height = Inches(8.27), Inches(11.69)
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Inches(0.9)
        for name, size, before, after in [("Normal", 11, 0, 7), ("Title", 21, 0, 4), ("Heading 1", 15, 16, 5), ("Heading 2", 12, 10, 3),
                                          ("List Bullet", 11, 0, 4), ("List Number", 11, 0, 5), ("Caption", 9.5, 2, 10)]:
            st = d.styles[name]
            st.font.name, st.font.size = "Calibri", Pt(size)
            fonts = st.element.get_or_add_rPr().get_or_add_rFonts()
            for a in list(fonts.attrib):
                if "Theme" in a:
                    del fonts.attrib[a]
            for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
                fonts.set(qn(a), "Calibri")
            st.paragraph_format.space_before, st.paragraph_format.space_after = Pt(before), Pt(after)
            if name in ("Title", "Heading 1", "Heading 2"):
                st.font.bold, st.font.color.rgb = True, RGBColor(0x0F, 0x4A, 0x96)
                st.paragraph_format.keep_with_next = True
        d.styles["Caption"].font.bold = False
        d.styles["Caption"].font.color.rgb = RGBColor(0x66, 0x66, 0x66)
        border = d.styles["Title"].element.pPr.find(qn("w:pBdr"))
        if border is not None:
            d.styles["Title"].element.pPr.remove(border)
        d.core_properties.author, d.core_properties.title = AUTHOR, f"{TITLE}: {subtitle}"
        d.add_paragraph(TITLE, "Title")
        run = d.add_paragraph().add_run(f"{subtitle}\n{AUTHOR} · Unified Mentor internship project · December 2026")
        run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
        f = s.footer.paragraphs[0]
        f.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for kind, text in [("begin", None), (None, "PAGE"), ("end", None)]:
            el = OxmlElement("w:fldChar" if kind else "w:instrText")
            if kind:
                el.set(qn("w:fldCharType"), kind)
            else:
                el.text = text
            f.add_run()._r.append(el)

    def h(self, text, level=1):
        self.d.add_heading(text, level)

    def t(self, text, style=None):
        """Paragraph; **double stars** make bold."""
        para = self.d.add_paragraph(style=style)
        for i, part in enumerate(text.split("**")):
            para.add_run(part).bold = bool(i % 2) or None

    def bullets(self, *items, numbered=False):
        for i in items:
            self.t(i, "List Number" if numbered else "List Bullet")

    def fig(self, name, caption, alt):
        self.fig_no += 1
        para = self.d.add_paragraph()
        para.paragraph_format.keep_with_next = True
        para.paragraph_format.space_after = Pt(2)
        pic = para.add_run().add_picture(str(FIG / f"{name}.png"), width=Inches(6.4))
        pic._inline.docPr.set("descr", alt)
        self.d.add_paragraph(f"Figure {self.fig_no}. {caption}", "Caption")

    def table(self, head, rows, widths, caption=None):
        if caption:
            self.tab_no += 1
            c = self.d.add_paragraph(f"Table {self.tab_no}. {caption}", "Caption")
            c.paragraph_format.keep_with_next = True
            c.paragraph_format.space_after = Pt(3)
        t = self.d.add_table(rows=0, cols=len(head), style="Table Grid")
        t.alignment, t.autofit = WD_TABLE_ALIGNMENT.CENTER, False
        for n, row in enumerate([head] + rows):
            line = t.add_row()
            props = line._tr.get_or_add_trPr()
            props.append(OxmlElement("w:cantSplit"))
            if n == 0:
                props.append(OxmlElement("w:tblHeader"))
            for i, (cell, val) in enumerate(zip(line.cells, row)):
                cell.width = Inches(widths[i])
                para = cell.paragraphs[0]
                para.paragraph_format.space_after = para.paragraph_format.space_before = Pt(2)
                para.paragraph_format.keep_with_next = n < len(rows)
                run = para.add_run(str(val))
                run.font.size = Pt(9.5)
                if n == 0:
                    run.bold = True
                    shade = OxmlElement("w:shd")
                    for k, v in (("val", "clear"), ("color", "auto"), ("fill", "E8F1FC")):
                        shade.set(qn(f"w:{k}"), v)
                    cell._tc.get_or_add_tcPr().append(shade)
                elif i and re.fullmatch(r"[+−-]?[\d,.]+%?|–", str(val)):
                    para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for col, w in zip(t.columns, widths):
            col.width = Inches(w)
        self.d.add_paragraph().paragraph_format.space_after = Pt(2)

    def save(self, name):
        self.d.save(OUT / name)
        print("Saved", OUT / name)


RECS = [
    f"Start with the children who have been in care the longest. In late 2025 only about {pct(q4_25.discharge_eff, 2)} of the children in care left on a reported day. Case files should show where each case is stuck, for example in finding a sponsor, vetting, paperwork or legal status.",
    f"Track discharge effectiveness every week and set an alert limit. With a 1% limit on the 7-report average, the slowdown would have been flagged on {day(first_low)}. The headcount alone hid it, because the number in care was still falling.",
    f"Plan extra capacity when care keeps growing, not when it is already full. HHS care grew by {num(big.hhs_change)} children between {day(big.start)} and {day(big.end)}. Ten growing reports in a row would have been an early signal.",
    f"Check why fewer children are discharged early in the week. Tuesday is at {wd.discharge_index['Tuesday']*100:.0f} and Sunday at {wd.discharge_index['Sunday']*100:.0f}, where 100 is the week's average. It may only be late reporting, so that should be ruled out first.",
    "Fix the published data. The real CBP figures for 2023 need to be restored, Fridays and Saturdays should be reported, and discharges should be split by reason so that sponsor placements can be counted.",
]


# ---------- research paper ----------
def paper():
    d = Doc("Research paper: exploratory analysis, insights and recommendations")
    d.h("Abstract")
    d.t(f"This paper studies how children move through the HHS Unaccompanied Alien Children (UAC) Program, from Customs and Border Protection (CBP) custody, to HHS care, to discharge. It uses {len(df)} daily reports from {day(df.date.iloc[0])} to {day(end.date)}. "
        f"The main finding is that the system became much smaller but also much slower. Children in HHS care fell from a peak of {num(peak.hhs)} to {num(end.hhs)}, while the share discharged per reported day fell from {pct(q.loc['2023Q1'].discharge_eff)} in early 2023 to {pct(q4_25.discharge_eff, 2)} in late 2025. "
        f"The implied length of stay rose from about {q.loc['2023Q1'].implied_stay:.0f} to about {q4_25.implied_stay:.0f} days. "
        f"The analysis also found that the CBP columns for {masked} of the {len(df)} reports are copies of later data. Those values are excluded from every result here.")

    d.h("1. Background and problem")
    d.t("The UAC Program is a pipeline with several stages. A child is apprehended and held by CBP, transferred to HHS for shelter, medical screening and case management, and then discharged, ideally to a vetted sponsor. Public reporting concentrates on how many children are in custody. It says little about how quickly they move.")
    d.t("The study asks four questions:")
    d.bullets("How efficiently are children transferred from CBP to HHS?", "Do discharges keep pace with arrivals?",
              "When and where do backlogs build up?", "Are placement outcomes improving or getting worse?")

    d.h("2. Data")
    d.table(["Column", "Meaning", "Role"], [
        ["Children apprehended and placed in CBP custody", "Daily intake", "Entry"],
        ["Children in CBP custody", "CBP care load on the day", "Stage 1"],
        ["Children transferred out of CBP custody", "Flow into HHS", "Stage 1 to 2"],
        ["Children in HHS care", "HHS care load on the day", "Stage 2"],
        ["Children discharged from HHS care", "Flow out of HHS", "Exit"]], [3.2, 2.1, 1.1], "Columns in the HHS dataset")
    d.t(f"The file has 1,170 rows, of which {len(df)} contain data. There are no missing values or duplicate dates in those rows. Three quality problems affect the analysis.")
    d.h("2.1 Copied CBP figures", 2)
    d.t(f"From {day(df.date.iloc[0])} to 30 January 2024, the three CBP columns repeat other parts of the file exactly. The longest block is {blocks.reports.max()} reports: the values for 8 February to 20 June 2023 appear again from 21 June to 31 October 2023, and again from 19 September 2024 to 27 January 2025.")
    d.t(f"A simple check shows which copy is genuine. From one day to the next, HHS care should change by transfers in minus discharges out. Before {day(p.CBP_VERIFIED_FROM)} the typical gap is {err[False]:.0f} children a day. From that date it is {err[True]:.0f}. The later figures are therefore treated as real, and the {masked} earlier CBP values are left out. HHS care and discharges are not copied and are used for the full period.")
    d.fig("quality", "Daily change in HHS care minus reported net flow. Values near zero mean the columns agree.", "Scatter plot of reconciliation error by date, wide before 31 January 2024 and close to zero after")
    d.h("2.2 Missing Fridays and Saturdays", 2)
    d.t(f"Only two Fridays and no Saturdays are reported. This matters because HHS care falls mostly across those gaps. In the verified period, care rose by {num(on_report)} across consecutive reported days and fell by {num(-on_gap)} across gaps. Adding up daily flows would wrongly suggest a growing backlog, so backlog is measured here from the HHS care count itself.")
    d.h("2.3 Intake does not cover every entry", 2)
    d.t(f"Transfers are higher than intake in {over:.0%} of verified reports, and higher in total ({num(ver.transfers.sum())} against {num(ver.intake.sum())}). The source marks the intake column with an asterisk, but the file does not include the note. Pipeline throughput is therefore useful as a trend, not as a share of children.")

    d.h("3. Method")
    d.t("The system is modelled as a flow: CBP custody, then HHS care, then discharge. Five indicators follow from the project brief.")
    d.table(["Indicator", "Calculation", "Reads as"], [
        ["Transfer efficiency ratio", "Transfers ÷ children in CBP custody", "Speed from CBP to HHS"],
        ["Discharge effectiveness index", "Discharges ÷ children in HHS care", "Share leaving care per reported day"],
        ["Pipeline throughput", "Discharges ÷ CBP intake", "Exits for each recorded entry"],
        ["Backlog accumulation rate", "Change in HHS care ÷ calendar days", "Above zero, the backlog is growing"],
        ["Outcome stability score", "100 ÷ (1 + coefficient of variation of daily discharge effectiveness)", "100 means the same rate every day"]], [1.9, 2.6, 1.9], "Key performance indicators")
    d.bullets("Ratios for a period are total over total, so days with very few children do not dominate.",
              "Trend lines use a rolling window of 7 reports, and stability uses 30.",
              "**Sustained growth:** HHS care higher than 7 reports earlier, for at least 10 reports in a row.",
              "**Stagnation:** discharge effectiveness below 1% for at least 10 reports in a row.",
              "**Sudden drop:** discharge effectiveness at least 30% below the 28 reports before it, for 3 or more reports.",
              "**Implied stay:** children in care divided by daily discharges (Little's law). It is an estimate that assumes a steady system, not a measured stay.")

    d.h("4. Results")
    d.h("4.1 Overview by quarter", 2)
    f = lambda v, fn: "–" if pd.isna(v) else fn(v)  # noqa: E731
    d.table(["Quarter", "Avg. HHS care", "Transfer efficiency", "Discharge effectiveness", "Throughput", "Backlog per day", "Stability", "Implied stay (days)"],
            [[f"Q{i[-1]} {i[:4]}", num(r.avg_hhs), f(r.transfer_eff, lambda v: pct(v, 0)), pct(r.discharge_eff, 2), f(r.throughput, lambda v: pct(v, 0)),
              f"{r.backlog_rate:+.1f}".replace("-", "−"), f"{r.stability:.0f}", f"{r.implied_stay:.0f}"] for i, r in q.iterrows()],
            [.75, .7, .8, 1.05, .95, .75, .7, .8], "Indicators by quarter. CBP measures start on 31 January 2024.")

    d.h("4.2 Transfers from CBP to HHS", 2)
    d.t(f"Through 2024, transfer efficiency was steady at 73% to 77%. It then fell to {pct(q.loc['2025Q2'].transfer_eff, 0)} in the second quarter of 2025 and {pct(q4_25.transfer_eff, 0)} in the fourth. Volumes fell too, from {q4_24.avg_transfers:.0f} transfers per reported day in late 2024 to {q4_25.avg_transfers:.0f} a year later. So CBP held far fewer children in late 2025, but moved a smaller share of them each day.")
    d.h("4.3 Discharges and arrivals", 2)
    d.t(f"Discharges broadly followed transfers during 2024. In the first quarter of 2025 arrivals collapsed first, and discharges stayed higher for several weeks, so HHS care fell by {abs(q1_25.backlog_rate):.0f} children a day. By late March both flows were close to ten a day and the decline stopped.")
    d.fig("flows", "Average children entering and leaving HHS care per reported day (rolling 7 reports).", "Line chart of transfers and discharges from 2024 to 2025; both fall sharply in early 2025")
    d.h("4.4 Backlogs", 2)
    d.t(f"HHS care grew without a break {len(grow)} times. The largest by far was summer 2023: from {day(big.start)} to {day(big.end)}, care rose from {num(big.hhs_start)} to {num(big.hhs_end)}. Discharge effectiveness stayed near {pct(big.avg_discharge_eff)} during that time, so the rise reflects more children arriving rather than slower discharge.")
    d.t(f"The growth periods of 2025 are different. They add only 180 to 290 children each, but they happen while discharge effectiveness is around half a percent or lower. In 2023 the pressure came from volume. In 2025 it comes from slow exits.")
    d.fig("census", "Children in HHS care. Shaded periods show sustained growth.", "Line chart of children in HHS care from 2023 to 2025 with growth periods shaded")
    top = grow.sort_values("hhs_change", ascending=False).head(6).sort_values("start")
    d.table(["Start", "End", "Reports", "Care at start", "Care at end", "Change", "Discharge effectiveness"],
            [[f"{r.start.day} {r.start:%b %Y}", f"{r.end.day} {r.end:%b %Y}", r.reports, num(r.hhs_start), num(r.hhs_end), f"{r.hhs_change:+,.0f}", pct(r.avg_discharge_eff, 2)] for r in top.itertuples()],
            [1, 1, .7, .95, .95, .75, 1.1], "The six largest periods of sustained growth")
    d.h("4.5 Discharge outcomes over time", 2)
    d.t(f"Discharge effectiveness drifted down slowly for two years, from {pct(q.loc['2023Q1'].discharge_eff)} to {pct(q4_24.discharge_eff)}. Then it fell sharply. The 7-report average first went below 1% on {day(first_low)}. The sudden-drop test marks {day(drops.start.iloc[0])} to {day(drops.end.iloc[0])} as the main break.")
    d.t(f"It has not recovered. Two long stagnation periods, {stag.reports.iloc[0]} and {stag.reports.iloc[1]} reports long, cover nearly all the time from {day(stag.start.iloc[0])} to the end of the data, with only a brief rise just above 1% in July 2025.")
    d.fig("discharge", "Discharge effectiveness, rolling 7 reports.", "Line chart of discharge effectiveness, near 3 percent until early 2025 and near half a percent afterwards")
    d.h("4.6 Day of the week", 2)
    d.t(f"Sunday is the only weekend day that can be compared. Over the full period it is not slower than weekdays. Its discharge effectiveness runs at {wd.discharge_index['Sunday']*100:.0f} and Thursday's at {wd.discharge_index['Thursday']*100:.0f}, against {wd.discharge_index['Tuesday']*100:.0f} on Tuesday, where 100 is the average of the surrounding week. Transfers vary much less. The pattern may partly reflect when discharges are recorded.")
    d.fig("weekday", "Efficiency by day, where 100 is the average of the surrounding 7 reports (median across weeks).", "Bar chart of transfer and discharge efficiency by weekday")
    d.h("4.7 Stability", 2)
    d.t(f"The stability score stayed between 79 and 84 in every quarter up to the end of 2024. It dropped to {q1_25.stability:.0f} in the first quarter of 2025, when the discharge rate changed level, and has since been around 70. Some of the later variation comes from small numbers: with about ten discharges a day, a change of three or four children is large in relative terms.")

    d.h("4.8 What a faster discharge rate would mean", 2)
    d.t(f"If arrivals and the discharge rate both stay fixed, the number of children in care settles at arrivals divided by the rate. In late 2025 about {q4_25.avg_transfers:.0f} children arrived per reported day.")
    d.table(["Discharge effectiveness", "Care level it settles at"], [
        [f"{pct(q4_25.discharge_eff, 2)} (late 2025)", num(q4_25.avg_transfers / q4_25.discharge_eff)],
        ["1.00% (alert limit)", num(q4_25.avg_transfers / .01)],
        [f"{pct(q4_24.discharge_eff, 2)} (late 2024)", num(q4_25.avg_transfers / q4_24.discharge_eff)]], [2.8, 2.2],
        f"Children in HHS care with {q4_25.avg_transfers:.1f} arrivals per reported day")
    d.t("This is a comparison, not a forecast. It shows that with so few arrivals, the discharge rate now decides how many children stay in care. The What if tab in the dashboard lets the reader try other values.")

    d.h("5. Discussion")
    d.t("Anyone looking only at the number of children in care would call 2025 a success, since it fell by more than half. The flow data is less comforting: the children who are still in care leave at a much lower rate than before.")
    d.t("The dataset cannot say why. Possible explanations include stricter sponsor checks, a change in which children remain in care, fewer available sponsors, or changes in how cases are recorded. Telling these apart needs case-level data and the dates of policy changes.")

    d.h("6. Recommendations")
    d.bullets(*RECS, numbered=True)

    d.h("7. Limitations")
    d.bullets(f"CBP measures cover {len(ver)} reports from {day(p.CBP_VERIFIED_FROM)}. Nothing is claimed about CBP efficiency before then.",
              "The project brief describes discharges as successful sponsor placements. The file gives no reason for discharge, so transfers to other custody, departures and children turning 18 may be included.",
              "Daily totals do not follow individual children. Length of stay is implied, not observed.",
              "Discharges on Fridays and Saturdays are unknown. If they differ from other days, the daily rates and implied stays would change.",
              "The thresholds (1%, 30%, 10 reports) are analytical choices. The 1% limit and the 10-report minimum can be changed in the dashboard.")

    d.h("8. Conclusion")
    d.t(f"Headcount and flow tell two different stories in this dataset. By the end of 2025 the program held about a fifth of its peak number of children, but discharged them at roughly one eighth of the early-2023 rate. The most useful next step is to learn, case by case, what is holding up the children still in care, and to repair the public data so that progress can be measured.")
    d.h("Source")
    d.t("U.S. Department of Health and Human Services, HHS Unaccompanied Alien Children Program dataset, as supplied with the Unified Mentor project brief. All calculations are in pipeline.py, and the dashboard is in app.py.")
    d.save("Research_Paper.docx")


# ---------- executive summary ----------
def summary():
    d = Doc("Executive summary for government stakeholders")
    d.t(f"By December 2025 far fewer children were in the UAC care system than two years earlier, but those still there were leaving much more slowly. Children in HHS care fell from {num(peak.hhs)} in December 2023 to {num(end.hhs)} on {day(end.date)}. The share discharged per reported day fell from {pct(q.loc['2023Q1'].discharge_eff)} in early 2023 to {pct(q4_25.discharge_eff, 2)} in late 2025.")
    row = lambda name, fn: [name] + [fn(r) for r in (q4_24, q4_25)]  # noqa: E731
    d.table(["Measure", "Oct–Dec 2024", "Oct–Dec 2025"], [
        row("Average children in HHS care", lambda r: num(r.avg_hhs)),
        row("Transfer efficiency (transfers ÷ CBP custody)", lambda r: pct(r.transfer_eff, 0)),
        row("Discharge effectiveness (discharges ÷ HHS care)", lambda r: pct(r.discharge_eff, 2)),
        row("Discharges per reported day", lambda r: f"{r.avg_discharges:.0f}"),
        row("Change in HHS care per calendar day", lambda r: f"{r.backlog_rate:+.1f}"),
        row("Outcome stability (out of 100)", lambda r: f"{r.stability:.0f}"),
        row("Implied stay in days (estimate)", lambda r: f"{r.implied_stay:.0f}")], [3.6, 1.4, 1.4])
    d.h("What the data shows")
    d.bullets(f"Discharges are the main bottleneck. The rate broke in February and March 2025 and has stayed below 1% almost continuously since {day(stag.start.iloc[0])}.",
              f"Transfers from CBP slowed as well. The share moved per day fell from {pct(q4_24.transfer_eff, 0)} to {pct(q4_25.transfer_eff, 0)}, although far fewer children are involved.",
              f"The number in care is growing again. HHS care rose from {num(low.hhs)} on {day(low.date)} to {num(end.hhs)} on {day(end.date)}, even with low arrivals.")
    d.fig("discharge", "Share of children in HHS care discharged per reported day (rolling 7 reports).", "Line chart of discharge effectiveness, near 3 percent until early 2025 and near half a percent afterwards")
    d.h("What we recommend")
    d.bullets(*RECS, numbered=True)
    d.h("What to keep in mind")
    d.bullets(f"CBP figures before {day(p.CBP_VERIFIED_FROM)} are copies of later data in the source file and were excluded.",
              "The data does not explain why discharges slowed, and it does not separate sponsor placements from other discharges.",
              "Fridays and Saturdays are almost never reported. Length of stay is an estimate from totals, not a measured figure.")
    d.save("Executive_Summary.docx")


if __name__ == "__main__":
    figures()
    paper()
    summary()
