"""Full Instagram Analytics Sync (page_analytics.json) & Action Executor (ig_ops.json) for Neon 4 Gemini.

Gives Neon complete read + write autonomy across ALL 4 connected Instagram accounts via Google Drive:
  - mohammadpooya  (@mohammadpooya.fx)
  - darycheh       (@darycheh_)
  - blackgarage    (@blackgarage.media)
  - blackgarge     (@blackgarge.media)
"""

from __future__ import annotations

import datetime as dt
import io
import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from composio_client import ComposioMCPClient
from drive_bridge import DriveControlBridge, deep_merge

ALL_IG_ACCOUNTS: Dict[str, Dict[str, str]] = {
    "mohammadpooya": {
        "username": "mohammadpooya.fx",
        "composio_account_id": "instagram_intima-lure",
        "ig_user_id": "29168741749464921",
    },
    "darycheh": {
        "username": "darycheh_",
        "composio_account_id": "instagram_crane-owser",
        "ig_user_id": "28714386054905690",
    },
    "blackgarage": {
        "username": "blackgarage.media",
        "composio_account_id": "instagram_instep-chuff",
        "ig_user_id": "29511770255180358",
    },
    "blackgarge": {
        "username": "blackgarge.media",
        "composio_account_id": "instagram_psi-comer",
        "ig_user_id": "28730798726602696",
    },
}

BRAND_ALIASES: Dict[str, str] = {
    "mohammadpooya": "mohammadpooya",
    "mohammadpooya.fx": "mohammadpooya",
    "@mohammadpooya.fx": "mohammadpooya",
    "pooya": "mohammadpooya",
    "pooya.fx": "mohammadpooya",
    "darycheh": "darycheh",
    "darycheh_": "darycheh",
    "@darycheh_": "darycheh",
    "daricheh": "darycheh",
    "دریچه": "darycheh",
    "دَریچه": "darycheh",
    "blackgarage": "blackgarage",
    "blackgarage.media": "blackgarage",
    "@blackgarage.media": "blackgarage",
    "blackgarge": "blackgarge",
    "blackgarge.media": "blackgarge",
    "@blackgarge.media": "blackgarge",
}

DEFAULT_IG_OPS_TEMPLATE: Dict[str, Any] = {
    "status": "idle",
    "note": (
        "Set status='pending' and add items to 'operations'. Supported ops: "
        "refresh_analytics, publish_story, publish_stories, publish_post, publish_reel, "
        "reply_comment, delete_comment, send_dm (accepts username or recipient_id), "
        "pause_account, resume_account, add_to_queue, remove_from_queue, clear_queue, "
        "set_cta, set_dm_reply, set_brief, update_control."
    ),
    "operations": [],
}


def resolve_brand(raw: str) -> Optional[str]:
    key = (raw or "").strip().lower()
    if key in BRAND_ALIASES:
        return BRAND_ALIASES[key]
    if key.lstrip("@") in BRAND_ALIASES:
        return BRAND_ALIASES[key.lstrip("@")]
    return None


def _parse_utc(ts_str: str) -> Optional[dt.datetime]:
    if not ts_str:
        return None
    try:
        s = ts_str.strip().replace("Z", "+00:00")
        if len(s) >= 5 and s[-5] in ("+", "-") and ":" not in s[-5:]:
            s = s[:-2] + ":" + s[-2:]
        parsed = dt.datetime.fromisoformat(s)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None


def _extract_list_items(resp: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not isinstance(resp, dict) or not resp.get("successful"):
        return []
    d = resp.get("data")
    if isinstance(d, list):
        return [x for x in d if isinstance(x, dict)]
    if isinstance(d, dict):
        inner = d.get("data")
        if isinstance(inner, list):
            return [x for x in inner if isinstance(x, dict)]
        if isinstance(inner, dict) and isinstance(inner.get("data"), list):
            return [x for x in inner["data"] if isinstance(x, dict)]
    return []


def _parse_insights_map(resp: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for m in _extract_list_items(resp):
        name = m.get("name")
        if not name:
            continue
        tv = m.get("total_value")
        val = tv.get("value") if isinstance(tv, dict) else tv
        if val is None:
            vals = m.get("values") or []
            if vals and isinstance(vals[0], dict):
                val = vals[0].get("value")
        if val is not None:
            out[str(name)] = val
    return out


def _ensure_ig_session(mcp: ComposioMCPClient) -> None:
    if not mcp.composio_session_id:
        mcp.init_instagram_session()


def _exec_batch(mcp: ComposioMCPClient, tools: List[Dict[str, Any]], step: str, chunk_size: int = 4) -> List[Dict[str, Any]]:
    if not tools:
        return []
    _ensure_ig_session(mcp)
    all_resps: List[Dict[str, Any]] = []
    for start in range(0, len(tools), chunk_size):
        chunk = tools[start : start + chunk_size]
        tag = f"{step}_{start // chunk_size + 1}" if len(tools) > chunk_size else step
        res = mcp.execute_tools(chunk, tag)
        results = (res.get("data") or {}).get("results") or []
        if not results and res.get("error"):
            print(f"[ig-analytics] Batch {tag} error: {str(res.get('error'))[:220]}", flush=True)
            all_resps.extend([{"successful": False, "error": res.get("error")}] * len(chunk))
            continue
        # Preserve positional order by index when present
        ordered: List[Dict[str, Any]] = [{"successful": False}] * len(chunk)
        for pos, r in enumerate(results):
            idx = r.get("index", pos)
            if isinstance(idx, int) and 0 <= idx < len(chunk):
                ordered[idx] = r.get("response") or {}
        all_resps.extend(ordered)
    return all_resps


def _save_jpeg_to_published(raw_bytes: bytes, dest_path: Path) -> Path:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw_bytes)) as img:
            rgb = img.convert("RGB")
            rgb.save(dest_path, format="JPEG", quality=92, optimize=True)
            return dest_path
    except Exception:
        dest_path.write_bytes(raw_bytes)
        return dest_path


def _resolve_drive_image_url(
    bridge: DriveControlBridge,
    file_id: str,
    file_name: str,
    published_dir: Path,
    tag: str,
    git_push_fn: Callable[[List[str], str], None],
    wait_url_fn: Callable[[str], None],
) -> Tuple[str, str]:
    fid = (file_id or "").strip()
    if not fid and file_name:
        meta = bridge.find_file_by_name_anywhere(file_name)
        if meta:
            fid = str(meta["id"])
    if not fid:
        raise RuntimeError(f"Drive image not found (file_id='{file_id}', file_name='{file_name}')")
    info = bridge.download_media_info(fid, fetch_bytes=True)
    raw_bytes = info.get("bytes")
    if not raw_bytes:
        if info.get("s3url"):
            return str(info["s3url"]), ""
        raise RuntimeError(f"Failed to download image bytes for Drive file {fid}")

    repo = os.environ.get("GITHUB_REPOSITORY", "")
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    if repo:
        fname = f"ops_{tag}.jpg"
        dest = published_dir / fname
        _save_jpeg_to_published(raw_bytes, dest)
        git_push_fn(["published"], f"chore: host neon ig_ops image {fname}")
        url = f"https://raw.githubusercontent.com/{repo}/{branch}/published/{fname}"
        wait_url_fn(url)
        return url, fname
    if info.get("s3url"):
        return str(info["s3url"]), ""
    raise RuntimeError("No public URL method available for Drive image (GITHUB_REPOSITORY missing and no s3url).")


def _resolve_drive_video_url(bridge: DriveControlBridge, file_id: str, file_name: str) -> str:
    fid = (file_id or "").strip()
    if not fid and file_name:
        meta = bridge.find_file_by_name_anywhere(file_name)
        if meta:
            fid = str(meta["id"])
    if not fid:
        raise RuntimeError(f"Drive video not found (file_id='{file_id}', file_name='{file_name}')")
    info = bridge.download_media_info(fid, fetch_bytes=False)
    s3url = str(info.get("s3url") or "")
    if not s3url:
        raise RuntimeError(f"Could not obtain signed download URL (s3url) for Drive video {fid}")
    return s3url


def refresh_page_analytics(
    mcp: ComposioMCPClient,
    bridge: DriveControlBridge,
    force: bool = False,
    target_brand: str = "all",
    max_age_hours: float = 2.0,
) -> Optional[Dict[str, Any]]:
    """Fetch live Instagram profile, recent posts/reels + insights, active stories, comments & DMs for all 4 pages."""
    if not bridge.connected:
        return None

    now_utc = dt.datetime.now(dt.timezone.utc)
    tehran_now = now_utc.astimezone(dt.timezone(dt.timedelta(hours=3, minutes=30)))

    existing = bridge.read_json_file("page_analytics.json")
    if not force and isinstance(existing, dict):
        prev_ts = _parse_utc(str(existing.get("updated_utc") or ""))
        prev_pages = existing.get("pages") or {}
        if prev_ts and len(prev_pages) >= len(ALL_IG_ACCOUNTS):
            age_hours = (now_utc - prev_ts).total_seconds() / 3600.0
            if age_hours < max_age_hours:
                print(
                    f"[ig-analytics] page_analytics.json is fresh ({age_hours:.2f}h < {max_age_hours}h) — skipping refresh.",
                    flush=True,
                )
                return existing

    if target_brand and target_brand.lower() != "all":
        resolved = resolve_brand(target_brand)
        brand_keys = [resolved] if resolved else list(ALL_IG_ACCOUNTS.keys())
    else:
        brand_keys = list(ALL_IG_ACCOUNTS.keys())

    print(f"[ig-analytics] Refreshing live Instagram analytics for {brand_keys}...", flush=True)
    pages_out: Dict[str, Any] = dict((existing or {}).get("pages") or {}) if isinstance(existing, dict) else {}

    # 1. Batch profile + recent media + active stories for all target accounts
    base_tools: List[Dict[str, Any]] = []
    for bk in brand_keys:
        acct = ALL_IG_ACCOUNTS[bk]
        cid = acct["composio_account_id"]
        uid = acct["ig_user_id"]
        base_tools.append(
            {
                "account": cid,
                "tool_slug": "INSTAGRAM_GET_USER_INFO",
                "arguments": {
                    "ig_user_id": "me",
                    "fields": "id,user_id,username,name,account_type,biography,followers_count,follows_count,media_count",
                },
            }
        )
        base_tools.append(
            {
                "account": cid,
                "tool_slug": "INSTAGRAM_GET_IG_USER_MEDIA",
                "arguments": {
                    "ig_user_id": "me",
                    "limit": 15,
                    "fields": "id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count,is_shared_to_feed",
                },
            }
        )
        base_tools.append(
            {
                "account": cid,
                "tool_slug": "INSTAGRAM_GET_IG_USER_STORIES",
                "arguments": {"ig_user_id": uid},
            }
        )

    base_responses = _exec_batch(mcp, base_tools, "FETCH_ALL_IG_PROFILES_AND_MEDIA")

    for idx, bk in enumerate(brand_keys):
        acct = ALL_IG_ACCOUNTS[bk]
        cid = acct["composio_account_id"]
        info_resp = base_responses[idx * 3] if idx * 3 < len(base_responses) else {}
        media_resp = base_responses[idx * 3 + 1] if idx * 3 + 1 < len(base_responses) else {}
        stories_resp = base_responses[idx * 3 + 2] if idx * 3 + 2 < len(base_responses) else {}

        profile_raw = (info_resp.get("data") or {}) if info_resp.get("successful") else {}
        own_username = str(profile_raw.get("username") or acct["username"]).lower()
        profile = {
            "brand_key": bk,
            "username": profile_raw.get("username") or acct["username"],
            "name": profile_raw.get("name") or "",
            "account_type": profile_raw.get("account_type") or "",
            "biography": profile_raw.get("biography") or "",
            "followers_count": profile_raw.get("followers_count"),
            "follows_count": profile_raw.get("follows_count"),
            "media_count": profile_raw.get("media_count"),
            "ig_user_id": acct["ig_user_id"],
            "composio_account_id": cid,
            "api_ok": bool(info_resp.get("successful")),
        }

        media_items = _extract_list_items(media_resp)
        active_stories = [
            {
                "id": s.get("id"),
                "media_type": s.get("media_type"),
                "timestamp": s.get("timestamp"),
                "permalink": s.get("permalink"),
            }
            for s in _extract_list_items(stories_resp)
        ]

        # 1b. Fetch 7-day account-level insights (reach, views, profile_views, interactions, follows)
        account_insights_7d: Dict[str, Any] = {}
        try:
            since_ts = int((now_utc - dt.timedelta(days=7)).timestamp())
            until_ts = int(now_utc.timestamp())
            ai_resps = _exec_batch(
                mcp,
                [
                    {
                        "account": cid,
                        "tool_slug": "INSTAGRAM_GET_USER_INSIGHTS",
                        "arguments": {
                            "ig_user_id": acct["ig_user_id"],
                            "metric": ["reach", "views", "profile_views", "accounts_engaged", "total_interactions", "follows_and_unfollows"],
                            "period": "day",
                            "metric_type": "total_value",
                            "since": since_ts,
                            "until": until_ts,
                        },
                    }
                ],
                f"FETCH_USER_INSIGHTS_{bk.upper()}",
            )
            account_insights_7d = _parse_insights_map(ai_resps[0] if ai_resps else {})
        except Exception as exc:
            print(f"[ig-analytics] User insights skipped for {bk}: {exc}", flush=True)

        # 2. Fetch per-post insights for up to 10 most recent posts/reels
        insights_by_id: Dict[str, Dict[str, Any]] = {}
        recent_for_insights = [m for m in media_items[:10] if m.get("id")]
        if recent_for_insights:
            ins_tools = [
                {
                    "account": cid,
                    "tool_slug": "INSTAGRAM_GET_IG_MEDIA_INSIGHTS",
                    "arguments": {
                        "ig_media_id": str(m["id"]),
                        "metric": ["views", "reach", "likes", "comments", "saved", "shares", "total_interactions"],
                    },
                }
                for m in recent_for_insights
            ]
            try:
                ins_resps = _exec_batch(mcp, ins_tools, f"FETCH_INSIGHTS_{bk.upper()}")
                for m, ir in zip(recent_for_insights, ins_resps):
                    parsed_ins = _parse_insights_map(ir)
                    if parsed_ins:
                        insights_by_id[str(m["id"])] = parsed_ins
            except Exception as exc:
                print(f"[ig-analytics] Insights partial error for {bk}: {exc}", flush=True)

        # 3. Fetch recent comments on up to 5 recent posts that have comments
        comments_list: List[Dict[str, Any]] = []
        posts_with_comments = [m for m in media_items[:8] if int(m.get("comments_count") or 0) > 0][:5]
        if posts_with_comments:
            c_tools = [
                {
                    "account": cid,
                    "tool_slug": "INSTAGRAM_GET_IG_MEDIA_COMMENTS",
                    "arguments": {"ig_media_id": str(m["id"]), "limit": 12},
                }
                for m in posts_with_comments
            ]
            try:
                c_resps = _exec_batch(mcp, c_tools, f"FETCH_COMMENTS_{bk.upper()}")
                for m, cr in zip(posts_with_comments, c_resps):
                    raw_comments = _extract_list_items(cr)
                    replied_parent_ids = {
                        str(c.get("parent_id"))
                        for c in raw_comments
                        if c.get("parent_id")
                        and str(c.get("username") or (c.get("from") or {}).get("username") or "").lower() == own_username
                    }
                    for c in raw_comments:
                        c_user = str(c.get("username") or (c.get("from") or {}).get("username") or "")
                        is_owner = c_user.lower() == own_username
                        cid_str = str(c.get("id") or "")
                        comments_list.append(
                            {
                                "comment_id": cid_str,
                                "media_id": str(m["id"]),
                                "media_permalink": m.get("permalink") or "",
                                "username": c_user,
                                "text": (c.get("text") or "")[:300],
                                "timestamp": c.get("timestamp") or "",
                                "parent_id": c.get("parent_id"),
                                "is_owner": is_owner,
                                "needs_reply": (not is_owner) and (not c.get("parent_id")) and (cid_str not in replied_parent_ids),
                            }
                        )
            except Exception as exc:
                print(f"[ig-analytics] Comments partial error for {bk}: {exc}", flush=True)

        # 4. Fetch recent DM contacts (IDs + usernames) so Neon can use send_dm if requested
        recent_dms: List[Dict[str, Any]] = []
        try:
            dm_resps = _exec_batch(
                mcp,
                [
                    {
                        "account": cid,
                        "tool_slug": "INSTAGRAM_LIST_ALL_CONVERSATIONS",
                        "arguments": {"ig_user_id": acct["ig_user_id"], "limit": 8},
                    }
                ],
                f"FETCH_DM_CONTACTS_{bk.upper()}",
            )
            for conv in _extract_list_items(dm_resps[0] if dm_resps else {}):
                parts = ((conv.get("participants") or {}).get("data")) or []
                other = next(
                    (p for p in parts if str(p.get("username") or "").lower() != own_username),
                    None,
                )
                if other:
                    recent_dms.append(
                        {
                            "conversation_id": conv.get("id"),
                            "recipient_id": str(other.get("id") or ""),
                            "username": other.get("username") or "",
                            "updated_time": conv.get("updated_time") or "",
                        }
                    )
        except Exception as exc:
            print(f"[ig-analytics] DM contacts skipped for {bk}: {exc}", flush=True)

        # Assemble clean post records + summary rollups
        posts_out: List[Dict[str, Any]] = []
        views_vals: List[int] = []
        reach_vals: List[int] = []
        likes_vals: List[int] = []
        saves_vals: List[int] = []
        shares_vals: List[int] = []

        for m in media_items:
            mid = str(m.get("id") or "")
            ins = insights_by_id.get(mid, {})
            likes = ins.get("likes", m.get("like_count"))
            comments_cnt = ins.get("comments", m.get("comments_count"))
            views = ins.get("views")
            reach = ins.get("reach")
            saved = ins.get("saved")
            shares = ins.get("shares")
            interactions = ins.get("total_interactions")
            eng_rate = None
            if isinstance(reach, (int, float)) and reach > 0 and isinstance(interactions, (int, float)):
                eng_rate = round((interactions / reach) * 100.0, 2)

            if isinstance(views, (int, float)):
                views_vals.append(int(views))
            if isinstance(reach, (int, float)):
                reach_vals.append(int(reach))
            if isinstance(likes, (int, float)):
                likes_vals.append(int(likes))
            if isinstance(saved, (int, float)):
                saves_vals.append(int(saved))
            if isinstance(shares, (int, float)):
                shares_vals.append(int(shares))

            cap = (m.get("caption") or "").strip()
            posts_out.append(
                {
                    "id": mid,
                    "media_type": m.get("media_type"),
                    "product_type": m.get("media_product_type"),
                    "timestamp": m.get("timestamp"),
                    "permalink": m.get("permalink"),
                    "is_shared_to_feed": m.get("is_shared_to_feed"),
                    "caption_preview": cap[:320],
                    "views": views,
                    "reach": reach,
                    "likes": likes,
                    "comments": comments_cnt,
                    "saved": saved,
                    "shares": shares,
                    "total_interactions": interactions,
                    "engagement_rate_pct": eng_rate,
                }
            )

        top_post = max(posts_out, key=lambda p: p.get("views") or 0) if posts_out else None
        summary = {
            "posts_analyzed": len(posts_out),
            "active_stories_count": len(active_stories),
            "avg_views_recent": round(sum(views_vals) / len(views_vals), 1) if views_vals else None,
            "avg_reach_recent": round(sum(reach_vals) / len(reach_vals), 1) if reach_vals else None,
            "avg_likes_recent": round(sum(likes_vals) / len(likes_vals), 1) if likes_vals else None,
            "avg_saves_recent": round(sum(saves_vals) / len(saves_vals), 1) if saves_vals else None,
            "avg_shares_recent": round(sum(shares_vals) / len(shares_vals), 1) if shares_vals else None,
            "unanswered_comments_count": sum(1 for c in comments_list if c.get("needs_reply")),
            "top_recent_post": (
                {
                    "id": top_post["id"],
                    "permalink": top_post["permalink"],
                    "views": top_post["views"],
                    "likes": top_post["likes"],
                    "caption_preview": top_post["caption_preview"][:120],
                }
                if top_post
                else None
            ),
        }

        pages_out[bk] = {
            "profile": profile,
            "account_insights_7d": account_insights_7d,
            "summary": summary,
            "active_stories": active_stories,
            "recent_posts": posts_out,
            "recent_comments": comments_list[:25],
            "recent_dm_contacts": recent_dms,
        }
        print(
            f"[ig-analytics] @{profile['username']}: followers={profile['followers_count']}, "
            f"posts={len(posts_out)}, avg_views={summary['avg_views_recent']}, "
            f"unanswered_comments={summary['unanswered_comments_count']}",
            flush=True,
        )

    payload = {
        "updated_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_tehran": tehran_now.strftime("%Y-%m-%d %H:%M IRST"),
        "accounts_covered": list(pages_out.keys()),
        "pages": pages_out,
    }
    bridge.write_json_file("page_analytics.json", payload)
    print(f"[ig-analytics] Saved live page_analytics.json ({len(pages_out)} pages) to Google Drive.", flush=True)
    return payload


def _resolve_dm_recipient_by_username(mcp: ComposioMCPClient, acct: Dict[str, str], target_username: str) -> str:
    clean_target = target_username.strip().lstrip("@").lower()
    if not clean_target:
        return ""
    resps = _exec_batch(
        mcp,
        [
            {
                "account": acct["composio_account_id"],
                "tool_slug": "INSTAGRAM_LIST_ALL_CONVERSATIONS",
                "arguments": {"ig_user_id": acct["ig_user_id"], "limit": 25},
            }
        ],
        "LOOKUP_DM_RECIPIENT_BY_USERNAME",
    )
    own_u = acct["username"].lower()
    for conv in _extract_list_items(resps[0] if resps else {}):
        parts = ((conv.get("participants") or {}).get("data")) or []
        for p in parts:
            pu = str(p.get("username") or "").strip().lower()
            if pu and pu != own_u and pu == clean_target:
                return str(p.get("id") or "")
    return ""


def process_ig_ops(
    mcp: ComposioMCPClient,
    bridge: DriveControlBridge,
    control: Dict[str, Any],
    control_path: Path,
    changed_repo_files: List[str],
    published_dir: Path,
    git_push_fn: Callable[[List[str], str], None],
    wait_url_fn: Callable[[str], None],
    render_story_fn: Callable[[Dict[str, Any], Path], None],
    queue: Optional[Dict[str, Any]] = None,
    dispatch_fn: Optional[Callable[[str, Dict[str, str]], Tuple[bool, str]]] = None,
) -> Tuple[Optional[Dict[str, Any]], bool, Dict[str, Any], bool]:
    """Execute Neon's ig_ops.json command queue in IG-Stories-Cloud-Backup.

    Returns (ops_summary, force_refresh_analytics, updated_control, queue_modified).
    """
    if not bridge.connected:
        return None, False, control, False

    doc = bridge.read_json_file("ig_ops.json")
    if doc is None:
        bridge.write_json_file("ig_ops.json", DEFAULT_IG_OPS_TEMPLATE)
        return None, False, control, False

    if str(doc.get("status") or "").strip().lower() != "pending":
        return None, False, control, False

    operations = doc.get("operations") or doc.get("actions") or []
    if not isinstance(operations, list) or not operations:
        return None, False, control, False

    now_utc = dt.datetime.now(dt.timezone.utc)
    now_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    ts = now_utc.strftime("%Y%m%d_%H%M%S")
    results: List[Dict[str, Any]] = []
    any_error = False
    force_refresh = False
    queue_modified = False

    def _save_control() -> None:
        control_path.write_text(json.dumps(control, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        changed_repo_files.append("control.json")
        bridge.write_json_file("control.json", control)

    print(f"[ig-ops] Processing {len(operations)} pending operation(s) from ig_ops.json...", flush=True)

    for idx, item in enumerate(operations):
        if not isinstance(item, dict):
            continue
        op = str(item.get("op") or item.get("action") or "").strip().lower()
        raw_brand = str(item.get("brand") or item.get("account") or item.get("username") or "").strip()
        bk = resolve_brand(raw_brand) if raw_brand and raw_brand.lower() != "all" else None

        try:
            if op == "refresh_analytics":
                force_refresh = True
                results.append({"index": idx, "op": op, "brand": bk or "all", "ok": True})

            elif op == "update_control":
                patch = item.get("patch") or item.get("control")
                if not isinstance(patch, dict):
                    raise RuntimeError("update_control requires a 'patch' dict")
                control = deep_merge(control, patch)
                _save_control()
                results.append({"index": idx, "op": op, "ok": True})

            elif op in ("pause_account", "resume_account"):
                targets = [bk] if bk else (["mohammadpooya", "darycheh", "blackgarage"] if raw_brand.lower() == "all" else [])
                if not targets:
                    raise RuntimeError(f"{op} requires a valid brand or 'all'")
                enabled_val = op == "resume_account"
                control.setdefault("accounts", {})
                for t in targets:
                    control["accounts"].setdefault(t, {})
                    control["accounts"][t]["enabled"] = enabled_val
                _save_control()
                results.append({"index": idx, "op": op, "brands": targets, "enabled": enabled_val, "ok": True})

            elif op == "set_cta":
                if not bk:
                    raise RuntimeError("set_cta requires 'brand'")
                policy_patch = {}
                for k in ("mode", "every_n_stories", "min_hours", "example_cta"):
                    if item.get(k) is not None:
                        policy_patch[k] = item[k]
                if not policy_patch:
                    raise RuntimeError("set_cta needs at least one of mode, every_n_stories, min_hours, example_cta")
                control.setdefault("accounts", {}).setdefault(bk, {}).setdefault("cta_policy", {})
                control["accounts"][bk]["cta_policy"].update(policy_patch)
                _save_control()
                results.append({"index": idx, "op": op, "brand": bk, "cta_policy": control["accounts"][bk]["cta_policy"], "ok": True})

            elif op == "set_brief":
                if not bk:
                    raise RuntimeError("set_brief requires 'brand'")
                control.setdefault("accounts", {}).setdefault(bk, {})
                for k in ("brief_override", "extra_rules", "layout_cycle"):
                    if item.get(k) is not None:
                        control["accounts"][bk][k] = item[k]
                _save_control()
                results.append({"index": idx, "op": op, "brand": bk, "ok": True})

            elif op == "set_dm_reply":
                dm_cfg = control.setdefault("dm_auto_reply", {})
                for k in ("enabled", "brands", "scope", "live_trade_time", "extra_instructions", "max_message_age_hours", "max_replies_per_run"):
                    if item.get(k) is not None:
                        dm_cfg[k] = item[k]
                blocked = list(dm_cfg.get("blocked_usernames") or [])
                if item.get("block_username"):
                    bu = str(item["block_username"]).strip().lstrip("@")
                    if bu and bu not in blocked:
                        blocked.append(bu)
                if item.get("unblock_username"):
                    uu = str(item["unblock_username"]).strip().lstrip("@").lower()
                    blocked = [u for u in blocked if u.lower() != uu]
                dm_cfg["blocked_usernames"] = blocked
                _save_control()
                results.append({"index": idx, "op": op, "ok": True})

            elif op == "add_to_queue":
                if queue is None:
                    raise RuntimeError("Queue object not available")
                if not bk:
                    raise RuntimeError("add_to_queue requires 'brand'")
                entry = dict(item.get("story") or item)
                entry.pop("op", None)
                entry.pop("action", None)
                entry["brand"] = bk
                entry.setdefault("id", f"neon-{ts}-{idx}")
                entry.setdefault("layout", "note" if bk == "mohammadpooya" else "fact")
                queue.setdefault("pending", []).append(entry)
                queue_modified = True
                results.append({"index": idx, "op": op, "brand": bk, "story_id": entry["id"], "ok": True})

            elif op == "remove_from_queue":
                if queue is None:
                    raise RuntimeError("Queue object not available")
                target_id = str(item.get("id") or item.get("story_id") or "").strip()
                match_text = str(item.get("headline_contains") or "").strip().lower()
                before = list(queue.get("pending") or [])
                kept = []
                removed = 0
                for qitem in before:
                    match = False
                    if target_id and str(qitem.get("id") or "") == target_id:
                        match = True
                    elif match_text and match_text in str(qitem.get("headline") or "").lower():
                        if not bk or qitem.get("brand") == bk:
                            match = True
                    if match:
                        removed += 1
                    else:
                        kept.append(qitem)
                queue["pending"] = kept
                if removed:
                    queue_modified = True
                results.append({"index": idx, "op": op, "removed": removed, "ok": True})

            elif op == "clear_queue":
                if queue is None:
                    raise RuntimeError("Queue object not available")
                before = list(queue.get("pending") or [])
                if bk:
                    kept = [q for q in before if q.get("brand") != bk]
                else:
                    kept = []
                removed = len(before) - len(kept)
                queue["pending"] = kept
                if removed:
                    queue_modified = True
                results.append({"index": idx, "op": op, "brand": bk or "all", "removed": removed, "ok": True})

            elif op == "publish_stories":
                if dispatch_fn is None:
                    raise RuntimeError("Workflow dispatch not available")
                t_brand = bk or "all"
                t_force = "true" if bool(item.get("force_cta", False)) else "false"
                ok, detail = dispatch_fn("publish-stories.yml", {"brand": t_brand, "force_cta": t_force})
                if not ok:
                    raise RuntimeError(f"Dispatch failed: {detail}")
                results.append({"index": idx, "op": op, "brand": t_brand, "detail": detail, "ok": True})

            elif op == "publish_story":
                if not bk or bk not in ALL_IG_ACCOUNTS:
                    raise RuntimeError(f"Unknown Instagram brand '{raw_brand}'")
                acct = ALL_IG_ACCOUNTS[bk]
                img_url = str(item.get("image_url") or "").strip()
                if not img_url:
                    fid = str(item.get("file_id") or item.get("image_file_id") or "").strip()
                    fname = str(item.get("file_name") or item.get("image_file_name") or "").strip()
                    if fid or fname:
                        img_url, _ = _resolve_drive_image_url(
                            bridge, fid, fname, published_dir, f"story_{bk}_{ts}_{idx}", git_push_fn, wait_url_fn
                        )
                    else:
                        spec = dict(item.get("spec") or item)
                        spec["brand"] = bk if bk in ("darycheh", "blackgarage", "mohammadpooya") else "mohammadpooya"
                        spec.setdefault("layout", "note" if bk == "mohammadpooya" else "fact")
                        spec.setdefault("source", "Pooya FX" if bk == "mohammadpooya" else acct["username"])
                        out_name = f"ops_story_{bk}_{ts}_{idx}.jpg"
                        out_path = published_dir / out_name
                        render_story_fn(spec, out_path)
                        repo = os.environ["GITHUB_REPOSITORY"]
                        branch = os.environ.get("GITHUB_REF_NAME", "main")
                        git_push_fn(["published"], f"chore: publish neon ig_ops story {out_name}")
                        img_url = f"https://raw.githubusercontent.com/{repo}/{branch}/published/{out_name}"
                        wait_url_fn(img_url)

                c_resp = _exec_batch(
                    mcp,
                    [
                        {
                            "account": acct["composio_account_id"],
                            "tool_slug": "INSTAGRAM_POST_IG_USER_MEDIA",
                            "arguments": {
                                "ig_user_id": acct["ig_user_id"],
                                "media_type": "STORIES",
                                "image_url": img_url,
                            },
                        }
                    ],
                    f"IG_OPS_CREATE_STORY_{idx}",
                )[0]
                if not c_resp.get("successful"):
                    raise RuntimeError(f"Story container failed: {str(c_resp)[:240]}")
                creation_id = c_resp["data"]["id"]
                p_resp = _exec_batch(
                    mcp,
                    [
                        {
                            "account": acct["composio_account_id"],
                            "tool_slug": "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH",
                            "arguments": {
                                "ig_user_id": acct["ig_user_id"],
                                "creation_id": creation_id,
                                "max_wait_seconds": 60,
                            },
                        }
                    ],
                    f"IG_OPS_PUBLISH_STORY_{idx}",
                )[0]
                if not p_resp.get("successful"):
                    raise RuntimeError(f"Story publish failed: {str(p_resp)[:240]}")
                media_id = p_resp["data"]["id"]
                results.append({"index": idx, "op": op, "brand": bk, "ok": True, "media_id": media_id, "image_url": img_url})
                force_refresh = True

            elif op == "publish_post":
                if not bk or bk not in ALL_IG_ACCOUNTS:
                    raise RuntimeError(f"Unknown Instagram brand '{raw_brand}'")
                acct = ALL_IG_ACCOUNTS[bk]
                caption = str(item.get("caption") or "").strip()
                multi_urls = item.get("image_urls") or []
                multi_fids = item.get("file_ids") or item.get("image_file_ids") or []
                multi_fnames = item.get("file_names") or item.get("image_file_names") or []

                resolved_urls: List[str] = [str(u).strip() for u in multi_urls if str(u).strip()]
                for j, fid in enumerate(multi_fids):
                    u, _ = _resolve_drive_image_url(
                        bridge, str(fid), "", published_dir, f"car_{bk}_{ts}_{idx}_{j}", git_push_fn, wait_url_fn
                    )
                    resolved_urls.append(u)
                for j, fname in enumerate(multi_fnames):
                    u, _ = _resolve_drive_image_url(
                        bridge, "", str(fname), published_dir, f"carn_{bk}_{ts}_{idx}_{j}", git_push_fn, wait_url_fn
                    )
                    resolved_urls.append(u)

                if len(resolved_urls) >= 2:
                    child_ids: List[str] = []
                    for j, u in enumerate(resolved_urls[:10]):
                        cr = _exec_batch(
                            mcp,
                            [
                                {
                                    "account": acct["composio_account_id"],
                                    "tool_slug": "INSTAGRAM_POST_IG_USER_MEDIA",
                                    "arguments": {
                                        "ig_user_id": acct["ig_user_id"],
                                        "image_url": u,
                                        "is_carousel_item": True,
                                    },
                                }
                            ],
                            f"IG_OPS_CAROUSEL_ITEM_{idx}_{j}",
                        )[0]
                        if not cr.get("successful"):
                            raise RuntimeError(f"Carousel item {j} failed: {str(cr)[:220]}")
                        child_ids.append(cr["data"]["id"])
                    parent_args: Dict[str, Any] = {
                        "ig_user_id": acct["ig_user_id"],
                        "media_type": "CAROUSEL",
                        "children": child_ids,
                    }
                    if caption:
                        parent_args["caption"] = caption
                    pr = _exec_batch(
                        mcp,
                        [
                            {
                                "account": acct["composio_account_id"],
                                "tool_slug": "INSTAGRAM_POST_IG_USER_MEDIA",
                                "arguments": parent_args,
                            }
                        ],
                        f"IG_OPS_CAROUSEL_PARENT_{idx}",
                    )[0]
                    if not pr.get("successful"):
                        raise RuntimeError(f"Carousel parent failed: {str(pr)[:240]}")
                    creation_id = pr["data"]["id"]
                else:
                    single_url = resolved_urls[0] if resolved_urls else str(item.get("image_url") or "").strip()
                    if not single_url:
                        single_url, _ = _resolve_drive_image_url(
                            bridge,
                            str(item.get("file_id") or item.get("image_file_id") or ""),
                            str(item.get("file_name") or item.get("image_file_name") or ""),
                            published_dir,
                            f"post_{bk}_{ts}_{idx}",
                            git_push_fn,
                            wait_url_fn,
                        )
                    post_args: Dict[str, Any] = {
                        "ig_user_id": acct["ig_user_id"],
                        "image_url": single_url,
                    }
                    if caption:
                        post_args["caption"] = caption
                    if item.get("alt_text"):
                        post_args["alt_text"] = str(item["alt_text"])[:1000]
                    cr = _exec_batch(
                        mcp,
                        [
                            {
                                "account": acct["composio_account_id"],
                                "tool_slug": "INSTAGRAM_POST_IG_USER_MEDIA",
                                "arguments": post_args,
                            }
                        ],
                        f"IG_OPS_POST_CONTAINER_{idx}",
                    )[0]
                    if not cr.get("successful"):
                        raise RuntimeError(f"Post container failed: {str(cr)[:240]}")
                    creation_id = cr["data"]["id"]

                pub = _exec_batch(
                    mcp,
                    [
                        {
                            "account": acct["composio_account_id"],
                            "tool_slug": "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH",
                            "arguments": {
                                "ig_user_id": acct["ig_user_id"],
                                "creation_id": creation_id,
                                "max_wait_seconds": 90,
                            },
                        }
                    ],
                    f"IG_OPS_PUBLISH_POST_{idx}",
                )[0]
                if not pub.get("successful"):
                    raise RuntimeError(f"Post publish failed: {str(pub)[:240]}")
                results.append({"index": idx, "op": op, "brand": bk, "ok": True, "media_id": pub["data"]["id"]})
                force_refresh = True

            elif op == "publish_reel":
                if not bk or bk not in ALL_IG_ACCOUNTS:
                    raise RuntimeError(f"Unknown Instagram brand '{raw_brand}'")
                acct = ALL_IG_ACCOUNTS[bk]
                video_url = str(item.get("video_url") or "").strip()
                if not video_url:
                    video_url = _resolve_drive_video_url(
                        bridge,
                        str(item.get("video_file_id") or item.get("file_id") or ""),
                        str(item.get("video_file_name") or item.get("file_name") or ""),
                    )
                reel_args: Dict[str, Any] = {
                    "ig_user_id": acct["ig_user_id"],
                    "media_type": "REELS",
                    "video_url": video_url,
                    "share_to_feed": bool(item.get("share_to_feed", True)),
                }
                if item.get("caption"):
                    reel_args["caption"] = str(item["caption"])
                cover_url = str(item.get("cover_url") or "").strip()
                if not cover_url and (item.get("cover_file_id") or item.get("cover_file_name")):
                    cover_url, _ = _resolve_drive_image_url(
                        bridge,
                        str(item.get("cover_file_id") or ""),
                        str(item.get("cover_file_name") or ""),
                        published_dir,
                        f"reelcov_{bk}_{ts}_{idx}",
                        git_push_fn,
                        wait_url_fn,
                    )
                if cover_url:
                    reel_args["cover_url"] = cover_url

                cr = _exec_batch(
                    mcp,
                    [
                        {
                            "account": acct["composio_account_id"],
                            "tool_slug": "INSTAGRAM_POST_IG_USER_MEDIA",
                            "arguments": reel_args,
                        }
                    ],
                    f"IG_OPS_REEL_CONTAINER_{idx}",
                )[0]
                if not cr.get("successful"):
                    raise RuntimeError(f"Reel container failed: {str(cr)[:240]}")
                creation_id = cr["data"]["id"]
                pub = _exec_batch(
                    mcp,
                    [
                        {
                            "account": acct["composio_account_id"],
                            "tool_slug": "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH",
                            "arguments": {
                                "ig_user_id": acct["ig_user_id"],
                                "creation_id": creation_id,
                                "max_wait_seconds": 180,
                                "poll_interval_seconds": 5,
                            },
                        }
                    ],
                    f"IG_OPS_PUBLISH_REEL_{idx}",
                )[0]
                if not pub.get("successful"):
                    raise RuntimeError(f"Reel publish failed: {str(pub)[:240]}")
                results.append({"index": idx, "op": op, "brand": bk, "ok": True, "media_id": pub["data"]["id"]})
                force_refresh = True

            elif op == "reply_comment":
                if not bk or bk not in ALL_IG_ACCOUNTS:
                    raise RuntimeError(f"Unknown Instagram brand '{raw_brand}'")
                acct = ALL_IG_ACCOUNTS[bk]
                comment_id = str(item.get("ig_comment_id") or item.get("comment_id") or "").strip()
                msg = str(item.get("message") or item.get("text") or "").strip()
                if not comment_id or not msg:
                    raise RuntimeError("reply_comment requires 'comment_id' and 'message'")
                resp = _exec_batch(
                    mcp,
                    [
                        {
                            "account": acct["composio_account_id"],
                            "tool_slug": "INSTAGRAM_POST_IG_COMMENT_REPLIES",
                            "arguments": {"ig_comment_id": comment_id, "message": msg[:300]},
                        }
                    ],
                    f"IG_OPS_REPLY_COMMENT_{idx}",
                )[0]
                if not resp.get("successful"):
                    raise RuntimeError(f"Comment reply failed: {str(resp)[:240]}")
                results.append({"index": idx, "op": op, "brand": bk, "comment_id": comment_id, "ok": True, "reply_id": (resp.get("data") or {}).get("id")})
                force_refresh = True

            elif op == "delete_comment":
                if not bk or bk not in ALL_IG_ACCOUNTS:
                    raise RuntimeError(f"Unknown Instagram brand '{raw_brand}'")
                acct = ALL_IG_ACCOUNTS[bk]
                comment_id = str(item.get("ig_comment_id") or item.get("comment_id") or "").strip()
                if not comment_id:
                    raise RuntimeError("delete_comment requires 'comment_id'")
                resp = _exec_batch(
                    mcp,
                    [
                        {
                            "account": acct["composio_account_id"],
                            "tool_slug": "INSTAGRAM_DELETE_COMMENT",
                            "arguments": {"ig_comment_id": comment_id},
                        }
                    ],
                    f"IG_OPS_DELETE_COMMENT_{idx}",
                )[0]
                if not resp.get("successful"):
                    raise RuntimeError(f"Delete comment failed: {str(resp)[:240]}")
                results.append({"index": idx, "op": op, "brand": bk, "comment_id": comment_id, "ok": True})

            elif op == "send_dm":
                if not bk or bk not in ALL_IG_ACCOUNTS:
                    raise RuntimeError(f"Unknown Instagram brand '{raw_brand}'")
                acct = ALL_IG_ACCOUNTS[bk]
                recipient_id = str(item.get("recipient_id") or "").strip()
                to_username = str(item.get("to_username") or item.get("recipient_username") or "").strip()
                text = str(item.get("text") or item.get("message") or "").strip()
                if not recipient_id and to_username:
                    recipient_id = _resolve_dm_recipient_by_username(mcp, acct, to_username)
                    if not recipient_id:
                        raise RuntimeError(f"No existing DM conversation found for username '@{to_username.lstrip('@')}' (Meta only lets bots DM users with an existing thread).")
                if not recipient_id or not text:
                    raise RuntimeError("send_dm requires ('recipient_id' or 'to_username') and 'text'")
                resp = _exec_batch(
                    mcp,
                    [
                        {
                            "account": acct["composio_account_id"],
                            "tool_slug": "INSTAGRAM_SEND_TEXT_MESSAGE",
                            "arguments": {
                                "ig_user_id": acct["ig_user_id"],
                                "recipient_id": recipient_id,
                                "text": text,
                            },
                        }
                    ],
                    f"IG_OPS_SEND_DM_{idx}",
                )[0]
                if not resp.get("successful"):
                    raise RuntimeError(f"Send DM failed: {str(resp)[:240]}")
                results.append({"index": idx, "op": op, "brand": bk, "recipient_id": recipient_id, "to_username": to_username or None, "ok": True})

            else:
                any_error = True
                results.append({"index": idx, "op": op, "ok": False, "error": f"Unknown op: {op}"})

        except Exception as exc:
            any_error = True
            err = f"{type(exc).__name__}: {str(exc)[:260]}"
            print(f"[ig-ops] Op #{idx} ({op}) FAILED: {err}", flush=True)
            results.append({"index": idx, "op": op, "brand": bk or raw_brand, "ok": False, "error": err})

    doc["status"] = "partial_error" if any_error else "done"
    doc["processed_utc"] = now_iso
    doc["results"] = results
    bridge.write_json_file("ig_ops.json", doc)

    summary = {
        "updated_utc": now_iso,
        "status": doc["status"],
        "count": len(results),
        "results": results,
    }
    bridge.write_json_file("ig_ops_status.json", summary)
    print(f"[ig-ops] Finished {len(results)} op(s) -> status={doc['status']}", flush=True)
    return summary, force_refresh, control, queue_modified
