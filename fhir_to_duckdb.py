import json
from pathlib import Path
from collections import Counter

# locate the folder
project_folder = Path(__file__).resolve().parent
data_folder = project_folder / "output" / "fhir"

# test: select Adam's file
files = list(data_folder.glob("Adam631_Bogisich202_*.json"))

if len(files) != 1:
    raise ValueError(f"Expected one Adam File, found {len(files)}")

# Read the Json file
with files[0].open("r", encoding="utf-8") as file:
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

for resource_type in ["Patient", "Observation", "Condition", "Encounter"]:
    print(f"{resource_type}: {counts[resource_type]}")

# map the observation codes to readable names
measurement_codes = {
    "4548-4": "HbA1c",
    "2339-0": "Glucose"
}

# map patient references to patient IDs
patient_lookup = {}

for entry in bundle.get("entry", []):
    resource = entry.get("resource", {})

    if resource.get("resourceType") == "Patient":
        patient_id = resource["id"]

        if entry.get("fullUrl"):
            patient_lookup[entry["fullUrl"]] = patient_id

        patient_lookup[f"Patient/{patient_id}"] = patient_id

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
        "abatemate_date": resource.get("abatementDateTime"),
    }

    patients.append(patient_row)

print(f"\nExtracted patients: {len(patients)}")

if patients:
    print(patients[0])