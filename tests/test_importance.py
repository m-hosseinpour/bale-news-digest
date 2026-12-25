import pytest

import news_collector
import news_importance
import main
import open_ai_client_provider
from model import Importance, NewsPost
from news_importance import ModelUnavailableError, _match_importance, judge_importance
from open_ai_client_provider import ModelAnswer
from types import SimpleNamespace


def _answer(text, finish_reason="stop"):
    return ModelAnswer(text, finish_reason)


# ---------- _match_importance ----------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("major", Importance.MAJOR),
        ("normal", Importance.NORMAL),
        ("trivial", Importance.TRIVIAL),
        ("Major", Importance.MAJOR),
        ("Normal.", Importance.NORMAL),
        ("  trivial  ", Importance.TRIVIAL),
        ("This is a major news event.", Importance.MAJOR),
        ("I would say: normal\n", Importance.NORMAL),
    ],
)
def test_match_importance_accepts_weak_model_forms(raw, expected):
    assert _match_importance(raw) is expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "majority",  # باید کل‌واژه باشد، نه زیررشته
        "triviality",
        "关于这个问题，我没有相关信息",
        "no answer",
        # نفی: مدل با رد کردن یک برچسب، همان برچسب را به ما می‌دهد. خواندنش
        # یعنی حذف خبری که مدل گفته کمارزش نیست.
        "not trivial",
        "This is not trivial; it is a war escalation",
        "not normal",
    ],
)
def test_match_importance_rejects_unparseable(raw):
    assert _match_importance(raw) is None


def test_match_importance_reads_the_label_after_a_negated_one():
    assert _match_importance("not normal, this is major") is Importance.MAJOR
    assert _match_importance("normal, not trivial") is Importance.NORMAL


# ---------- judge_importance ----------

CHINESE_REFUSAL = "关于这个问题，我没有相关信息，您可以尝试问我其它问题，我会尽力为您解答~"


def test_importance_empty_response_is_retried_then_succeeds(monkeypatch):
    monkeypatch.setattr(news_importance.time, "sleep", lambda _s: None)

    calls = {"n": 0}

    def flaky(_text, _published_ms=None):
        calls["n"] += 1
        return _answer(None, None) if calls["n"] < 3 else _answer("major")

    monkeypatch.setattr(news_importance, "_request_importance", flaky)

    assert judge_importance("خبری برای سنجش اهمیت") is Importance.MAJOR
    assert calls["n"] == 3


def test_importance_label_less_response_is_retried_then_succeeds(monkeypatch):
    monkeypatch.setattr(news_importance.time, "sleep", lambda _s: None)

    calls = {"n": 0}

    def off_script(_text, _published_ms=None):
        calls["n"] += 1
        return _answer(CHINESE_REFUSAL) if calls["n"] < 2 else _answer("trivial")

    monkeypatch.setattr(news_importance, "_request_importance", off_script)

    assert judge_importance("خبری برای سنجش اهمیت") is Importance.TRIVIAL
    assert calls["n"] == 2


def test_importance_persistent_bad_response_raises_after_retries(monkeypatch):
    monkeypatch.setattr(news_importance.time, "sleep", lambda _s: None)

    calls = {"n": 0}

    def always_empty(_text, _published_ms=None):
        calls["n"] += 1
        return _answer(None, None)

    monkeypatch.setattr(news_importance, "_request_importance", always_empty)

    with pytest.raises(RuntimeError):
        judge_importance("خبری برای سنجش اهمیت")

    assert calls["n"] == news_importance.MAX_BAD_RESPONSE_RETRIES + 1


def test_unusable_answer_is_logged_with_the_raw_output(monkeypatch, capsys):
    """پاسخ بی‌برچسب باید با متن خام خودش لاگ شود.

    بدون این، شکست سنجش هیچ ردی از خودش جا نمی‌گذاشت: فقط «بدون برچسب
    معتبر» چاپ می‌شد و معلوم نبود مدل چه گفته بود (۲۵ سپتامبر: بکاند خراب
    پاسخ ۴۰۹۶ توکنی خارج از نقش می‌داد و هیچ‌جا دیده نمی‌شد).
    """
    monkeypatch.setattr(news_importance.time, "sleep", lambda _s: None)

    runaway = "این خبر ورزشی است و اهمیت آن ..." * 5
    monkeypatch.setattr(
        news_importance,
        "_request_importance",
        lambda _t, _published_ms=None: _answer(runaway, "length"),
    )

    with pytest.raises(RuntimeError) as excinfo:
        judge_importance("خبری برای سنجش اهمیت")

    output = capsys.readouterr().out
    assert "finish_reason=length" in output
    assert runaway[:50] in output
    # همان توصیف باید در پیام استثنا هم باشد، چون collector آن را لاگ می‌کند.
    assert "finish_reason=length" in str(excinfo.value)


def test_huge_raw_answer_is_truncated_in_the_log(monkeypatch, capsys):
    monkeypatch.setattr(news_importance.time, "sleep", lambda _s: None)

    huge = "ب" * 20_000
    monkeypatch.setattr(
        news_importance,
        "_request_importance",
        lambda _t, _published_ms=None: _answer(huge, "length"),
    )

    with pytest.raises(RuntimeError):
        judge_importance("خبری برای سنجش اهمیت")

    output = capsys.readouterr().out
    assert len(output) < open_ai_client_provider.RAW_ANSWER_LOG_CHARS * 20
    assert open_ai_client_provider.RAW_ANSWER_LOG_CHARS < len(huge)


def test_importance_transport_error_is_retried_then_succeeds(monkeypatch):
    """یک تپق شبکه‌ای نباید همان لحظه به fail-open (ارسال) برسد."""
    monkeypatch.setattr(news_importance.time, "sleep", lambda _s: None)

    calls = {"n": 0}

    def flaky(_text, _published_ms=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("گیتوی جواب نداد")
        return _answer("major")

    monkeypatch.setattr(news_importance, "_request_importance", flaky)

    assert judge_importance("خبری برای سنجش اهمیت") is Importance.MAJOR
    assert calls["n"] == 2


def test_importance_persistent_transport_error_raises_after_retries(monkeypatch):
    monkeypatch.setattr(news_importance.time, "sleep", lambda _s: None)

    calls = {"n": 0}

    def always_timeout(_text, _published_ms=None):
        calls["n"] += 1
        raise TimeoutError("گیتوی جواب نداد")

    monkeypatch.setattr(news_importance, "_request_importance", always_timeout)

    with pytest.raises(ModelUnavailableError):
        judge_importance("خبری برای سنجش اهمیت")

    # ۴ تلاش پشت سر هم، بعد شکست؛ collector این نوع را fail-open نمی‌کند و
    # اجرا را سریع با خطا متوقف می‌کند.
    assert calls["n"] == news_importance.MAX_BAD_RESPONSE_RETRIES + 1


def test_importance_of_content_free_text_is_none_without_calling_model(monkeypatch):
    def boom(_text, _published_ms=None):
        raise AssertionError("نباید برای متن بدون محتوا به مدل درخواست بزند")

    monkeypatch.setattr(news_importance, "_request_importance", boom)
    assert judge_importance("🔴🎥🔺") is None


class _RecordingCompletions:
    def __init__(self, content):
        self.content = content
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        choice = SimpleNamespace(
            message=SimpleNamespace(content=self.content), finish_reason="stop"
        )
        return SimpleNamespace(choices=[choice])


def test_importance_published_time_is_metadata_not_news(monkeypatch):
    fake = _RecordingCompletions("major")
    monkeypatch.setattr(
        news_importance,
        "open_ai_client",
        SimpleNamespace(chat=SimpleNamespace(completions=fake)),
    )

    assert judge_importance("خبری برای سنجش اهمیت", 1795098193219) is Importance.MAJOR

    system = fake.requests[0]["messages"][0]["content"]
    user = fake.requests[0]["messages"][1]["content"]
    assert "METADATA" in system
    assert "۲۸ آبان ۱۴۰۵" in system
    assert "۱۴۰۵" not in user


# ---------- NewsPost model ----------


def test_news_post_parses_importance():
    post = NewsPost(sid="1-1", text="خبر", importance="major")
    assert post.importance is Importance.MAJOR


def test_news_post_importance_defaults_to_none():
    post = NewsPost(sid="1-1", text="خبر")
    assert post.importance is None


def test_news_post_invalid_importance_falls_back_to_none():
    post = NewsPost(sid="1-1", text="خبر", importance="urgent")
    assert post.importance is None


# ---------- gate in main ----------


def _post(importance: Importance | None) -> NewsPost:
    return NewsPost(
        sid="1-1", text="خبر", importance=importance
    )


def test_gate_sends_when_importance_is_unknown(monkeypatch):
    # fail-open: خرابیِ سنجش نباید خبر را بی‌صدا حذف کند.
    monkeypatch.setattr(main, "MIN_IMPORTANCE", Importance.MAJOR)
    assert main._meets_importance(_post(None)) is True


def test_gate_threshold_major_only(monkeypatch):
    monkeypatch.setattr(main, "MIN_IMPORTANCE", Importance.MAJOR)
    assert main._meets_importance(_post(Importance.MAJOR)) is True
    assert main._meets_importance(_post(Importance.NORMAL)) is False
    assert main._meets_importance(_post(Importance.TRIVIAL)) is False


def test_gate_threshold_normal(monkeypatch):
    monkeypatch.setattr(main, "MIN_IMPORTANCE", Importance.NORMAL)
    assert main._meets_importance(_post(Importance.MAJOR)) is True
    assert main._meets_importance(_post(Importance.NORMAL)) is True
    assert main._meets_importance(_post(Importance.TRIVIAL)) is False


def test_run_once_dispatches_only_posts_that_pass_the_gate(monkeypatch):
    """گِیت را در مسیر واقعی run_once قفل می‌کند.

    بدون این تست، حذف `and _meets_importance(...)` از run_once هیچ تستی را
    قرمز نمی‌کرد.
    """
    monkeypatch.setattr(main, "MIN_IMPORTANCE", Importance.MAJOR)

    posts = [
        NewsPost(
            sid="1-1", text="خبر مهم", importance=Importance.MAJOR,
        ),
        NewsPost(
            sid="2-2", text="خبر عادی", importance=Importance.NORMAL,
        ),
        NewsPost(
            sid="3-3", text="خبر با سنجش شکست‌خورده", importance=None,
        ),
        NewsPost(
            sid="4-4", text="خبر ورزشی", importance=Importance.TRIVIAL,
        ),
    ]

    dispatched: list[NewsPost] = []
    monkeypatch.setattr(main, "load_posts", lambda: [])
    monkeypatch.setattr(main, "save_posts", lambda _posts: None)
    monkeypatch.setattr(main, "dispatch_post", dispatched.append)
    monkeypatch.setattr(main, "fetch_new_posts", lambda _seen: iter(posts))

    main.run_once()

    # فقط major می‌رود؛ normal و trivial نه. پست ۳ سنجشش شکست خورده و
    # fail-open فرستاده می‌شود — تنها راه نشتی هنگام خرابی گیتوی.
    assert {p.sid for p in dispatched} == {"1-1", "3-3"}


def test_run_once_sends_oldest_first(monkeypatch):
    """ترتیب ارسال باید ترتیب زمان باشد، نه ترتیب واکشی.

    واکشی جدیدترین→قدیمی‌ترین است (همان ترتیبی که مرزِ «دیده‌شده» را یکتا نگه
    می‌دارد)؛ بدون معکوس‌کردن، کانال مقصد بعد از یک وقفه یک بلوک خبری برعکسِ
    زمان می‌گرفت. `fetch_new_posts` عمداً همان ترتیب واکشی را yield می‌کند.
    """
    monkeypatch.setattr(main, "MIN_IMPORTANCE", Importance.MAJOR)

    posts = [
        NewsPost(sid="1-3000", text="جدیدترین", importance=Importance.MAJOR),
        NewsPost(sid="2-2000", text="میانی", importance=Importance.MAJOR),
        NewsPost(sid="3-1000", text="قدیمی‌ترین", importance=Importance.MAJOR),
    ]

    dispatched: list[NewsPost] = []
    monkeypatch.setattr(main, "load_posts", lambda: [])
    monkeypatch.setattr(main, "save_posts", lambda _posts: None)
    monkeypatch.setattr(main, "dispatch_post", dispatched.append)
    monkeypatch.setattr(main, "fetch_new_posts", lambda _seen: iter(posts))

    main.run_once()

    assert [p.sid for p in dispatched] == ["3-1000", "2-2000", "1-3000"]


# ---------- collector wiring ----------


def _entry(rid: str, date: int, text: str) -> dict:
    return {"rid": rid, "date": date, "message": {"textMessage": {"text": text}}}


def _collect(monkeypatch, history):
    monkeypatch.setattr(news_collector, "PEER_ID", 1)
    monkeypatch.setattr(news_collector, "HISTORY_PAGE_SLEEP", 0)
    monkeypatch.setattr(news_collector, "MAX_PAGES_PER_RUN", 5)
    monkeypatch.setattr(news_collector, "MAX_POSTS_PER_RUN", 100)
    pages = [history, []]
    monkeypatch.setattr(news_collector, "load_history", lambda _p, _d: pages.pop(0))
    return list(news_collector.fetch_new_posts(set()))


def test_collector_stores_the_judged_importance(monkeypatch):
    monkeypatch.setattr(news_collector, "judge_importance", lambda _t, _published_ms=None: Importance.MAJOR)

    posts = _collect(monkeypatch, [_entry("1", 2000, "خبر مهم")])

    assert posts[0].importance is Importance.MAJOR


def test_collector_passes_the_post_date_to_the_judge(monkeypatch):
    """تاریخ انتشار پست باید به سنجش اهمیت برسد، وگرنه گیت «حالا» ندارد.

    بدون این تست، حذف آرگومان دوم judge_importance در collector هیچ تستی را
    قرمز نمی‌کرد، چون همهٔ stubها آن را اختیاری می‌گیرند.
    """
    seen: list[int | None] = []

    def capture(_text, published_ms=None):
        seen.append(published_ms)
        return Importance.MAJOR

    monkeypatch.setattr(news_collector, "judge_importance", capture)

    _collect(monkeypatch, [_entry("1", 1795098193219, "خبر مهم")])

    assert seen == [1795098193219]


def test_collector_marks_content_free_post_trivial(monkeypatch):
    """متن بدون محتوا (فقط ایموجی/لینک) حکم trivial می‌گیرد، نه None.

    با None، fail-open همان پست را به کانال می‌فرستاد.
    """
    monkeypatch.setattr(news_collector, "judge_importance", lambda _t, _published_ms=None: None)

    posts = _collect(monkeypatch, [_entry("1", 2000, "🔴🎥🔺")])

    assert posts[0].importance is Importance.TRIVIAL


def test_collector_importance_failure_is_fail_open(monkeypatch):
    def boom(_text, _published_ms=None):
        raise RuntimeError("پاسخ بی‌برچسب از مدل")

    monkeypatch.setattr(news_collector, "judge_importance", boom)

    posts = _collect(monkeypatch, [_entry("1", 2000, "خبر مهم")])

    # پست با importance=None ذخیره می‌شود و در main فرستاده خواهد شد.
    assert posts[0].importance is None


def test_collector_model_unavailable_aborts_the_run(monkeypatch):
    """وقتی خود سرویس مدل خطا می‌دهد، اجرا نباید پست‌ها را fail-open کند."""

    def down(_text, _published_ms=None):
        raise ModelUnavailableError("تماس با مدل ناموفق بود")

    monkeypatch.setattr(news_collector, "judge_importance", down)

    with pytest.raises(ModelUnavailableError):
        _collect(monkeypatch, [_entry("1", 2000, "خبر مهم")])
