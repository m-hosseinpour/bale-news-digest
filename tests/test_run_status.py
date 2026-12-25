import json
from datetime import UTC, datetime

import pytest

import main


def test_main_writes_success_status(monkeypatch, tmp_path):
    status_path = tmp_path / "data" / "last_run.json"
    monkeypatch.setattr(main, "RUN_STATUS_PATH", str(status_path))
    monkeypatch.setattr(main, "run_once", lambda: None)

    main.main()

    record = json.loads(status_path.read_text(encoding="utf-8"))
    assert record["ok"] is True
    assert "error" not in record
    assert datetime.fromisoformat(record["ts"]).tzinfo == UTC


def test_main_writes_failure_status_and_reraises(monkeypatch, tmp_path):
    status_path = tmp_path / "data" / "last_run.json"
    monkeypatch.setattr(main, "RUN_STATUS_PATH", str(status_path))

    def boom():
        raise RuntimeError("تماس با مدل ناموفق بود\nخط دوم")

    monkeypatch.setattr(main, "run_once", boom)

    with pytest.raises(RuntimeError):
        main.main()

    record = json.loads(status_path.read_text(encoding="utf-8"))
    assert record["ok"] is False
    assert record["error"] == "تماس با مدل ناموفق بود خط دوم"


def test_status_error_is_capped(monkeypatch, tmp_path):
    status_path = tmp_path / "last_run.json"
    monkeypatch.setattr(main, "RUN_STATUS_PATH", str(status_path))

    main.write_run_status(False, "x" * 1000)

    record = json.loads(status_path.read_text(encoding="utf-8"))
    assert len(record["error"]) == main.STATUS_ERROR_CHARS


def test_empty_status_path_disables_writing(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "RUN_STATUS_PATH", "")

    main.write_run_status(False, "خطا")
