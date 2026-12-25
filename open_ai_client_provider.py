from typing import NamedTuple

import httpx
from openai import OpenAI

from config import OPEN_AI_BASE_URL, OPEN_AI_API_KEY

# OpenCode Go (opencode.ai/inference/go) از کلاینتی که صدایش می‌زند می‌خواهد با
# نام خودش معرفی شود و یک شناسهٔ ثابت نشست بفرستد تا مسیریابی و کش پرامپت
# پایدار بماند. providerهای دیگر به این دو هدر نیازی ندارند.
# شناسه عمداً برای همهٔ پست‌ها یکی است، نه یکتا برای هر پست: پرامپت سیستمی
# تکرارشونده است و همین باعث می‌شود در کش بماند.
LLM_USER_AGENT = "bale-news-digest/1.0"
LLM_SESSION_ID = "ses_bale_news_digest"


def _build_open_ai_client() -> OpenAI:
    """کلاینت مدل را می‌سازد، مستقل از پروکسی‌های محیط.

    httpx هنگام ساخت هر کلاینت، هر ورودی NO_PROXY را به الگوی URL تبدیل می‌کند
    و ورودی‌های CIDR آی‌پی‌وی‌شیش مثل fe80::/10 و fc00::/7 را با
    InvalidURL: Invalid port: ':' رد می‌کند؛ ابزار پروکسی سیستم چنین فهرستی
    می‌نویسد و آن‌وقت ساختن کلاینت — و با آن، کل برنامه — در همان import
    می‌شکند. دروازهٔ پیش‌فرض همین ماشین است و به پروکسی نیاز ندارد؛ درخواست‌های
    بله با requests می‌مانند و پروکسی محیط را می‌بینند.
    """
    return OpenAI(
        base_url=OPEN_AI_BASE_URL,
        api_key=OPEN_AI_API_KEY,
        http_client=httpx.Client(trust_env=False),
        default_headers={
            "User-Agent": LLM_USER_AGENT,
            "x-opencode-session": LLM_SESSION_ID,
        },
    )


open_ai_client = _build_open_ai_client()


class ModelUnavailableError(RuntimeError):
    """تماس با خود سرویس مدل شکست خورد (شبکه، timeout یا پاسخ HTTP خطا).

    پاسخ بی‌برچسب با RuntimeError معمولی برمی‌گردد و collector آن را fail-open
    می‌کند؛ این نوع یعنی خود مدل در دسترس نیست و اجرا باید سریع متوقف شود.
    """


class ModelAnswer(NamedTuple):
    """پاسخ یک فراخوانی مدل: متن و علت پایان‌یافتنش."""

    text: str | None
    finish_reason: str | None


# چقدر از پاسخ خام در لاگ بیاید. کافی است تا شکل خرابی معلوم شود
# (متن بلند خارج از نقش، بریدگی، پاسخ چینی) بدون آنکه لاگ را پر کند.
RAW_ANSWER_LOG_CHARS = 300


def describe_answer(answer: ModelAnswer | None) -> str:
    """پاسخ خام مدل را برای لاگ توصیف می‌کند.

    بدون این، شکست‌های «پاسخ بی‌استفاده» هیچ ردی از خودشان جا نمی‌گذاشتند و
    بعد از وقوع قابل تشخیص نبودند — مدل پاسخی داده بود که هیچ‌جا دیده نمی‌شد.
    """
    if answer is None:
        return "پاسخی نرسید"

    parts = [f"finish_reason={answer.finish_reason}"]
    if answer.text is None:
        parts.append("متن خالی")
    else:
        parts.append(f"پاسخ خام: {answer.text[:RAW_ANSWER_LOG_CHARS]!r}")
    return " | ".join(parts)
