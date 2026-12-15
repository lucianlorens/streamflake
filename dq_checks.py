import pandas as pd
import numpy as np

def _col(df, *names):
    for name in names:
        if name in df.columns:
            return name
    return None

def profile_data(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for col in df.columns:
        s = df[col]
        rows.append({
            "column": col,
            "dtype": str(s.dtype),
            "records": len(s),
            "missing": int(s.isna().sum()),
            "missing_pct": round(float(s.isna().mean() * 100), 2) if len(s) else 0.0,
            "distinct": int(s.nunique(dropna=True)),
        })
    return pd.DataFrame(rows).sort_values("missing_pct", ascending=False)

def _make_check(rule_id, rule_name, column, severity, description, mask, df):
    mask = pd.Series(mask, index=df.index).fillna(False).astype(bool)
    failed = int(mask.sum())
    applicable = (
        len(df) if rule_id == "COMP_SHOT_TYPE"
        else int(df[column].notna().sum()) if column in df.columns
        else len(df)
    )
    status = "FAIL" if failed else "PASS"
    if severity == "WARNING" and failed:
        status = "WARNING"
    sample_cols = [c for c in [
        "source_row_id", "shot_id_number", "match_event_id", "match_id",
        "team_id"
    ] if c in df.columns]
    # Include the canonical field and any retained duplicate-source variant
    # so discrepancy rows show both sides of the comparison.
    sample_cols += [c for c in df.columns if c == column or c.startswith(column + ".")
                    or c.startswith(column + "_source_duplicate")]
    sample_cols = list(dict.fromkeys(sample_cols))
    sample = df.loc[mask, sample_cols].head(250).copy()
    return {
        "rule_id": rule_id,
        "rule_name": rule_name,
        "column": column,
        "severity": severity,
        "status": status,
        "failed_records": failed,
        "applicable_records": applicable,
        "failure_pct": round(failed / applicable * 100, 2) if applicable else 0.0,
        "description": description,
        "sample_rows": sample,
    }

def run_checks(df: pd.DataFrame) -> pd.DataFrame:
    results = []
    n = len(df)

    # Completeness checks: report as warnings because nulls may be intentional
    # or represent records requiring business review.
    mutually_exclusive_shot_type_fields = {
        "type_of_shot", "type_of_combined_shot"
    }
    for col in df.columns:
        if col in ["source_row_id"] or col in mutually_exclusive_shot_type_fields:
            continue
        missing = df[col].isna()
        if missing.any():
            results.append(_make_check(
                f"COMP_{len(results)+1:03d}", f"Missing values in {col}",
                col, "WARNING", f"{int(missing.sum())} records have no value for {col}.",
                missing, df
            ))

    # The source uses two mutually exclusive shot-type representations.
    # Neither field should be judged incomplete individually; the pair is
    # incomplete only when both are null.
    shot_type_a = _col(df, "type_of_shot")
    shot_type_b = _col(df, "type_of_combined_shot")
    if shot_type_a and shot_type_b:
        mask = df[shot_type_a].isna() & df[shot_type_b].isna()
        results.append(_make_check(
            "COMP_SHOT_TYPE", "At least one shot type representation",
            shot_type_a, "WARNING",
            "A record should contain either type_of_shot or type_of_combined_shot.",
            mask, df
        ))

    goal = _col(df, "is_goal")
    if goal:
        s = pd.to_numeric(df[goal], errors="coerce")
        mask = s.notna() & ~s.isin([0, 1])
        results.append(_make_check("VAL_001", "Goal flag must be 0 or 1", goal,
                                   "ERROR", "Non-null values must be binary.", mask, df))

    sec = _col(df, "remaining_sec")
    if sec:
        s = pd.to_numeric(df[sec], errors="coerce")
        mask = s.notna() & ~s.between(0, 59)
        results.append(_make_check("VAL_002", "Remaining seconds in [0, 59]", sec,
                                   "ERROR", "Seconds should be between 0 and 59.", mask, df))

    minute = _col(df, "remaining_min")
    if minute:
        s = pd.to_numeric(df[minute], errors="coerce")
        mask = s.notna() & (s < 0)
        results.append(_make_check("VAL_003", "Remaining minutes non-negative", minute,
                                   "ERROR", "Minutes should not be negative.", mask, df))

    distance = _col(df, "distance_of_shot")
    if distance:
        s = pd.to_numeric(df[distance], errors="coerce")
        mask = s.notna() & (s < 0)
        results.append(_make_check("VAL_004", "Shot distance non-negative", distance,
                                   "ERROR", "Shot distance should not be negative.", mask, df))

    power = _col(df, "power_of_shot")
    if power:
        s = pd.to_numeric(df[power], errors="coerce")
        mask = s.notna() & ~s.between(1, 7)
        results.append(_make_check("VAL_005", "Power of shot in [1, 7]", power,
                                   "ERROR", "Observed source values suggest a 1–7 range; confirm domain semantics.", mask, df))

    knockout = _col(df, "knockout_match")
    if knockout:
        s = pd.to_numeric(df[knockout], errors="coerce")
        mask = s.notna() & ~s.isin([0, 1])
        results.append(_make_check("VAL_006", "Knockout flag must be binary", knockout,
                                   "ERROR", "Non-null values must be 0 or 1.", mask, df))

    shot_id = _col(df, "shot_id_number")
    if shot_id:
        s = df[shot_id]
        mask = s.notna() & s.duplicated(keep=False)
        results.append(_make_check("UNI_001", "Shot ID uniqueness", shot_id,
                                   "ERROR", "Repeated shot identifiers are potential duplicate business records.", mask, df))

    # Duplicate-source comparison checks, only when both columns are available.
    duplicate_pairs = [
        ("remaining_min", ("remaining_min_source_duplicate", "remaining_min.1"), "CMP_001"),
        ("power_of_shot", ("power_of_shot_source_duplicate", "power_of_shot.1"), "CMP_002"),
        ("knockout_match", ("knockout_match_source_duplicate", "knockout_match.1"), "CMP_003"),
        ("remaining_sec", ("remaining_sec_source_duplicate", "remaining_sec.1"), "CMP_004"),
        ("distance_of_shot", ("distance_of_shot_source_duplicate", "distance_of_shot.1"), "CMP_005"),
    ]
    for canonical, duplicate_candidates, rule_id in duplicate_pairs:
        duplicate = next((name for name in duplicate_candidates if name in df.columns), None)
        if canonical in df.columns and duplicate:
            a = pd.to_numeric(df[canonical], errors="coerce")
            b = pd.to_numeric(df[duplicate], errors="coerce")
            mask = a.notna() & b.notna() & ~np.isclose(a, b, equal_nan=False)
            results.append(_make_check(
                rule_id, f"Conflicting duplicate source field: {canonical}",
                canonical, "WARNING",
                f"Both source columns are populated but differ. Compare {canonical} with {duplicate}.",
                mask, df
            ))

    if not results:
        return pd.DataFrame(columns=[
            "rule_id","rule_name","column","severity","status",
            "failed_records","applicable_records","failure_pct","description","sample_rows"
        ])
    return pd.DataFrame(results)

def build_quality_summary(checks: pd.DataFrame) -> dict:
    if checks.empty:
        return {"quality_score": np.nan, "dimensions": pd.DataFrame()}
    # Keep completeness visible as its own dimension: many nulls are warnings,
    # and counting each nullable column as a binary failed rule distorts the score.
    scored = checks[~checks["rule_id"].astype(str).str.startswith("COMP_")]
    passed = int((scored["status"] == "PASS").sum())
    total = len(scored)
    score = passed / total * 100 if total else np.nan
    dimensions = checks.groupby("severity", dropna=False).agg(
        rules=("rule_id", "count"),
        failed_rules=("status", lambda x: int((x != "PASS").sum())),
        failed_records=("failed_records", "sum"),
    ).reset_index()
    return {"quality_score": score, "dimensions": dimensions}
