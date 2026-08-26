from streamlit.testing.v1 import AppTest


def test_streamlit_app_renders_and_processes_sample():
    app = AppTest.from_file("streamlit_app.py").run(timeout=20)
    assert not app.exception

    submit = next(button for button in app.button if button.label == "Xử lý batch")
    submit.click()
    app.run(timeout=20)

    assert not app.exception
    assert app.success[0].value.startswith("Đã xử lý batch")
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["Fetched"] == "1"
    assert metrics["Review"] == "1"
