"""2-way Google Drive Control Plane Bridge for Neon <-> GitHub Actions via Composio Connect MCP.

Uses the existing COMPOSIO_API_KEY (no extra Google Cloud secrets needed once Google Drive is connected in Composio).
Syncs:
  - control.json  (Drive -> Repo): live settings, CTA cadence, briefs, DM reply rules
  - queue.json    (Drive <-> Repo): custom stories queued by Neon
  - trigger.json  (Drive <-> Repo): immediate run requests (publish_stories / reply_dms)
  - code_update_run_stories.py / code_update_render_story.py (Drive -> Repo, py_compile verified)
  - status.json & NEON_GUIDE.md (Repo -> Drive): live status & instructions for Neon
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import py_compile
import tempfile
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from composio_client import ComposioMCPClient

DEFAULT_DRIVE_FOLDER_ID = "1Brcenj7ZLoleKztxT1apGuHNB3HioyQk"
DEFAULT_DRIVE_FOLDER_NAME = "IG-Stories-Cloud-Backup"

ALLOWED_CODE_UPDATES = {
    "code_update_run_stories.py": "run_stories.py",
    "code_update_render_story.py": "render_story.py",
}


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class DriveControlBridge:
    def __init__(
        self,
        mcp: ComposioMCPClient,
        folder_id: str = DEFAULT_DRIVE_FOLDER_ID,
        folder_name: str = DEFAULT_DRIVE_FOLDER_NAME,
    ) -> None:
        self.mcp = mcp
        self.folder_id = folder_id
        self.folder_name = folder_name
        self.session_id: Optional[str] = None
        self.account_id: Optional[str] = None
        self.connected: bool = False
        self._file_index: Dict[str, Dict[str, Any]] = {}

    def connect(self) -> bool:
        try:
            res = self.mcp.call_tool(
                "COMPOSIO_SEARCH_TOOLS",
                {
                    "queries": [
                        {
                            "use_case": (
                                "find files in google drive folder, download file content, "
                                "create text file, and edit file content in google drive"
                            )
                        }
                    ],
                    "session": {"generate_id": True},
                },
            )
            data = res.get("data", res)
            self.session_id = (data.get("session") or {}).get("id")
            statuses = data.get("toolkit_connection_statuses") or []
            for st in statuses:
                if (st.get("toolkit") or "").lower() == "googledrive":
                    if st.get("has_active_connection"):
                        accounts = st.get("accounts") or []
                        active = next((a for a in accounts if str(a.get("status") or "").upper() == "ACTIVE"), None)
                        if active:
                            self.account_id = active.get("id")
                        self.connected = True
                    break
            if not self.connected:
                print("[drive-bridge] Google Drive not connected in Composio yet — using local repo config.", flush=True)
                return False
            self._refresh_folder_index()
            print(f"[drive-bridge] Connected to Drive folder {self.folder_id} ({len(self._file_index)} files).", flush=True)
            return True
        except Exception as exc:
            print(f"[drive-bridge] Init skipped ({exc}) — falling back to local repo config.", flush=True)
            self.connected = False
            return False

    def _exec(self, tool_slug: str, arguments: Dict[str, Any], step: str) -> Dict[str, Any]:
        tool: Dict[str, Any] = {"tool_slug": tool_slug, "arguments": arguments}
        if self.account_id:
            tool["account"] = self.account_id
        res = self.mcp.call_tool(
            "COMPOSIO_MULTI_EXECUTE_TOOL",
            {
                "session_id": self.session_id,
                "sync_response_to_workbench": False,
                "current_step": step,
                "current_step_metric": "0/1",
                "thought": f"Google Drive control plane: {step}",
                "tools": [tool],
            },
        )
        return res["data"]["results"][0]["response"]

    def _refresh_folder_index(self) -> None:
        resp = self._exec(
            "GOOGLEDRIVE_FIND_FILE",
            {
                "q": f"'{self.folder_id}' in parents and trashed = false",
                "fields": "files(id, name, mimeType, modifiedTime)",
                "pageSize": 100,
            },
            "LIST_DRIVE_CONTROL_FILES",
        )
        if not resp.get("successful"):
            # Fallback: search folder by name
            f_resp = self._exec(
                "GOOGLEDRIVE_FIND_FILE",
                {
                    "q": f"name = '{self.folder_name}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false",
                    "fields": "files(id, name)",
                    "pageSize": 5,
                },
                "FIND_DRIVE_CONTROL_FOLDER",
            )
            folders = (f_resp.get("data") or {}).get("files") or []
            if not folders:
                return
            self.folder_id = folders[0]["id"]
            resp = self._exec(
                "GOOGLEDRIVE_FIND_FILE",
                {
                    "q": f"'{self.folder_id}' in parents and trashed = false",
                    "fields": "files(id, name, mimeType, modifiedTime)",
                    "pageSize": 100,
                },
                "LIST_DRIVE_CONTROL_FILES",
            )

        files = (resp.get("data") or {}).get("files") or []
        # Keep most recently modified if duplicate names exist
        files.sort(key=lambda f: f.get("modifiedTime", ""))
        self._file_index = {f["name"]: f for f in files if f.get("name") and f.get("id")}

    def _extract_downloaded_text(self, resp: Dict[str, Any]) -> Optional[str]:
        if not resp.get("successful"):
            return None
        data = resp.get("data")
        if isinstance(data, str):
            return data
        if not isinstance(data, dict):
            return None

        # Direct string content fields
        for key in ("content", "text", "file_content", "downloaded_file_content", "body"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                return val

        # Nested file object with s3url / url / content (Composio returns downloaded_file_content as dict with s3url)
        file_obj = (
            data.get("downloaded_file_content")
            if isinstance(data.get("downloaded_file_content"), dict)
            else (data.get("file") or data.get("downloaded_file") or data)
        )
        if isinstance(file_obj, dict):
            for url_key in ("s3url", "download_url", "url"):
                u = file_obj.get(url_key)
                if isinstance(u, str) and u.startswith("http"):
                    req = urllib.request.Request(u, headers={"User-Agent": "ig-story-cloud/2.0"})
                    with urllib.request.urlopen(req, timeout=30) as r:
                        return r.read().decode("utf-8", errors="replace")
            for b64_key in ("data", "base64", "bytes"):
                b64_val = file_obj.get(b64_key)
                if isinstance(b64_val, str):
                    try:
                        return base64.b64decode(b64_val).decode("utf-8", errors="replace")
                    except Exception:
                        pass
            fpath = file_obj.get("path") or file_obj.get("local_path")
            if isinstance(fpath, str) and Path(fpath).exists():
                return Path(fpath).read_text(encoding="utf-8", errors="replace")
        return None

    def find_file_by_name_anywhere(self, filename: str) -> Optional[Dict[str, Any]]:
        if not self.connected or not filename:
            return None
        if filename in self._file_index:
            return self._file_index[filename]
        safe_name = filename.replace("'", "\\'")
        resp = self._exec(
            "GOOGLEDRIVE_FIND_FILE",
            {
                "q": f"name = '{safe_name}' and trashed = false",
                "fields": "files(id, name, mimeType, modifiedTime)",
                "pageSize": 5,
            },
            "FIND_DRIVE_FILE_ANYWHERE",
        )
        files = (resp.get("data") or {}).get("files") or []
        if not files:
            return None
        files.sort(key=lambda f: f.get("modifiedTime", ""), reverse=True)
        return files[0]

    def download_media_info(self, file_id: str, fetch_bytes: bool = False) -> Dict[str, Any]:
        """Download metadata + signed s3url (and optional raw bytes) for a Drive media file."""
        if not self.connected:
            raise RuntimeError("Google Drive bridge is not connected.")
        resp = self._exec("GOOGLEDRIVE_DOWNLOAD_FILE", {"fileId": file_id}, f"DOWNLOAD_MEDIA_{file_id[:8]}")
        if not resp.get("successful"):
            raise RuntimeError(f"GOOGLEDRIVE_DOWNLOAD_FILE failed for {file_id}: {str(resp)[:240]}")
        data = resp.get("data") or {}
        file_obj = (
            data.get("downloaded_file_content")
            if isinstance(data.get("downloaded_file_content"), dict)
            else (data.get("file") or data.get("downloaded_file") or data)
        )
        s3url = ""
        s3key = ""
        mime_type = ""
        name = ""
        raw_bytes: Optional[bytes] = None
        if isinstance(file_obj, dict):
            for k in ("s3url", "download_url", "url"):
                v = file_obj.get(k)
                if isinstance(v, str) and v.startswith("http"):
                    s3url = v
                    break
            s3key = str(file_obj.get("s3key") or "")
            mime_type = str(file_obj.get("mimetype") or file_obj.get("mime_type") or "")
            name = str(file_obj.get("name") or "")
            if fetch_bytes:
                if s3url:
                    req = urllib.request.Request(s3url, headers={"User-Agent": "ig-story-cloud/2.0"})
                    with urllib.request.urlopen(req, timeout=90) as r:
                        raw_bytes = r.read()
                else:
                    for b64_key in ("data", "base64", "bytes"):
                        b64_val = file_obj.get(b64_key)
                        if isinstance(b64_val, str):
                            raw_bytes = base64.b64decode(b64_val)
                            break
        return {
            "file_id": file_id,
            "s3url": s3url,
            "s3key": s3key,
            "mime_type": mime_type,
            "name": name,
            "bytes": raw_bytes,
        }

    def read_text_file(self, filename: str) -> Optional[str]:
        if not self.connected:
            return None
        meta = self._file_index.get(filename)
        if not meta:
            return None
        args: Dict[str, Any] = {"fileId": meta["id"]}
        if meta.get("mimeType") == "application/vnd.google-apps.document":
            args["mime_type"] = "text/plain"
        resp = self._exec("GOOGLEDRIVE_DOWNLOAD_FILE", args, f"READ_{filename.upper()}")
        return self._extract_downloaded_text(resp)

    def read_json_file(self, filename: str) -> Optional[Dict[str, Any]]:
        raw = self.read_text_file(filename)
        if not raw:
            return None
        # Strip BOM or accidental markdown code fences Neon might wrap around JSON
        cleaned = raw.strip().lstrip("\ufeff")
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        try:
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, dict) else None
        except Exception as exc:
            print(f"[drive-bridge] Invalid JSON in Drive '{filename}': {exc}", flush=True)
            return None

    def write_text_file(self, filename: str, content: str, mime_type: str = "application/json") -> bool:
        if not self.connected:
            return False
        meta = self._file_index.get(filename)
        # Never try GOOGLEDRIVE_EDIT_FILE on a Google Doc native file; create a clean plain file instead
        if meta and meta.get("mimeType") != "application/vnd.google-apps.document":
            resp = self._exec(
                "GOOGLEDRIVE_EDIT_FILE",
                {"file_id": meta["id"], "content": content, "mime_type": mime_type},
                f"UPDATE_{filename.upper()}",
            )
            if resp.get("successful"):
                return True
            print(f"[drive-bridge] Update failed for '{filename}': {resp}", flush=True)
            return False

        # Create new file then write its content
        create_resp = self._exec(
            "GOOGLEDRIVE_CREATE_FILE",
            {
                "name": filename,
                "parents": [self.folder_id],
                "mimeType": mime_type,
                "fields": "id, name, mimeType",
            },
            f"CREATE_{filename.upper()}",
        )
        if not create_resp.get("successful"):
            print(f"[drive-bridge] Create failed for '{filename}': {create_resp}", flush=True)
            return False
        created = create_resp.get("data") or {}
        new_id = created.get("id") or (created.get("file") or {}).get("id")
        if not new_id:
            return False
        self._file_index[filename] = {"id": new_id, "name": filename, "mimeType": mime_type}
        edit_resp = self._exec(
            "GOOGLEDRIVE_EDIT_FILE",
            {"file_id": new_id, "content": content, "mime_type": mime_type},
            f"WRITE_{filename.upper()}",
        )
        return bool(edit_resp.get("successful"))

    def write_json_file(self, filename: str, obj: Dict[str, Any]) -> bool:
        return self.write_text_file(
            filename,
            json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
            mime_type="application/json",
        )

    def sync_code_updates(self, base_dir: Path) -> Tuple[List[str], List[str]]:
        """Safely pull optional code_update_*.py files from Drive after py_compile verification."""
        applied: List[str] = []
        errors: List[str] = []
        if not self.connected:
            return applied, errors

        now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for drive_name, target_rel in ALLOWED_CODE_UPDATES.items():
            if drive_name not in self._file_index:
                continue
            code = self.read_text_file(drive_name)
            if not code or not code.strip():
                continue
            stripped = code.strip()
            # Skip already-applied marker files
            if stripped.startswith("# APPLIED_AT:"):
                continue
            if len(stripped) < 200:
                errors.append(f"{drive_name}: too short ({len(stripped)} chars), skipped for safety")
                continue

            # Syntax check before touching repo file
            try:
                with tempfile.NamedTemporaryFile("w", suffix=".py", encoding="utf-8", delete=False) as tf:
                    tf.write(code)
                    tmp_path = Path(tf.name)
                try:
                    py_compile.compile(str(tmp_path), doraise=True)
                finally:
                    tmp_path.unlink(missing_ok=True)
            except Exception as exc:
                msg = f"{drive_name}: py_compile failed ({exc})"
                print(f"[drive-bridge] REJECTED {msg}", flush=True)
                errors.append(msg)
                continue

            target_path = base_dir / target_rel
            target_path.write_text(code, encoding="utf-8")
            applied.append(target_rel)
            # Mark Drive update file as applied so it won't re-apply next cycle
            self.write_text_file(
                drive_name,
                f"# APPLIED_AT: {now_iso}\n# Target: {target_rel}\n# Replace this file with full Python source to push a new update.\n",
                mime_type="text/plain",
            )
            print(f"[drive-bridge] Applied verified code update: {drive_name} -> {target_rel}", flush=True)

        return applied, errors
