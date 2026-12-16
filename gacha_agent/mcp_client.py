"""最小可用的 MCP Streamable HTTP 客户端（纯标准库）。

只实现本项目需要的三件事：initialize 握手、tools/list、tools/call。
兼容 JSON 响应与 SSE（text/event-stream）响应两种传输形态。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

PROTOCOL_VERSION = "2025-03-26"


class McpError(RuntimeError):
    """MCP 传输或协议层错误。"""


@dataclass
class ToolResult:
    is_error: bool = False
    contents: list[str] = field(default_factory=list)
    structured: Any = None

    @property
    def text(self) -> str:
        return "\n".join(self.contents)

    def json(self) -> Any:
        """把工具返回的文本内容解析为 JSON；失败时回退到 structured_content。

        mcp 2.x 会把工具返回的 list 包成 {"result": [...]}，这里统一拆包。
        """
        if self.structured is not None:
            data = self.structured
            if isinstance(data, dict) and set(data.keys()) == {"result"}:
                return data["result"]
            return data
        raw = self.text.strip()
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            # 某些工具会把多个 JSON 对象依次放进 content 数组
            objs: list[Any] = []
            for chunk in self.contents:
                chunk = chunk.strip()
                if not chunk:
                    continue
                try:
                    objs.append(json.loads(chunk))
                except ValueError:
                    return raw
            return objs if objs else raw


def parse_sse_messages(body: str) -> list[dict[str, Any]]:
    """解析 SSE 文本流为 JSON-RPC 消息列表。"""
    messages: list[dict[str, Any]] = []
    data_lines: list[str] = []

    def flush() -> None:
        if not data_lines:
            return
        payload = "\n".join(data_lines)
        data_lines.clear()
        try:
            parsed = json.loads(payload)
        except ValueError:
            return
        if isinstance(parsed, list):
            messages.extend(m for m in parsed if isinstance(m, dict))
        elif isinstance(parsed, dict):
            messages.append(parsed)

    for line in body.splitlines():
        if line.startswith("data:"):
            data_lines.append(line[5:].strip())
        elif line.strip() == "":
            flush()
    flush()
    return messages


class McpHttpClient:
    """Streamable HTTP MCP 客户端。每个实例对应一个会话。"""

    def __init__(self, url: str, token: str | None = None, timeout: float = 30.0) -> None:
        self.url = url
        self.token = token
        self.timeout = timeout
        self.session_id: str | None = None
        self.server_info: dict[str, Any] = {}
        self._next_id = 0
        self._initialized = False

    # ------------------------------------------------------------------ 传输
    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        return headers

    def _post(self, payload: dict[str, Any], expect_response: bool = True) -> Any:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.url, data=data, headers=self._headers(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                status = resp.status
                headers = {k.lower(): v for k, v in resp.headers.items()}
                body = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise McpError(f"HTTP {exc.code} from {self.url}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise McpError(f"无法连接 {self.url}: {exc}") from exc

        sid = headers.get("mcp-session-id")
        if sid:
            self.session_id = sid
        if not expect_response or status == 202 or not body.strip():
            return None

        ctype = headers.get("content-type", "")
        if "text/event-stream" in ctype:
            messages = parse_sse_messages(body)
        else:
            try:
                parsed = json.loads(body)
            except ValueError as exc:
                raise McpError(f"响应不是合法 JSON：{body[:200]}") from exc
            messages = parsed if isinstance(parsed, list) else [parsed]

        for msg in messages:
            if not isinstance(msg, dict):
                continue
            if msg.get("id") == payload.get("id"):
                if "error" in msg and msg["error"]:
                    err = msg["error"]
                    raise McpError(f"MCP 错误 {err.get('code')}: {err.get('message')}")
                return msg.get("result")
        raise McpError(f"未找到与请求 id={payload.get('id')} 匹配的响应")

    # ------------------------------------------------------------------ 协议
    def connect(self) -> dict[str, Any]:
        if self._initialized:
            return self.server_info
        self._next_id += 1
        result = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id,
                "method": "initialize",
                "params": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "gacha-daily-agent", "version": "0.1.0"},
                },
            }
        )
        if not isinstance(result, dict):
            raise McpError("initialize 返回为空")
        self.server_info = result.get("serverInfo", {}) or {}
        self.instructions = result.get("instructions", "")
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, expect_response=False)
        self._initialized = True
        return self.server_info

    def list_tools(self) -> list[dict[str, Any]]:
        self.connect()
        self._next_id += 1
        result = self._post(
            {"jsonrpc": "2.0", "id": self._next_id, "method": "tools/list", "params": {}}
        )
        tools = (result or {}).get("tools", [])
        return list(tools)

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> ToolResult:
        self.connect()
        self._next_id += 1
        result = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            }
        )
        result = result or {}
        contents = []
        for item in result.get("content", []) or []:
            if isinstance(item, dict) and item.get("type") == "text":
                contents.append(str(item.get("text", "")))
        structured = result.get("structuredContent")
        if structured is None:
            structured = result.get("structured_content")
        return ToolResult(
            is_error=bool(result.get("isError", result.get("is_error", False))),
            contents=contents,
            structured=structured,
        )
