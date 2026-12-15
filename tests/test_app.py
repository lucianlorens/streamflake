from pathlib import Path

import pytest
streamlit = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_PATH = PROJECT_ROOT / "app.py"
SAMPLE_CSV = PROJECT_ROOT / "data" / "raw" / "yds_data.csv"


@pytest.mark.skipif(not SAMPLE_CSV.exists(), reason="Bundled sample CSV is not present")
def test_streamlit_app_renders_with_local_sample_data(monkeypatch):
    monkeypatch.chdir(PROJECT_ROOT)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60).run()

    assert not app.exception
    assert any("Streamflake" in item.value for item in app.title)
    assert any(item.value == "Data source" for item in app.header)
    assert any(item.label == "Records in view" for item in app.metric)


@pytest.mark.skipif(not SAMPLE_CSV.exists(), reason="Bundled sample CSV is not present")
def test_streamlit_app_renders_all_dashboard_sections(monkeypatch):
    monkeypatch.chdir(PROJECT_ROOT)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60).run()

    assert not app.exception
    rendered_text = " ".join(
        item.value for collection in (app.subheader, app.caption) for item in collection
    )
    for expected in [
        "Data health", "Column profiling", "Validation results",
        "Discrepancy explorer", "Current data preview",
    ]:
        assert expected in rendered_text

    assert app.radio[0].value == "Uploaded/local CSV"
    assert any(item.label == "Shot outcome" for item in app.selectbox)


@pytest.mark.skipif(not SAMPLE_CSV.exists(), reason="Bundled sample CSV is not present")
def test_outcome_filter_can_be_changed(monkeypatch):
    monkeypatch.chdir(PROJECT_ROOT)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60).run()
    assert not app.exception

    outcome_filter = next(item for item in app.selectbox if item.label == "Shot outcome")
    outcome_filter.select("Goal").run()

    assert not app.exception
    assert outcome_filter.value == "Goal"
