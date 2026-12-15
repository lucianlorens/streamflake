# Streamflake — Data Quality Portfolio

A starter application for profiling and monitoring the YDS shots CSV, with a Snowflake landing and validation pipeline.

## Contents

- `app.py` — Streamlit dashboard.
- `dq_checks.py` — reusable profiling and validation logic for local CSV mode.
- `sql/01_snowflake_pipeline.sql` — Snowflake landing, typed curated table and SQL rule results.
- `data/raw/yds_data.csv` — supplied source dataset.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

The app loads `data/raw/yds_data.csv` by default. You can also upload a CSV in the sidebar.

## Snowflake setup

1. Open a Snowflake worksheet and run `sql/01_snowflake_pipeline.sql` up to the `COPY INTO` statement.
2. Upload the CSV to the internal stage. Example with SnowSQL:

   ```sql
   PUT file://<absolute-local-path>/yds_data.csv
     @DQ_PORTFOLIO.DQ.YDS_STAGE
     AUTO_COMPRESS=TRUE
     OVERWRITE=TRUE;
   ```

3. Run the `COPY INTO` statement.
4. Run the remaining SQL to create `CLEAN_SHOTS`, `DQ_RESULTS`, and `DQ_RESULTS_ENRICHED`.
5. In Streamlit, choose **Snowflake** as the data source.

The SQL uses generic positional landing columns (`C001` ... `C028`) because the CSV has repeated header names. It retains the five repeated fields as `*_SOURCE_DUPLICATE` columns instead of silently discarding them.

### Snowflake Streamlit connection

For a Streamlit app running inside Snowflake, the app attempts to use `get_active_session()`.

For local Streamlit, copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`, fill in your account details, and use the Snowflake connection.

Never commit credentials or secrets to GitHub.

## Important data caveats

- The file has 30,697 data rows and 28 source columns, including an exported index.
- Five column names are duplicated in the original CSV header.
- The duplicate columns disagree on a material number of populated rows. The pipeline retains both versions for diagnosis.
- `team_name` is `Manchester United` while `team_id` is constant at `1610612747`, and `home/away` values use `MANU` against NBA opponent abbreviations. Treat this as a source metadata inconsistency requiring business confirmation; do not auto-correct it.
- The first occurrence of each repeated field is used as the canonical field only as a provisional choice. Confirm this with the data owner before production use.
- The dashboard's rule pass-rate excludes completeness checks; missingness is profiled separately. It is not a statistical or business-certified accuracy score.

## Next engineering steps

1. Confirm the authoritative version of each duplicated field.
2. Add a persistent execution-history table and scheduled task/procedure.
3. Add row-level failed-record persistence.
4. Parameterize rule definitions and severity.
5. Add automated tests and CI/CD from GitHub to Snowflake.

## Running tests

Install the app and development dependencies:

```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt
```

Run all tests from the project root:

```bash
python -m pytest -v
```

Run each suite independently:

```bash
python -m pytest tests/test_dq_checks.py -v
python -m pytest tests/test_app.py -v
```

The DQ tests use small in-memory DataFrames. The Streamlit tests use
`streamlit.testing.v1.AppTest` and the bundled local CSV; they do not require
Snowflake credentials or a live Snowflake connection.
