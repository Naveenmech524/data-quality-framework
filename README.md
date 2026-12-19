# Data Quality Framework | Retail Orders

A configurable Python and BigQuery portfolio demonstration that validates synthetic retail order batches before downstream ingestion. This is original practice code and synthetic data, not a production system or a copy of client data.

![Data quality architecture](architecture.png)

## 1. Business objective

Prevent incomplete, invalid, duplicate, stale or unmatched orders from entering downstream analytics. Retain good records as a candidate dataset, quarantine bad rows with the exact rule and field, and produce a machine-readable quality report. A batch is eligible for loading only when its quality gate passes.

## 2. Architecture

CSV orders + customer reference + JSON rules → Python quality engine → clean candidate CSV + rejected JSONL + audit report → quality gate. A passing gate permits a downstream consumer to load the candidate data; a failing gate blocks that stage via exit code 2. This example does not actually run a downstream load. Separately, GoogleSQL scripts demonstrate equivalent quality checks on raw BigQuery tables.

## 3. Repository structure

| Path | Purpose |
|---|---|
| main.py | CLI, CSV workflow, outputs, gate exit status |
| quality_engine.py | Config-driven validation, format checks and metrics |
| config/rules.json | Required fields, uniqueness, ranges, allowed values, freshness, reference and threshold |
| data/orders.csv | Synthetic input with 18 records and deliberate quality issues |
| data/customers.csv | Five valid customer reference IDs |
| sql/01_create_tables.sql | Raw BigQuery tables |
| sql/02_validation.sql | Validated view with error arrays |
| sql/03_quality_report.sql | Batch score, rule counts and quarantine query |
| sql/04_quality_gate.sql | BigQuery assertion and eligible clean rows |
| tests/test_quality_engine.py | Automated unit and integration tests |
| example_output/ | Generated candidate data, quarantine, report and clean recheck |
| .github/workflows/quality-tests.yml | Proposed GitHub Actions CI to run tests and gate examples |
| architecture.png / architecture.dot | Architecture image and editable Graphviz source |

## 4. Quality dimensions

| Dimension | Demo rule |
|---|---|
| Completeness | All seven fields required |
| Validity | IDs match configured formats; quantity 1–1000; positive amount of at most 100000 with up to two decimal places; valid dates, currencies and statuses |
| Uniqueness | Each nonempty order ID appears once; all records sharing a duplicate ID are rejected |
| Integrity | Customer ID exists in the supplied reference CSV |
| Freshness | Order date is between 0 and 30 days before the fixed evaluation date of 2026-01-31; future dates rejected |

All values are trimmed before checks; matching is case sensitive. Optional blank fields skip further checks, but required blanks fail completeness. A row may fail more than one rule; rule failure counts may exceed rejected row counts. Dimension counts measure distinct affected rows within each dimension (a row may be counted in several dimensions). Amounts use exact Python Decimal checks. The engine does not convert currencies or perform financial analysis. Empty batches fail the gate.

## 5. Run locally

Python 3.10+ is sufficient. No third-party packages, Google Cloud account or credentials are required. Open a terminal in the repository root:

```bash
python -m unittest discover -s tests -v
python main.py --input data/orders.csv --reference data/customers.csv --config config/rules.json --output output
```

The dirty sample **intentionally returns exit code 2** after generating outputs. This is expected, not a crash. Reports are still written for investigation. Other unhandled input/configuration errors (e.g., wrong CSV header or malformed field count) fail the entire batch with a nonzero exit status and should not be treated as a normal quarantine result.

| Sample outcome | Result |
|---|---:|
| Input records | 18 |
| Accepted candidate records | 8 |
| Rejected records | 10 |
| Batch pass rate | 44.44% |
| Required pass rate | 90% |
| Gate | FAIL |

Inspect `output/quality_report.json`, `output/rejected_orders.jsonl` and `output/clean_orders.csv`. To recheck the clean candidate with the same rules, run:

```bash
python main.py --input output/clean_orders.csv --output output/clean-check
```

That demonstration returns exit code 0 and a 100% score across 8 rows. In production, dropping rejected rows alone is not reconciliation; investigate and address root causes before authorizing a new batch.

### Quality gate semantics

PASS means the input is nonempty and the **unrounded** accepted-record percentage meets or exceeds the configured threshold. FAIL means the output candidate is not approved for downstream ingestion. A downstream orchestrator should proceed only on exit code 0 and current-run evidence. Output files are overwritten at the requested path; use a new run directory in a real workflow. Do not rely on a stale report after a failed execution.

## 6. Optional BigQuery implementation

The SQL scripts mirror the included sample rule values manually; they are not generated dynamically from JSON. Update both the config and SQL when changing a rule. The Google Cloud scripts have not been executed against a live GCP project.

Prerequisites: authorized sandbox GCP project, BigQuery API, Google Cloud CLI (`bq`), billing/free-tier access, and scoped permissions to create the demo dataset/tables, load and query data. Use only synthetic CSVs. Never commit credentials. The SQL defaults to the US location. Change all location settings together if necessary.

From Cloud Shell or Bash, replace the project ID and run:

```bash
PROJECT_ID=your-gcp-project-id
sed "s/YOUR_PROJECT_ID/$PROJECT_ID/g" sql/01_create_tables.sql | bq --project_id="$PROJECT_ID" --location=US query --use_legacy_sql=false
bq --project_id="$PROJECT_ID" --location=US load --replace --source_format=CSV --skip_leading_rows=1 "$PROJECT_ID:data_quality_demo.orders_raw" data/orders.csv
bq --project_id="$PROJECT_ID" --location=US load --replace --source_format=CSV --skip_leading_rows=1 "$PROJECT_ID:data_quality_demo.customers" data/customers.csv
sed "s/YOUR_PROJECT_ID/$PROJECT_ID/g" sql/02_validation.sql | bq --project_id="$PROJECT_ID" --location=US query --use_legacy_sql=false
sed "s/YOUR_PROJECT_ID/$PROJECT_ID/g" sql/03_quality_report.sql | bq --project_id="$PROJECT_ID" --location=US query --use_legacy_sql=false
sed "s/YOUR_PROJECT_ID/$PROJECT_ID/g" sql/04_quality_gate.sql | bq --project_id="$PROJECT_ID" --location=US query --use_legacy_sql=false
```

Warning: the two `--replace` commands overwrite the specified **demo raw tables**; do not use an existing shared or production dataset. The last command should fail on the supplied dirty input. If using the console, replace the project placeholder, create tables, load CSV files with header skipped, and run the remaining files in order. Use the precreated STRING schema so invalid values reach SQL checks rather than failing type conversion on ingestion. No actual downstream table is written by the assertion. Cloud resources may incur charges; clean up only resources you create for this demo.

## 7. Continuous integration

The included GitHub Actions workflow runs the unit suite, checks that the dirty sample returns code 2, and checks that the clean candidate returns code 0. The workflow has not run on GitHub yet. Upload the hidden .github directory with the rest of the files if you want to enable it.

## 8. Verification and limitations

- 17 local automated tests passed; they cover missing fields, value formats, duplicates, reference errors, date boundaries, threshold logic, failed CSV/configuration and end-to-end outputs.
- The sample dirty and clean runs were both executed locally. The local tests use Python 3.12.
- BigQuery queries, cloud IAM, GitHub Actions execution and any downstream production integration have not been tested.
- This framework holds a small batch in memory. For large volumes, use a managed/distributed processing approach and persisted keys. Quality rules here cover five dimensions; real accuracy against authoritative business systems, orchestration, alerting, privacy controls, lineage and recovery need separate design.
- The reference date and 90% gate are deliberately fixed sample choices. Configure them for your scenario. Reject outputs preserve synthetic values; in real settings, restrict and redact sensitive values.

## 9. Interview discussion

- **How do you handle bad data?** Identify the rule, write to quarantine and record an audit report.
- **How do you prevent duplicates?** Count occurrences of the business key; reject every copy when the key is ambiguous.
- **What is a quality gate?** A threshold check that stops downstream processing when data is unacceptable.
- **How do you monitor quality?** Compare report metrics across runs; add alerts and root-cause investigation in a production design.
- **Why raw STRING columns?** Preserve invalid source values so SQL can identify them safely before type conversion.
