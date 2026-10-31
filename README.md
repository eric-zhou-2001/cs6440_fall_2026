# cs6440_fall_2026

### Setup for patients
```
/run_synthea -s 42 -p 100 -a 48-85 -k src/main/resources/keep_modules/keep_diabetes --exporter.years_of_history=0
```

Use preconfiguration with seed = 42 to generate patients with diabetes.