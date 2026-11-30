from textwrap import dedent

import duckdb
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from build_duckdb import DB_PATH, SNAPSHOT_DATE, build

st.set_page_config(page_title="Diabetes Dashboard", page_icon="🩺", layout="wide")

SNAPSHOT = pd.Timestamp(SNAPSHOT_DATE)

BLUE = "#2a78d6"
ORANGE = "#eb6834"
GOOD = "#0ca30c"
WARN = "#fab219"
SERIOUS = "#ec835a"
CRIT = "#d03b3b"
GREY = "#8a8a85"
INK = "#0b0b0b"
INK2 = "#52514e"
GRID = "#e4e3df"

PHASES = ["Before diagnosis", "Diagnosed, not yet on medication", "On diabetes medication"]
CONTROL_ORDER = [
    "At goal (under 7.0%)",
    "Above goal (7.0 to 7.9%)",
    "Elevated (8.0 to 8.9%)",
    "High (9.0% or more)",
    "No HbA1c on record",
]
CONTROL_COLORS = {
    CONTROL_ORDER[0]: GOOD,
    CONTROL_ORDER[1]: WARN,
    CONTROL_ORDER[2]: SERIOUS,
    CONTROL_ORDER[3]: CRIT,
    CONTROL_ORDER[4]: GREY,
}
COMPLICATIONS = {
    "has_neuropathy": "Neuropathy",
    "has_kidney_disease": "Kidney disease",
    "has_retinopathy": "Retinopathy",
    "has_heart_disease": "Heart disease",
}
RISK_FACTORS = {
    "has_high_blood_pressure": "High blood pressure",
    "has_lipid_disorder": "Lipid disorder",
    "has_obesity": "Obesity",
    "has_metabolic_syndrome": "Metabolic syndrome",
}


@st.cache_resource(show_spinner="Building the DuckDB database from the standardized files...")
def get_connection():
    if not DB_PATH.exists():
        build(DB_PATH)
    return duckdb.connect(str(DB_PATH), read_only=True)


@st.cache_data(show_spinner=False)
def load_tables():
    cursor = get_connection().cursor()
    fetch = lambda sql: cursor.execute(sql).df()
    return {
        "summary": fetch("select * from patient_summary"),
        "hba1c": fetch("select * from hba1c_enriched order by measured_at"),
        "glucose": fetch(
            "select patient_id, measured_at, value from measurements "
            "where measurement = 'Glucose' order by measured_at"
        ),
        "events": fetch("select * from condition_events order by onset_at"),
        "meds": fetch(
            "select patient_id, medication_text, med_class, is_diabetes_med, status, authored_at "
            "from medication_requests"
        ),
        "treatment": fetch("select * from treatment_response"),
        "pairs": fetch(
            "select a.value as hba1c, b.value as glucose "
            "from measurements a join measurements b "
            "on a.patient_id = b.patient_id and a.measured_at = b.measured_at "
            "and a.measurement = 'HbA1c' and b.measurement = 'Glucose'"
        ),
    }


def fmt_date(value):
    if pd.isna(value):
        return "unknown"
    return f"{value:%b} {value.day}, {value.year}"


def base_layout(fig, height=360, title=None):
    fig.update_layout(
        template="plotly_white",
        height=height,
        title=dict(text=title, font=dict(size=15, color=INK), x=0, y=0.97, yanchor="top") if title else None,
        margin=dict(l=10, r=10, t=85 if title else 30, b=10),
        font=dict(color=INK2, size=12),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0),
        hoverlabel=dict(bgcolor="white", font_size=12),
    )
    fig.update_xaxes(showgrid=False, linecolor=GRID, ticks="outside", tickcolor=GRID)
    fig.update_yaxes(gridcolor=GRID, zeroline=False)
    return fig


def show(fig):
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})


def vline(fig, x, label, color=GREY, dash="dot", row=0):
    fig.add_shape(type="line", x0=x, x1=x, y0=0, y1=1, xref="x", yref="paper",
                  line=dict(color=color, width=1.5, dash=dash))
    fig.add_annotation(x=x, y=1, yref="paper", text=label, showarrow=False,
                       xanchor="left", yanchor="top", yshift=-14 * row,
                       font=dict(size=11, color=INK2), bgcolor="rgba(255,255,255,0.7)")


# ----------------------------------------------------------------------------
# Patient view
# ----------------------------------------------------------------------------

def window_start(choice, dx_at):
    if choice == "Last 2 years":
        return SNAPSHOT - pd.DateOffset(years=2)
    if choice == "Last 5 years":
        return SNAPSHOT - pd.DateOffset(years=5)
    if choice == "Last 10 years":
        return SNAPSHOT - pd.DateOffset(years=10)
    if choice == "Since diagnosis" and pd.notna(dx_at):
        return dx_at
    return pd.Timestamp("1900-01-01")


def hba1c_chart(h, patient_events, start):
    visible = h[h["measured_at"] >= start]
    fig = go.Figure()
    if visible.empty:
        return None

    low = min(3.5, visible["value"].min() - 0.3)
    high = max(9.5, visible["value"].max() + 0.4)

    for y0, y1, color, opacity in [(low, 4, GREY, 0.14), (4, 7, GOOD, 0.10),
                                   (7, 8, WARN, 0.16), (8, high, CRIT, 0.10)]:
        if y1 > y0:
            fig.add_hrect(y0=y0, y1=y1, fillcolor=color, opacity=opacity, line_width=0, layer="below")

    for y, text in [((low + 4) / 2, "Below 4%: unusual"), (5.5, "Goal: under 7%"),
                    (7.5, "Above goal"), ((8 + high) / 2, "Elevated")]:
        if low <= y <= high:
            fig.add_annotation(x=0.995, xref="paper", y=y, text=text, showarrow=False,
                               xanchor="right", font=dict(size=11, color=INK2))

    usual = visible[~visible["below_physiologic"]]
    unusual = visible[visible["below_physiologic"]]

    fig.add_trace(go.Scatter(
        x=visible["measured_at"], y=visible["value"], mode="lines",
        line=dict(color=BLUE, width=2), hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(
        x=usual["measured_at"], y=usual["value"], mode="markers", name="HbA1c result",
        marker=dict(color=BLUE, size=8, line=dict(color="white", width=2)),
        hovertemplate="%{x|%b %d, %Y}<br>HbA1c %{y:.1f}%<extra></extra>"))
    if not unusual.empty:
        fig.add_trace(go.Scatter(
            x=unusual["measured_at"], y=unusual["value"], mode="markers",
            name="Below 4% (unusually low)",
            marker=dict(color="white", size=8, line=dict(color=GREY, width=2)),
            hovertemplate="%{x|%b %d, %Y}<br>HbA1c %{y:.1f}% (unusually low)<extra></extra>"))

    row = 0
    for _, event in patient_events.iterrows():
        if event["date"] >= start:
            vline(fig, event["date"], event["label"], row=row)
            row += 1

    fig.update_yaxes(range=[low, high], title="HbA1c (%)")
    fig.update_xaxes(range=[max(start, visible["measured_at"].min() - pd.Timedelta(days=30)),
                            max(visible["measured_at"].max(), SNAPSHOT) + pd.Timedelta(days=30)])
    return base_layout(fig, height=400)


def glucose_chart(g, start):
    visible = g[g["measured_at"] >= start]
    if visible.empty:
        return None
    low = min(55, visible["value"].min() - 5)
    high = max(210, visible["value"].max() + 10)

    fig = go.Figure()
    fig.add_hrect(y0=70, y1=180, fillcolor=GOOD, opacity=0.10, line_width=0, layer="below")
    fig.add_annotation(x=0.995, xref="paper", y=125, text="Reference range: 70 to 180", showarrow=False,
                       xanchor="right", font=dict(size=11, color=INK2))
    fig.add_trace(go.Scatter(
        x=visible["measured_at"], y=visible["value"], mode="lines",
        line=dict(color=ORANGE, width=2), hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(
        x=visible["measured_at"], y=visible["value"], mode="markers", name="Glucose reading",
        marker=dict(color=ORANGE, size=8, line=dict(color="white", width=2)),
        hovertemplate="%{x|%b %d, %Y}<br>Glucose %{y:.0f} mg/dL<extra></extra>"))
    fig.update_yaxes(range=[low, high], title="Glucose (mg/dL)")
    fig.update_xaxes(range=[max(start, visible["measured_at"].min() - pd.Timedelta(days=30)),
                            max(visible["measured_at"].max(), SNAPSHOT) + pd.Timedelta(days=30)])
    return base_layout(fig, height=320)


def timeline_chart(timeline):
    lanes = ["Diabetes and medicines", "Complications", "Related conditions"]
    colors = {lanes[0]: BLUE, lanes[1]: CRIT, lanes[2]: GREY}
    fig = go.Figure()
    for lane in lanes:
        part = timeline[timeline["lane"] == lane]
        if part.empty:
            continue
        fig.add_trace(go.Scatter(
            x=part["date"], y=part["lane"], mode="markers", name=lane,
            marker=dict(color=colors[lane], size=12, symbol="diamond", line=dict(color="white", width=2)),
            text=part["label"],
            hovertemplate="%{x|%b %d, %Y}<br>%{text}<extra></extra>"))
    fig.update_yaxes(categoryorder="array", categoryarray=lanes[::-1], gridcolor=GRID)
    return base_layout(fig, height=260)


def hba1c_explanation(row, h):
    if h.empty:
        return ["No HbA1c results are on record for this patient."]
    last = h.iloc[-1]
    value = last["value"]
    when = fmt_date(last["measured_at"])
    lines = [
    "**What this test shows.** "
    "[HbA1c](?view=about-diabetes) measures your "
    "average blood sugar over the past 2 to 3 months. "
    "An HbA1c below 7% is a common goal for many "
    "nonpregnant adults with diabetes. "
    "Your personal goal may be different.",

    "Sources: "
    "[NIDDK](https://www.niddk.nih.gov/health-information/diagnostic-tests/a1c-test) "
    "| [ADA Standards of Care 2026](https://doi.org/10.2337/dc26-s006)"
]
    if value < 4:
        lines.append(
            f"**Your latest result** was {value:.1f}% on {when}. "
            "**Unusually low.** This value may reflect limitations "
            "of the synthetic dataset rather than actual blood "
            "sugar control (see Data quality)."
        )

    elif value < 7:
        lines.append(
            f"**Your latest result** was {value:.1f}% on {when}. "
            "**Within common target.** This result meets the "
            "recommended HbA1c goal of below 7% for many "
            "nonpregnant adults with diabetes. Individual goals "
            "may vary."
        )

    elif value < 8:
        lines.append(
            f"**Your latest result** was {value:.1f}% on {when}. "
            "**Above common target.** This result is at or above "
            "the recommended HbA1c goal of 7%. However, a higher "
            "target may be appropriate depending on your "
            "individual health circumstances."
        )

    elif value < 9:
        lines.append(
            f"**Your latest result** was {value:.1f}% on {when}. "
            "**High.** This result is above the common HbA1c "
            "target for adults with diabetes. Discuss your blood "
            "sugar management and individual goals with "
            "your care team."
        )

    else:
        lines.append(
            f"**Your latest result** was {value:.1f}% on {when}. "
            "**Very high.** This result indicates elevated "
            "average blood sugar levels over the past few months. "
            "Discuss your diabetes management plan with "
            "your care team."
        )
    earlier = h[h["measured_at"] <= last["measured_at"] - pd.Timedelta(days=330)]
    if not earlier.empty:
        prior = earlier.iloc[-1]
        change = value - prior["value"]
        if abs(change) < 0.2:
            lines.append(f"**Compared with an earlier result.** About the same as {prior['value']:.1f}% on {fmt_date(prior['measured_at'])}.")
        else:
            direction = "higher" if change > 0 else "lower"
            lines.append(
                f"**Compared with an earlier result.** {abs(change):.1f} points {direction} than "
                f"{prior['value']:.1f}% on {fmt_date(prior['measured_at'])}."
            )
    trend = row["hba1c_trend"]
    if trend == "Not enough results":
        lines.append("**Trend.** There are too few results in the last 3 years to describe a trend.")
    else:
        lines.append(f"**Trend.** Over the last 3 years your results have been {trend.lower()}.")
    return lines


def glucose_explanation(row, g):
    lines = [
        "**What this test shows.** A glucose reading measures "
        "the amount of sugar in your blood at the time of testing. "
        "Blood sugar levels can change with meals, physical "
        "activity, and medication. Both individual readings "
        "and long-term patterns provide important information "
        "about diabetes management.",

        "**Understanding your results.** This dashboard uses "
        "70 to 180 mg/dL as a reference range, based on common "
        "continuous glucose monitoring targets. "
        "Individual glucose goals may vary depending on meal "
        "timing and personal health circumstances.",

        "- **Low:** Below 70 mg/dL. Low blood sugar "
        "(hypoglycemia) may require immediate attention.\n"
        "- **Within reference range:** 70 to 180 mg/dL.\n"
        "- **High:** Above 180 mg/dL. This is above the "
        "dashboard's reference range."
    ]

    if row["n_glucose_12m"] == 0:
        lines.append(
            "**Last 12 months.** No glucose readings "
            "are recorded during this period."
        )
    else:
        lines.append(
            f"**Last 12 months.** "
            f"{row['pct_glucose_in_range_12m']:.0f}% of "
            f"{int(row['n_glucose_12m'])} recorded glucose "
            "readings were within the reference range "
            f"(average {row['mean_glucose_12m']:.0f} mg/dL), "
            f"and {row['pct_glucose_low_12m']:.0f}% "
            "were low (below 70 mg/dL)."
        )

    lines.append(
        "The percentage of recorded readings within range "
        "is not equivalent to continuous glucose monitoring "
        "time in range."
    )

    lines.append(
        "Source: [ADA Standards of Care in Diabetes 2026]"
        "(https://doi.org/10.2337/dc26-s006)."
    )

    return lines


def care_checklist(row):
    items = []
    months = row["months_since_hba1c"]
    if pd.isna(months):
        items.append((
            "warn",
            "No HbA1c test is recorded in your health record."
        ))

    elif months <= 6:
        items.append((
            "ok",
            f"HbA1c was checked {months:.0f} months ago. "
            "Testing at least twice a year is generally recommended, "
            "with more frequent testing when treatment changes "
            "or blood sugar goals are not met."
        ))

    else:
        items.append((
            "warn",
            f"Your last HbA1c test was {months:.0f} months ago. "
            "Discuss whether another test is due with your care team."
        ))

    if pd.notna(row["latest_hba1c"]):
        if row["latest_hba1c"] < 4:
            items.append((
                "info",
                "Latest HbA1c is unusually low and may reflect "
                "limitations of the synthetic dataset "
                "(see Data quality)."
            ))

        elif row["latest_hba1c"] < 7:
            items.append((
                "ok",
                "Latest HbA1c is within the common treatment "
                "target of below 7%. Individual goals may vary."
            ))

        else:
            items.append((
                "warn",
                f"Latest HbA1c ({row['latest_hba1c']:.1f}%) "
                "is at or above the common treatment target of 7%. "
                "Discuss your individual goal with your care team."
            ))

    if row["n_glucose_12m"] > 0:
        items.append((
            "info",
            f"{row['pct_glucose_in_range_12m']:.0f}% of recorded "
            "glucose readings in the last year were within "
            "the 70–180 mg/dL reference range."
        ))

        if row["pct_glucose_low_12m"] > 0:
            items.append((
                "warn",
                "Low blood sugar readings (below 70 mg/dL) "
                "were recorded. Discuss these results "
                "with your care team."
            ))
    else:
        items.append((
            "info",
            "No glucose readings were recorded "
            "in the last 12 months."
        ))

    if 40 <= row["age"] <= 75:
        if row["on_statin"]:
            items.append((
                "ok",
                "A cholesterol-lowering statin is listed among "
                "your active medications. Statins are generally "
                "recommended for adults aged 40 to 75 with "
                "diabetes to reduce cardiovascular risk."
            ))
        else:
            items.append((
                "info",
                "No active statin is recorded in your medication "
                "list. Statins are generally recommended for "
                "adults aged 40 to 75 with diabetes. Discuss "
                "whether this treatment is appropriate for you "
                "with your care team."
            ))

    if row["has_high_blood_pressure"] and not row["on_bp_med"]:
        items.append((
            "info",
            "High blood pressure is listed in your health "
            "record, but no active blood pressure medication "
            "is recorded. Discuss your blood pressure "
            "management with your care team."
        ))

    return items


def questions_for_care_team(row):
    questions = []
    if pd.isna(row["months_since_hba1c"]) or row["months_since_hba1c"] > 6:
        questions.append("Is it time for another HbA1c test?")
    if pd.notna(row["latest_hba1c"]) and row["latest_hba1c"] >= 7:
        questions.append("What HbA1c goal is right for me, and what would help me get there?")
    if row["hba1c_trend"] == "Rising":
        questions.append("My HbA1c has been rising. Should we change my plan?")
    if row["has_kidney_disease"]:
        questions.append("How often should my kidney function be checked?")
    if row["has_retinopathy"]:
        questions.append("How often should I have my eyes examined?")
    if row["has_neuropathy"]:
        questions.append("What should I do to protect my feet?")
    if 40 <= row["age"] <= 75 and not row["on_statin"]:
        questions.append("Should I be taking a cholesterol-lowering medicine?")
    if not questions:
        questions.append("What should I keep doing to stay on track?")
    return questions


def patient_page(tables):
    summary = tables["summary"].sort_values("display_name").reset_index(drop=True)
    labels = summary.apply(lambda r: f"{r['display_name']} ({r['age']}, {r['gender']})", axis=1)
    duplicated = labels.duplicated(keep=False)
    labels = labels.where(~duplicated, labels + " " + summary["patient_id"].str[:4])
    choice = st.selectbox("Choose a patient", labels)
    row = summary.loc[labels[labels == choice].index[0]]
    patient_id = row["patient_id"]

    h = tables["hba1c"][tables["hba1c"]["patient_id"] == patient_id]
    g = tables["glucose"][tables["glucose"]["patient_id"] == patient_id]
    ev = tables["events"][tables["events"]["patient_id"] == patient_id]
    meds = tables["meds"][tables["meds"]["patient_id"] == patient_id]

    st.subheader(f"{row['display_name']}")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Age and sex", f"{row['age']}, {row['gender']}")
    c2.metric("Living with diabetes since", f"{row['diabetes_dx_at'].year}",
              f"{row['years_with_diabetes']:.0f} years", delta_color="off")
    if pd.notna(row["latest_hba1c"]):
        previous = h.iloc[-2]["value"] if len(h) > 1 else None
        delta = f"{row['latest_hba1c'] - previous:+.1f} since previous" if previous is not None else None
        c3.metric("Latest HbA1c", f"{row['latest_hba1c']:.1f}%", delta, delta_color="inverse")
    else:
        c3.metric("Latest HbA1c", "None")
    c4.metric("Diabetes medicines now", row["current_diabetes_meds"])

    medicine_events = (
        meds[meds["is_diabetes_med"]].groupby("med_class")["authored_at"].min().reset_index()
    )
    marker_events = [{"date": row["diabetes_dx_at"], "label": "Diagnosed with diabetes", "lane": "Diabetes and medicines"}]
    if pd.notna(row["prediabetes_at"]):
        marker_events.append({"date": row["prediabetes_at"], "label": "Prediabetes noted", "lane": "Diabetes and medicines"})
    for _, med in medicine_events.iterrows():
        marker_events.append({"date": med["authored_at"], "label": f"Started {med['med_class'].lower()}", "lane": "Diabetes and medicines"})
    first_by_category = ev.groupby(["category", "group_type"])["onset_at"].min().reset_index()
    for _, item in first_by_category.iterrows():
        if item["group_type"] == "complication":
            marker_events.append({"date": item["onset_at"], "label": f"{item['category']} first recorded", "lane": "Complications"})
        elif item["group_type"] == "risk_factor":
            marker_events.append({"date": item["onset_at"], "label": f"{item['category']} first recorded", "lane": "Related conditions"})
    timeline = pd.DataFrame(marker_events).sort_values("date")

    st.markdown("#### Care checklist")
    icons = {"ok": "✅", "warn": "⚠️", "info": "ℹ️"}
    for kind, text in care_checklist(row):
        st.markdown(f"{icons[kind]} {text}")

    last_five = int((h["measured_at"] >= SNAPSHOT - pd.DateOffset(years=5)).sum())
    ranges = ["Last 2 years", "Last 5 years", "Last 10 years", "Since diagnosis", "All history"]
    default = ranges.index("Last 5 years") if last_five >= 4 else ranges.index("All history")
    window = st.radio("Time range", ranges, index=default, horizontal=True)
    start = window_start(window, row["diabetes_dx_at"])

    left, right = st.columns([3, 2])
    with left:
        st.markdown("#### HbA1c over time")
        chart = hba1c_chart(h, timeline[timeline["lane"] == "Diabetes and medicines"], start)
        if chart is None:
            st.info("No HbA1c results in this time range. Try a longer range.")
        else:
            show(chart)
            st.caption(
                "Each marker represents a recorded synthetic "
                "HbA1c observation. Lines connect available "
                "measurements and do not represent measurements "
                "taken between visits. Repeated identical values "
                "may reflect limitations of the synthetic data, "
                "rather than actual blood sugar stability."
            )
    with right:
        st.markdown("#### What this means")
        for line in hba1c_explanation(row, h):
            st.markdown(line)

    left, right = st.columns([3, 2])
    with left:
        st.markdown("#### Blood glucose over time")
        chart = glucose_chart(g, start)
        if chart is None:
            st.info("No glucose readings in this time range. Try a longer range.")
        else:
            show(chart)
    with right:
        st.markdown("#### What this means")
        for line in glucose_explanation(row, g):
            st.markdown(line)

    left, right = st.columns([3, 2])
    with left:
        st.markdown("#### Health timeline")
        show(timeline_chart(timeline))
    with right:
        st.markdown("#### Questions to ask your care team")
        for question in questions_for_care_team(row):
            st.markdown(f"- {question}")
        active = meds[meds["status"] == "active"]["medication_text"].drop_duplicates().sort_values()
        with st.expander(f"Current medicines ({len(active)})"):
            for name in active:
                st.markdown(f"- {name}")

    st.caption("Educational only, not medical advice. All data is synthetic (Synthea), so values are not clinically validated.")


# page for educational context about diabetes
def about_diabetes_page():
    st.title("What is diabetes?")
    st.markdown(
        """
        Diabetes is a chronic condition that occurs when one's body cannot effectively
        regulate elevated **glucose** (blood sugar) levels due to insulin deficiency or insulin 
        resistance ([NIDDK](https://www.niddk.nih.gov/health-information/diabetes/overview/what-is-diabetes)).
        Glucose is critical for one's body to function, serving as the fuel for cells to function and is commonly
        ingested through carbohydrates in food and also produced by an indivdiual's liver 
        ([NIDDK](https://www.niddk.nih.gov/health-information/diabetes/overview/what-is-diabetes)).
        To actually enable cells to activate and use glucose, the pancreas produces a hormone called **insulin**
        when blood glucose levels rise, functioning as the signal that triggers cells to ingest glucose
        ([CDC](https://www.cdc.gov/diabetes/about/)). However, insufficient or the complete lack of 
        insulin production can lead to constantly elevated glucose levels, which can severely 
        damage one's organs and impact an individual's quality of life ([CDC](https://www.cdc.gov/diabetes/about/)). 
        This phenonemon is commonly known as **diabetes mellitus**, which is the most common form of diabetes. There are
        also different types of diabetes, including **type 1**, **type 2**, and **gestational diabetes**.
        """
    )

    left, right = st.columns(2)
    with left:
        st.subheader("What is Hemoglobin A1C (HbA1c)?")
        st.markdown(
            dedent(
                """
                Whereas blood glucose levels are important to best represent one's diabetes levels,
                they often times don't provide a holistic, lengthy period of how one's glucose levels
                have been over time, acting more as a snapshot rather than a full timeline view. Hemoglobin A1c 
                (HbA1c) is a blood test that measures the blood glucose levels over the past 2 to 3 months, providing
                a more stable metric to best represent how one's diabetes management is going ([Medline](https://medlineplus.gov/lab-tests/hemoglobin-a1c-hba1c-test/)).
                """
            )
        )
    with right:
        st.subheader("What are some common medications for diabetes?")
        st.markdown(
            dedent("""
            While there are many types of medications for diabetes, some of the most common ones include:
            - **Metformin**
            - **Sulfonylureas**
            - **DPP-4 inhibitors**\n
            For more information, please see: https://www.healthline.com/type-2-diabetes/medications/metformin
            """)
        )

    st.subheader("Main types")
    type1, type2, gestational = st.columns(3)
    with type1:
        st.markdown("**Type 1**")
        st.write("The body makes little or no insulin because the immune system attacks insulin-producing cells. This is usually diagnosed in children and young adults.")
    with type2:
        st.markdown("**Type 2**")
        st.write("The body does not use insulin well and may not make enough to keep blood sugar in a healthy range. This is the most common type of diabetes, often linked to lifestyle and genetics.")
    with gestational:
        st.markdown("**Gestational**")
        st.write("Diabetes diagnosed during pregnancy. It often goes away after birth, but can affect future risk.")

    st.subheader("Why this dashboard tracks it")
    left, right = st.columns(2)
    with left:
        st.markdown(
            dedent(
                """\
                **Blood sugar over time**

                The dashboard shows HbA1c and glucose results across the patient timeline.
                These measures describe different aspects of blood sugar and should be
                read in context with a care team."""
            )
        )
    with right:
        st.markdown(
            dedent(
                """\
                **Related health conditions**

                Over time, diabetes can increase the risk of problems affecting the
                heart, kidneys, eyes, and nerves. The dashboard highlights related
                conditions recorded in the dataset. ([NIDDK](https://www.niddk.nih.gov/health-information/diabetes/overview/what-is-diabetes))"""
            )
        )

    st.info(
        dedent(
            """\
            This dashboard uses a synthetic Synthea cohort for demonstration. Its
            records are not real patient data, and its results are not clinical advice."""
        )
    )

    st.markdown("#### Sources")
    st.markdown(
        "- [CDC: Diabetes Basics](https://www.cdc.gov/diabetes/about/)\n"
        "- [NIDDK: What Is Diabetes?](https://www.niddk.nih.gov/health-information/diabetes/overview/what-is-diabetes/)\n"
        "- [MedlinePlus: Hemoglobin A1c (HbA1c) Test](https://medlineplus.gov/lab-tests/hemoglobin-a1c-hba1c-test/)\n"
        "- [Healthline](https://www.healthline.com/type-2-diabetes/medications/metformin)"
    )


def attention_table(f):
    out = f.copy()
    latest = out["latest_hba1c"]
    score = (
        np.select([latest >= 9, latest >= 8, latest >= 7], [3, 2, 1], default=0)
        + out["hba1c_overdue"].astype(int) * 2
        + (out["hba1c_trend"] == "Rising").astype(int)
        + out["n_complications"]
        + (~out["on_statin"] & out["age"].between(40, 75)).astype(int)
    )
    out["attention_score"] = score

    def reasons(r):
        parts = []
        if pd.notna(r["latest_hba1c"]) and r["latest_hba1c"] >= 7:
            parts.append(f"HbA1c {r['latest_hba1c']:.1f}%")
        if r["hba1c_overdue"]:
            parts.append("HbA1c overdue")
        if r["hba1c_trend"] == "Rising":
            parts.append("rising trend")
        if r["n_complications"]:
            parts.append(f"{r['n_complications']} complication(s)")
        if 40 <= r["age"] <= 75 and not r["on_statin"]:
            parts.append("no statin")
        return ", ".join(parts)

    out["why"] = out.apply(reasons, axis=1)
    cols = ["display_name", "age", "gender", "latest_hba1c", "months_since_hba1c", "hba1c_trend",
            "n_complications", "current_diabetes_meds", "attention_score", "why"]
    table = out.sort_values(["attention_score", "latest_hba1c"], ascending=False)[cols]
    return table.rename(columns={
        "display_name": "Patient", "age": "Age", "gender": "Sex", "latest_hba1c": "Latest HbA1c (%)",
        "months_since_hba1c": "Months since HbA1c", "hba1c_trend": "3-year trend",
        "n_complications": "Complications", "current_diabetes_meds": "Diabetes medicines",
        "attention_score": "Attention score", "why": "Why",
    })


def overview_page(f):
    st.subheader("Cohort overview")
    total = len(f)
    if total == 0:
        st.warning("No patients match the current filters.")
        return
    at_goal = (f["control_category"] == CONTROL_ORDER[0]).mean() * 100
    overdue = f["hba1c_overdue"].mean() * 100
    statin_eligible = f[f["age"].between(40, 75)]
    statin_rate = statin_eligible["on_statin"].mean() * 100 if len(statin_eligible) else float("nan")

    c = st.columns(6)
    c[0].metric("Patients", total)
    c[1].metric("Median age", f"{f['age'].median():.0f}")
    c[2].metric("Latest HbA1c under 7%", f"{at_goal:.0f}%",
                help="Includes results below 4%, which are unusual and come from how Synthea models treatment (see Data quality).")
    c[3].metric("HbA1c older than 6 months", f"{overdue:.0f}%")
    c[4].metric("On a statin (ages 40 to 75)", f"{statin_rate:.0f}%")
    c[5].metric("Avg complications", f"{f['n_complications'].mean():.1f}")

    left, right = st.columns(2)
    with left:
        fig = px.histogram(f.dropna(subset=["latest_hba1c"]), x="latest_hba1c", nbins=28,
                           color_discrete_sequence=[BLUE])
        fig.update_traces(marker_line_color="white", marker_line_width=1.5,
                          hovertemplate="HbA1c %{x}<br>%{y} patients<extra></extra>")
        for x, label in [(4, "4%"), (7, "7% goal")]:
            fig.add_vline(x=x, line_dash="dot", line_color=GREY)
            fig.add_annotation(x=x, y=1, yref="paper", text=label, showarrow=False, xanchor="left",
                               font=dict(size=11, color=INK2))
        fig.update_xaxes(title="Most recent HbA1c (%)")
        fig.update_yaxes(title="Patients")
        show(base_layout(fig, title="Where patients stand today"))
        low_latest = int(f["latest_hba1c_below_physiologic"].sum())
        st.caption(
            f"{low_latest} patients ({low_latest / total * 100:.0f}%) have a latest HbA1c below 4%, "
            "which is unusual in real patients and is flagged as a data artifact."
        )
    with right:
        grouped = f.assign(age_group=pd.cut(f["age"], [0, 54, 64, 74, 200],
                                            labels=["Under 55", "55 to 64", "65 to 74", "75 and over"]))
        counts = grouped.groupby(["age_group", "control_category"], observed=True).size().reset_index(name="patients")
        fig = px.bar(counts, x="age_group", y="patients", color="control_category",
                     category_orders={"control_category": CONTROL_ORDER},
                     color_discrete_map=CONTROL_COLORS)
        fig.update_traces(marker_line_color="white", marker_line_width=2,
                          hovertemplate="%{x}<br>%{fullData.name}: %{y} patients<extra></extra>")
        fig.update_xaxes(title="Age group")
        fig.update_yaxes(title="Patients")
        fig.update_layout(legend_title_text="")
        show(base_layout(fig, title="Glucose control by age group"))

    left, right = st.columns(2)
    with left:
        trend = f["hba1c_trend"].value_counts().reindex(["Rising", "Steady", "Falling", "Not enough results"]).fillna(0).reset_index()
        trend.columns = ["trend", "patients"]
        fig = px.bar(trend, x="trend", y="patients", color_discrete_sequence=[BLUE])
        fig.update_traces(hovertemplate="%{x}: %{y} patients<extra></extra>")
        fig.update_xaxes(title="HbA1c direction over the last 3 years")
        fig.update_yaxes(title="Patients")
        show(base_layout(fig, height=320, title="Which way are results moving?"))
    with right:
        glucose = f[f["n_glucose_12m"] > 0]
        fig = px.histogram(glucose, x="pct_glucose_in_range_12m", nbins=10, color_discrete_sequence=[ORANGE])
        fig.update_traces(marker_line_color="white", marker_line_width=1.5,
                          hovertemplate="%{x}% in range<br>%{y} patients<extra></extra>")
        fig.update_xaxes(title="Share of glucose readings in range, last 12 months (%)")
        fig.update_yaxes(title="Patients")
        show(base_layout(fig, height=320, title="Time in glucose range (70 to 180 mg/dL)"))

    st.markdown("#### Who may need attention first")
    st.caption(
        "Rule-based score for illustration: HbA1c at 7 to 7.9 (+1), 8 to 8.9 (+2), 9 or more (+3); HbA1c older than 6 months (+2); "
        "rising trend (+1); each complication (+1); no statin at ages 40 to 75 (+1). It has not been clinically validated."
    )
    st.dataframe(
        attention_table(f), hide_index=True, width="stretch", height=380,
        column_config={
            "Latest HbA1c (%)": st.column_config.NumberColumn(format="%.1f"),
            "Months since HbA1c": st.column_config.NumberColumn(format="%.0f"),
        },
    )


def treatment_page(f, tables):
    ids = set(f["patient_id"])
    h = tables["hba1c"][tables["hba1c"]["patient_id"].isin(ids)]
    meds = tables["meds"][tables["meds"]["patient_id"].isin(ids)]
    treat = tables["treatment"][tables["treatment"]["patient_id"].isin(ids)].merge(
        f[["patient_id", "display_name"]], on="patient_id")
    events = tables["events"][tables["events"]["patient_id"].isin(ids)]

    st.subheader("Treatment and complications")

    left, right = st.columns(2)
    with left:
        fig = px.box(h, x="phase", y="value", category_orders={"phase": PHASES},
                     color_discrete_sequence=[BLUE], points=False)
        fig.add_hline(y=7, line_dash="dot", line_color=GREY)
        fig.add_hline(y=4, line_dash="dot", line_color=GREY)
        fig.update_xaxes(title=None)
        fig.update_yaxes(title="HbA1c (%)")
        show(base_layout(fig, title="HbA1c at each stage of care"))
        low_share = h.groupby("phase")["below_physiologic"].mean().mul(100).round(0)
        st.caption(
            "Results below 4% are rare in real patients. In this data they make up "
            f"{low_share.get(PHASES[2], 0):.0f}% of results while on medication, so the drop after treatment "
            "mostly reflects how Synthea models treatment, not a clinical finding."
        )
    with right:
        after_dx = h[h["years_since_dx"] >= 0].copy()
        after_dx["years_bucket"] = (after_dx["years_since_dx"] // 5 * 5).astype(int)
        by_bucket = after_dx.groupby("years_bucket").agg(mean=("value", "mean"), results=("value", "size")).reset_index()
        by_bucket["label"] = by_bucket["years_bucket"].astype(str) + " to " + (by_bucket["years_bucket"] + 4).astype(str)
        fig = go.Figure(go.Scatter(
            x=by_bucket["label"], y=by_bucket["mean"], mode="lines+markers", line=dict(color=BLUE, width=2),
            marker=dict(size=9, color=BLUE, line=dict(color="white", width=2)),
            customdata=by_bucket["results"],
            hovertemplate="%{x} years after diagnosis<br>Average HbA1c %{y:.1f}%<br>%{customdata} results<extra></extra>"))
        fig.update_xaxes(title="Years since diabetes diagnosis")
        fig.update_yaxes(title="Average HbA1c (%)")
        show(base_layout(fig, title="Average HbA1c by years since diagnosis"))

    st.markdown("#### Did HbA1c change after the first diabetes medicine?")
    if treat.empty:
        st.info("No patients in this filter have results both before and after starting medicine.")
    else:
        left, right = st.columns([3, 2])
        with left:
            order = treat.sort_values("change")
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=np.array([[b, a, None] for b, a in zip(order["before_hba1c"], order["after_hba1c"])]).ravel(),
                y=np.array([[n, n, None] for n in order["display_name"]]).ravel(),
                mode="lines", line=dict(color=GRID, width=2), hoverinfo="skip", showlegend=False))
            fig.add_trace(go.Scatter(x=order["before_hba1c"], y=order["display_name"], mode="markers",
                                     name="Year before medicine", marker=dict(color=ORANGE, size=14),
                                     hovertemplate="%{y}<br>Before: %{x:.1f}%<extra></extra>"))
            fig.add_trace(go.Scatter(x=order["after_hba1c"], y=order["display_name"], mode="markers",
                                     name="3 to 15 months after", marker=dict(color=BLUE, size=9),
                                     hovertemplate="%{y}<br>After: %{x:.1f}%<extra></extra>"))
            fig.update_xaxes(title="Average HbA1c (%)")
            fig.update_yaxes(showgrid=True)
            show(base_layout(fig, height=max(320, 26 * len(order) + 120)))
        with right:
            summary = treat.groupby("first_class").agg(
                patients=("patient_id", "size"), before=("before_hba1c", "mean"),
                after=("after_hba1c", "mean"), change=("change", "mean")).round(2).reset_index()
            summary.columns = ["First medicine", "Patients", "Before (%)", "After (%)", "Change"]
            st.dataframe(summary, hide_index=True, width="stretch")
            st.caption(
                f"Only {len(treat)} patients have HbA1c results in both the year before and 3 to 15 months after "
                "their first diabetes medicine. Treat this as a demonstration, not evidence."
            )

    left, right = st.columns(2)
    with left:
        current = f["current_diabetes_meds"].value_counts().reset_index()
        current.columns = ["regimen", "patients"]
        fig = px.bar(current, x="patients", y="regimen", orientation="h", color_discrete_sequence=[BLUE])
        fig.update_traces(hovertemplate="%{y}: %{x} patients<extra></extra>")
        fig.update_yaxes(title=None, categoryorder="total ascending")
        fig.update_xaxes(title="Patients")
        show(base_layout(fig, height=300, title="Current diabetes medicine regimens"))
    with right:
        pre = f.dropna(subset=["prediabetes_at"])
        years = (pre["diabetes_dx_at"] - pre["prediabetes_at"]).dt.days / 365.25
        fig = px.histogram(x=years[years >= 0], nbins=12, color_discrete_sequence=[BLUE])
        fig.update_traces(marker_line_color="white", marker_line_width=1.5,
                          hovertemplate="%{x} years<br>%{y} patients<extra></extra>")
        fig.update_xaxes(title="Years from prediabetes to diabetes diagnosis")
        fig.update_yaxes(title="Patients")
        show(base_layout(fig, height=300, title=f"Progression from prediabetes ({len(pre)} patients)"))

    st.markdown("#### Complications and related conditions")
    left, right = st.columns(2)
    with left:
        names = {**COMPLICATIONS, **RISK_FACTORS}
        prevalence = pd.DataFrame({
            "condition": list(names.values()),
            "percent": [f[col].mean() * 100 for col in names],
            "kind": ["Complication"] * len(COMPLICATIONS) + ["Related condition"] * len(RISK_FACTORS),
        })
        fig = px.bar(prevalence, x="percent", y="condition", color="kind", orientation="h",
                     color_discrete_map={"Complication": CRIT, "Related condition": GREY})
        fig.update_traces(hovertemplate="%{y}: %{x:.0f}% of patients<extra></extra>")
        fig.update_yaxes(title=None, categoryorder="total ascending")
        fig.update_xaxes(title="Share of patients (%)")
        fig.update_layout(legend_title_text="")
        show(base_layout(fig, height=340, title="How common are they?"))
    with right:
        fig = px.box(f, x="n_complications", y="years_with_diabetes", color_discrete_sequence=[BLUE], points="all")
        fig.update_traces(marker=dict(size=5, opacity=0.5))
        fig.update_xaxes(title="Number of complications", dtick=1)
        fig.update_yaxes(title="Years with diabetes")
        show(base_layout(fig, height=340, title="Complications build up with time"))

    left, right = st.columns(2)
    with left:
        cols = list(COMPLICATIONS)
        matrix = pd.DataFrame(
            [[int((f[a] & f[b]).sum()) for b in cols] for a in cols],
            index=list(COMPLICATIONS.values()), columns=list(COMPLICATIONS.values()))
        fig = px.imshow(matrix, text_auto=True, color_continuous_scale=["#cde2fb", "#256abf", "#0d366b"], aspect="auto")
        fig.update_traces(hovertemplate="%{y} and %{x}: %{z} patients<extra></extra>")
        fig.update_layout(coloraxis_showscale=False)
        show(base_layout(fig, height=340, title="Which complications occur together?"))
    with right:
        first = events[events["group_type"] == "complication"].groupby(["patient_id", "category"])["onset_at"].min().reset_index()
        first = first.merge(f[["patient_id", "diabetes_dx_at"]], on="patient_id")
        first["years_after_dx"] = (first["onset_at"] - first["diabetes_dx_at"]).dt.days / 365.25
        first = first[first["years_after_dx"] >= 0]
        fig = px.box(first, x="category", y="years_after_dx", color_discrete_sequence=[CRIT], points=False)
        fig.update_xaxes(title=None)
        fig.update_yaxes(title="Years after diagnosis")
        show(base_layout(fig, height=340, title="How long until each complication appears?"))


def quality_page(tables):
    st.subheader("Data quality and how this works")
    h = tables["hba1c"]
    summary = tables["summary"]
    pairs = tables["pairs"]

    below = h["below_physiologic"].mean() * 100
    corr = pairs["hba1c"].corr(pairs["glucose"])
    c = st.columns(4)
    c[0].metric("HbA1c results below 4%", f"{below:.0f}%")
    c[1].metric("Patients whose latest HbA1c is below 4%", int(summary["latest_hba1c_below_physiologic"].sum()))
    c[2].metric("HbA1c vs same-day glucose correlation", f"{corr:.2f}", f"{len(pairs):,} pairs", delta_color="off")
    c[3].metric("Patients with fewer than 3 HbA1c in 3 years", int((summary["n_hba1c_3y"].fillna(0) < 3).sum()))

    left, right = st.columns(2)
    with left:
        shares = h.groupby("phase")["below_physiologic"].mean().mul(100).reindex(PHASES).reset_index()
        shares.columns = ["phase", "percent"]
        fig = px.bar(shares, x="phase", y="percent", color_discrete_sequence=[GREY])
        fig.update_traces(hovertemplate="%{x}: %{y:.0f}% of results<extra></extra>")
        fig.update_xaxes(title=None)
        fig.update_yaxes(title="Results below 4% (%)")
        show(base_layout(fig, height=320, title="Unusually low HbA1c appears only after treatment starts"))
    with right:
        sample = pairs.sample(min(len(pairs), 4000), random_state=1)
        fig = px.density_heatmap(sample, x="hba1c", y="glucose", nbinsx=30, nbinsy=30,
                                 color_continuous_scale=["#cde2fb", "#256abf", "#0d366b"])
        fig.update_xaxes(title="HbA1c (%)")
        fig.update_yaxes(title="Glucose (mg/dL)")
        fig.update_layout(coloraxis_showscale=False)
        show(base_layout(fig, height=320, title=f"HbA1c and glucose are only weakly related (r = {corr:.2f})"))

    fig = px.histogram(summary, x="n_hba1c", nbins=30, color_discrete_sequence=[BLUE])
    fig.update_traces(marker_line_color="white", marker_line_width=1.5,
                      hovertemplate="%{x} results<br>%{y} patients<extra></extra>")
    fig.update_xaxes(title="HbA1c results per patient")
    fig.update_yaxes(title="Patients")
    show(base_layout(fig, height=300, title="Some timelines are sparse, others very dense"))

    st.markdown(
        "**What to keep in mind**\n"
        "- The cohort is synthetic (Synthea, seed 42, Massachusetts). Structure is realistic, values are not clinically validated.\n"
        "- HbA1c below 4% is flagged rather than hidden. It is shown as a hollow grey marker and never counted as a sign of good control.\n"
        "- HbA1c and same-day glucose are only weakly related in this generator, unlike real patients, so read the two charts separately.\n"
        f"- Ages, recency, and 'last 12 months' are measured from the cohort snapshot date, {SNAPSHOT_DATE}.\n"
        "- Complication groups are mapped from SNOMED codes in `build_duckdb.py`. The care checklist and attention score are illustrative rules, not clinical decision support."
    )
    st.markdown(
        "**Pipeline**\n\n"
        "`Synthea` → FHIR R4 bundles → `fhir_to_duckdb.py` (extract and standardize to JSONL) → "
        "`build_duckdb.py` (DuckDB tables, derived metrics, validation against the source bundles) → this Streamlit app."
    )


# ----------------------------------------------------------------------------
# Layout
# ----------------------------------------------------------------------------

def main():
    if st.query_params.get("view") == "about-diabetes":
        st.session_state["dashboard_view"] = "About diabetes"
        del st.query_params["view"]

    tables = load_tables()
    summary = tables["summary"]

    st.sidebar.title("Diabetes dashboard")
    page = st.sidebar.radio(
        "View",
        ["My dashboard", "About diabetes", "Cohort overview", "Treatment and complications", "Data quality"],
        key="dashboard_view",
    )

    filtered = summary
    if page in ("Cohort overview", "Treatment and complications"):
        st.sidebar.markdown("**Filter the cohort**")
        sexes = st.sidebar.multiselect("Sex", sorted(summary["gender"].unique()), default=sorted(summary["gender"].unique()))
        lo, hi = int(summary["age"].min()), int(summary["age"].max())
        ages = st.sidebar.slider("Age", lo, hi, (lo, hi))
        filtered = summary[summary["gender"].isin(sexes) & summary["age"].between(*ages)]
        st.sidebar.caption(f"{len(filtered)} of {len(summary)} patients")

    st.sidebar.caption(f"Synthetic Synthea cohort. Snapshot date {SNAPSHOT_DATE}.")

    if page == "My dashboard":
        patient_page(tables)
    elif page == "About diabetes":
        about_diabetes_page()
    elif page == "Cohort overview":
        overview_page(filtered)
    elif page == "Treatment and complications":
        if filtered.empty:
            st.warning("No patients match the current filters.")
        else:
            treatment_page(filtered, tables)
    else:
        quality_page(tables)


main()
