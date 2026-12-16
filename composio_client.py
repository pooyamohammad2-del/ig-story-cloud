"""Lightweight Streamable HTTP MCP client for Composio Connect (https://connect.composio.dev/mcp)."""

import json
import urllib.request
from typing import Any, Dict, List, Optional


class ComposioMCPClient:
    def __init__(self, consumer_api_key: str, url: str = "https://connect.composio.dev/mcp"):
        self.url = url
        self.consumer_api_key = consumer_api_key
        self.mcp_session_id: Optional[str] = None
        self.composio_session_id: Optional[str] = None
        self._req_id = 0

    def _rpc(self, method: str, params: Optional[Dict[str, Any]] = None, is_notification: bool = False) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if not is_notification:
            self._req_id += 1
            payload["id"] = self._req_id
        if params is not None:
            payload["params"] = params

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "ig-story-cloud/1.0",
            "x-consumer-api-key": self.consumer_api_key,
        }
        if self.mcp_session_id:
            headers["Mcp-Session-Id"] = self.mcp_session_id

        req = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
            if sid:
                self.mcp_session_id = sid
            raw = resp.read().decode("utf-8", errors="replace").strip()
            if not raw or is_notification:
                return {}

            content_type = resp.headers.get("Content-Type", "")
            if "text/event-stream" in content_type or raw.startswith("event:") or raw.startswith("data:"):
                last_json: Dict[str, Any] = {}
                for line in raw.splitlines():
                    if line.startswith("data:"):
                        chunk = line[5:].strip()
                        if chunk and chunk != "[DONE]":
                            try:
                                last_json = json.loads(chunk)
                            except json.JSONDecodeError:
                                pass
                return last_json
            return json.loads(raw)

    def connect(self) -> None:
        self._rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "ig-story-cloud", "version": "1.0.0"},
            },
        )
        self._rpc("notifications/initialized", {}, is_notification=True)

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        resp = self._rpc("tools/call", {"name": name, "arguments": arguments})
        if "error" in resp:
            raise RuntimeError(f"MCP error calling {name}: {str(resp['error'])[:240]}")
        result = resp.get("result", {})
        parsed: Optional[Dict[str, Any]] = None
        for item in result.get("content", []):
            if item.get("type") == "text":
                try:
                    parsed = json.loads(item["text"])
                except json.JSONDecodeError:
                    parsed = {"text": item["text"]}
                break
        if result.get("isError"):
            if isinstance(parsed, dict) and isinstance((parsed.get("data") or {}).get("results"), list):
                return parsed
            err_summary = (parsed.get("error") if isinstance(parsed, dict) else None) or str(result)[:240]
            raise RuntimeError(f"Tool error in {name}: {str(err_summary)[:240]}")
        return parsed if parsed is not None else result

    def init_instagram_session(self) -> str:
        res = self.call_tool(
            "COMPOSIO_SEARCH_TOOLS",
            {
                "queries": [{"use_case": "publish instagram story and list active stories"}],
                "session": {"generate_id": True},
            },
        )
        self.composio_session_id = res["data"]["session"]["id"]
        return self.composio_session_id

    def execute_tools(self, tools: List[Dict[str, Any]], step: str) -> Dict[str, Any]:
        if not self.composio_session_id:
            self.init_instagram_session()
        return self.call_tool(
            "COMPOSIO_MULTI_EXECUTE_TOOL",
            {
                "session_id": self.composio_session_id,
                "sync_response_to_workbench": False,
                "current_step": step,
                "current_step_metric": f"0/{len(tools)}",
                "thought": f"Execute {step} via Composio Instagram tools.",
                "tools": tools,
            },
        )
