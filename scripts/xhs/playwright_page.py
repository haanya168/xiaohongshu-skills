"""PlaywrightPage - 通过 Playwright 实现与 CDP Page / BridgePage 相同的接口。

适用于服务器端无浏览器扩展的环境，通过 persistent context 复用登录态。
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import random
import time
from pathlib import Path
from typing import Any

from playwright.sync_api import BrowserContext, Playwright, sync_playwright
from playwright.sync_api import Page as PwPage

from .errors import CDPError, ElementNotFoundError

logger = logging.getLogger(__name__)

_DEFAULT_USER_DATA_DIR = os.path.join(os.path.expanduser("~"), ".xhs", "browser_data")
_XHS_URL_PREFIX = "https://www.xiaohongshu.com"


class PlaywrightPage:
    """与 CDP Page / BridgePage 接口兼容的 Playwright 实现。"""

    def __init__(
        self,
        page: PwPage,
        context: BrowserContext,
        playwright: Playwright,
    ) -> None:
        self._page = page
        self._context = context
        self._playwright = playwright
        self.target_id = "playwright-page"

    # ─── 导航 ───────────────────────────────────────────────────

    def navigate(self, url: str) -> None:
        current = self._page.url or ""
        if _XHS_URL_PREFIX in current and _XHS_URL_PREFIX in url:
            self._page.evaluate(f'window.location.href = "{url}"')
            with contextlib.suppress(Exception):
                self._page.wait_for_load_state("domcontentloaded", timeout=30000)
        else:
            self._page.goto(url, wait_until="domcontentloaded", timeout=60000)

    def wait_for_load(self, timeout: float = 60.0) -> None:
        with contextlib.suppress(Exception):
            self._page.wait_for_load_state("load", timeout=int(timeout * 1000))

    def wait_dom_stable(self, timeout: float = 10.0, interval: float = 0.5) -> None:
        last_size = -1
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                size = self._page.evaluate("document.body ? document.body.innerHTML.length : 0")
                if size == last_size and size > 0:
                    return
                last_size = size
            except Exception:
                pass
            time.sleep(interval)

    # ─── JavaScript 执行 ────────────────────────────────────────

    def evaluate(self, expression: str, timeout: float = 30.0) -> Any:
        try:
            return self._page.evaluate(f"() => {{ return ({expression}) }}")
        except Exception as e:
            raise CDPError(f"JS 执行异常: {e}") from e

    def evaluate_function(self, function_body: str, *args: Any) -> Any:
        try:
            return self._page.evaluate(f"() => {{ return ({function_body})() }}")
        except Exception as e:
            raise CDPError(f"JS 函数执行异常: {e}") from e

    # ─── 元素查询 ────────────────────────────────────────────────

    def query_selector(self, selector: str) -> str | None:
        el = self._page.query_selector(selector)
        return "found" if el else None

    def query_selector_all(self, selector: str) -> list[str]:
        count = self.get_elements_count(selector)
        return ["found"] * count

    def has_element(self, selector: str) -> bool:
        return self._page.query_selector(selector) is not None

    def wait_for_element(self, selector: str, timeout: float = 30.0) -> str:
        try:
            self._page.wait_for_selector(selector, timeout=int(timeout * 1000))
            return "found"
        except Exception as exc:
            raise ElementNotFoundError(selector) from exc

    # ─── 元素操作 ────────────────────────────────────────────────

    def click_element(self, selector: str) -> None:
        self._page.evaluate(
            f"""
            (() => {{
                const nodes = Array.from(document.querySelectorAll({json.dumps(selector)}));
                if (!nodes.length) return;
                const visible = nodes.find((el) => {{
                    const rect = el.getBoundingClientRect();
                    if (rect.width <= 0 || rect.height <= 0) return false;
                    const style = window.getComputedStyle(el);
                    return style.display !== 'none' && style.visibility !== 'hidden';
                }}) || nodes[0];
                const target = visible.closest("button,[role='button'],a,[tabindex]") || visible;
                target.scrollIntoView({{block: 'center'}});
                if (typeof target.focus === 'function') target.focus();
                target.click();
            }})()
            """
        )

    def click_element_by_text(self, selector: str, text: str) -> None:
        el = self._page.locator(selector).filter(has_text=text).first
        if el:
            el.click()

    def input_text(self, selector: str, text: str) -> None:
        self._page.evaluate(
            f"""
            (() => {{
                const el = document.querySelector({json.dumps(selector)});
                if (!el) return;
                el.focus();
                el.value = {json.dumps(text)};
                el.dispatchEvent(new Event('input', {{bubbles: true}}));
                el.dispatchEvent(new Event('change', {{bubbles: true}}));
            }})()
            """
        )

    def input_content_editable(self, selector: str, text: str) -> None:
        self._page.evaluate(
            f"""
            (() => {{
                const el = document.querySelector({json.dumps(selector)});
                if (!el) return;
                el.focus();
                document.execCommand('selectAll', false, null);
                document.execCommand('delete', false, null);
                const lines = {json.dumps(text)}.split('\\n');
                for (let i = 0; i < lines.length; i++) {{
                    if (lines[i]) document.execCommand('insertText', false, lines[i]);
                    if (i < lines.length - 1) {{
                        document.execCommand('insertParagraph', false, null);
                    }}
                }}
            }})()
            """
        )

    def get_element_text(self, selector: str) -> str | None:
        el = self._page.query_selector(selector)
        if not el:
            return None
        return el.text_content()

    def get_element_attribute(self, selector: str, attr: str) -> str | None:
        el = self._page.query_selector(selector)
        if not el:
            return None
        return el.get_attribute(attr)

    def get_elements_count(self, selector: str) -> int:
        return self._page.locator(selector).count()

    def remove_element(self, selector: str) -> None:
        self._page.evaluate(
            f"""
            (() => {{
                const el = document.querySelector({json.dumps(selector)});
                if (el) el.remove();
            }})()
            """
        )

    def hover_element(self, selector: str) -> None:
        el = self._page.query_selector(selector)
        if el:
            el.hover()

    def select_all_text(self, selector: str) -> None:
        self._page.evaluate(
            f"""
            (() => {{
                const el = document.querySelector({json.dumps(selector)});
                if (!el) return;
                el.focus();
                el.select ? el.select() : document.execCommand('selectAll');
            }})()
            """
        )

    # ─── 滚动 ────────────────────────────────────────────────────

    def scroll_by(self, x: int, y: int) -> None:
        self._page.evaluate(f"window.scrollBy({x}, {y})")

    def scroll_to(self, x: int, y: int) -> None:
        self._page.evaluate(f"window.scrollTo({x}, {y})")

    def scroll_to_bottom(self) -> None:
        self._page.evaluate("window.scrollTo(0, document.body.scrollHeight)")

    def scroll_element_into_view(self, selector: str) -> None:
        el = self._page.query_selector(selector)
        if el:
            el.scroll_into_view_if_needed()

    def scroll_nth_element_into_view(self, selector: str, index: int) -> None:
        self._page.evaluate(
            f"""
            (() => {{
                const els = document.querySelectorAll({json.dumps(selector)});
                if (els[{index}]) els[{index}].scrollIntoView(
                    {{behavior: 'smooth', block: 'center'}}
                );
            }})()
            """
        )

    def get_scroll_top(self) -> int:
        result = self._page.evaluate(
            "window.pageYOffset || document.documentElement.scrollTop || 0"
        )
        return int(result) if result else 0

    def get_viewport_height(self) -> int:
        result = self._page.evaluate("window.innerHeight")
        return int(result) if result else 768

    # ─── 输入事件 ────────────────────────────────────────────────

    def press_key(self, key: str) -> None:
        pw_key = {
            "Enter": "Enter",
            "ArrowDown": "ArrowDown",
            "Tab": "Tab",
            "Backspace": "Backspace",
        }.get(key, key)
        self._page.keyboard.press(pw_key)

    def type_text(self, text: str, delay_ms: int = 50) -> None:
        self._page.keyboard.type(text, delay=delay_ms)

    def mouse_move(self, x: float, y: float) -> None:
        self._page.mouse.move(x, y)

    def mouse_click(self, x: float, y: float, button: str = "left") -> None:
        self._page.mouse.click(x, y, button=button)

    def dispatch_wheel_event(self, delta_y: float) -> None:
        self._page.evaluate(
            f"""
            (() => {{
                let target = document.querySelector('.note-scroller')
                    || document.querySelector('.interaction-container')
                    || document.documentElement;
                target.dispatchEvent(new WheelEvent('wheel', {{
                    deltaY: {delta_y}, deltaMode: 0, bubbles: true, cancelable: true, view: window
                }}));
            }})()
            """
        )

    # ─── 文件上传 ────────────────────────────────────────────────

    def set_file_input(self, selector: str, files: list[str]) -> None:
        abs_paths = [os.path.abspath(p) for p in files]
        self._page.set_input_files(selector, abs_paths)

    # ─── 截图 ────────────────────────────────────────────────────

    def screenshot_element(self, selector: str, padding: int = 0) -> bytes:
        el = self._page.query_selector(selector)
        if not el:
            return b""
        return el.screenshot(padding=padding)

    # ─── 风控分析（在 Playwright 中用 JS 注入实现） ─────────────

    def get_404_diagnostics(self) -> list[dict]:
        return self._page.evaluate("window.__xhs404Diagnostics || []")

    def clear_404_diagnostics(self) -> None:
        self._page.evaluate("window.__xhs404Diagnostics = []")

    def analyze_risk_control(self, probe_urls: list[str] | None = None) -> dict:
        urls_json = json.dumps(probe_urls or [])
        return self._page.evaluate(
            f"""
            (() => {{
                if (typeof window.__xhsRiskAnalyzer === 'function') {{
                    return window.__xhsRiskAnalyzer({urls_json});
                }}
                return {{risk_level: 'unknown', issues: [], message: '风控分析脚本未注入'}};
            }})()
            """
        )

    # ─── NetLog（Playwright 端用 CDP session 替代） ──────────────

    def get_netlog_enabled(self) -> bool:
        result = self._page.evaluate("window.__xhsNetLogEnabled || false")
        return bool(result)

    def get_netlog(self) -> list[dict]:
        result = self._page.evaluate("window.__xhsNetLogEntries || []")
        return result if isinstance(result, list) else []

    # ─── stealth 注入标记 ────────────────────────────────────────

    def inject_stealth(self) -> None:
        pass

    # ─── 鼠标轨迹模拟 ────────────────────────────────────────────

    def simulate_reading_mouse(self, duration_ms: int = 3000) -> None:

        vw = self._page.evaluate("window.innerWidth || 1280") or 1280
        vh = self._page.evaluate("window.innerHeight || 800") or 800

        left, right = int(vw * 0.25), int(vw * 0.75)
        top, bottom = int(vh * 0.20), int(vh * 0.80)

        def rand(a: int, b: int) -> int:
            return random.randint(a, b)

        def ease(t: float) -> float:
            return 2 * t * t if t < 0.5 else -1 + (4 - 2 * t) * t

        waypoints: list[tuple[int, int, float]] = []
        cx, cy = rand(left, right), rand(top, top + (bottom - top) // 3)
        line_count = max(3, duration_ms // 600)
        line_step = (bottom - top) // line_count

        for _ in range(line_count):
            row_end = rand(left + (right - left) // 2, right)
            steps = max(3, rand(4, 8))
            for s in range(1, steps + 1):
                t = ease(s / steps)
                wx = int(cx + (row_end - cx) * t) + rand(-3, 3)
                wy = cy + rand(-2, 2)
                waypoints.append((wx, wy, rand(14, 28) / 1000))
            if random.random() < 0.3:
                waypoints.append((row_end, cy, rand(150, 500) / 1000))
            cy += line_step + rand(-6, 6)
            if cy > bottom:
                break
            cx = rand(left, left + (right - left) // 3)
            waypoints.append((cx, cy, rand(40, 80) / 1000))

        for x, y, delay in waypoints:
            self._page.mouse.move(x, y)
            time.sleep(delay)

    # ─── Cookie 操作 ─────────────────────────────────────────────

    def get_cookies(self, domain: str = "xiaohongshu.com") -> list[dict]:
        cookies = self._context.cookies()
        return [c for c in cookies if domain in c.get("domain", "")]


# ─── 浏览器生命周期管理 ──────────────────────────────────────────

_pw_instance: Playwright | None = None
_pw_context: BrowserContext | None = None
_pw_page: PwPage | None = None


def create_playwright_page(
    user_data_dir: str | None = None,
    headless: bool = True,
    channel: str = "chromium",
) -> tuple[PlaywrightPage, BrowserContext, Playwright]:
    """创建 Playwright 页面（persistent context，复用登录态）。

    Returns:
        (page, context, playwright)
    """
    global _pw_instance, _pw_context, _pw_page

    data_dir = user_data_dir or os.getenv("XHS_USER_DATA_DIR", _DEFAULT_USER_DATA_DIR)
    Path(data_dir).mkdir(parents=True, exist_ok=True)

    # 检测外部 Chrome（服务器环境通常预装了）
    chrome_bin = None
    if os.getenv("XHS_CHROME_BIN") and os.access(os.getenv("XHS_CHROME_BIN"), os.X_OK):
        chrome_bin = os.getenv("XHS_CHROME_BIN")
    elif os.access("/app/chrome-linux64/chrome", os.X_OK):
        chrome_bin = "/app/chrome-linux64/chrome"

    pw = sync_playwright().start()
    _pw_instance = pw

    launch_args = [
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
    ]

    launch_kwargs: dict[str, Any] = {
        "user_data_dir": data_dir,
        "headless": headless,
        "args": launch_args,
        "viewport": {"width": 1440, "height": 900},
        "locale": "zh-CN",
        "timezone_id": "Asia/Shanghai",
    }

    if chrome_bin:
        logger.info("使用外部 Chrome: %s", chrome_bin)
        launch_kwargs["executable_path"] = chrome_bin
    elif channel != "chromium":
        launch_kwargs["channel"] = channel

    context = pw.chromium.launch_persistent_context(**launch_kwargs)
    _pw_context = context

    _apply_stealth_scripts(context)

    page = context.pages[0] if context.pages else context.new_page()
    _pw_page = page

    return PlaywrightPage(page, context, pw), context, pw


def _apply_stealth_scripts(context: BrowserContext) -> None:
    """注入反检测脚本到所有页面。"""
    context.add_init_script("""
        // navigator.webdriver
        Object.defineProperty(navigator, 'webdriver', {
            get: () => undefined,
            configurable: true,
        });

        // plugins
        Object.defineProperty(navigator, 'plugins', {
            get: () => {
                const arr = [
                    { name: 'Chrome PDF Plugin', filename: 'internal-pdf-viewer' },
                    { name: 'Chrome PDF Viewer', filename: 'mhjfbmdgcfjbbpaeojofohoefgiehjai' },
                    { name: 'Native Client', filename: 'internal-nacl-plugin' },
                ];
                arr.refresh = () => {};
                return arr;
            },
            configurable: true,
        });

        // languages
        Object.defineProperty(navigator, 'languages', {
            get: () => ['zh-CN', 'zh', 'en'],
            configurable: true,
        });

        // chrome runtime
        if (!window.chrome) {
            window.chrome = {};
        }
        if (!window.chrome.runtime) {
            window.chrome.runtime = { connect: function(){}, sendMessage: function(){} };
        }

        // permissions
        const origQuery = window.navigator.permissions.query;
        window.navigator.permissions.query = (parameters) => {
            if (parameters.name === 'notifications') {
                return Promise.resolve({ state: Notification.permission });
            }
            return origQuery(parameters);
        };

        // visibilityState
        Object.defineProperty(document, 'visibilityState', {
            get: () => 'visible',
            configurable: true,
        });
        Object.defineProperty(document, 'hidden', {
            get: () => false,
            configurable: true,
        });

        // iframe contentWindow
        const getter = Object.getOwnPropertyDescriptor(
            HTMLIFrameElement.prototype, 'contentWindow'
        ).get;
        Object.defineProperty(HTMLIFrameElement.prototype, 'contentWindow', {
            get: function() {
                const win = getter.call(this);
                if (win) {
                    try {
                        Object.defineProperty(win.navigator, 'webdriver', {
                            get: () => undefined
                        });
                    } catch(e) {}
                }
                return win;
            },
            configurable: true,
        });
    """)

    context.add_init_script("""
        // 404 诊断存储
        window.__xhs404Diagnostics = window.__xhs404Diagnostics || [];

        // NetLog 存储
        window.__xhsNetLogEntries = window.__xhsNetLogEntries || [];
        window.__xhsNetLogEnabled = window.__xhsNetLogEnabled || false;

        // 风控分析函数
        window.__xhsRiskAnalyzer = function(probeUrls) {
            const report = {
                timestamp: new Date().toISOString(),
                fingerprints: {},
                page_state: {},
                api_probes: {},
                risk_level: 'safe',
                issues: [],
            };

            const fp = report.fingerprints;
            fp.webdriver = navigator.webdriver;
            fp.plugins_count = navigator.plugins.length;
            fp.languages = Array.from(navigator.languages || []);
            fp.user_agent = navigator.userAgent;
            fp.is_headless_ua = /HeadlessChrome|Electron|PhantomJS/.test(navigator.userAgent);
            fp.chrome_exists = typeof window.chrome !== 'undefined';
            fp.chrome_runtime = !!(window.chrome && window.chrome.runtime);
            fp.visibility_state = document.visibilityState;
            fp.document_hidden = document.hidden;

            const ps = report.page_state;
            ps.current_url = window.location.href;
            ps.page_title = document.title;
            try {
                const state = window.__INITIAL_STATE__;
                if (state) {
                    ps.has_initial_state = true;
                    const u1 = state?.user?.userInfo?.userId;
                    const u2 = state?.login?.userInfo?.userId;
                    ps.user_logged_in = !!(u1 || u2);
                } else {
                    ps.has_initial_state = false;
                }
            } catch(e) { ps.has_initial_state = false; }

            const issues = [];
            if (fp.webdriver === true)
                issues.push({level: 'high', msg: 'navigator.webdriver = true'});
            if (fp.plugins_count === 0)
                issues.push({level: 'medium', msg: 'navigator.plugins 为空'});
            if (fp.is_headless_ua)
                issues.push({level: 'high', msg: 'User-Agent 含自动化标志'});

            report.issues = issues;
            const high = issues.filter(i => i.level === 'high').length;
            const med = issues.filter(i => i.level === 'medium').length;
            if (high >= 2) report.risk_level = 'high';
            else if (high >= 1 || med >= 2) report.risk_level = 'medium';
            else if (med >= 1) report.risk_level = 'low';

            return report;
        };
    """)


def cleanup_playwright() -> None:
    """关闭 Playwright 浏览器和进程。"""
    global _pw_instance, _pw_context
    if _pw_context:
        with contextlib.suppress(Exception):
            _pw_context.close()
        _pw_context = None
    if _pw_instance:
        with contextlib.suppress(Exception):
            _pw_instance.stop()
        _pw_instance = None
