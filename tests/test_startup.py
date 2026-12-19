import sys
import pytest

if sys.platform != "win32":
    pytest.skip("Windows startup", allow_module_level=True)
from scripts import bookleaf_watch as watch

@pytest.fixture
def healthy(monkeypatch, tmp_path):
    monkeypatch.setattr(watch, "state", tmp_path)
    (tmp_path / "heartbeat").touch()
    responses = {8000: dict(status="ok", airtable=True, ollama=True),
                 11434: dict(models=[dict(name="mistral:7b-instruct")]),
                 5678: dict(status="ok"), 7860: True}
    monkeypatch.setattr(watch, "get", lambda port, path: True if path == "/author" else responses[port])
    rows = [(key, name, True, None) for key, name in watch.REQUIRED.items()]
    monkeypatch.setattr(watch, "workflows", lambda: rows)
    return rows

def test_dashboard_evidence(healthy, tmp_path):
    assert watch.report()
    path = tmp_path / "dashboard.txt"
    assert not path.exists()
    assert watch.report(dashboard=True)
    assert "READY" in path.read_text()

def test_missing_workflow(healthy):
    healthy.pop()
    assert not watch.report()

def test_inactive_and_duplicate(healthy):
    key, name, _, _ = healthy.pop()
    healthy.extend([(key, name, False, None), ("draft", name, True, None)])
    assert not watch.report()


def test_only_bookleaf_workflows(healthy, capsys):
    assert set(watch.REQUIRED) == {"BookLeafIntake01", "BookLeafGmail001", "BookLeafRemind01"}
    healthy.extend([("other", "Legacy", True, None), ("draft", "Tutorial", False, None)])
    assert watch.report()
    output = capsys.readouterr().out
    assert "Legacy" not in output and "Tutorial" not in output
    assert all(name in output for name in watch.REQUIRED.values())

def test_author_down_api_up(healthy,monkeypatch,tmp_path):
    monkeypatch.setattr(watch,"portal_ready",lambda:False)
    assert not watch.report(dashboard=True)
    text=(tmp_path/"dashboard.txt").read_text()
    assert "CHECK REQUIRED" in text and "Author Portal    8000    UNAVAILABLE" in text

def test_author_page_identity():
    assert watch.valid_portal((watch.root/"ui"/"author.html").read_bytes())
    assert not watch.valid_portal(b"BookLeaf API running")

def test_chrome_waits_for_portal(healthy,monkeypatch):
    from unittest.mock import Mock
    ready=Mock(side_effect=[False,True])
    launch=Mock()
    monkeypatch.setattr(watch,"portal_ready",ready)
    monkeypatch.setattr(watch.time,"sleep",lambda _:None)
    monkeypatch.setattr(watch.sp,"Popen",launch)
    monkeypatch.setattr(watch.Path,"is_file",lambda self:True)
    assert watch.open_portal()
    assert ready.call_count==2
    launch.assert_called_once()
    assert launch.call_args.args[0][-1]==watch.PORTAL
