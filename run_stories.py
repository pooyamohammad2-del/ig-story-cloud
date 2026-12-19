"""Autonomous 24/7 Cloud Automation for 3 Instagram Pages + Fast IG DM Replies + @OmittedHQ YouTube + Neon Drive Control Plane."""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from composio_client import ComposioMCPClient
from drive_bridge import DEFAULT_DRIVE_FOLDER_ID, DEFAULT_DRIVE_FOLDER_NAME, DriveControlBridge, deep_merge
from ig_ops_and_analytics import process_ig_ops, refresh_page_analytics
from render_story import render_story

BASE_DIR = Path(__file__).resolve().parent
HISTORY_PATH = BASE_DIR / "history.json"
CONTROL_PATH = BASE_DIR / "control.json"
QUEUE_PATH = BASE_DIR / "queue.json"
NEON_GUIDE_PATH = BASE_DIR / "NEON_GUIDE.md"
PUBLISHED_DIR = BASE_DIR / "published"
ASSETS_DIR = BASE_DIR / "assets"

LAYOUT_CYCLE = ["quiz", "myth", "fact", "question"]
POOYA_TEXT_LAYOUT_CYCLE = ["note", "fact", "note", "myth"]
IG_BRANDS = ("darycheh", "blackgarage", "mohammadpooya")

POOYA_CTA_EVERY_N_STORIES = 14
POOYA_CTA_MIN_HOURS = 72

TEXT_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-4-hydrogen",
]
IMAGE_MODELS = [
    "gemini-nano-banana-2.1",
    "gemini-3.1-flash-lite-image",
]

DEFAULT_CONTROL: Dict[str, Any] = {
    "version": 2,
    "drive_folder_id": DEFAULT_DRIVE_FOLDER_ID,
    "drive_folder_name": DEFAULT_DRIVE_FOLDER_NAME,
    "accounts": {
        "mohammadpooya": {
            "enabled": True,
            "layout_cycle": POOYA_TEXT_LAYOUT_CYCLE,
            "cta_policy": {
                "mode": "rare_subtle",
                "every_n_stories": POOYA_CTA_EVERY_N_STORIES,
                "min_hours": POOYA_CTA_MIN_HOURS,
                "example_cta": "اگه سوالی درباره مدیریت ریسک یا لایو ۱۶ داری، دایرکت بده خودم جواب می‌دم.",
            },
            "brief_override": "",
            "extra_rules": "",
        },
        "darycheh": {
            "enabled": True,
            "layout_cycle": LAYOUT_CYCLE,
            "cta_policy": {"mode": "always", "every_n_stories": 1, "min_hours": 0},
            "brief_override": "",
            "extra_rules": "",
        },
        "blackgarage": {
            "enabled": True,
            "layout_cycle": LAYOUT_CYCLE,
            "cta_policy": {"mode": "always", "every_n_stories": 1, "min_hours": 0},
            "brief_override": "",
            "extra_rules": "",
        },
    },
    "dm_auto_reply": {
        "enabled": True,
        "brands": ["mohammadpooya"],
        "scope": "story_and_trading",
        "max_message_age_hours": 20,
        "max_replies_per_run": 10,
        "live_trade_time": "ساعت ۱۶ به وقت تهران",
        "blocked_usernames": [],
        "extra_instructions": "",
    },
    "youtube": {
        "omittedhq_comments_enabled": True,
    },
    "allow_code_updates_from_drive": True,
}

BRAND_BRIEFS = {
    "darycheh": (
        "پیج «دَریچه | روایت‌هایی از زاویه‌ی دیگر» (@darycheh_).\n"
        "موضوع: نوروساینس، روانشناسی شناختی، خطاهای ذهن، تست‌های ۵ ثانیه‌ای ذهن و آزمایش‌های علمی واقعی.\n"
        "لحن: فارسی محاوره‌ایِ شیک و عمیق، کوتاه، تکان‌دهنده، بدون کلیشه‌های هوش مصنوعی و بدون هیچ آمار ساختگی.\n"
        "اکشن اجباری (CTA): مخاطب را وادار به ریپلای کردن عدد یا کلمه کوتاه کند (مثلاً برای گرفتن جواب دقیق یا راه‌حل)."
    ),
    "blackgarage": (
        "پیج «بلک گاراژ | داستان و مهندسی خودرو» (@blackgarage.media).\n"
        "موضوع: داستان واقعی پشت ماشین‌ها، مهندسی و باورهای غلط رانندگی، رکوردهای واقعی سرعت، رمز اسم برندها و نوستالژی خودرویی ایران و جهان (زانتیا، ۲۰۶، پارس، پورشه، BMW، فراری، بوگاتی، تویوتا، بنز).\n"
        "لحن: فارسی تیز، ماشین‌باز، مستند، سرگرم‌کننده و چالشی — بدون آمار ساختگی.\n"
        "اکشن اجباری (CTA): مخاطب را به چالش بکشد و وادار به ریپلای عدد گزینه یا نظرش کند (مثل «بدون گوگل عددش رو ریپلای کن»)."
    ),
    "mohammadpooya": (
        "پیج شخصی «Pooya | تریدر طلا و لایو ترید» (@mohammadpooya.fx).\n"
        "موضوع: ترید طلا (XAUUSD) بدون ادعا، روانشناسی ترید، ریاضیات مدیریت سرمایه و دراودان، اشتباهات ذهنی تریدرها (FOMO، اورتریدینگ، انتقام از بازار، جابجا کردن استاپ)، سشن‌های لندن/نیویورک و تجربه‌های واقعی بازار.\n"
        "لحن: فارسی محاوره‌ایِ حرفه‌ای، خاکی، سنگین و واقعی — مثل یادداشت کوتاه یه تریدر باتجربه. بدون شعار، بدون وعده سود تضمینی، بدون سیگنال‌فروشی و بدون لحن چیپِ اینستاگرامی."
    ),
}

STORY_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "topic": {"type": "string"},
        "badge": {"type": "string"},
        "headline": {"type": "string"},
        "punchline": {"type": "string"},
        "stat": {"type": "string"},
        "stat_label": {"type": "string"},
        "body": {"type": "string"},
        "myth": {"type": "string"},
        "truth": {"type": "string"},
        "options": {"type": "array", "items": {"type": "string"}},
        "prompt": {"type": "string"},
        "cta": {"type": "string"},
        "source": {"type": "string"},
        "art_prompt_en": {"type": "string"},
    },
    "required": ["topic", "badge", "headline", "cta", "source", "art_prompt_en"],
}


def load_control() -> Dict[str, Any]:
    local = {}
    if CONTROL_PATH.exists():
        try:
            local = json.loads(CONTROL_PATH.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[control] Warning: failed to parse local control.json ({exc})", flush=True)
    return deep_merge(DEFAULT_CONTROL, local)


def load_queue() -> Dict[str, Any]:
    if QUEUE_PATH.exists():
        try:
            q = json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
            if isinstance(q, dict):
                q.setdefault("pending", [])
                q.setdefault("published", [])
                return q
        except Exception as exc:
            print(f"[queue] Warning: failed to parse local queue.json ({exc})", flush=True)
    return {"pending": [], "published": []}


def _parse_utc(ts_str: str) -> Optional[dt.datetime]:
    if not ts_str:
        return None
    try:
        normalized = ts_str.strip().replace("Z", "+00:00")
        if len(normalized) >= 5 and normalized[-5] in ("+", "-") and ":" not in normalized[-5:]:
            normalized = normalized[:-2] + ":" + normalized[-2:]
        parsed = dt.datetime.fromisoformat(normalized)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None


def compute_cta_status(
    brand: str,
    posted: List[Dict[str, Any]],
    control: Dict[str, Any],
    now_utc: Optional[dt.datetime] = None,
) -> Dict[str, Any]:
    acct_ctrl = (control.get("accounts") or {}).get(brand) or {}
    policy = acct_ctrl.get("cta_policy") or {}
    mode = (policy.get("mode") or ("rare_subtle" if brand == "mohammadpooya" else "always")).lower()

    if mode == "never":
        return {"include_cta": False, "mode": mode, "stories_since_cta": None, "hours_since_cta": None}
    if mode == "always":
        return {"include_cta": True, "mode": mode, "stories_since_cta": 0, "hours_since_cta": 0.0}

    every_n = max(1, int(policy.get("every_n_stories", POOYA_CTA_EVERY_N_STORIES)))
    min_hours = max(0.0, float(policy.get("min_hours", POOYA_CTA_MIN_HOURS)))

    if not posted:
        return {
            "include_cta": False,
            "mode": mode,
            "stories_since_cta": 0,
            "stories_remaining": every_n,
            "hours_since_cta": 0.0,
            "hours_remaining": min_hours,
        }

    now = now_utc or dt.datetime.now(dt.timezone.utc)
    # Legacy entries without `has_cta` are treated as True (previous runs always had CTAs)
    last_cta_idx = None
    for idx in range(len(posted) - 1, -1, -1):
        if posted[idx].get("has_cta", True):
            last_cta_idx = idx
            break

    if last_cta_idx is None:
        stories_since = len(posted)
        hours_since = 9999.0
    else:
        stories_since = (len(posted) - 1) - last_cta_idx
        last_ts = _parse_utc(posted[last_cta_idx].get("timestamp_utc", ""))
        hours_since = ((now - last_ts).total_seconds() / 3600.0) if last_ts else 9999.0

    include = (stories_since >= every_n) and (hours_since >= min_hours)
    return {
        "include_cta": include,
        "mode": mode,
        "stories_since_cta": stories_since,
        "stories_remaining": max(0, every_n - stories_since),
        "hours_since_cta": round(hours_since, 1),
        "hours_remaining": round(max(0.0, min_hours - hours_since), 1),
    }


def next_layout(brand: str, posted: List[Dict[str, Any]], control: Dict[str, Any], include_cta: bool = True) -> str:
    acct_ctrl = (control.get("accounts") or {}).get(brand) or {}
    cycle = acct_ctrl.get("layout_cycle") or (POOYA_TEXT_LAYOUT_CYCLE if brand == "mohammadpooya" else LAYOUT_CYCLE)
    if brand == "mohammadpooya" and include_cta:
        return "note"
    if not posted:
        return cycle[0]
    last = posted[-1].get("layout", "")
    if last in cycle:
        return cycle[(cycle.index(last) + 1) % len(cycle)]
    return cycle[len(posted) % len(cycle)]


def pop_queued_story(queue: Dict[str, Any], brand: str, now_utc: Optional[dt.datetime] = None) -> Optional[Dict[str, Any]]:
    now = now_utc or dt.datetime.now(dt.timezone.utc)
    pending = queue.get("pending") or []
    for idx, item in enumerate(pending):
        if not isinstance(item, dict) or item.get("brand") != brand:
            continue
        after_str = item.get("publish_after_utc") or ""
        if after_str:
            after_dt = _parse_utc(after_str)
            if after_dt and now < after_dt:
                continue
        chosen = pending.pop(idx)
        return chosen
    return None


def gemini_interaction(api_key: str, payload: Dict[str, Any], timeout: int = 45) -> Dict[str, Any]:
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1/interactions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "User-Agent": "ig-story-cloud/2.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def extract_text_from_interaction(data: Dict[str, Any]) -> str:
    for key in ("steps", "outputs"):
        items = data.get(key) or []
        texts = []
        for item in items:
            if item.get("type") in ("model_output", "text") or key == "outputs":
                if "text" in item and isinstance(item["text"], str):
                    texts.append(item["text"])
                for part in item.get("content") or []:
                    if part.get("type") == "text" and isinstance(part.get("text"), str):
                        texts.append(part["text"])
        if texts:
            return "".join(texts).strip()
    raise RuntimeError(f"No text output in Gemini interaction response: {str(data)[:400]}")


def extract_image_from_interaction(data: Dict[str, Any]) -> Optional[bytes]:
    for key in ("steps", "outputs"):
        for item in data.get(key) or []:
            if item.get("type") == "image" and item.get("data"):
                return base64.b64decode(item["data"])
            for part in item.get("content") or []:
                if part.get("type") == "image" and part.get("data"):
                    return base64.b64decode(part["data"])
    return None


def call_gemini_text(api_key: str, prompt: str, json_schema: Optional[Dict[str, Any]] = None) -> str:
    models = ([os.environ["GEMINI_TEXT_MODEL"]] if os.environ.get("GEMINI_TEXT_MODEL") else []) + TEXT_MODELS
    last_err = ""
    for model in models:
        payload: Dict[str, Any] = {"model": model, "input": prompt}
        if json_schema is not None:
            payload["response_format"] = {
                "type": "text",
                "mime_type": "application/json",
                "schema": json_schema,
            }
        try:
            data = gemini_interaction(api_key, payload, timeout=45)
            txt = extract_text_from_interaction(data)
            print(f"  [gemini] {model} -> OK ({len(txt)} chars)", flush=True)
            return txt
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:200]
            last_err = f"{model} HTTP {e.code}: {body}"
            print(f"  [gemini] fallback from {last_err}", flush=True)
        except Exception as e:
            last_err = f"{model} {type(e).__name__}: {e}"
            print(f"  [gemini] fallback from {last_err}", flush=True)
    raise RuntimeError(f"All Gemini text models failed. Last error: {last_err}")


def sanitize_pooya_cta(cta: str) -> str:
    cleaned = cta.replace("👇", "").replace("⬇️", "").strip()
    banned_fragments = ("کامنت کن", "عدد ۱", "عدد 1", "ریپلای کن تا", "بفرست تا")
    if any(b in cleaned for b in banned_fragments):
        return "اگه سوالی درباره مدیریت ریسک یا لایو ۱۶ داری، دایرکت بده خودم جواب می‌دم."
    return cleaned


def generate_story_spec(
    api_key: str,
    brand: str,
    layout: str,
    past_topics: List[str],
    control: Dict[str, Any],
    include_cta: bool = True,
) -> Dict[str, Any]:
    tehran_now = dt.datetime.now(dt.timezone(dt.timedelta(hours=3, minutes=30)))
    hour = tehran_now.hour
    time_vibe = (
        "صبح (شروع تند و پرانرژی)" if hour < 12
        else "ظهر (فکت یا باور غلط غافلگیرکننده)" if hour < 16
        else "عصر (نکتهٔ عمیق و کاربردی)" if hour < 21
        else "شب (فکر عمیق و یادداشت صمیمی)"
    )
    avoid_list = "\n".join(f"- {t}" for t in past_topics[-30:]) or "- (none yet)"
    acct_ctrl = (control.get("accounts") or {}).get(brand) or {}
    brief = (acct_ctrl.get("brief_override") or "").strip() or BRAND_BRIEFS[brand]
    extra_rules = (acct_ctrl.get("extra_rules") or "").strip()
    policy = acct_ctrl.get("cta_policy") or {}
    example_cta = (policy.get("example_cta") or "").strip() or "اگه سوالی درباره مدیریت ریسک یا لایو ۱۶ داری، دایرکت بده خودم جواب می‌دم."

    if not include_cta:
        cta_rule = (
            "4. Keep headline under 75 chars. STRICT: set `cta` to an EMPTY string \"\" "
            "(NO call-to-action, NO 'ریپلای کن', NO 'کامنت کن', NO 'دایرکت بده', NO 👇). "
            "Let the editorial insight stand cleanly on its own."
        )
    elif brand == "mohammadpooya":
        cta_rule = (
            "4. Keep headline under 75 chars. Include ONE dignified, subtle, natural Persian DM invitation "
            "in `cta` (under 85 chars). NEVER use cheap clickbait like «اینو کامنت کن», «عدد ۱ رو بفرست», "
            f"or «👇» spam. Example tone: «{example_cta}»"
        )
    else:
        cta_rule = "4. Keep headline under 75 chars, CTA under 85 chars ending with 👇, and force a fast DM reply."

    extra_block = f"5. OWNER EXTRA DIRECTION: {extra_rules}\n" if extra_rules else ""

    prompt = (
        f"You are a World #1 Persian Instagram Story creative director.\n"
        f"{brief}\n\n"
        f"Current Tehran time slot: {tehran_now.strftime('%H:%M')} ({time_vibe}).\n"
        f"REQUIRED LAYOUT: \"{layout}\"\n"
        f"- If layout is 'note': write a sharp, standalone editorial text story — strong `headline`, "
        f"optional short `punchline` (3-6 words), and 2-3 crisp lines of real, practical Persian insight in `body`.\n"
        f"- If layout is 'quiz': provide exactly 3 short sharp Persian options in `options`, short punchy `stat` (e.g. '۸۵٪ اشتباه جواب می‌دن'), keep `body` empty.\n"
        f"- If layout is 'myth': fill `myth`, `truth`, and 1-line takeaway in `body`.\n"
        f"- If layout is 'fact': fill `headline`, bold `punchline` (short 4-7 words), and crisp 2-line `body`.\n"
        f"- If layout is 'question': fill strong personal `headline` and engaging 2-line `prompt`.\n\n"
        f"STRICT RULES:\n"
        f"1. NEVER repeat or closely overlap any of these already-posted topics:\n{avoid_list}\n"
        f"2. Use ONLY 100% real, verified facts. NEVER invent numbers or studies.\n"
        f"3. Write ultra-natural spoken Persian — zero robotic/AI phrasing.\n"
        f"{cta_rule}\n"
        f"{extra_block}"
        f"Return valid JSON strictly matching the schema."
    )
    raw_json = call_gemini_text(api_key, prompt, json_schema=STORY_JSON_SCHEMA)
    spec = json.loads(raw_json)
    spec["brand"] = brand
    spec["layout"] = layout
    if not include_cta:
        spec["cta"] = ""
    elif brand == "mohammadpooya":
        spec["cta"] = sanitize_pooya_cta(spec.get("cta", ""))
    return spec


def pick_background_art(api_key: str, brand: str, layout: str, art_prompt: str, out_path: Path) -> Optional[Path]:
    # Pure text editorial cards for @mohammadpooya.fx 'note' layout
    if brand == "mohammadpooya" and layout == "note":
        return None

    if os.environ.get("ENABLE_LIVE_IMAGE_GEN") == "1" and art_prompt:
        for model in IMAGE_MODELS:
            try:
                data = gemini_interaction(
                    api_key,
                    {
                        "model": model,
                        "input": f"{art_prompt}. 9:16 vertical dark editorial, subject in upper-middle third, bottom 55% dark negative space, NO text, NO logos.",
                        "response_format": {"type": "image", "aspect_ratio": "9:16", "mime_type": "image/jpeg"},
                    },
                    timeout=45,
                )
                img_bytes = extract_image_from_interaction(data)
                if img_bytes:
                    out_path.write_bytes(img_bytes)
                    print(f"  [art] Generated fresh 9:16 art with {model}", flush=True)
                    return out_path
            except Exception as e:
                print(f"  [art] {model} skipped ({e})", flush=True)

    if layout in ("quiz", "fact"):
        bundled = ASSETS_DIR / f"{brand}_bg.jpg"
        if bundled.exists():
            print(f"  [art] Using bundled cinematic brand background: {bundled.name}", flush=True)
            return bundled
    return None


def _pick_tool_slug(search_res: Dict[str, Any], keywords: List[str], fallback: str) -> str:
    candidates: List[str] = []
    data = search_res.get("data", {})
    for bucket_key in ("results", "tools", "primary_tool_slugs"):
        items = data.get(bucket_key) or []
        for item in items:
            if isinstance(item, str):
                candidates.append(item)
            elif isinstance(item, dict):
                slug = item.get("tool_slug") or item.get("slug") or item.get("name")
                if slug:
                    candidates.append(slug)
                for nested in item.get("primary_tool_slugs") or []:
                    if isinstance(nested, str):
                        candidates.append(nested)
    for slug in candidates:
        upper = slug.upper()
        if all(kw in upper for kw in keywords):
            return slug
    return fallback


def handle_instagram_dms(
    api_key: str,
    mcp: ComposioMCPClient,
    history: Dict[str, Any],
    control: Dict[str, Any],
) -> Dict[str, Any]:
    """Check recent Instagram DMs for enabled brands and reply naturally within Meta's 24h window."""
    dm_cfg = control.get("dm_auto_reply") or {}
    summary: Dict[str, Any] = {
        "enabled": bool(dm_cfg.get("enabled", True)),
        "checked_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "brands": {},
    }
    if not dm_cfg.get("enabled", True):
        print("[ig-dm] Auto-reply disabled in control.json.", flush=True)
        return summary

    brands = dm_cfg.get("brands") or ["mohammadpooya"]
    scope = (dm_cfg.get("scope") or "story_and_trading").lower()
    max_age_hours = float(dm_cfg.get("max_message_age_hours", 20))
    max_replies = int(dm_cfg.get("max_replies_per_run", 10))
    live_trade_time = (dm_cfg.get("live_trade_time") or "ساعت ۱۶ به وقت تهران").strip()
    extra_instructions = (dm_cfg.get("extra_instructions") or "").strip()
    blocked_users = {str(u).lstrip("@").strip().lower() for u in (dm_cfg.get("blocked_usernames") or []) if str(u).strip()}

    try:
        search_res = mcp.call_tool(
            "COMPOSIO_SEARCH_TOOLS",
            {
                "queries": [{"use_case": "list instagram direct message conversations, list messages in conversation, and send instagram direct message"}],
                "session": {"generate_id": True},
            },
        )
        dm_sid = search_res["data"]["session"]["id"]
        list_conv_slug = _pick_tool_slug(search_res, ["INSTAGRAM", "CONVERSATION"], "INSTAGRAM_LIST_ALL_CONVERSATIONS")
        list_msg_slug = _pick_tool_slug(search_res, ["INSTAGRAM", "LIST", "MESSAGE"], "INSTAGRAM_LIST_ALL_MESSAGES")
        send_dm_slug = _pick_tool_slug(search_res, ["INSTAGRAM", "SEND", "MESSAGE"], "INSTAGRAM_SEND_TEXT_MESSAGE")
    except Exception as exc:
        print(f"Warning: Instagram DM session init failed ({exc})", file=sys.stderr, flush=True)
        summary["error"] = str(exc)
        return summary

    now_utc = dt.datetime.now(dt.timezone.utc)

    for brand_key in brands:
        acct = (history.get("accounts") or {}).get(brand_key)
        if not acct:
            continue

        ig_user_id = str(acct["ig_user_id"])
        ig_account = acct["composio_account_id"]
        own_username = (acct.get("username") or "").lstrip("@").lower()
        replied_set = set(acct.get("replied_dm_ids", []))
        recent_stories = acct.get("posted", [])[-5:]
        stories_ctx = "\n".join(
            f"- {s.get('headline', '')} ({s.get('topic', '')})" for s in recent_stories if s.get("headline")
        ) or "- (استوری اخیر ثبت نشده)"

        brand_sum: Dict[str, Any] = {"checked_conversations": 0, "replied": 0, "skipped": 0, "errors": [], "recent_actions": []}
        try:
            conv_res = mcp.call_tool(
                "COMPOSIO_MULTI_EXECUTE_TOOL",
                {
                    "session_id": dm_sid,
                    "sync_response_to_workbench": False,
                    "current_step": "FETCHING_IG_DM_CONVERSATIONS",
                    "current_step_metric": "0/1",
                    "thought": f"List recent Instagram DM conversations for @{own_username}.",
                    "tools": [
                        {
                            "account": ig_account,
                            "tool_slug": list_conv_slug,
                            "arguments": {"ig_user_id": ig_user_id, "platform": "instagram", "limit": 15},
                        }
                    ],
                },
            )
            conv_resp = conv_res["data"]["results"][0]["response"]
            if not conv_resp.get("successful"):
                err_msg = f"list conversations error: {str(conv_resp)[:240]}"
                print(f"[ig-dm:@{own_username}] {err_msg}", flush=True)
                brand_sum["errors"].append(err_msg)
                summary["brands"][brand_key] = brand_sum
                continue

            conversations = (conv_resp.get("data") or {}).get("data") or []
            # Filter conversations updated within max_age_hours
            fresh_conv_ids = []
            for c in conversations[:15]:
                cid = c.get("id")
                if not cid:
                    continue
                upd = _parse_utc(c.get("updated_time", ""))
                if upd and (now_utc - upd).total_seconds() / 3600.0 > max_age_hours:
                    continue
                fresh_conv_ids.append(cid)

            brand_sum["checked_conversations"] = len(fresh_conv_ids)
            if not fresh_conv_ids:
                print(f"[ig-dm:@{own_username}] No conversations updated within {max_age_hours}h.", flush=True)
                summary["brands"][brand_key] = brand_sum
                continue

            msg_tools = [
                {
                    "account": ig_account,
                    "tool_slug": list_msg_slug,
                    "arguments": {
                        "conversation_id": cid,
                        "fields": "id,from,to,message,created_time,story,attachments",
                        "limit": 5,
                    },
                }
                for cid in fresh_conv_ids[:12]
            ]
            msgs_res = mcp.call_tool(
                "COMPOSIO_MULTI_EXECUTE_TOOL",
                {
                    "session_id": dm_sid,
                    "sync_response_to_workbench": False,
                    "current_step": "FETCHING_IG_DM_MESSAGES",
                    "current_step_metric": f"0/{len(msg_tools)}",
                    "thought": f"Read recent DM messages for @{own_username}.",
                    "tools": msg_tools,
                },
            )

            pending_sends: List[Tuple[str, str, Dict[str, Any]]] = []  # (mid, sender_username, tool_payload)
            skipped_ids: List[str] = []

            for res_item in msgs_res["data"]["results"]:
                m_resp = res_item.get("response", {})
                if not m_resp.get("successful"):
                    continue
                messages = (m_resp.get("data") or {}).get("data") or []
                if not messages:
                    continue

                # Collect our own messaging IDs from `to` / `from` where username matches own_username
                own_ids = {ig_user_id}
                for m in messages:
                    f_obj = m.get("from") or {}
                    if (f_obj.get("username") or "").lstrip("@").lower() == own_username and f_obj.get("id"):
                        own_ids.add(str(f_obj["id"]))
                    for t_obj in ((m.get("to") or {}).get("data") or []):
                        if (t_obj.get("username") or "").lstrip("@").lower() == own_username and t_obj.get("id"):
                            own_ids.add(str(t_obj["id"]))

                latest = messages[0]
                mid = str(latest.get("id") or "")
                sender = latest.get("from") or {}
                sender_id = str(sender.get("id") or "")
                sender_username = (sender.get("username") or "").lstrip("@").strip()
                text = (latest.get("message") or latest.get("text") or "").strip()
                created_dt = _parse_utc(latest.get("created_time", ""))
                story_ref = latest.get("story") or {}

                # Strict safety checks:
                # 1. Never reply to ourselves (by ID OR username!)
                if not mid or not sender_id or sender_id in own_ids or sender_username.lower() == own_username:
                    continue
                # 2. Skip already handled messages
                if mid in replied_set:
                    continue
                # 3. Skip blocked usernames (e.g. close friends configured in control.json)
                if sender_username.lower() in blocked_users:
                    brand_sum["skipped"] += 1
                    continue
                # 4. Skip messages outside Meta's safe messaging window
                if created_dt and (now_utc - created_dt).total_seconds() / 3600.0 > max_age_hours:
                    continue
                # 5. Skip empty/attachment-only messages without text
                if not text:
                    continue

                # Build short thread context (oldest -> newest, up to 4 messages)
                thread_lines = []
                for m in reversed(messages[:4]):
                    mf = m.get("from") or {}
                    who = "من (صاحب پیج)" if (
                        str(mf.get("id") or "") in own_ids
                        or (mf.get("username") or "").lstrip("@").lower() == own_username
                    ) else f"مخاطب (@{mf.get('username') or 'user'})"
                    mtxt = (m.get("message") or "").strip() or "[رسانه/واکنش]"
                    thread_lines.append(f"{who}: {mtxt}")
                thread_ctx = "\n".join(thread_lines)

                is_story_reply = bool(story_ref)
                story_hint = f"بله (ریپلای مستقیم به استوری: {json.dumps(story_ref, ensure_ascii=False)[:220]})" if is_story_reply else "خیر (پیام مستقیم)"

                scope_rule = (
                    "- خیلی مهم: اگر از لحن مکالمه مشخص است که این فرد دوست/آشنای صمیمی یا چت شخصیِ نامرتبط با ترید، طلا، لایو یا استوری‌های پیج است (مثلاً شوخی دوستانه و چت خصوصی روزمره)، حتماً فقط بنویس: SKIP تا خودم دستی جوابش رو بدم.\n"
                    "- اما اگر مخاطب/فالوور به استوری ریپلای زده، یا درباره ترید، طلا، مدیریت ریسک، لایو ترید، سوال آموزشی یا همکاری پیام داده، حتماً جواب بده."
                    if scope == "story_and_trading"
                    else "- به همهٔ پیام‌های واقعی مخاطبان جواب بده و فقط اسپم/تبلیغ/توهین را SKIP کن."
                )
                extra_dm_rule = f"- دستور ویژهٔ الان: {extra_instructions}\n" if extra_instructions else ""

                reply_prompt = (
                    f"تو محمدپویا هستی، صاحب پیج ترید طلا @{own_username}.\n"
                    "با فارسی محاوره‌ای ایرانی (تهرانی)، خاکی، محترمانه، کوتاه (۱ تا ۳ جمله) و حرفه‌ای جواب دایرکت مخاطب رو بده.\n"
                    "قوانین سخت:\n"
                    "- هیچ‌وقت لحن رباتی یا «ممنون از پیام ارزشمند شما» ننویس.\n"
                    "- هیچ سیگنال خرید/فروش یا وعده سود تضمینی نده.\n"
                    f"- اگه درباره لایو ترید پرسید، بگو لایو ترید روزانه {live_trade_time} برگزار می‌شه.\n"
                    "- اگه ریپلای به استوری اخیر بود، دقیق و مرتبط با استوری جواب بده.\n"
                    f"{scope_rule}\n"
                    f"{extra_dm_rule}"
                    "- اگه پیام اسپم، تبلیغ، لینک کلاهبرداری یا توهین بود، فقط بنویس: SKIP\n\n"
                    f"آخرین استوری‌های پیج:\n{stories_ctx}\n\n"
                    f"آیا ریپلای به استوری بوده؟ {story_hint}\n"
                    f"تاریخچهٔ کوتاه همین چت:\n{thread_ctx}\n\n"
                    f"آخرین پیام مخاطب (@{sender_username}):\n{text}\n"
                )
                reply_text = call_gemini_text(api_key, reply_prompt).strip()
                if not reply_text or reply_text.upper() == "SKIP":
                    replied_set.add(mid)
                    skipped_ids.append(mid)
                    brand_sum["skipped"] += 1
                    continue

                tool_payload = {
                    "account": ig_account,
                    "tool_slug": send_dm_slug,
                    "arguments": {
                        "ig_user_id": ig_user_id,
                        "recipient_id": sender_id,
                        "text": reply_text,
                        "reply_to_message_id": mid,
                    },
                }
                pending_sends.append((mid, sender_username, tool_payload))
                if len(pending_sends) >= max_replies:
                    break

            sent_ids: List[str] = []
            if pending_sends:
                send_res = mcp.call_tool(
                    "COMPOSIO_MULTI_EXECUTE_TOOL",
                    {
                        "session_id": dm_sid,
                        "sync_response_to_workbench": False,
                        "current_step": "REPLYING_IG_DMS",
                        "current_step_metric": f"0/{len(pending_sends)}",
                        "thought": f"Send DM replies on @{own_username}.",
                        "tools": [p[2] for p in pending_sends],
                    },
                )
                send_results = send_res["data"]["results"]
                for idx, (mid, uname, payload) in enumerate(pending_sends):
                    r = send_results[idx].get("response", {})
                    if r.get("successful"):
                        sent_ids.append(mid)
                        brand_sum["replied"] += 1
                        brand_sum["recent_actions"].append({"to": f"@{uname}", "status": "replied"})
                    else:
                        err_txt = str(r)[:220]
                        # Retry once without reply_to_message_id if not 2534022 window error
                        if "2534022" in err_txt:
                            skipped_ids.append(mid)
                            brand_sum["errors"].append(f"@{uname}: 24h window/webhook (2534022)")
                        else:
                            retry_args = dict(payload["arguments"])
                            retry_args.pop("reply_to_message_id", None)
                            retry_res = mcp.call_tool(
                                "COMPOSIO_MULTI_EXECUTE_TOOL",
                                {
                                    "session_id": dm_sid,
                                    "sync_response_to_workbench": False,
                                    "current_step": "RETRY_IG_DM_NO_REPLY_REF",
                                    "current_step_metric": "0/1",
                                    "thought": f"Retry DM reply without reply_to_message_id for @{uname}.",
                                    "tools": [{"account": ig_account, "tool_slug": send_dm_slug, "arguments": retry_args}],
                                },
                            )
                            rr = retry_res["data"]["results"][0].get("response", {})
                            if rr.get("successful"):
                                sent_ids.append(mid)
                                brand_sum["replied"] += 1
                                brand_sum["recent_actions"].append({"to": f"@{uname}", "status": "replied"})
                            else:
                                brand_sum["errors"].append(f"@{uname}: {str(rr)[:180]}")

            print(
                f"[ig-dm:@{own_username}] Checked {brand_sum['checked_conversations']} fresh threads -> "
                f"replied={brand_sum['replied']}, skipped={brand_sum['skipped']}, errors={len(brand_sum['errors'])}",
                flush=True,
            )

            all_recorded = sent_ids + skipped_ids
            if all_recorded:
                acct.setdefault("replied_dm_ids", []).extend(all_recorded)
                # Deduplicate preserving order, keep latest 400 IDs
                acct["replied_dm_ids"] = list(dict.fromkeys(acct["replied_dm_ids"]))[-400:]
        except Exception as exc:
            err_short = f"{type(exc).__name__}: {str(exc)[:200]}"
            print(f"Warning: Instagram DM sync failed for @{own_username} ({err_short})", file=sys.stderr, flush=True)
            brand_sum["errors"].append(err_short)

        summary["brands"][brand_key] = brand_sum

    return summary


def handle_youtube_comments(
    api_key: str,
    mcp: ComposioMCPClient,
    history: Dict[str, Any],
    control: Dict[str, Any],
) -> Dict[str, Any]:
    yt_enabled = (control.get("youtube") or {}).get("omittedhq_comments_enabled", True)
    if not yt_enabled:
        print("[youtube:@omittedhq] Comment auto-reply disabled in control.json.", flush=True)
        return {"enabled": False, "replied": 0}

    yt_cfg = history.get("youtube", {}).get("omittedhq")
    if not yt_cfg:
        return {"enabled": True, "replied": 0}
    channel_id = yt_cfg["channel_id"]
    yt_account = yt_cfg["composio_account_id"]
    replied_set = set(yt_cfg.get("replied_comment_ids", []))

    try:
        res = mcp.call_tool(
            "COMPOSIO_SEARCH_TOOLS",
            {
                "queries": [{"use_case": "list youtube channel comments and reply to comments"}],
                "session": {"generate_id": True},
            },
        )
        yt_sid = res["data"]["session"]["id"]

        list_res = mcp.call_tool(
            "COMPOSIO_MULTI_EXECUTE_TOOL",
            {
                "session_id": yt_sid,
                "sync_response_to_workbench": False,
                "current_step": "FETCHING_YOUTUBE_COMMENTS",
                "current_step_metric": "0/1",
                "thought": "Fetch latest comment threads on @OmittedHQ YouTube channel.",
                "tools": [
                    {
                        "account": yt_account,
                        "tool_slug": "YOUTUBE_LIST_COMMENT_THREADS2",
                        "arguments": {
                            "part": "snippet,replies",
                            "allThreadsRelatedToChannelId": channel_id,
                            "maxResults": 15,
                            "order": "time",
                            "textFormat": "plainText",
                        },
                    }
                ],
            },
        )
        threads = list_res["data"]["results"][0]["response"].get("data", {}).get("items", [])
        reply_tools = []
        new_replied_ids = []

        for thread in threads:
            top = thread.get("snippet", {}).get("topLevelComment", {})
            cid = top.get("id")
            snip = top.get("snippet", {})
            author_channel = snip.get("authorChannelId", {}).get("value", "")
            text = (snip.get("textDisplay") or "").strip()
            existing_replies = thread.get("replies", {}).get("comments", [])

            if not cid or not text or cid in replied_set or author_channel == channel_id:
                continue
            if any(r.get("snippet", {}).get("authorChannelId", {}).get("value") == channel_id for r in existing_replies):
                replied_set.add(cid)
                new_replied_ids.append(cid)
                continue

            reply_prompt = (
                "You are the calm, documentary-grade voice of the English YouTube channel Omitted (@OmittedHQ). "
                f"Viewer comment:\n{text}\n\n"
                "If spam, gibberish, or toxic trolling, output ONLY: SKIP\n"
                "Otherwise write a sharp, authentic 1-2 sentence reply in natural English (no emoji spam, no 'Great comment!', no em-dashes)."
            )
            reply_text = call_gemini_text(api_key, reply_prompt).strip()
            if not reply_text or reply_text.upper() == "SKIP":
                continue

            reply_tools.append(
                {
                    "account": yt_account,
                    "tool_slug": "YOUTUBE_CREATE_COMMENT_REPLY",
                    "arguments": {"parentId": cid, "textOriginal": reply_text},
                }
            )
            new_replied_ids.append(cid)
            if len(reply_tools) >= 5:
                break

        if reply_tools:
            mcp.call_tool(
                "COMPOSIO_MULTI_EXECUTE_TOOL",
                {
                    "session_id": yt_sid,
                    "sync_response_to_workbench": False,
                    "current_step": "REPLYING_YOUTUBE_COMMENTS",
                    "current_step_metric": f"0/{len(reply_tools)}",
                    "thought": "Reply to new unanswered comments on @OmittedHQ.",
                    "tools": reply_tools,
                },
            )
            print(f"[youtube:@omittedhq] Replied to {len(reply_tools)} new comments.", flush=True)
        else:
            print("[youtube:@omittedhq] Checked comments — no new unanswered viewer comments.", flush=True)

        if new_replied_ids:
            yt_cfg.setdefault("replied_comment_ids", []).extend(new_replied_ids)
            yt_cfg["replied_comment_ids"] = list(dict.fromkeys(yt_cfg["replied_comment_ids"]))[-200:]
        return {"enabled": True, "replied": len(reply_tools)}
    except Exception as exc:
        print(f"Warning: YouTube comment sync skipped ({exc})", file=sys.stderr, flush=True)
        return {"enabled": True, "replied": 0, "error": str(exc)}


def dispatch_github_workflow(workflow_file: str, inputs: Dict[str, str]) -> Tuple[bool, str]:
    token = os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    if not token or not repo:
        return False, "Missing GITHUB_TOKEN or GITHUB_REPOSITORY"
    url = f"https://api.github.com/repos/{repo}/actions/workflows/{workflow_file}/dispatches"
    payload = json.dumps({"ref": branch, "inputs": inputs}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "ig-story-cloud/2.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return (200 <= resp.status < 300), f"HTTP {resp.status}"
    except Exception as exc:
        return False, str(exc)


def prune_old_published(max_age_hours: int = 36) -> None:
    PUBLISHED_DIR.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - max_age_hours * 3600
    for f in PUBLISHED_DIR.glob("*.jpg"):
        if f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)


def git_push_files(paths: List[str], message: str) -> None:
    existing = [p for p in paths if (BASE_DIR / p).exists()]
    if not existing:
        return
    subprocess.run(["git", "add", "--all", *existing], cwd=BASE_DIR, check=True)
    # Check ONLY staged changes so untracked files like __pycache__/ never trigger an empty commit
    staged = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=BASE_DIR)
    if staged.returncode == 0:
        return
    subprocess.run(["git", "commit", "-m", message], cwd=BASE_DIR, check=True)
    subprocess.run(["git", "push", "origin", "HEAD"], cwd=BASE_DIR, check=True)


def wait_for_public_url(url: str, timeout_sec: int = 60) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "ig-story-cloud/2.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
        time.sleep(3)
    raise RuntimeError(f"Public image URL did not become ready in {timeout_sec}s: {url}")


def build_drive_status(
    history: Dict[str, Any],
    control: Dict[str, Any],
    queue: Dict[str, Any],
    mode: str,
    dm_summary: Optional[Dict[str, Any]] = None,
    yt_summary: Optional[Dict[str, Any]] = None,
    ig_ops_summary: Optional[Dict[str, Any]] = None,
    page_analytics_updated_utc: str = "",
    code_updates: Optional[List[str]] = None,
    code_errors: Optional[List[str]] = None,
    trigger_note: str = "",
) -> Dict[str, Any]:
    now_utc = dt.datetime.now(dt.timezone.utc)
    tehran_now = now_utc.astimezone(dt.timezone(dt.timedelta(hours=3, minutes=30)))
    accounts_status = {}
    for bk in IG_BRANDS:
        acct = (history.get("accounts") or {}).get(bk) or {}
        posted = acct.get("posted") or []
        last = posted[-1] if posted else {}
        accounts_status[bk] = {
            "username": acct.get("username"),
            "enabled": bool(((control.get("accounts") or {}).get(bk) or {}).get("enabled", True)),
            "total_posted": len(posted),
            "last_story": {
                "timestamp_utc": last.get("timestamp_utc"),
                "layout": last.get("layout"),
                "headline": last.get("headline"),
                "has_cta": last.get("has_cta", True),
                "permalink": last.get("permalink"),
            } if last else None,
            "cta_status": compute_cta_status(bk, posted, control, now_utc),
            "pending_queue_count": sum(1 for item in (queue.get("pending") or []) if item.get("brand") == bk),
        }

    return {
        "updated_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_tehran": tehran_now.strftime("%Y-%m-%d %H:%M IRST"),
        "last_run_mode": mode,
        "accounts": accounts_status,
        "dm_auto_reply": dm_summary or {"enabled": bool((control.get("dm_auto_reply") or {}).get("enabled", True))},
        "youtube": yt_summary or {"enabled": bool((control.get("youtube") or {}).get("omittedhq_comments_enabled", True))},
        "ig_ops": ig_ops_summary,
        "page_analytics_updated_utc": page_analytics_updated_utc,
        "applied_code_updates": code_updates or [],
        "code_update_errors": code_errors or [],
        "last_trigger_note": trigger_note,
    }


def sync_from_drive(
    bridge: DriveControlBridge,
    control: Dict[str, Any],
    queue: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any], Optional[Dict[str, Any]], List[str], List[str], List[str]]:
    """Pull control.json, queue.json, trigger.json, and optional verified code updates from Google Drive."""
    changed_repo_files: List[str] = []
    if not bridge.connected:
        return control, queue, None, [], [], changed_repo_files

    drive_ctrl = bridge.read_json_file("control.json")
    if drive_ctrl:
        merged_ctrl = deep_merge(DEFAULT_CONTROL, drive_ctrl)
        if merged_ctrl != control:
            control = merged_ctrl
            CONTROL_PATH.write_text(json.dumps(control, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            changed_repo_files.append("control.json")
            print("[drive-bridge] Synced updated control.json from Google Drive.", flush=True)
    else:
        # Bootstrap control.json in Drive if missing
        bridge.write_json_file("control.json", control)

    drive_queue = bridge.read_json_file("queue.json")
    if drive_queue and isinstance(drive_queue.get("pending"), list):
        drive_queue.setdefault("published", [])
        if drive_queue != queue:
            queue = drive_queue
            QUEUE_PATH.write_text(json.dumps(queue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            changed_repo_files.append("queue.json")
            print(f"[drive-bridge] Synced queue.json from Drive ({len(queue['pending'])} pending).", flush=True)
    else:
        bridge.write_json_file("queue.json", queue)

    trigger = bridge.read_json_file("trigger.json")
    if trigger is None:
        bridge.write_json_file(
            "trigger.json",
            {"run_now": False, "action": "publish_stories", "brand": "all", "force_cta": False, "note": "", "last_triggered_utc": "", "last_result": ""},
        )

    applied_code: List[str] = []
    code_errors: List[str] = []
    if control.get("allow_code_updates_from_drive", True):
        applied_code, code_errors = bridge.sync_code_updates(BASE_DIR)
        changed_repo_files.extend(applied_code)

    return control, queue, trigger, applied_code, code_errors, changed_repo_files


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["stories", "dms", "sync", "all"], default="stories")
    parser.add_argument("--brand", default="all", help="all | mohammadpooya | darycheh | blackgarage")
    parser.add_argument("--force-cta", action="store_true", help="Force CTA on this run")
    parser.add_argument("--force-analytics", action="store_true", help="Force refresh of page_analytics.json in Drive")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--sample", action="store_true", help="Render offline sample card for --dry-run testing without API key")
    args = parser.parse_args()

    history = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    control = load_control()
    queue = load_queue()
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")

    # Fast offline sample dry-run for visual QA
    if args.dry_run and args.sample:
        sample_spec = {
            "brand": "mohammadpooya",
            "layout": "note",
            "badge": "یادداشت ترید طلا",
            "headline": "بزرگ‌ترین دشمن حسابت، سودِ خوبِ دیروزه",
            "punchline": "بعد از سود سنگین، مغز دنبال هیجانه نه ستاپ",
            "body": "بیشتر دراودان‌های سنگین روی طلا دقیقاً روزی اتفاق می‌افته که دیروزش عالی بستی و امروز با اعتمادبه‌نفس زیادی حجم رو بالا می‌بری.\n\nبازار هیچ تعهدی نداره سود دیروزت رو امروز هم تکرار کنه.",
            "cta": "",
            "source": "Pooya FX",
            "topic": "Overconfidence after a winning day on XAUUSD",
        }
        out_jpg = PUBLISHED_DIR / f"sample_mohammadpooya_{ts}.jpg"
        render_story(sample_spec, out_jpg)
        print(f"SAMPLE DRY RUN rendered -> {out_jpg}", flush=True)
        return

    api_key = os.environ.get("GEMINI_API_KEY", "")
    composio_key = os.environ.get("COMPOSIO_API_KEY", "")

    mcp: Optional[ComposioMCPClient] = None
    bridge: Optional[DriveControlBridge] = None
    changed_repo_files: List[str] = []
    applied_code: List[str] = []
    code_errors: List[str] = []
    trigger_note = ""

    if not args.dry_run and composio_key:
        mcp = ComposioMCPClient(consumer_api_key=composio_key)
        mcp.connect()
        bridge = DriveControlBridge(
            mcp,
            folder_id=control.get("drive_folder_id", DEFAULT_DRIVE_FOLDER_ID),
            folder_name=control.get("drive_folder_name", DEFAULT_DRIVE_FOLDER_NAME),
        )
        if bridge.connect():
            control, queue, trigger, applied_code, code_errors, changed_repo_files = sync_from_drive(bridge, control, queue)
            # Handle remote trigger.json from Neon in dms/sync mode
            if trigger and trigger.get("run_now") and args.mode in ("dms", "sync"):
                action = (trigger.get("action") or "publish_stories").strip().lower()
                t_brand = (trigger.get("brand") or "all").strip().lower()
                t_force_cta = bool(trigger.get("force_cta", False))
                now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                if action == "publish_stories":
                    ok, detail = dispatch_github_workflow(
                        "publish-stories.yml",
                        {"brand": t_brand, "force_cta": "true" if t_force_cta else "false"},
                    )
                    trigger_note = f"Dispatched publish-stories.yml (brand={t_brand}): ok={ok} ({detail})"
                    print(f"[drive-bridge] {trigger_note}", flush=True)
                elif action == "reply_dms":
                    trigger_note = "Executing reply_dms immediately in current run"
                    print(f"[drive-bridge] {trigger_note}", flush=True)
                elif action == "refresh_analytics":
                    args.force_analytics = True
                    trigger_note = f"Forcing page_analytics.json refresh (brand={t_brand})"
                    print(f"[drive-bridge] {trigger_note}", flush=True)
                else:
                    trigger_note = f"Unknown trigger action '{action}'"
                trigger["run_now"] = False
                trigger["last_triggered_utc"] = now_iso
                trigger["last_result"] = trigger_note
                bridge.write_json_file("trigger.json", trigger)

    dm_summary: Optional[Dict[str, Any]] = None
    yt_summary: Optional[Dict[str, Any]] = None
    ig_ops_summary: Optional[Dict[str, Any]] = None
    page_analytics_updated_utc = ""
    force_analytics = bool(args.force_analytics)
    queue_modified = False

    # Process Neon's ig_ops.json queue (full IG + queue + control commands)
    if not args.dry_run and mcp is not None and bridge is not None and bridge.connected:
        try:
            ig_ops_summary, ops_force_analytics, control, ops_q_mod = process_ig_ops(
                mcp=mcp,
                bridge=bridge,
                control=control,
                control_path=CONTROL_PATH,
                changed_repo_files=changed_repo_files,
                published_dir=PUBLISHED_DIR,
                git_push_fn=git_push_files,
                wait_url_fn=wait_for_public_url,
                render_story_fn=render_story,
                queue=queue,
                dispatch_fn=dispatch_github_workflow,
            )
            if ops_force_analytics:
                force_analytics = True
            if ops_q_mod:
                queue_modified = True
        except Exception as exc:
            print(f"[ig-ops] Unexpected error: {exc}", flush=True)
            ig_ops_summary = {"status": "error", "error": str(exc)[:260]}

    # === MODE: STORIES (or ALL) ===
    if args.mode in ("stories", "all"):
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is required for story generation.")
        prune_old_published()
        shift_map = {"darycheh": -180, "blackgarage": -210, "mohammadpooya": -20}
        target_brands = IG_BRANDS if args.brand == "all" else tuple(b for b in IG_BRANDS if b == args.brand)
        active_brands = [
            bk for bk in target_brands
            if bool(((control.get("accounts") or {}).get(bk) or {}).get("enabled", True))
        ]
        generated: Dict[str, Dict[str, Any]] = {}

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            for brand_key in active_brands:
                acct = history["accounts"][brand_key]
                posted = acct.get("posted", [])
                past_topics = [p.get("topic", "") for p in posted]

                queued_item = pop_queued_story(queue, brand_key)
                if queued_item is not None:
                    queue_modified = True
                    spec = dict(queued_item)
                    spec["brand"] = brand_key
                    spec.setdefault("layout", "note" if brand_key == "mohammadpooya" else "fact")
                    spec.setdefault("source", "Pooya FX" if brand_key == "mohammadpooya" else acct.get("username", ""))
                    spec.setdefault("art_prompt_en", "")
                    print(f"[{brand_key}] Using queued custom story from Neon: '{spec.get('headline', '')[:50]}'", flush=True)
                else:
                    cta_info = compute_cta_status(brand_key, posted, control)
                    include_cta = True if args.force_cta else bool(cta_info["include_cta"])
                    layout = next_layout(brand_key, posted, control, include_cta=include_cta)
                    print(f"[{brand_key}] Generating '{layout}' story spec (include_cta={include_cta})...", flush=True)
                    spec = generate_story_spec(api_key, brand_key, layout, past_topics, control, include_cta=include_cta)

                art_file = pick_background_art(
                    api_key, brand_key, spec["layout"], spec.get("art_prompt_en", ""), tmp / f"{brand_key}_bg.jpg"
                )
                if art_file:
                    spec["bg_image"] = str(art_file)
                    spec["bg_shift_y"] = shift_map.get(brand_key, -160)

                out_name = f"{brand_key}_{ts}.jpg"
                out_jpg = PUBLISHED_DIR / out_name
                render_story(spec, out_jpg)
                print(f"[{brand_key}] Rendered 1080x1920 JPEG -> {out_jpg.name}", flush=True)
                generated[brand_key] = {
                    "spec": spec,
                    "filename": out_name,
                    "path": out_jpg,
                    "has_cta": bool((spec.get("cta") or "").strip()),
                    "queued_item": queued_item,
                }

        if args.dry_run:
            print("DRY RUN complete.", flush=True)
            return

        if generated and mcp is not None:
            repo = os.environ["GITHUB_REPOSITORY"]
            branch = os.environ.get("GITHUB_REF_NAME", "main")
            pub_brands = list(generated.keys())

            git_push_files(["published"], f"chore: upload rendered stories {ts}")

            raw_urls: Dict[str, str] = {}
            for brand_key, item in generated.items():
                url = f"https://raw.githubusercontent.com/{repo}/{branch}/published/{item['filename']}"
                wait_for_public_url(url)
                raw_urls[brand_key] = url
                print(f"[{brand_key}] Public CDN URL ready: {url}", flush=True)

            mcp.init_instagram_session()
            create_tools = [
                {
                    "account": history["accounts"][bk]["composio_account_id"],
                    "tool_slug": "INSTAGRAM_POST_IG_USER_MEDIA",
                    "arguments": {
                        "ig_user_id": history["accounts"][bk]["ig_user_id"],
                        "media_type": "STORIES",
                        "image_url": raw_urls[bk],
                    },
                }
                for bk in pub_brands
            ]
            create_res = mcp.execute_tools(create_tools, "CREATING_STORY_CONTAINERS")
            results = create_res["data"]["results"]
            creation_ids = {}
            for idx, bk in enumerate(pub_brands):
                r = results[idx]["response"]
                if not r.get("successful"):
                    raise RuntimeError(f"Container creation failed for {bk}: {r}")
                creation_ids[bk] = r["data"]["id"]
                print(f"[{bk}] Container created: {creation_ids[bk]}", flush=True)

            publish_tools = [
                {
                    "account": history["accounts"][bk]["composio_account_id"],
                    "tool_slug": "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH",
                    "arguments": {
                        "ig_user_id": history["accounts"][bk]["ig_user_id"],
                        "creation_id": creation_ids[bk],
                    },
                }
                for bk in pub_brands
            ]
            pub_res = mcp.execute_tools(publish_tools, "PUBLISHING_STORIES")
            pub_results = pub_res["data"]["results"]
            story_ids = {}
            for idx, bk in enumerate(pub_brands):
                r = pub_results[idx]["response"]
                if not r.get("successful"):
                    raise RuntimeError(f"Story publish failed for {bk}: {r}")
                story_ids[bk] = r["data"]["id"]
                print(f"[{bk}] Published Story ID: {story_ids[bk]}", flush=True)

            verify_tools = [
                {
                    "account": history["accounts"][bk]["composio_account_id"],
                    "tool_slug": "INSTAGRAM_GET_IG_USER_STORIES",
                    "arguments": {"ig_user_id": history["accounts"][bk]["ig_user_id"]},
                }
                for bk in pub_brands
            ]
            ver_res = mcp.execute_tools(verify_tools, "VERIFYING_LIVE_STORIES")
            now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")
            for idx, bk in enumerate(pub_brands):
                stories = ver_res["data"]["results"][idx]["response"].get("data", {}).get("data", [])
                match = next((s for s in stories if s.get("id") == story_ids[bk]), None)
                permalink = match.get("permalink", "") if match else ""
                spec = generated[bk]["spec"]
                history["accounts"][bk]["posted"].append(
                    {
                        "timestamp_utc": match.get("timestamp", now_iso) if match else now_iso,
                        "layout": spec["layout"],
                        "topic": spec.get("topic", ""),
                        "headline": spec.get("headline", ""),
                        "has_cta": generated[bk]["has_cta"],
                        "story_id": story_ids[bk],
                        "permalink": permalink,
                        "image_url": raw_urls[bk],
                    }
                )
                if generated[bk].get("queued_item") is not None:
                    q_done = dict(generated[bk]["queued_item"])
                    q_done["published_utc"] = now_iso
                    q_done["story_id"] = story_ids[bk]
                    q_done["permalink"] = permalink
                    queue.setdefault("published", []).append(q_done)
                    queue["published"] = queue["published"][-50:]
                print(f"[{bk}] LIVE VERIFIED: {permalink or story_ids[bk]}", flush=True)

            changed_repo_files.append("history.json")

        # Also sync DMs & YouTube comments on story runs
        if mcp is not None and api_key:
            dm_summary = handle_instagram_dms(api_key, mcp, history, control)
            yt_summary = handle_youtube_comments(api_key, mcp, history, control)
            changed_repo_files.append("history.json")

    # === MODE: DMS ===
    elif args.mode == "dms":
        if mcp is not None and api_key:
            dm_summary = handle_instagram_dms(api_key, mcp, history, control)
            changed_repo_files.append("history.json")

    if queue_modified:
        QUEUE_PATH.write_text(json.dumps(queue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        changed_repo_files.append("queue.json")
        if bridge and bridge.connected:
            bridge.write_json_file("queue.json", queue)

    if "history.json" in changed_repo_files:
        HISTORY_PATH.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Refresh live page_analytics.json (auto every 2h or immediately when requested)
    if not args.dry_run and mcp is not None and bridge is not None and bridge.connected:
        try:
            analytics_doc = refresh_page_analytics(
                mcp=mcp,
                bridge=bridge,
                force=force_analytics,
                target_brand=args.brand,
                max_age_hours=1.0,
            )
            if isinstance(analytics_doc, dict):
                page_analytics_updated_utc = str(analytics_doc.get("updated_utc") or "")
        except Exception as exc:
            print(f"[ig-analytics] Unexpected error: {exc}", flush=True)

    # Push private status report back to Google Drive for Neon
    if bridge and bridge.connected:
        status_payload = build_drive_status(
            history,
            control,
            queue,
            args.mode,
            dm_summary=dm_summary,
            yt_summary=yt_summary,
            ig_ops_summary=ig_ops_summary,
            page_analytics_updated_utc=page_analytics_updated_utc,
            code_updates=applied_code,
            code_errors=code_errors,
            trigger_note=trigger_note,
        )
        bridge.write_json_file("status.json", status_payload)
        if NEON_GUIDE_PATH.exists() and "NEON_GUIDE.md" not in bridge._file_index:
            bridge.write_text_file("NEON_GUIDE.md", NEON_GUIDE_PATH.read_text(encoding="utf-8"), mime_type="text/markdown")

    if not args.dry_run and changed_repo_files:
        unique_files = list(dict.fromkeys(changed_repo_files))
        git_push_files(unique_files, f"chore: sync {args.mode} run {ts}")

    print(f"ALL DONE (mode={args.mode})!", flush=True)


if __name__ == "__main__":
    main()
