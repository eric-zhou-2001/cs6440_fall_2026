# cs6440_fall_2026

### Setup for patients
```
/run_synthea -s 42 -p 100 -a 48-85 -k src/main/resources/keep_modules/keep_diabetes --exporter.years_of_history=0
```

Use preconfiguration with seed = 42 to generate patients with diabetes.

Make sure Java version is also 17; some Unix machines/downloads default to 25,

### Run the ETL pipeline

After generating or placing FHIR bundle JSON files in `output/fhir/`, run the
parser from the project root:

```bash
python3 fhir_to_duckdb.py
```

The script uses Python's standard library and writes standardized JSONL files
to `standardized_all/`: `patients.jsonl`, `measurements.jsonl`,
`conditions.jsonl`, and `medication_requests.jsonl`. 
