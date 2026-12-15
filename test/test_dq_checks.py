import numpy as np
import pandas as pd
import pytest

from dq_checks import build_quality_summary, profile_data, run_checks


@pytest.fixture
def clean_shots():
    return pd.DataFrame({
        "source_row_id": [1, 2, 3], "shot_id_number": [101, 102, 103],
        "is_goal": [0, 1, 0], "remaining_sec": [0, 30, 59],
        "remaining_min": [1, 2, 3], "distance_of_shot": [5.0, 10.0, 15.0],
        "power_of_shot": [1, 4, 7], "knockout_match": [0, 1, 0],
        "type_of_shot": ["jump shot", None, "layup"],
        "type_of_combined_shot": [None, "shot - 2", None],
    })


def get_rule(checks, rule_id):
    rows = checks.loc[checks.rule_id == rule_id]
    assert len(rows) == 1, f"Expected one result for {rule_id}"
    return rows.iloc[0]


def test_profile_data_reports_statistics():
    profile = profile_data(pd.DataFrame({"player": ["A", "B", None], "points": [2, 2, 4]})).set_index("column")
    assert profile.loc["player", "records"] == 3
    assert profile.loc["player", "missing"] == 1
    assert profile.loc["player", "missing_pct"] == pytest.approx(33.33)
    assert profile.loc["points", "distinct"] == 2


def test_profile_data_handles_empty_dataframe():
    profile = profile_data(pd.DataFrame(columns=["a", "b"]))
    assert set(profile.column) == {"a", "b"}
    assert (profile.records == 0).all()
    assert (profile.missing_pct == 0.0).all()


def test_valid_rows_pass_domain_rules_and_mutually_exclusive_shot_type(clean_shots):
    checks = run_checks(clean_shots)
    for rule_id in ["VAL_001", "VAL_002", "VAL_003", "VAL_004", "VAL_005", "VAL_006", "UNI_001"]:
        assert get_rule(checks, rule_id).status == "PASS"
    assert get_rule(checks, "COMP_SHOT_TYPE").failed_records == 0
    assert not checks.rule_name.str.contains(
        r"Missing values in type_of_shot|Missing values in type_of_combined_shot"
    ).any()


@pytest.mark.parametrize(("column", "bad_value", "rule_id"), [
    ("is_goal", 2, "VAL_001"),
    ("remaining_sec", 60, "VAL_002"),
    ("remaining_min", -1, "VAL_003"),
    ("distance_of_shot", -0.1, "VAL_004"),
    ("power_of_shot", 8, "VAL_005"),
    ("knockout_match", 3, "VAL_006"),
])
def test_domain_rules_flag_invalid_values(clean_shots, column, bad_value, rule_id):
    clean_shots.loc[0, column] = bad_value
    result = get_rule(run_checks(clean_shots), rule_id)
    assert result.status == "FAIL"
    assert result.failed_records == 1
    assert result.applicable_records == 3


def test_null_values_are_not_domain_rule_failures(clean_shots):
    clean_shots.loc[0, "is_goal"] = np.nan
    result = get_rule(run_checks(clean_shots), "VAL_001")
    assert result.status == "PASS"
    assert result.failed_records == 0


def test_shot_type_pair_fails_only_when_both_are_missing(clean_shots):
    clean_shots.loc[1, ["type_of_shot", "type_of_combined_shot"]] = [None, None]
    result = get_rule(run_checks(clean_shots), "COMP_SHOT_TYPE")
    assert result.status == "WARNING"
    assert result.failed_records == 1


def test_duplicate_shot_ids_are_reported(clean_shots):
    clean_shots.loc[2, "shot_id_number"] = 102
    result = get_rule(run_checks(clean_shots), "UNI_001")
    assert result.status == "FAIL"
    assert result.failed_records == 2


def test_duplicate_source_column_mismatch_is_reported(clean_shots):
    clean_shots["remaining_sec.1"] = [0, 31, 59]
    result = get_rule(run_checks(clean_shots), "CMP_004")
    assert result.status == "WARNING"
    assert result.failed_records == 1
    assert "remaining_sec.1" in result.description


def test_duplicate_source_comparison_ignores_null_pairs(clean_shots):
    clean_shots["remaining_sec.1"] = [np.nan, 30, 59]
    result = get_rule(run_checks(clean_shots), "CMP_004")
    assert result.status == "PASS"
    assert result.failed_records == 0


def test_missingness_is_warning_and_includes_sample_rows(clean_shots):
    clean_shots["team_id"] = [np.nan, 1, 1]
    result = run_checks(clean_shots).query("rule_name == 'Missing values in team_id'").iloc[0]
    assert result.severity == "WARNING"
    assert result.failed_records == 1
    assert isinstance(result.sample_rows, pd.DataFrame)
    assert len(result.sample_rows) == 1


def test_quality_score_excludes_completeness_rules():
    checks = pd.DataFrame({
        "rule_id": ["COMP_001", "VAL_001", "VAL_002"],
        "severity": ["WARNING", "ERROR", "ERROR"],
        "status": ["WARNING", "PASS", "FAIL"],
        "failed_records": [5, 0, 2],
    })
    summary = build_quality_summary(checks)
    assert summary["quality_score"] == pytest.approx(50.0)
    errors = summary["dimensions"].set_index("severity").loc["ERROR"]
    assert errors.rules == 2
    assert errors.failed_rules == 1
    assert errors.failed_records == 2


def test_quality_summary_is_nan_when_only_completeness_rules_exist():
    checks = pd.DataFrame({
        "rule_id": ["COMP_001"], "severity": ["WARNING"],
        "status": ["WARNING"], "failed_records": [4],
    })
    summary = build_quality_summary(checks)
    assert np.isnan(summary["quality_score"])
    assert not summary["dimensions"].empty


def test_run_checks_returns_empty_result_for_empty_schema():
    checks = run_checks(pd.DataFrame())
    assert checks.empty
    assert {"rule_id", "rule_name", "status", "failed_records", "sample_rows"}.issubset(checks.columns)


def test_run_checks_returns_empty_result_when_no_known_rules_apply():
    assert run_checks(pd.DataFrame({"unclassified_field": ["x", "y"]})).empty
