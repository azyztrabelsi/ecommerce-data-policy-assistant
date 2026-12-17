from pathlib import Path

from streamlit.testing.v1 import AppTest


APP = Path(__file__).resolve().parents[1] / "frontend" / "app.py"


def test_streamlit_app_renders_without_starting_external_services():
    app = AppTest.from_file(str(APP)).run(timeout=15)

    assert not app.exception
    assert any("E-commerce Data & Policy Assistant" in title.value for title in app.title)
    assert any("Policy document management" in heading.value for heading in app.subheader)
