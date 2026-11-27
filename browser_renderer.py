"""Optional JavaScript renderer. Never bypasses a robots prohibition or CAPTCHA."""
from __future__ import annotations

from core import same_site, safe_url


class BrowserRenderer:
    def __init__(self, log):
        self.log = log
        self.manager = None
        self.browser = None
        self.context = None

    def __enter__(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError('Install the optional dependency: pip install playwright') from exc
        self.manager = sync_playwright().start()
        try:
            self.browser = self.manager.chromium.launch(headless=True)
            self.context = self.browser.new_context(
                java_script_enabled=True, service_workers='block', accept_downloads=False,
                user_agent='CentralFLDealerResearchBot/2.0 (+public-business-research; respects robots.txt)',
            )
        except Exception as exc:
            self.manager.stop()
            raise RuntimeError('Chromium unavailable. Run: python -m playwright install chromium') from exc
        return self

    def render(self, url: str, site: str, fetcher) -> str:
        target = safe_url(url, site)
        if not target or fetcher.stop.is_set() or not fetcher._robots(target):
            return ''
        # The browser's main-document load is subject to the same per-host pacing.
        try:
            fetcher._wait(__import__('urllib.parse', fromlist=['urlparse']).urlparse(target).netloc.lower())
        except InterruptedError:
            return ''
        page = self.context.new_page()
        try:
            def route_handler(route):
                request = route.request
                if (request.resource_type in ('image', 'font', 'media') or
                        not same_site(request.url, site)):
                    route.abort()
                else:
                    route.continue_()
            page.route('**/*', route_handler)
            page.goto(target, wait_until='domcontentloaded', timeout=25000)
            if not same_site(page.url, site):
                return ''
            page.wait_for_timeout(1100)
            if fetcher.stop.is_set():
                return ''
            return page.content()[:2_000_000]
        finally:
            page.close()

    def __exit__(self, exc_type, exc, tb):
        if self.context is not None:
            self.context.close()
        if self.browser is not None:
            self.browser.close()
        if self.manager is not None:
            self.manager.stop()
