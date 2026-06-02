"""用户主页，对应 Go xiaohongshu/user_profile.go。"""

from __future__ import annotations

import json
import logging
import time

from .cdp import Page
from .types import Feed, UserBasicInfo, UserInteraction, UserProfileResponse
from .urls import make_user_profile_url

logger = logging.getLogger(__name__)

# 提取用户数据的 JS
_EXTRACT_USER_DATA_JS = """
(() => {
    if (window.__INITIAL_STATE__ &&
        window.__INITIAL_STATE__.user &&
        window.__INITIAL_STATE__.user.userPageData) {
        const userPageData = window.__INITIAL_STATE__.user.userPageData;
        const data = userPageData.value !== undefined ? userPageData.value : userPageData._value;
        if (data) {
            return JSON.stringify(data);
        }
    }
    return "";
})()
"""

_EXTRACT_USER_NOTES_JS = """
(() => {
    if (window.__INITIAL_STATE__ &&
        window.__INITIAL_STATE__.user &&
        window.__INITIAL_STATE__.user.notes) {
        const notes = window.__INITIAL_STATE__.user.notes;
        const data = notes.value !== undefined ? notes.value : notes._value;
        if (data) {
            return JSON.stringify(data);
        }
    }
    return "";
})()
"""


def get_user_profile(page: Page, user_id: str, xsec_token: str) -> UserProfileResponse:
    """获取用户主页信息及帖子。

    Args:
        page: CDP 页面对象。
        user_id: 用户 ID。
        xsec_token: xsec_token。

    Raises:
        RuntimeError: 数据提取失败。
    """
    url = make_user_profile_url(user_id, xsec_token)
    page.navigate(url)
    page.wait_for_load()
    page.wait_dom_stable()

    return _extract_user_profile_data(page)


def list_my_posts(page: Page, limit: int = 20) -> list[Feed]:
    from .login import check_login_status
    from .selectors import USER_PROFILE_NAV_LINK
    from .urls import EXPLORE_URL

    page.navigate(EXPLORE_URL)
    page.wait_for_load()
    page.wait_dom_stable()

    if not check_login_status(page):
        raise RuntimeError("未登录")

    profile_href = page.evaluate(
        f"document.querySelector({json.dumps(USER_PROFILE_NAV_LINK)})?.getAttribute('href') || ''"
    )
    if not profile_href:
        raise RuntimeError("未找到个人主页链接")

    profile_url = (
        profile_href if profile_href.startswith("http") else f"https://www.xiaohongshu.com{profile_href}"
    )
    page.navigate(profile_url)
    page.wait_for_load()
    page.wait_dom_stable()

    _wait_for_initial_state(page)

    notes_result = page.evaluate(_EXTRACT_USER_NOTES_JS)
    if not notes_result:
        raise RuntimeError("user.notes.value not found in __INITIAL_STATE__")

    notes_feeds_raw = json.loads(notes_result)
    feeds: list[Feed] = []
    for feed_group in notes_feeds_raw:
        if isinstance(feed_group, list):
            for f in feed_group:
                feeds.append(Feed.from_dict(f))
        elif isinstance(feed_group, dict):
            feeds.append(Feed.from_dict(feed_group))

    if limit > 0:
        feeds = feeds[:limit]
    return feeds


def list_my_liked_posts(page: Page, limit: int = 20) -> list[dict]:
    from .human import sleep_random
    from .login import check_login_status
    from .selectors import USER_PROFILE_NAV_LINK
    from .urls import EXPLORE_URL

    page.navigate(EXPLORE_URL)
    page.wait_for_load()
    page.wait_dom_stable()

    if not check_login_status(page):
        raise RuntimeError("未登录")

    profile_href = page.evaluate(
        f"document.querySelector({json.dumps(USER_PROFILE_NAV_LINK)})?.getAttribute('href') || ''"
    )
    if not profile_href:
        raise RuntimeError("未找到个人主页链接")

    profile_url = (
        profile_href if profile_href.startswith("http") else f"https://www.xiaohongshu.com{profile_href}"
    )
    page.navigate(profile_url)
    page.wait_for_load()
    page.wait_dom_stable()

    liked_href = page.evaluate(
        """
        (() => {
          const needles = ["赞过", "喜欢", "我赞过", "我喜欢"];
          const anchors = Array.from(document.querySelectorAll('a[href]'))
            .filter(a => {
              const t = (a.innerText || "").trim();
              if (!t) return false;
              return needles.some(n => t === n || t.includes(n));
            });
          for (const a of anchors.slice(0, 20)) {
            const href = a.getAttribute("href") || "";
            if (!href) continue;
            return href.startsWith("http") ? href : ("https://www.xiaohongshu.com" + href);
          }
          return "";
        })()
        """
    )
    if liked_href:
        page.navigate(liked_href)
        page.wait_for_load()
        page.wait_dom_stable()

    clicked = page.evaluate(
        """
        (() => {
          const needles = ["赞过", "喜欢", "我赞过", "我喜欢"];
          const pick = (els) => {
            for (const el of els.slice(0, 40)) {
              const r = el.getBoundingClientRect();
              if (r.width < 2 || r.height < 2) continue;
              el.click();
              return true;
            }
            return false;
          };
          const roleTabs = Array.from(document.querySelectorAll('[role="tab"],[data-tab],a,button'))
            .filter(el => {
              const t = (el.innerText || "").trim();
              if (!t) return false;
              return needles.some(n => t === n || t.includes(n));
            });
          if (pick(roleTabs)) return true;
          const els = Array.from(document.querySelectorAll("a,button,div,span"))
            .filter(el => {
              const t = (el.innerText || "").trim();
              if (!t) return false;
              return needles.some(n => t === n || t.includes(n));
            });
          return pick(els);
        })()
        """
    )
    if clicked:
        sleep_random(400, 900)
        page.wait_for_load()
        page.wait_dom_stable()

    items: dict[str, dict] = {}

    _wait_for_initial_state(page)
    state_items_raw = page.evaluate(
        """
        (() => {
          const root = window.__INITIAL_STATE__ || {};
          const user = root.user || {};
          const unwrap = (v) => {
            if (!v) return v;
            if (v.value !== undefined) return v.value;
            if (v._value !== undefined) return v._value;
            return v;
          };
          const out = [];
          const seen = new Set();
          const pushFeed = (f) => {
            if (!f || typeof f !== "object") return;
            const id = f.id || "";
            if (!id || seen.has(id)) return;
            seen.add(id);
            const xsecToken = f.xsecToken || "";
            const noteCard = f.noteCard || {};
            const title = (noteCard.displayTitle || "").toString();
            out.push({id, xsecToken, title});
          };
          const userKeys = Object.keys(user);
          const likeKeys = userKeys.filter(k => k.toLowerCase().includes("like"));
          for (const k of likeKeys) {
            const v = unwrap(user[k]);
            if (!v) continue;
            if (Array.isArray(v)) {
              for (const g of v) {
                if (Array.isArray(g)) for (const f of g) pushFeed(f);
                else pushFeed(g);
              }
            } else if (Array.isArray(v.list)) {
              for (const f of v.list) pushFeed(f);
            }
          }
          return JSON.stringify(out.slice(0, 200));
        })()
        """
    )
    if state_items_raw:
        try:
            got = json.loads(state_items_raw)
            for it in got:
                note_id = (it or {}).get("id", "")
                if not note_id:
                    continue
                items[note_id] = {
                    "id": note_id,
                    "xsecToken": (it or {}).get("xsecToken", ""),
                    "url": "",
                    "title": (it or {}).get("title", ""),
                }
        except Exception:
            pass

    last_count = 0
    rounds = 0
    max_rounds = 30
    while rounds < max_rounds:
        rounds += 1
        raw = page.evaluate(
            """
            (() => {
              const out = [];
              const anchors = Array.from(document.querySelectorAll('a[href]'));
              for (const a of anchors) {
                const href = a.getAttribute("href") || "";
                if (!href) continue;
                const isExplore = href.includes("/explore/");
                const isDiscovery = href.includes("/discovery/item/");
                if (!isExplore && !isDiscovery) continue;
                const full = href.startsWith("http") ? href : ("https://www.xiaohongshu.com" + href);
                let id = "";
                if (isExplore) {
                  const m = full.match(/\\/explore\\/([^?/#]+)/);
                  if (m) id = m[1];
                } else {
                  const m = full.match(/\\/discovery\\/item\\/([^?/#]+)/);
                  if (m) id = m[1];
                }
                if (!id) continue;
                let xsecToken = "";
                try {
                  const u = new URL(full);
                  xsecToken = u.searchParams.get("xsec_token") || "";
                } catch (e) {}
                let title = "";
                const card = a.closest("section,div,article") || a;
                const t = (card.innerText || "").trim();
                if (t) title = t.split("\\n")[0].trim();
                out.push({id, xsecToken, url: full, title});
              }
              const uniq = new Map();
              for (const it of out) {
                if (!uniq.has(it.id)) uniq.set(it.id, it);
              }
              return JSON.stringify(Array.from(uniq.values()).slice(0, 200));
            })()
            """
        )
        if raw:
            try:
                got = json.loads(raw)
                for it in got:
                    note_id = (it or {}).get("id", "")
                    if not note_id:
                        continue
                    items[note_id] = {
                        "id": note_id,
                        "xsecToken": (it or {}).get("xsecToken", ""),
                        "url": (it or {}).get("url", ""),
                        "title": (it or {}).get("title", ""),
                    }
            except Exception:
                pass

        if not items:
            attrs_raw = page.evaluate(
                """
                (() => {
                  const out = [];
                  const seen = new Set();
                  const els = Array.from(document.querySelectorAll("[data-note-id],[data-noteid],[data-id]"));
                  for (const el of els.slice(0, 500)) {
                    const id = el.getAttribute("data-note-id") || el.getAttribute("data-noteid") || el.getAttribute("data-id") || "";
                    if (!id || id.length < 8 || id.length > 64) continue;
                    if (seen.has(id)) continue;
                    seen.add(id);
                    const t = (el.innerText || "").trim();
                    const title = t ? t.split("\\n")[0].trim() : "";
                    out.push({id, xsecToken: "", url: "", title});
                    if (out.length >= 200) break;
                  }
                  return JSON.stringify(out);
                })()
                """
            )
            if attrs_raw:
                try:
                    got2 = json.loads(attrs_raw)
                    for it in got2:
                        note_id = (it or {}).get("id", "")
                        if not note_id:
                            continue
                        if note_id not in items:
                            items[note_id] = {
                                "id": note_id,
                                "xsecToken": (it or {}).get("xsecToken", ""),
                                "url": (it or {}).get("url", ""),
                                "title": (it or {}).get("title", ""),
                            }
                except Exception:
                    pass

        if limit > 0 and len(items) >= limit:
            break

        if len(items) == last_count:
            stagnant = page.evaluate(
                """
                (() => {
                  const doc = document.scrollingElement || document.documentElement;
                  const isDocScrollable = doc && (doc.scrollHeight - doc.clientHeight) > 10;
                  const isDocBottom = isDocScrollable && (doc.scrollTop + doc.clientHeight) >= (doc.scrollHeight - 2);
                  if (isDocScrollable) return isDocBottom;
                  let best = null;
                  let bestDelta = 0;
                  const candidates = Array.from(document.querySelectorAll("div,main,section"))
                    .filter(el => {
                      const s = getComputedStyle(el);
                      return (s.overflowY === "auto" || s.overflowY === "scroll") && (el.scrollHeight - el.clientHeight) > 10;
                    });
                  for (const el of candidates) {
                    const delta = el.scrollHeight - el.clientHeight;
                    if (delta > bestDelta) { best = el; bestDelta = delta; }
                  }
                  if (!best) return true;
                  return (best.scrollTop + best.clientHeight) >= (best.scrollHeight - 2);
                })()
                """
            )
            if stagnant:
                break
        last_count = len(items)

        page.evaluate(
            """
            (() => {
              const delta = Math.max(800, window.innerHeight || 800);
              const doc = document.scrollingElement || document.documentElement;
              const isDocScrollable = doc && (doc.scrollHeight - doc.clientHeight) > 10;
              if (isDocScrollable) {
                doc.scrollTop = doc.scrollTop + delta;
                return;
              }
              let best = null;
              let bestDelta = 0;
              const candidates = Array.from(document.querySelectorAll("div,main,section"))
                .filter(el => {
                  const s = getComputedStyle(el);
                  return (s.overflowY === "auto" || s.overflowY === "scroll") && (el.scrollHeight - el.clientHeight) > 10;
                });
              for (const el of candidates) {
                const d = el.scrollHeight - el.clientHeight;
                if (d > bestDelta) { best = el; bestDelta = d; }
              }
              if (best) best.scrollTop = best.scrollTop + delta;
            })()
            """
        )
        sleep_random(500, 900)

    result = list(items.values())
    if limit > 0:
        result = result[:limit]
    return result


def _extract_user_profile_data(page: Page) -> UserProfileResponse:
    """从页面提取用户资料数据。"""
    # 等待 __INITIAL_STATE__
    _wait_for_initial_state(page)

    # 提取用户信息
    user_data_result = page.evaluate(_EXTRACT_USER_DATA_JS)
    if not user_data_result:
        raise RuntimeError("user.userPageData.value not found in __INITIAL_STATE__")

    # 提取用户帖子
    notes_result = page.evaluate(_EXTRACT_USER_NOTES_JS)
    if not notes_result:
        raise RuntimeError("user.notes.value not found in __INITIAL_STATE__")

    # 解析用户信息
    user_page_data = json.loads(user_data_result)
    basic_info = UserBasicInfo.from_dict(user_page_data.get("basicInfo", {}))
    interactions = [UserInteraction.from_dict(i) for i in user_page_data.get("interactions", [])]

    # 解析帖子（双重数组，展平）
    notes_feeds_raw = json.loads(notes_result)
    feeds: list[Feed] = []
    for feed_group in notes_feeds_raw:
        if isinstance(feed_group, list):
            for f in feed_group:
                feeds.append(Feed.from_dict(f))
        elif isinstance(feed_group, dict):
            feeds.append(Feed.from_dict(feed_group))

    return UserProfileResponse(
        user_basic_info=basic_info,
        interactions=interactions,
        feeds=feeds,
    )


def _wait_for_initial_state(page: Page, timeout: float = 10.0) -> None:
    """等待 __INITIAL_STATE__ 就绪。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ready = page.evaluate("window.__INITIAL_STATE__ !== undefined")
        if ready:
            return
        time.sleep(0.5)
    logger.warning("等待 __INITIAL_STATE__ 超时")
