from pathlib import Path

from streamlit.testing.v1 import AppTest


APP = Path(__file__).resolve().parents[1] / "frontend" / "app.py"


def test_streamlit_app_renders_without_starting_external_services():
    app = AppTest.from_file(str(APP)).run(timeout=15)

    assert not app.exception
    assert any("E-commerce Data & Policy Assistant" in title.value for title in app.title)
    assert any("Policy document management" in heading.value for heading in app.subheader)
    assert [tab.label for tab in app.tabs] == [
        "Assistant",
        "Business Intelligence",
        "Customer Support",
        "Documents",
    ]

    next(button for button in app.button if button.label == "Run business query").click().run(
        timeout=15
    )
    assert any("Enter a business question." in error.value for error in app.error)

    next(button for button in app.button if button.label == "Get support answer").click().run(
        timeout=15
    )
    assert any("Enter the customer's question." in error.value for error in app.error)

    next(
        text_input for text_input in app.text_input if text_input.label == "Order ID (optional)"
    ).set_value("invalid")
    next(
        text_area for text_area in app.text_area if text_area.label == "Customer question"
    ).set_value("Where is my order?")
    next(button for button in app.button if button.label == "Get support answer").click().run(
        timeout=15
    )
    assert any("exactly 32 hexadecimal characters" in error.value for error in app.error)
