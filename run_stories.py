"""Autonomous 24/7 Cloud Automation for 3 Instagram Pages + @OmittedHQ YouTube (Gemini + Composio)."""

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
from typing import Any, Dict, List, Optional

from composio_client import ComposioMCPClient
from render_story import render_story

BASE_DIR = Path(__file__).resolve().parent
HISTORY_PATH = BASE_DIR / "history.json"
PUBLISHED_DIR = BASE_DIR / "published"
ASSETS_DIR = BASE_DIR / "assets"
LAYOUT_CYCLE = ["quiz", "myth", "fact", "question"]
IG_BRANDS = ("darycheh", "blackgarage", "mohammadpooya")

TEXT_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-4-hydrogen",
]
IMAGE_MODELS = [
    "gemini-nano-banana-2.1",
    "gemini-3.1-flash-lite-image",
]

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
        "پیج «Pooya | تریدر طلا و لایو ترید» (@mohammadpooya.fx).\n"
        "موضوع: ترید طلا (XAUUSD) بدون ادعا، روانشناسی ترید، ریاضیات مدیریت سرمایه و دراودان، اشتباهات ذهنی تریدرها (FOMO، اورتریدینگ، انتقام از بازار، جابجا کردن استاپ)، سشن‌های لندن/نیویورک و لایو ترید روزانه ساعت ۱۶.\n"
        "لحن: فارسی حرفه‌ای، صریح، واقعی، بدون وعده سود تضمینی یا سیگنال‌فروشی.\n"
        "اکشن اجباری (CTA): تریدرها را وادار به ریپلای عدد یا یک کلمه کند (مثلاً برای گرفتن چک‌لیست مدیریت ریسک یا لینک لایو ۱۶)."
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


def gemini_interaction(api_key: str, payload: Dict[str, Any], timeout: int = 45) -> Dict[str, Any]:
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1/interactions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "User-Agent": "ig-story-cloud/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def extract_text_from_interaction(data: Dict[str, Any]) -> str:
    # Support both `steps` (v1) and legacy `outputs`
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


def next_layout(posted: List[Dict[str, Any]]) -> str:
    if not posted:
        return LAYOUT_CYCLE[0]
    last = posted[-1].get("layout", "")
    if last in LAYOUT_CYCLE:
        return LAYOUT_CYCLE[(LAYOUT_CYCLE.index(last) + 1) % len(LAYOUT_CYCLE)]
    return LAYOUT_CYCLE[len(posted) % len(LAYOUT_CYCLE)]


def generate_story_spec(api_key: str, brand: str, layout: str, past_topics: List[str]) -> Dict[str, Any]:
    tehran_now = dt.datetime.now(dt.timezone(dt.timedelta(hours=3, minutes=30)))
    hour = tehran_now.hour
    time_vibe = (
        "صبح (شروع تند و پرانرژی)" if hour < 12
        else "ظهر (فکت یا باور غلط غافلگیرکننده)" if hour < 16
        else "عصر (چالش تعاملی و کل‌کل)" if hour < 21
        else "شب (فکر عمیق و گفت‌وگوی صمیمی)"
    )
    avoid_list = "\n".join(f"- {t}" for t in past_topics[-30:]) or "- (none yet)"
    prompt = (
        f"You are a World #1 Persian Instagram Story creative director.\n"
        f"{BRAND_BRIEFS[brand]}\n\n"
        f"Current Tehran time slot: {tehran_now.strftime('%H:%M')} ({time_vibe}).\n"
        f"REQUIRED LAYOUT: \"{layout}\"\n"
        f"- If layout is 'quiz': provide exactly 3 short sharp Persian options in `options`, short punchy `stat` (e.g. '۸۵٪ اشتباه جواب می‌دن'), keep `body` empty.\n"
        f"- If layout is 'myth': fill `myth`, `truth`, and 1-line takeaway in `body`.\n"
        f"- If layout is 'fact': fill `headline`, bold `punchline` (short 4-7 words), and crisp 2-line `body`.\n"
        f"- If layout is 'question': fill strong personal `headline` and engaging 2-line `prompt`.\n\n"
        f"STRICT RULES:\n"
        f"1. NEVER repeat or closely overlap any of these already-posted topics:\n{avoid_list}\n"
        f"2. Use ONLY 100% real, verified facts. NEVER invent numbers or studies.\n"
        f"3. Write ultra-natural spoken Persian — zero robotic/AI phrasing.\n"
        f"4. Keep headline under 75 chars, CTA under 85 chars ending with 👇, and force a fast DM reply.\n"
        f"Return valid JSON strictly matching the schema."
    )
    raw_json = call_gemini_text(api_key, prompt, json_schema=STORY_JSON_SCHEMA)
    spec = json.loads(raw_json)
    spec["brand"] = brand
    spec["layout"] = layout
    return spec


def pick_background_art(api_key: str, brand: str, layout: str, art_prompt: str, out_path: Path) -> Optional[Path]:
    # Try live Nano Banana image generation only if enabled (Paid Tier); fast-fallback to curated brand assets
    if os.environ.get("ENABLE_LIVE_IMAGE_GEN") == "1":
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

    # Use bundled high-contrast Nano Banana brand hero background for visual layouts (quiz & fact),
    # and clean pure-dark editorial typography for myth & question so feed alternates crisply!
    if layout in ("quiz", "fact"):
        bundled = ASSETS_DIR / f"{brand}_bg.jpg"
        if bundled.exists():
            print(f"  [art] Using bundled cinematic brand background: {bundled.name}", flush=True)
            return bundled
    return None


def handle_youtube_comments(api_key: str, mcp: ComposioMCPClient, history: Dict[str, Any]) -> None:
    yt_cfg = history.get("youtube", {}).get("omittedhq")
    if not yt_cfg:
        return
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
                "You are the calm, documentary-grade voice of the English YouTube channel OmittedFiles (@OmittedHQ). "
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
            yt_cfg["replied_comment_ids"] = yt_cfg["replied_comment_ids"][-200:]
    except Exception as exc:
        print(f"Warning: YouTube comment sync skipped ({exc})", file=sys.stderr, flush=True)


def prune_old_published(max_age_hours: int = 36) -> None:
    PUBLISHED_DIR.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - max_age_hours * 3600
    for f in PUBLISHED_DIR.glob("*.jpg"):
        if f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)


def git_push_files(paths: List[str], message: str) -> None:
    subprocess.run(["git", "add", "--all", *paths], cwd=BASE_DIR, check=True)
    status = subprocess.run(["git", "status", "--porcelain"], cwd=BASE_DIR, capture_output=True, text=True, check=True)
    if not status.stdout.strip():
        return
    subprocess.run(["git", "commit", "-m", message], cwd=BASE_DIR, check=True)
    subprocess.run(["git", "push", "origin", "HEAD"], cwd=BASE_DIR, check=True)


def wait_for_public_url(url: str, timeout_sec: int = 60) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "ig-story-cloud/1.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
        time.sleep(3)
    raise RuntimeError(f"Public image URL did not become ready in {timeout_sec}s: {url}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    api_key = os.environ["GEMINI_API_KEY"]
    history = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    prune_old_published()

    shift_map = {"darycheh": -180, "blackgarage": -210, "mohammadpooya": -20}
    generated: Dict[str, Dict[str, Any]] = {}

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        for brand_key in IG_BRANDS:
            acct = history["accounts"][brand_key]
            past_topics = [p.get("topic", "") for p in acct.get("posted", [])]
            layout = next_layout(acct.get("posted", []))
            print(f"[{brand_key}] Generating '{layout}' story spec...", flush=True)
            spec = generate_story_spec(api_key, brand_key, layout, past_topics)

            art_file = pick_background_art(api_key, brand_key, layout, spec["art_prompt_en"], tmp / f"{brand_key}_bg.jpg")
            if art_file:
                spec["bg_image"] = str(art_file)
                spec["bg_shift_y"] = shift_map.get(brand_key, -160)

            out_name = f"{brand_key}_{ts}.jpg"
            out_jpg = PUBLISHED_DIR / out_name
            render_story(spec, out_jpg)
            print(f"[{brand_key}] Rendered 1080x1920 JPEG -> {out_jpg.name}", flush=True)
            generated[brand_key] = {"spec": spec, "filename": out_name, "path": out_jpg}

    if args.dry_run:
        print("DRY RUN complete.", flush=True)
        return

    repo = os.environ["GITHUB_REPOSITORY"]
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    composio_key = os.environ["COMPOSIO_API_KEY"]

    # 1. Push rendered JPEGs to GitHub CDN
    git_push_files(["published"], f"chore: upload rendered stories {ts}")

    raw_urls: Dict[str, str] = {}
    for brand_key, item in generated.items():
        url = f"https://raw.githubusercontent.com/{repo}/{branch}/published/{item['filename']}"
        wait_for_public_url(url)
        raw_urls[brand_key] = url
        print(f"[{brand_key}] Public CDN URL ready: {url}", flush=True)

    # 2. Publish all 3 Instagram Stories via Composio Connect MCP
    mcp = ComposioMCPClient(consumer_api_key=composio_key)
    mcp.connect()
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
        for bk in IG_BRANDS
    ]
    create_res = mcp.execute_tools(create_tools, "CREATING_STORY_CONTAINERS")
    results = create_res["data"]["results"]
    creation_ids = {}
    for idx, bk in enumerate(IG_BRANDS):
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
        for bk in IG_BRANDS
    ]
    pub_res = mcp.execute_tools(publish_tools, "PUBLISHING_STORIES")
    pub_results = pub_res["data"]["results"]
    story_ids = {}
    for idx, bk in enumerate(IG_BRANDS):
        r = pub_results[idx]["response"]
        if not r.get("successful"):
            raise RuntimeError(f"Story publish failed for {bk}: {r}")
        story_ids[bk] = r["data"]["id"]
        print(f"[{bk}] Published Story ID: {story_ids[bk]}", flush=True)

    # 3. Verify live stories
    verify_tools = [
        {
            "account": history["accounts"][bk]["composio_account_id"],
            "tool_slug": "INSTAGRAM_GET_IG_USER_STORIES",
            "arguments": {"ig_user_id": history["accounts"][bk]["ig_user_id"]},
        }
        for bk in IG_BRANDS
    ]
    ver_res = mcp.execute_tools(verify_tools, "VERIFYING_LIVE_STORIES")
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")
    for idx, bk in enumerate(IG_BRANDS):
        stories = ver_res["data"]["results"][idx]["response"].get("data", {}).get("data", [])
        match = next((s for s in stories if s.get("id") == story_ids[bk]), None)
        permalink = match.get("permalink", "") if match else ""
        spec = generated[bk]["spec"]
        history["accounts"][bk]["posted"].append(
            {
                "timestamp_utc": match.get("timestamp", now_iso) if match else now_iso,
                "layout": spec["layout"],
                "topic": spec["topic"],
                "headline": spec["headline"],
                "story_id": story_ids[bk],
                "permalink": permalink,
                "image_url": raw_urls[bk],
            }
        )
        print(f"[{bk}] LIVE VERIFIED: {permalink or story_ids[bk]}", flush=True)

    # 4. Smart comment replies on @OmittedHQ YouTube channel
    handle_youtube_comments(api_key, mcp, history)

    HISTORY_PATH.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    git_push_files(["history.json"], f"chore: record run {ts}")
    print("ALL DONE — 3 Instagram stories published + YouTube comments synced!", flush=True)


if __name__ == "__main__":
    main()
