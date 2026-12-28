# Care Transition Efficiency & Placement Outcome Analytics

Internship project for Unified Mentor. It measures how efficiently children move
through the HHS Unaccompanied Alien Children Program: CBP custody → HHS care → discharge.

**Live dashboard:** https://gaurav-care-transition.streamlit.app

## Run the dashboard

Windows: double-click `run.bat`. The first run installs the libraries.

Any system (Python 3.12 or newer):

    pip install -r requirements.txt
    streamlit run app.py

## Deliverables

| Brief asks for | File |
|---|---|
| Research paper | `reports/Research_Paper.docx` and `.pdf` |
| Streamlit dashboard | `app.py` |
| Executive summary | `reports/Executive_Summary.docx` and `.pdf` |

## Code

- `pipeline.py`: cleaning, KPIs, backlog, stagnation and drop detection, and the what-if calculation
- `build_reports.py`: rebuilds the two Word reports and their charts
- `tests/`: run with `pytest` after `pip install -r requirements-dev.txt`

## Data notes

- CBP columns before 31 January 2024 are exact copies of later blocks in the file, so
  the KPIs skip them. The dashboard's Data quality tab shows the evidence.
- Fridays and Saturdays are almost never reported, so backlog is measured from the
  HHS care count, not by adding daily flows.
- Discharges are not split by reason, so they are not all confirmed sponsor placements.
