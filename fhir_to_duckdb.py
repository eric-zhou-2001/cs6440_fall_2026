import json
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone


#************************************************************
# 1, Extract patient details, observations, and conditions.
# 2, Standardize codes, units, dates, and missing values.
# 3, Load the records into DuckDB.
# 4, Validate the results against the original JSON.
#************************************************************

#********************
# Step 1 Extraction
#********************

# locate the folder
project_folder = Path(__file__).resolve().parent
data_folder = project_folder / "output" / "fhir"

# test: select Adam's file
# files = list(data_folder.glob("Adam631_Bogisich202_*.json"))
all_files = sorted(data_folder.glob("*.json"))
print(f"JSON files found: {len(all_files)}")

# keep testing with Adam
# files = [path for path in all_files if path.name.startswith("Adam631_Bogisich202_")]

# if len(files) != 1:
#     raise ValueError(f"Expected one Adam File, found {len(files)}")

# # Read the Json file
# with files[0].open("r", encoding="utf-8") as file:
#     bundle = json.load(file)

def process_bundle(file_path):
    with file_path.open("r", encoding="utf-8") as file:
        bundle = json.load(file)

    if bundle.get("resourceType") != "Bundle":
        raise ValueError("Expected a FHIR Bundle")

    # Extract the resources from the bundle
    resources = [
        entry["resource"]
        for entry in bundle.get("entry", [])
        if "resource" in entry
    ]

    # count the resource
    counts = Counter(
        resource.get("resourceType", "Unknown")
        for resource in resources
    )

    if counts["Patient"] == 0:
        print(f"Skipping {file_path.name}: no Patient resource")
        return None

    for resource_type in [
        "Patient",
        "Observation",
        "Condition",
        "Encounter",
        "MedicationRequest",
    ]:
        print(f"{resource_type}: {counts[resource_type]}")

    # map the observation codes to readable names
    measurement_codes = {
        "4548-4": "HbA1c",
        "2339-0": "Glucose", # blood
        "2345-7": "Glucose"  # serum or plasma
    }

    # map patient and medication references to bundle resources
    patient_lookup = {}
    medication_lookup = {}

    for entry in bundle.get("entry", []):
        resource = entry.get("resource", {})

        if resource.get("resourceType") == "Patient":
            patient_id = resource["id"]

            if entry.get("fullUrl"):
                patient_lookup[entry["fullUrl"]] = patient_id

            patient_lookup[f"Patient/{patient_id}"] = patient_id

        elif resource.get("resourceType") == "Medication":
            medication_id = resource.get("id")
            if medication_id:
                medication_lookup[f"Medication/{medication_id}"] = resource
                medication_lookup[f"urn:uuid:{medication_id}"] = resource

            if entry.get("fullUrl"):
                medication_lookup[entry["fullUrl"]] = resource

    measurements = []

    for resource in resources:
        # Only examine observation resources
        if resource.get("resourceType") != "Observation":
            continue

        for coding in resource.get("code", {}).get("coding", []):
            code = coding.get("code")

            # match both the code system and the measurement code
            if (
                coding.get("system") == "http://loinc.org"
                and code in measurement_codes
            ):
                quantity = resource.get("valueQuantity", {})

                patient_reference = resource.get("subject", {}).get("reference")
                patient_id = patient_lookup.get(patient_reference)

                if patient_id is None:
                    raise ValueError(
                        f"Cannot resolve patient reference: {patient_reference}"
                    )

                row = {
                    "patient_id": patient_id,
                    "observation_id": resource.get("id"),
                    "measurement": measurement_codes[code],
                    "code": code,
                    "date": resource.get("effectiveDateTime"),
                    "value": quantity.get("value"),
                    "unit": quantity.get("code"),
                    "unit_system": quantity.get("system"),
                    "status": resource.get("status")
                }

                measurements.append(row)
                break

    # check the extracted measurement counts
    measurement_counts = Counter(
        row["measurement"] for row in measurements
    )

    print("\nExtracted measurements:")
    print(f"HbA1c: {measurement_counts['HbA1c']}")
    print(f"Glucose: {measurement_counts['Glucose']}")
    print(f"Total: {len(measurements)}")

    # Display one row
    if measurements:
        print("\nExample row:")
        print(measurements[0])

    # extract patient details
    patients = []

    for resource in resources:
        if resource.get("resourceType") != "Patient":
            continue

        # Prefer the official name
        names = resource.get("name", [])
        name = next(
            (item for item in names if item.get("use") == "official"),
            names[0] if names else {}
        )

        given_name = " ".join(name.get("given", []))
        family_name = name.get("family", "")
        full_name = f"{given_name} {family_name}".strip()

        patient_row = {
            "patient_id": resource["id"],
            "name": full_name or None,
            "birth_date": resource.get("birthDate"),
            "gender": resource.get("gender")
        }

        patients.append(patient_row)

    print(f"\nExtracted patients: {len(patients)}")

    if patients:
        print(patients[0])

    # extract conditions
    conditions = []

    for resource in resources:
        if resource.get("resourceType") != "Condition":
            continue

        # Prefer the official name
        patient_reference = resource.get("subject", {}).get("reference")
        patient_id = patient_lookup.get(patient_reference)

        if patient_id is None:
            raise ValueError(
                f"Cannot resolve patient reference: {patient_reference}"
            )

        condition_row = {
            "patient_id": patient_id,
            "condition_id": resource.get("id"),
            "codings": resource.get("code", {}).get("coding", []),
            "description": resource.get("code", {}).get("text"),
            "clinical_status": resource.get("clinicalStatus", {}).get("coding", []),
            "verification_status": resource.get("verificationStatus", {}).get("coding", []),
            "onset_date": resource.get("onsetDateTime"),
            "abatement_date": resource.get("abatementDateTime"),
        }

        conditions.append(condition_row)

    # extract medication request
    # reference https://hl7.org/fhir/medicationrequest.html
    medication_requests = []

    for resource in resources:
        if resource.get("resourceType") != "MedicationRequest":
            continue

        patient_reference = resource.get("subject", {}).get("reference")
        patient_id = patient_lookup.get(patient_reference)
        if patient_id is None:
            raise ValueError(
                "Cannot resolve medication request patient reference: "
                f"{patient_reference}"
            )

        medication_concept = resource.get("medicationCodeableConcept", {})
        medication_reference = resource.get("medicationReference", {}).get("reference")
        medication_resource = medication_lookup.get(medication_reference, {})
        medication_code = medication_resource.get("code", {})
        medication_codings = (
            medication_concept.get("coding")
            or medication_code.get("coding")
            or []
        )
        medication_coding = medication_codings[0] if medication_codings else {}

        dosage_instructions = resource.get("dosageInstruction", [])
        dosage = dosage_instructions[0] if dosage_instructions else {}

        medication_request_row = {
            "patient_id": patient_id,
            "medication_request_id": resource.get("id"),
            "status": resource.get("status"),
            "medication_text": (
                medication_concept.get("text")
                or medication_code.get("text")
                or medication_coding.get("display")
            ),
            # For this project, use authoredOn as the medication start date.
            "authored_on": resource.get("authoredOn"),
            "dosage_text": dosage.get("text"),
        }

        medication_requests.append(medication_request_row)

    print(f"\nExtracted conditions: {len(conditions)}")

    if conditions:
        print("\nExample condition:")
        print(conditions[0])

    medication_request_counts = Counter(
        row["status"] for row in medication_requests
    )
    print(f"\nExtracted medication requests: {len(medication_requests)}")
    print("Medication request counts by status:", dict(medication_request_counts))

    if medication_requests:
        print("\nExample medication request:")
        print(medication_requests[0])

    #********************
    # Step 2 Standardization
    #********************
    for condition in conditions:
        # check SNOMED CT code
        diagnosis = next(
            (
                item for item in condition["codings"]
                if item.get("system") == "http://snomed.info/sct"
            ),
            {}
        )

        condition["code"] = diagnosis.get("code")
        condition["code_system"] = diagnosis.get("system")

        # preserve the original lists before adding simpler fields
        condition["clinical_status_codings"] = condition["clinical_status"] 
        condition["verification_status_codings"] = condition["verification_status"] 

        clinical = next(
            (
                item for item in condition["clinical_status_codings"]
                if item.get("system") 
                == "http://terminology.hl7.org/CodeSystem/condition-clinical"
            ),
            {}
        )

        verification = next(
            (
                item for item in condition["verification_status_codings"]
                if item.get("system") 
                == "http://terminology.hl7.org/CodeSystem/condition-ver-status"
            ),
            {}
        )

        condition["clinical_status"] = clinical.get("code")
        condition["verification_status"] = verification.get("code")

    if conditions:
        print("\nStandardized condition fields:")
        for field in ["code", "code_system", "clinical_status", "verification_status"]:
            print(f"{field}: {conditions[0][field]}")

    # convert full timestamps 
    def to_utc(value):
        if not value:
            return None

        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))

        if timestamp.tzinfo is None:
            return None 

        return timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    for row in measurements:
        row["date_utc"] = to_utc(row["date"])

    for condition in conditions:
        condition["onset_utc"] = to_utc(condition["onset_date"])
        condition["abatement_utc"] = to_utc(condition["abatement_date"])

    for medication_request in medication_requests:
        medication_request["authored_on_utc"] = to_utc(
            medication_request["authored_on"]
        )
        
    if measurements:
        print("\nFirst measurement timestamp:")
        print("Original:", measurements[0]["date"])
        print("UTC:     ", measurements[0]["date_utc"])

    expected_units = {
        "HbA1c": "%",
        "Glucose": "mg/dL"
    }

    unit_counts = Counter()
    missing_values = 0
    unexpected_units = 0

    for row in measurements:
        measurement = row["measurement"]
        unit = row["unit"]
        unit_counts[(measurement, unit)] += 1

        if row["value"] is None:
            missing_values += 1

        if unit != expected_units[measurement] or row["unit_system"] != "http://unitsofmeasure.org":
            unexpected_units += 1

    print("\nMeasurement unit check:")
    for (measurement, unit), count in unit_counts.items():
        print(f"{measurement} ({unit}): {count}")

    print(f"Missing measurement values: {missing_values}")
    print(f"Unexpected or missing units: {unexpected_units}")

    return {
        "patients": patients,
        "measurements": measurements,
        "conditions": conditions,
        "medication_requests": medication_requests,
    }

output_folder = project_folder / "standardized_all"
output_folder.mkdir(exist_ok=True)

if not all_files:
    raise ValueError(f"No JSON files found in {data_folder}")

totals = Counter()
skipped = 0

with (
    (output_folder / "patients.jsonl").open("w", encoding="utf-8") as patient_file,
    (output_folder / "measurements.jsonl").open("w", encoding="utf-8") as measurement_file,
    (output_folder / "conditions.jsonl").open("w", encoding="utf-8") as condition_file,
    (output_folder / "medication_requests.jsonl").open("w", encoding="utf-8") as medication_request_file,
):

    outputs = {
        "patients": patient_file,
        "measurements": measurement_file,
        "conditions": condition_file,
        "medication_requests": medication_request_file,
    }

    for file_path in all_files:
        print(f"\nProcessing {file_path.name}")
        result = process_bundle(file_path)

        if result is None:
            skipped += 1
            continue

        for table, rows in result.items():
            for row in rows:
                row["source_file"] = file_path.name
                outputs[table].write(json.dumps(row) + "\n")
            totals[table] += len(rows)  

print("\nFull dataset results")  
print(f"Files scanned: {len(all_files)}")  
print(f"Bundles containing patients: {len(all_files) - skipped}")
print(f"Bundles skipped: {skipped}")
print(f"Patient rows: {totals['patients']}") 
print(f"hbA1c and glucose rows: {totals['measurements']}") 
print(f"Condition rows: {totals['conditions']}") 
print(f"Medication request rows: {totals['medication_requests']}")

