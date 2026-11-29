from pathlib import Path
from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parents[1] / "app.py")


def test_decision_room_user_journey():
    at = AppTest.from_file(APP_PATH, default_timeout=60)
    at.run()
    assert not at.exception

    # Verify initial Equity First render
    assert len(at.metric) >= 4
    assert any("Equity First" in sub.value for sub in at.markdown)

    # Switch to Circularity First and click Run Allocation Duel
    at.radio[0].set_value("circularity_first").run()
    at.button[0].click().run()
    assert not at.exception
    assert any("Circularity First" in sub.value for sub in at.markdown)
