import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import duckdb

PROJECT = Path(__file__).resolve().parent
STANDARDIZED = PROJECT / "standardized_all"
FHIR_FOLDER = PROJECT / "output" / "fhir"
DB_PATH = PROJECT / "diabetes.duckdb"

# Synthea generated this cohort with a reference time of 2026-10-31, so the
# dashboard treats that day as "today" when computing ages and recency.
SNAPSHOT_DATE = "2026-10-31"

HBA1C_FLOOR = 4.0
GLUCOSE_LOW = 70
GLUCOSE_HIGH = 180

# (snomed_code, category, group_type)
CONDITION_MAP = [
    ("44054006", "Type 2 diabetes", "diabetes"),
    ("714628002", "Prediabetes", "diabetes"),
    ("368581000119106", "Neuropathy", "complication"),
    ("127013003", "Kidney disease", "complication"),
    ("90781000119102", "Kidney disease", "complication"),
    ("157141000119108", "Kidney disease", "complication"),
    ("431855005", "Kidney disease", "complication"),
    ("431856006", "Kidney disease", "complication"),
    ("433144002", "Kidney disease", "complication"),
    ("431857002", "Kidney disease", "complication"),
    ("46177005", "Kidney disease", "complication"),
    ("698306007", "Kidney disease", "complication"),
    ("161665007", "Kidney disease", "complication"),
    ("1551000119108", "Retinopathy", "complication"),
    ("1501000119109", "Retinopathy", "complication"),
    ("414545008", "Heart disease", "complication"),
    ("22298006", "Heart disease", "complication"),
    ("399211009", "Heart disease", "complication"),
    ("401314000", "Heart disease", "complication"),
    ("401303003", "Heart disease", "complication"),
    ("399261000", "Heart disease", "complication"),
    ("88805009", "Heart disease", "complication"),
    ("49436004", "Heart disease", "complication"),
    ("429280009", "Foot amputation", "complication"),
    ("59621000", "High blood pressure", "risk_factor"),
    ("55822004", "Lipid disorder", "risk_factor"),
    ("302870006", "Lipid disorder", "risk_factor"),
    ("237602007", "Metabolic syndrome", "risk_factor"),
    ("162864005", "Obesity", "risk_factor"),
    ("408512008", "Obesity", "risk_factor"),
    ("78275009", "Sleep apnea", "risk_factor"),
    ("73430006", "Sleep apnea", "risk_factor"),
]

MED_CLASS_SQL = """
case
    when regexp_matches(lower(medication_text), 'metformin') then 'Metformin'
    when regexp_matches(lower(medication_text), 'insulin') then 'Insulin'
    when regexp_matches(lower(medication_text), 'liraglutide|semaglutide|dulaglutide|exenatide') then 'GLP-1 agonist'
    when regexp_matches(lower(medication_text), 'glipizide|glyburide|glimepiride|gliclazide') then 'Sulfonylurea'
    when regexp_matches(lower(medication_text), 'sitagliptin|linagliptin|saxagliptin') then 'DPP-4 inhibitor'
    when regexp_matches(lower(medication_text), 'empagliflozin|canagliflozin|dapagliflozin') then 'SGLT2 inhibitor'
    when regexp_matches(lower(medication_text), '(^|[^a-z])(simva|atorva|rosuva|prava|lova)statin') then 'Statin'
    when regexp_matches(lower(medication_text), 'lisinopril|losartan|amlodipine|hydrochlorothiazide|metoprolol|enalapril|valsartan|carvedilol') then 'Blood pressure'
    else 'Other'
end
"""

DIABETES_MED_CLASSES = (
    "'Metformin','Insulin','GLP-1 agonist','Sulfonylurea','DPP-4 inhibitor','SGLT2 inhibitor'"
)

TABLES = ["patients", "measurements", "conditions", "medication_requests"]


def load_raw(con):
    jsonl = lambda name: (STANDARDIZED / f"{name}.jsonl").as_posix()
    options = "format='newline_delimited', maximum_object_size=10000000"

    con.execute(f"""
        create or replace table patients as
        select
            patient_id,
            name,
            trim(regexp_replace(name, '[0-9]+', '', 'g')) as display_name,
            birth_date,
            gender,
            source_file
        from read_json('{jsonl("patients")}', {options},
            columns={{patient_id:'VARCHAR', name:'VARCHAR', birth_date:'DATE',
                      gender:'VARCHAR', source_file:'VARCHAR'}})
    """)

    con.execute(f"""
        create or replace table measurements as
        select
            patient_id,
            observation_id,
            measurement,
            code,
            date_utc as measured_at,
            value,
            unit,
            source_file,
            case
                when measurement = 'HbA1c' then value < {HBA1C_FLOOR}
                else false
            end as below_physiologic
        from read_json('{jsonl("measurements")}', {options},
            columns={{patient_id:'VARCHAR', observation_id:'VARCHAR', measurement:'VARCHAR',
                      code:'VARCHAR', date_utc:'TIMESTAMP', value:'DOUBLE', unit:'VARCHAR',
                      source_file:'VARCHAR'}})
    """)

    con.execute(f"""
        create or replace table conditions as
        select
            patient_id,
            condition_id,
            code as snomed_code,
            description,
            clinical_status,
            verification_status,
            onset_utc as onset_at,
            abatement_utc as abatement_at,
            source_file
        from read_json('{jsonl("conditions")}', {options},
            columns={{patient_id:'VARCHAR', condition_id:'VARCHAR', code:'VARCHAR',
                      description:'VARCHAR', clinical_status:'VARCHAR',
                      verification_status:'VARCHAR', onset_utc:'TIMESTAMP',
                      abatement_utc:'TIMESTAMP', source_file:'VARCHAR'}})
    """)

    con.execute(f"""
        create or replace table medication_requests as
        select
            patient_id,
            medication_request_id,
            status,
            medication_text,
            authored_on_utc as authored_at,
            dosage_text,
            source_file,
            {MED_CLASS_SQL} as med_class,
            ({MED_CLASS_SQL}) in ({DIABETES_MED_CLASSES}) as is_diabetes_med
        from read_json('{jsonl("medication_requests")}', {options},
            columns={{patient_id:'VARCHAR', medication_request_id:'VARCHAR', status:'VARCHAR',
                      medication_text:'VARCHAR', authored_on_utc:'TIMESTAMP',
                      dosage_text:'VARCHAR', source_file:'VARCHAR'}})
    """)

    con.execute(
        "create or replace table ref_condition_category "
        "(snomed_code varchar, category varchar, group_type varchar)"
    )
    con.executemany("insert into ref_condition_category values (?, ?, ?)", CONDITION_MAP)

    con.execute(f"""
        create or replace table ref_settings as
        select
            timestamp '{SNAPSHOT_DATE}' as snapshot_at,
            {HBA1C_FLOOR} as hba1c_floor,
            {GLUCOSE_LOW} as glucose_low,
            {GLUCOSE_HIGH} as glucose_high
    """)


def build_derived(con):
    ref = f"timestamp '{SNAPSHOT_DATE}'"

    con.execute(f"""
        create or replace table condition_events as
        select c.patient_id, c.condition_id, c.snomed_code, c.description, c.onset_at,
               c.abatement_at, c.clinical_status, m.category, m.group_type
        from conditions c
        join ref_condition_category m using (snomed_code)
    """)

    con.execute(f"""
        create or replace table patient_summary as
        with
        dx as (
            select patient_id, min(onset_at) as diabetes_dx_at
            from conditions where snomed_code = '44054006' group by 1
        ),
        pre as (
            select patient_id, min(onset_at) as prediabetes_at
            from conditions where snomed_code = '714628002' group by 1
        ),
        a1c as (select * from measurements where measurement = 'HbA1c'),
        glu as (select * from measurements where measurement = 'Glucose'),
        a1c_all as (
            select patient_id,
                   count(*) as n_hba1c,
                   arg_max(value, measured_at) as latest_hba1c,
                   max(measured_at) as latest_hba1c_at,
                   avg(value) as mean_hba1c
            from a1c group by 1
        ),
        a1c_recent as (
            select patient_id,
                   count(*) as n_hba1c_3y,
                   regr_slope(value, epoch(measured_at) / 31557600.0) as hba1c_slope_per_year,
                   stddev_samp(value) as hba1c_sd_3y
            from a1c
            where measured_at >= {ref} - interval 3 year
            group by 1
        ),
        glu_all as (
            select patient_id,
                   count(*) as n_glucose,
                   arg_max(value, measured_at) as latest_glucose,
                   max(measured_at) as latest_glucose_at
            from glu group by 1
        ),
        glu_recent as (
            select patient_id,
                   count(*) as n_glucose_12m,
                   avg(value) as mean_glucose_12m,
                   100.0 * avg((value between {GLUCOSE_LOW} and {GLUCOSE_HIGH})::int) as pct_glucose_in_range_12m,
                   100.0 * avg((value < {GLUCOSE_LOW})::int) as pct_glucose_low_12m
            from glu
            where measured_at >= {ref} - interval 1 year
            group by 1
        ),
        meds as (
            select patient_id,
                   min(authored_at) filter (where is_diabetes_med) as first_diabetes_med_at,
                   arg_min(med_class, authored_at) filter (where is_diabetes_med) as first_diabetes_med_class,
                   string_agg(distinct med_class, ', ' order by med_class) filter (where is_diabetes_med and status = 'active') as current_diabetes_meds,
                   count(distinct medication_text) filter (where status = 'active') as n_active_meds,
                   coalesce(bool_or(med_class = 'Statin' and status = 'active'), false) as on_statin,
                   coalesce(bool_or(med_class = 'Blood pressure' and status = 'active'), false) as on_bp_med
            from medication_requests group by 1
        ),
        comp as (
            select patient_id,
                   count(distinct category) filter (where group_type = 'complication') as n_complications,
                   count(distinct category) filter (where group_type = 'risk_factor') as n_risk_factors,
                   coalesce(bool_or(category = 'Neuropathy'), false) as has_neuropathy,
                   coalesce(bool_or(category = 'Kidney disease'), false) as has_kidney_disease,
                   coalesce(bool_or(category = 'Retinopathy'), false) as has_retinopathy,
                   coalesce(bool_or(category = 'Heart disease'), false) as has_heart_disease,
                   coalesce(bool_or(category = 'Foot amputation'), false) as has_foot_amputation,
                   coalesce(bool_or(category = 'High blood pressure'), false) as has_high_blood_pressure,
                   coalesce(bool_or(category = 'Lipid disorder'), false) as has_lipid_disorder,
                   coalesce(bool_or(category = 'Obesity'), false) as has_obesity,
                   coalesce(bool_or(category = 'Metabolic syndrome'), false) as has_metabolic_syndrome
            from condition_events group by 1
        )
        select
            p.patient_id,
            p.display_name,
            p.gender,
            p.birth_date,
            date_diff('year', p.birth_date, {ref}::date) as age,
            dx.diabetes_dx_at,
            pre.prediabetes_at,
            date_diff('day', dx.diabetes_dx_at, {ref}) / 365.25 as years_with_diabetes,
            date_diff('year', p.birth_date, dx.diabetes_dx_at::date) as age_at_diagnosis,
            coalesce(a.n_hba1c, 0) as n_hba1c,
            a.latest_hba1c,
            a.latest_hba1c_at,
            a.mean_hba1c,
            date_diff('day', a.latest_hba1c_at, {ref}) / 30.4375 as months_since_hba1c,
            coalesce(a.latest_hba1c < {HBA1C_FLOOR}, false) as latest_hba1c_below_physiologic,
            case
                when a.latest_hba1c is null then 'No HbA1c on record'
                when a.latest_hba1c < 7 then 'At goal (under 7.0%)'
                when a.latest_hba1c < 8 then 'Above goal (7.0 to 7.9%)'
                when a.latest_hba1c < 9 then 'Elevated (8.0 to 8.9%)'
                else 'High (9.0% or more)'
            end as control_category,
            r.n_hba1c_3y,
            r.hba1c_slope_per_year,
            r.hba1c_sd_3y,
            case
                when r.n_hba1c_3y is null or r.n_hba1c_3y < 3 then 'Not enough results'
                when r.hba1c_slope_per_year > 0.1 then 'Rising'
                when r.hba1c_slope_per_year < -0.1 then 'Falling'
                else 'Steady'
            end as hba1c_trend,
            coalesce(a.latest_hba1c_at < {ref} - interval 6 month, true) as hba1c_overdue,
            coalesce(g.n_glucose, 0) as n_glucose,
            g.latest_glucose,
            g.latest_glucose_at,
            coalesce(gr.n_glucose_12m, 0) as n_glucose_12m,
            gr.mean_glucose_12m,
            gr.pct_glucose_in_range_12m,
            gr.pct_glucose_low_12m,
            m.first_diabetes_med_at,
            m.first_diabetes_med_class,
            coalesce(m.current_diabetes_meds, 'None active') as current_diabetes_meds,
            coalesce(m.n_active_meds, 0) as n_active_meds,
            coalesce(m.on_statin, false) as on_statin,
            coalesce(m.on_bp_med, false) as on_bp_med,
            coalesce(c.n_complications, 0) as n_complications,
            coalesce(c.n_risk_factors, 0) as n_risk_factors,
            coalesce(c.has_neuropathy, false) as has_neuropathy,
            coalesce(c.has_kidney_disease, false) as has_kidney_disease,
            coalesce(c.has_retinopathy, false) as has_retinopathy,
            coalesce(c.has_heart_disease, false) as has_heart_disease,
            coalesce(c.has_foot_amputation, false) as has_foot_amputation,
            coalesce(c.has_high_blood_pressure, false) as has_high_blood_pressure,
            coalesce(c.has_lipid_disorder, false) as has_lipid_disorder,
            coalesce(c.has_obesity, false) as has_obesity,
            coalesce(c.has_metabolic_syndrome, false) as has_metabolic_syndrome,
            p.source_file
        from patients p
        left join dx using (patient_id)
        left join pre using (patient_id)
        left join a1c_all a using (patient_id)
        left join a1c_recent r using (patient_id)
        left join glu_all g using (patient_id)
        left join glu_recent gr using (patient_id)
        left join meds m using (patient_id)
        left join comp c using (patient_id)
    """)

    con.execute(f"""
        create or replace table hba1c_enriched as
        select
            m.patient_id,
            m.observation_id,
            m.measured_at,
            m.value,
            m.below_physiologic,
            s.diabetes_dx_at,
            s.first_diabetes_med_at,
            date_diff('day', s.diabetes_dx_at, m.measured_at) / 365.25 as years_since_dx,
            case
                when s.diabetes_dx_at is null or m.measured_at < s.diabetes_dx_at then 'Before diagnosis'
                when s.first_diabetes_med_at is null or m.measured_at < s.first_diabetes_med_at
                    then 'Diagnosed, not yet on medication'
                else 'On diabetes medication'
            end as phase
        from measurements m
        join patient_summary s using (patient_id)
        where m.measurement = 'HbA1c'
    """)

    con.execute(f"""
        create or replace table treatment_response as
        with s as (
            select patient_id, first_diabetes_med_at as t0, first_diabetes_med_class as first_class
            from patient_summary where first_diabetes_med_at is not null
        ),
        b as (
            select s.patient_id, avg(m.value) as before_hba1c, count(*) as n_before
            from s join measurements m
              on m.patient_id = s.patient_id and m.measurement = 'HbA1c'
             and m.measured_at < s.t0 and m.measured_at >= s.t0 - interval 1 year
            group by 1
        ),
        a as (
            select s.patient_id, avg(m.value) as after_hba1c, count(*) as n_after
            from s join measurements m
              on m.patient_id = s.patient_id and m.measurement = 'HbA1c'
             and m.measured_at >= s.t0 + interval 3 month and m.measured_at < s.t0 + interval 15 month
            group by 1
        )
        select s.patient_id, s.t0 as treatment_start, s.first_class,
               b.before_hba1c, b.n_before, a.after_hba1c, a.n_after,
               a.after_hba1c - b.before_hba1c as change
        from s join b using (patient_id) join a using (patient_id)
    """)


def row_count(con, table):
    return con.execute(f"select count(*) from {table}").fetchone()[0]


def validate_counts(con):
    results = []
    for table in TABLES:
        with (STANDARDIZED / f"{table}.jsonl").open("r", encoding="utf-8") as handle:
            expected = sum(1 for line in handle if line.strip())
        actual = row_count(con, table)
        results.append((f"{table}: JSONL lines vs DuckDB rows", expected, actual))

    key_checks = {
        "patients": "patient_id",
        "measurements": "observation_id",
        "conditions": "condition_id",
        "medication_requests": "medication_request_id",
    }
    for table, key in key_checks.items():
        total, distinct, nulls = con.execute(
            f"select count(*), count(distinct {key}), count(*) filter (where {key} is null) from {table}"
        ).fetchone()
        results.append((f"{table}: duplicate {key} values", 0, total - distinct))
        results.append((f"{table}: null {key} values", 0, nulls))

    for table in ["measurements", "conditions", "medication_requests"]:
        orphans = con.execute(
            f"select count(*) from {table} t left join patients p using (patient_id) where p.patient_id is null"
        ).fetchone()[0]
        results.append((f"{table}: rows without a matching patient", 0, orphans))

    results.append((
        "patient_summary: one row per patient",
        row_count(con, "patients"),
        row_count(con, "patient_summary"),
    ))
    results.append((
        "patients with a diabetes diagnosis date",
        row_count(con, "patients"),
        con.execute("select count(*) from patient_summary where diabetes_dx_at is not null").fetchone()[0],
    ))
    return results


def validate_against_source(con, limit):
    files = sorted(FHIR_FOLDER.glob("*.json"), key=lambda path: path.stat().st_size)
    files = [path for path in files if not path.name.startswith(("hospitalInformation", "practitionerInformation"))]

    if limit != "all":
        count = int(limit)
        if count < len(files):
            step = (len(files) - 1) / max(count - 1, 1)
            files = [files[round(i * step)] for i in range(count)]

    measurement_codes = {"4548-4", "2339-0", "2345-7"}
    mismatches = []

    for path in files:
        with path.open("r", encoding="utf-8") as handle:
            bundle = json.load(handle)

        expected = Counter()
        for entry in bundle.get("entry", []):
            resource = entry.get("resource", {})
            kind = resource.get("resourceType")
            if kind == "Patient":
                expected["patients"] += 1
            elif kind == "Condition":
                expected["conditions"] += 1
            elif kind == "MedicationRequest":
                expected["medication_requests"] += 1
            elif kind == "Observation":
                codings = resource.get("code", {}).get("coding", [])
                if any(
                    item.get("system") == "http://loinc.org" and item.get("code") in measurement_codes
                    for item in codings
                ):
                    expected["measurements"] += 1

        for table in TABLES:
            actual = con.execute(
                f"select count(*) from {table} where source_file = ?", [path.name]
            ).fetchone()[0]
            if actual != expected[table]:
                mismatches.append((path.name, table, expected[table], actual))

    return len(files), mismatches


def build(db_path=DB_PATH):
    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    load_raw(con)
    build_derived(con)
    con.close()


def main():
    parser = argparse.ArgumentParser(description="Build the diabetes DuckDB database.")
    parser.add_argument(
        "--validate-source",
        metavar="N",
        help="re-read N original FHIR bundles (or 'all') and compare counts with the database",
    )
    args = parser.parse_args()

    started = time.time()
    build()
    print(f"Built {DB_PATH.name} in {time.time() - started:.1f}s")

    con = duckdb.connect(str(DB_PATH), read_only=True)

    print("\nTable sizes")
    for table in TABLES + ["condition_events", "patient_summary", "hba1c_enriched", "treatment_response"]:
        print(f"  {table}: {row_count(con, table):,}")

    print("\nValidation: JSONL vs DuckDB")
    failures = 0
    for label, expected, actual in validate_counts(con):
        status = "ok" if expected == actual else "MISMATCH"
        failures += status != "ok"
        print(f"  [{status}] {label}: expected {expected:,}, got {actual:,}")

    if args.validate_source:
        started = time.time()
        checked, mismatches = validate_against_source(con, args.validate_source)
        print(f"\nValidation: DuckDB vs {checked} original FHIR bundles ({time.time() - started:.0f}s)")
        if mismatches:
            failures += len(mismatches)
            for name, table, expected, actual in mismatches:
                print(f"  [MISMATCH] {name} {table}: bundle {expected}, database {actual}")
        else:
            print("  [ok] patient, condition, medication request and measurement counts match for every bundle checked")

    con.close()
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
