from pathlib import Path
import pandas as pd
import streamlit as st
import plotly.express as px

from dq_checks import profile_data, run_checks, build_quality_summary

st.set_page_config(
    page_title="Streamflake | Data Quality Portfolio",
    page_icon="📊",
    layout="wide",
)

st.title("📊 Streamflake — Data Quality Portfolio")
st.caption("A reusable data-quality monitor for the YDS shots dataset.")

@st.cache_data(show_spinner=False)
def load_local_csv(path: str) -> pd.DataFrame:
    # Preserve the CSV's duplicate headers as Pandas' .1-suffixed names.
    return pd.read_csv(path)

def load_snowflake() -> pd.DataFrame:
    """Load curated data from Snowflake; supports SiS and local Streamlit."""
    try:
        from snowflake.snowpark.context import get_active_session
        session = get_active_session()
        return session.table("DQ_PORTFOLIO.DQ.CLEAN_SHOTS").to_pandas()
    except Exception:
        pass

    try:
        conn = st.connection("snowflake")
        return conn.query(
            "SELECT * FROM DQ_PORTFOLIO.DQ.CLEAN_SHOTS",
            ttl=300,
        )
    except Exception as exc:
        st.error(f"Could not connect to Snowflake: {exc}")
        st.stop()

with st.sidebar:
    st.header("Data source")
    source = st.radio("Load data from", ["Uploaded/local CSV", "Snowflake"])
    if source == "Uploaded/local CSV":
        uploaded = st.file_uploader("Upload CSV", type=["csv"])
        default_path = Path("data/raw/yds_data.csv")
        if uploaded is not None:
            df = pd.read_csv(uploaded)
            st.caption("Using uploaded file.")
        elif default_path.exists():
            df = load_local_csv(str(default_path))
            st.caption(f"Using `{default_path}`.")
        else:
            st.info("Upload yds_data.csv or place it in data/raw/yds_data.csv.")
            st.stop()
    else:
        df = load_snowflake()
        st.caption("Using DQ_PORTFOLIO.DQ.CLEAN_SHOTS.")

# Normalize common Snowflake uppercase column names for the dashboard.
df.columns = [str(c).lower() for c in df.columns]

# The SQL pipeline creates canonical names and keeps duplicate source values
# as *_source_duplicate columns. Local CSV retains Pandas .1 suffixes.
checks = run_checks(df)
profile = profile_data(df)
summary = build_quality_summary(checks)

# Sidebar filters
with st.sidebar:
    st.divider()
    st.header("Filters")
    if "game_season" in df.columns:
        seasons = sorted(df["game_season"].dropna().astype(str).unique())
        selected_seasons = st.multiselect("Season", seasons, default=seasons)
        if selected_seasons:
            df = df[df["game_season"].astype(str).isin(selected_seasons)]
    if "is_goal" in df.columns:
        goal_filter = st.selectbox("Shot outcome", ["All", "Goal", "Miss"])
        if goal_filter == "Goal":
            df = df[df["is_goal"] == 1]
        elif goal_filter == "Miss":
            df = df[df["is_goal"] == 0]

# Re-run checks on filtered data for interactive diagnostics.
checks = run_checks(df)
profile = profile_data(df)
summary = build_quality_summary(checks)

total_rows = len(df)
total_rules = len(checks)
failed_rules = int((checks["status"] == "FAIL").sum()) if total_rules else 0
warning_rules = int((checks["status"] == "WARNING").sum()) if total_rules else 0
quality_score = summary["quality_score"]

k1, k2, k3, k4 = st.columns(4)
k1.metric("Records in view", f"{total_rows:,}")
k2.metric("Rule pass rate", f"{quality_score:.1f}%" if pd.notna(quality_score) else "N/A")
k3.metric("Failed rules", f"{failed_rules:,}")
k4.metric("Warnings", f"{warning_rules:,}")

tabs = st.tabs([
    "Overview", "Data profiling", "Rule results",
    "Discrepancies", "Data preview"
])

with tabs[0]:
    st.subheader("Data health")
    left, right = st.columns([1.2, 1])
    with left:
        if not profile.empty:
            missing = profile.sort_values("missing_pct", ascending=False).head(15)
            fig = px.bar(
                missing, x="column", y="missing_pct",
                title="Missing values by column (%)",
                labels={"missing_pct": "Missing (%)", "column": "Column"},
            )
            fig.update_layout(xaxis_tickangle=-45)
            st.plotly_chart(fig, use_container_width=True)
    with right:
        if not checks.empty:
            counts = checks["status"].value_counts().rename_axis("status").reset_index(name="rules")
            fig = px.pie(counts, names="status", values="rules",
                         title="Validation rule outcomes", hole=0.55)
            st.plotly_chart(fig, use_container_width=True)
    st.subheader("Quality dimensions")
    if not summary["dimensions"].empty:
        st.dataframe(summary["dimensions"], use_container_width=True, hide_index=True)
    st.info(
        "Rule pass rate excludes completeness checks, which are shown separately because "
        "missingness should be interpreted by field and business purpose. This is a diagnostic "
        "indicator, not a certified measure of data accuracy."
    )

with tabs[1]:
    st.subheader("Column profiling")
    st.dataframe(profile, use_container_width=True, hide_index=True)
    numeric = df.select_dtypes(include="number").columns.tolist()
    if numeric:
        selected_numeric = st.selectbox("Numeric distribution", numeric)
        fig = px.histogram(df, x=selected_numeric, nbins=40,
                           title=f"Distribution of {selected_numeric}")
        st.plotly_chart(fig, use_container_width=True)
    categorical = df.select_dtypes(include=["object", "category"]).columns.tolist()
    if categorical:
        selected_cat = st.selectbox("Categorical distribution", categorical)
        top_values = df[selected_cat].fillna("<NULL>").astype(str).value_counts().head(20)
        cat_df = top_values.rename_axis("value").reset_index(name="records")
        fig = px.bar(cat_df, x="value", y="records",
                     title=f"Top values: {selected_cat}")
        fig.update_layout(xaxis_tickangle=-45)
        st.plotly_chart(fig, use_container_width=True)

with tabs[2]:
    st.subheader("Validation results")
    st.dataframe(checks, use_container_width=True, hide_index=True)
    csv = checks.to_csv(index=False).encode("utf-8")
    st.download_button("Download rule results", csv, "dq_rule_results.csv", "text/csv")

with tabs[3]:
    st.subheader("Discrepancy explorer")
    failing = checks[checks["status"].isin(["FAIL", "WARNING"])]
    if failing.empty:
        st.success("No failed or warning rules in the current filtered view.")
    else:
        chosen_rule = st.selectbox("Select a rule", failing["rule_id"].tolist(),
                                   format_func=lambda x: f"{x} — {failing.loc[failing.rule_id == x, 'rule_name'].iloc[0]}")
        detail = failing[failing["rule_id"] == chosen_rule].iloc[0]
        st.write(detail["description"])
        issue_df = detail["sample_rows"]
        if isinstance(issue_df, pd.DataFrame) and not issue_df.empty:
            st.dataframe(issue_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download discrepancy sample",
                issue_df.to_csv(index=False).encode("utf-8"),
                f"{chosen_rule.lower()}_discrepancies.csv",
                "text/csv",
            )
        else:
            st.caption("No row-level sample is available for this rule.")

with tabs[4]:
    st.subheader("Current data preview")
    st.caption(f"{len(df):,} records · {len(df.columns)} columns")
    st.dataframe(df.head(500), use_container_width=True, hide_index=True)
    st.download_button(
        "Download current filtered data",
        df.to_csv(index=False).encode("utf-8"),
        "filtered_shots.csv",
        "text/csv",
    )
