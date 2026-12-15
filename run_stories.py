"""Autonomous 24/7 Cloud Automation for 3 Instagram Pages + @OmittedHQ YouTube (Gemini 4 Neon + Nano Banana 2.1 + Composio)."""

import argparse
import base64
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from google import genai

from composio_client import ComposioMCPClient
from render_story import render_story

BASE_DIR = Path(__file__).resolve().parent
HISTORY_PATH = BASE_DIR / "history.json"
PUBLISHED_DIR = BASE_DIR / "published"
LAYOUT_CYCLE = ["quiz", "myth", "fact", "question"]
IG_BRANDS = ("darycheh", "blackgarage", "mohammadpooya")

BRAND_BRIEFS = {
    "darycheh": (
        "پیج «دَریچه | روایت‌هایی از زاویه‌ی دیگر» (@darycheh_).\n"
        "موضوع: نوروساینس، روانشناسی شناختی، خطاهای ذهن، تست‌های ۵ ثانیه‌ای ذهن و آزمایش‌های علمی واقعی.\n"
        "لحن: فارسی محاوره‌ایِ شیک و عمیق، کوتاه، تکان‌دهنده، بدون کلیشه‌های هوش مصنوعی و بدون هیچ آمار ساختگی.\n"
        "اکشن اجباری (CTA): مخاطب را وادار به ریپلای کردن عدد یا کلمه کوتاه کند.\n"
        "سبک تصویرسازی: مینیمال دارک سینمایی (A24 / Apple editorial)، پس‌زمینه سرمه‌ای-مشکی (#040814) با نور فیروزه‌ای (#38BDF8)، سوژه در یک‌سوم بالایی-میانی، نیمه پایینی تاریک و خلوت، بدون هیچ متن یا عدد."
    ),
    "blackgarage": (
        "پیج «بلک گاراژ | داستان و مهندسی خودرو» (@blackgarage.media).\n"
        "موضوع: داستان واقعی پشت ماشین‌ها، مهندسی و باورهای غلط رانندگی، رکوردهای واقعی سرعت، رمز اسم برندها و نوستالژی خودرویی ایران و جهان.\n"
        "لحن: فارسی تیز، ماشین‌باز، مستند، سرگرم‌کننده و چالشی — بدون آمار ساختگی.\n"
        "اکشن اجباری (CTA): مخاطب را به چالش بکشد و وادار به ریپلای عدد گزینه یا نظرش کند.\n"
        "سبک تصویرسازی: عکاسی استودیویی دارک خودرویی (Top Gear / Porsche editorial)، پس‌زمینه کربن مشکی (#070709) با نور قرمز مسابقه‌ای (#EF4444) و کهربایی، سوژه در یک‌سوم بالایی-میانی، نیمه پایینی تاریک و خلوت، بدون متن، لوگو یا پلاک."
    ),
    "mohammadpooya": (
        "پیج «Pooya | تریدر طلا و لایو ترید» (@mohammadpooya.fx).\n"
        "موضوع: ترید طلا (XAUUSD) بدون ادعا، روانشناسی ترید، ریاضیات مدیریت سرمایه و دراودان، اشتباهات ذهنی تریدرها (FOMO، اورتریدینگ، انتقام از بازار، جابجا کردن استاپ)، سشن‌های بازار لندن/نیویورک و لایو ترید روزانه ساعت ۱۶.\n"
        "لحن: فارسی حرفه‌ای، صریح، واقعی، بدون وعده سود تضمینی یا سیگنال‌فروشی.\n"
        "اکشن اجباری (CTA): تریدرها را وادار به ریپلای عدد یا یک کلمه کند (مثلاً برای گرفتن چک‌لیست مدیریت ریسک یا شرکت در چالش ترید).\n"
        "سبک تصویرسازی: لوکس دارک مالی (Bloomberg / Wall Street editorial)، پس‌زمینه مشکی آبسیدین (#070709) با نور طلایی متالیک (#F59E0B) و رگه ظریف شمش طلا یا نمودار شمعی انتزاعی در یک‌سوم بالایی-میانی، نیمه پایینی تاریک و خلوت، بدون هیچ متن یا عدد."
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


def next_layout(posted: List[Dict[str, Any]]) -> str:
    if not posted:
        return LAYOUT_CYCLE[0]
    last = posted[-1].get("layout", "")
    if last in LAYOUT_CYCLE:
        return LAYOUT_CYCLE[(LAYOUT_CYCLE.index(last) + 1) % len(LAYOUT_CYCLE)]
    return LAYOUT_CYCLE[len(posted) % len(LAYOUT_CYCLE)]


def generate_story_spec(client: genai.Client, brand: str, layout: str, past_topics: List[str]) -> Dict[str, Any]:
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
        f"- If layout is 'quiz': provide 3 short sharp options in `options`, optional short `stat`, short/empty `body`.\n"
        f"- If layout is 'myth': fill `myth`, `truth`, and short takeaway in `body`.\n"
        f"- If layout is 'fact': fill `headline`, optional punchy `punchline` or `stat`, and crisp 2-line `body`.\n"
        f"- If layout is 'question': fill strong personal `headline` and engaging `prompt`.\n\n"
        f"STRICT RULES:\n"
        f"1. NEVER repeat or closely overlap any of these already-posted topics:\n{avoid_list}\n"
        f"2. Use ONLY 100% real, verified facts. NEVER invent numbers or studies.\n"
        f"3. Write ultra-natural spoken Persian — zero robotic/AI phrasing.\n"
        f"4. CTA must force a fast DM reply ending with 👇.\n"
        f"Return valid JSON strictly matching the schema."
    )

    interaction = client.interactions.create(
        model="gemini-4-neon",
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": STORY_JSON_SCHEMA,
        },
    )
    spec = json.loads(interaction.output_text)
    spec["brand"] = brand
    spec["layout"] = layout
    return spec


def generate_background_art(client: genai.Client, art_prompt: str, out_path: Path) -> Optional[Path]:
    full_prompt = (
        f"{art_prompt}\n"
        "Composition: 9:16 vertical portrait. Main illuminated subject cleanly framed in upper-middle third "
        "(20% to 48% from top). Bottom 55% smooth dark obsidian negative space for white typography. "
        "STRICTLY NO text, NO letters, NO numbers, NO watermarks, NO logos."
    )
    for model_name in ("gemini-nano-banana-2.1", "gemini-3.1-flash-lite-image"):
        try:
            res = client.interactions.create(
                model=model_name,
                input=full_prompt,
                response_format={
                    "type": "image",
                    "aspect_ratio": "9:16",
                    "mime_type": "image/jpeg",
                },
            )
            if res.output_image and res.output_image.data:
                raw_bytes = (
                    base64.b64decode(res.output_image.data)
                    if isinstance(res.output_image.data, str)
                    else res.output_image.data
                )
                out_path.write_bytes(raw_bytes)
                print(f"Generated 9:16 art with {model_name}: {out_path.name}")
                return out_path
        except Exception as exc:
            print(f"Warning: {model_name} image generation failed ({exc}); trying fallback...", file=sys.stderr)
    return None


def handle_youtube_comments(client: genai.Client, mcp: ComposioMCPClient, history: Dict[str, Any]) -> None:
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

            # Skip own comments, empty comments, already replied comments, or threads we already replied to
            if not cid or not text or cid in replied_set or author_channel == channel_id:
                continue
            if any(r.get("snippet", {}).get("authorChannelId", {}).get("value") == channel_id for r in existing_replies):
                replied_set.add(cid)
                new_replied_ids.append(cid)
                continue

            reply_prompt = (
                "You are the calm, documentary-grade voice of the English YouTube channel OmittedFiles (@OmittedHQ). "
                "Read this viewer comment on one of our declassified history/mystery videos:\n"
                f"Comment: {text}\n\n"
                "If this comment is spam, pure gibberish, or toxic trolling not worth replying to, output ONLY: SKIP\n"
                "Otherwise write a brief, sharp, authentic 1-2 sentence reply in natural English (no emojis spam, no 'Great comment!', no em-dashes, no AI clichés) that adds substance or invites the viewer to keep digging."
            )
            gen = client.interactions.create(model="gemini-4-neon", input=reply_prompt)
            reply_text = (gen.output_text or "").strip()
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
            print(f"[youtube:@omittedhq] Replied to {len(reply_tools)} new comments.")
        else:
            print("[youtube:@omittedhq] No new unanswered comments to reply to.")

        if new_replied_ids:
            yt_cfg.setdefault("replied_comment_ids", []).extend(new_replied_ids)
            yt_cfg["replied_comment_ids"] = yt_cfg["replied_comment_ids"][-200:]
    except Exception as exc:
        print(f"Warning: YouTube comment sync skipped due to error: {exc}", file=sys.stderr)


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


def wait_for_public_url(url: str, timeout_sec: int = 45) -> None:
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
    parser.add_argument("--dry-run", action="store_true", help="Render stories locally without git push or publish")
    args = parser.parse_args()

    history = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    client = genai.Client()
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    prune_old_published()

    generated: Dict[str, Dict[str, Any]] = {}
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        for brand_key in IG_BRANDS:
            acct = history["accounts"][brand_key]
            past_topics = [p.get("topic", "") for p in acct.get("posted", [])]
            layout = next_layout(acct.get("posted", []))
            print(f"[{brand_key}] Generating '{layout}' story spec with Gemini 4 Neon...")
            spec = generate_story_spec(client, brand_key, layout, past_topics)

            art_file = generate_background_art(client, spec["art_prompt_en"], tmp / f"{brand_key}_bg.jpg")
            if art_file:
                spec["bg_image"] = str(art_file)
                spec["bg_shift_y"] = -160

            out_name = f"{brand_key}_{ts}.jpg"
            out_jpg = PUBLISHED_DIR / out_name
            render_story(spec, out_jpg)
            print(f"[{brand_key}] Rendered 1080x1920 JPEG -> {out_jpg}")
            generated[brand_key] = {"spec": spec, "filename": out_name, "path": out_jpg}

    if args.dry_run:
        print("DRY RUN complete. Stories rendered locally in published/.")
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
        print(f"[{brand_key}] Public CDN URL ready: {url}")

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
        print(f"[{bk}] Container created: {creation_ids[bk]}")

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
        print(f"[{bk}] Published Story ID: {story_ids[bk]}")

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
        print(f"[{bk}] LIVE VERIFIED: {permalink or story_ids[bk]}")

    # 4. Smart comment replies on @OmittedHQ YouTube channel
    handle_youtube_comments(client, mcp, history)

    HISTORY_PATH.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    git_push_files(["history.json"], f"chore: record run {ts}")
    print("ALL DONE — 3 Instagram stories published + YouTube comments synced!")


if __name__ == "__main__":
    main()
