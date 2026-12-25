import json
import os
from datetime import UTC, datetime
from pathlib import Path

from bale_bot_message_sender import send_post
from config import BALE_BOT_CHAT_ID, MAX_STORED_POSTS, MIN_IMPORTANCE, RUN_STATUS_PATH
from model import IMPORTANCE_RANK, NewsPost
from news_collector import fetch_new_posts
from news_summarizer import compose_message, summarize_single_post
from utils import load_posts, save_posts

STATUS_ERROR_CHARS = 300


def _meets_importance(post: NewsPost) -> bool:
    """آیا اهمیت پست به آستانهٔ ارسال می‌رسد؟

    پستی که اهمیتش سنجیده نشده (None) فرستاده می‌شود؛ خرابیِ سنجش نباید خبر را
    بی‌صدا حذف کند.
    """
    if post.importance is None:
        return True
    return IMPORTANCE_RANK[post.importance] >= IMPORTANCE_RANK[MIN_IMPORTANCE]


def dispatch_post(post: NewsPost) -> None:
    """خلاصه را فقط به کانال اصلی می‌فرستد؛ کانال اختصاصی دسته‌ها وجود ندارد."""
    if BALE_BOT_CHAT_ID is None:
        print("⚠ BALE_BOT_CHAT_ID تنظیم نشده؛ پست ارسال نشد.")
        return

    summary = summarize_single_post(post)
    message = compose_message(post, summary)

    print('=' * 50 + ' MESSAGE-TO-SEND ' + '=' * 50)
    print(message)

    send_post(message, post.media, BALE_BOT_CHAT_ID)


def run_once() -> None:
    all_posts: list[NewsPost] = load_posts()
    seen_sids: set[str] = {p.sid for p in all_posts}

    # واکشی از جدیدترین به قدیمی‌ترین پیش می‌رود، چون همان ترتیب است که مرزِ
    # «دیده‌شده» را یکتا نگه می‌دارد؛ ولی کانال مقصد باید خبر را به ترتیب زمان
    # بگیرد. پس کل ران اول جمع می‌شود و بعد از قدیمی‌ترین به جدیدترین می‌رود.
    new_posts = list(fetch_new_posts(seen_sids))

    for new_post in reversed(new_posts):
        all_posts.append(new_post)

        if _meets_importance(new_post):
            dispatch_post(new_post)

        all_posts = all_posts[-MAX_STORED_POSTS:]
        save_posts(all_posts)


def error_summary(exc: Exception) -> str:
    """پیام خطا را برای فایل وضعیت یک‌خطی و کوتاه می‌کند."""
    text = " ".join(str(exc).split())
    return (text or type(exc).__name__)[:STATUS_ERROR_CHARS]


def write_run_status(ok: bool, error: str = "") -> None:
    """آخرین نتیجهٔ اجرا را اتمیک در RUN_STATUS_PATH می‌نویسد."""
    raw = str(RUN_STATUS_PATH).strip()
    if not raw:
        return

    record: dict[str, object] = {
        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
        "ok": ok,
    }
    if error:
        record["error"] = error[:STATUS_ERROR_CHARS]

    path = Path(raw)
    tmp: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(
            json.dumps(record, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, path)
    except (OSError, ValueError, UnicodeError) as exc:
        # خرابی نوشتن وضعیت نباید نتیجهٔ خود اجرا را عوض کند.
        print(f"⚠ نوشتن فایل وضعیت اجرا ممکن نشد ({path}): {exc}")
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def main() -> None:
    try:
        run_once()
    except Exception as exc:
        write_run_status(False, error_summary(exc))
        raise
    write_run_status(True)


if __name__ == "__main__":
    main()
