from open_ai_client_provider import _build_open_ai_client


def test_building_the_client_survives_ipv6_cidrs_in_no_proxy(monkeypatch):
    """پروکسی سیستم NO_PROXY را با CIDRهای IPv6 پر می‌کند.

    httpx هر ورودی NO_PROXY را به الگوی URL تبدیل می‌کند و fe80::/10 و
    fc00::/7 را با InvalidURL رد می‌کند؛ ۱۴۰۵-۰۹-۱۲ همین باعث شد ساختن کلاینت
    در import بشکند و هیچ رانی اجرا نشود. کلاینت مدل باید از پروکسی محیط
    مستقل بماند.
    """
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:8317")
    monkeypatch.setenv(
        "NO_PROXY",
        "localhost,127.0.0.1,::1,fe80::/10,fc00::/7",
    )

    client = _build_open_ai_client()
    client.close()
