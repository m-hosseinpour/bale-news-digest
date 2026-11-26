from types import SimpleNamespace

import news_importance
import news_summarizer
from open_ai_client_provider import open_ai_client


def _capture_create(monkeypatch):
    """درخواستی که به SDK می‌رود را می‌گیرد و یک پاسخ قابل‌استفاده برمی‌گرداند."""
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        message = SimpleNamespace(content="major")
        return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")])

    monkeypatch.setattr(open_ai_client.chat.completions, "create", fake_create)
    return captured


def test_importance_never_leaves_stream_unset(monkeypatch):
    """۹router نبودِ stream را استریم می‌خواند و پاسخ JSON زیر هدر
    event-stream را خالی می‌بیند؛ بعد مدل سالم combo را رد می‌کند و روی
    بک‌اند خراب می‌افتد. این تست همان قرارداد را می‌بندد."""
    captured = _capture_create(monkeypatch)

    news_importance._request_importance("خبری برای سنجش اهمیت")

    assert captured["stream"] is False


def test_summary_never_leaves_stream_unset(monkeypatch):
    captured = _capture_create(monkeypatch)

    news_summarizer._request_summary("یک خبر برای خلاصه‌سازی")

    assert captured["stream"] is False
