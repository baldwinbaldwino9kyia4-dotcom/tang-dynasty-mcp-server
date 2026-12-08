#!/usr/bin/env python3
"""Smoke test for tang-dynasty-mcp.

Starts the server as a stdio subprocess and drives it with raw JSON-RPC:
initialize -> notifications/initialized -> tools/list -> tools/call x5.
Prints PASS/FAIL per assertion and exits non-zero on any failure.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TOOLS = {"list_topics", "search_topics", "get_topic", "get_volume_review"}
EVIDENCE_NOTE = (
    "本库结论按 A 史料实证／B 学界主流推断／C 存疑争议／D 后世传说四级标注，"
    "引用时请连等级一并引用。"
)

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if detail else ""))


def server_command() -> tuple[list[str], dict]:
    env = dict(os.environ)
    script = ROOT / ".venv" / "bin" / "tang-dynasty-mcp"
    if script.exists():
        return [str(script)], env
    env["PYTHONPATH"] = str(ROOT / "src")
    return [sys.executable, "-m", "tang_dynasty_mcp.server"], env


class StdioClient:
    def __init__(self, cmd: list[str], env: dict):
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=ROOT,
            env=env,
        )
        self.messages: queue.Queue = queue.Queue()
        self._next_id = 0
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()

    def _pump(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            line = line.strip()
            if line:
                try:
                    self.messages.put(json.loads(line))
                except json.JSONDecodeError:
                    pass

    def send(self, payload: dict) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write((json.dumps(payload, ensure_ascii=False) + "\n").encode())
        self.proc.stdin.flush()

    def request(self, method: str, params: dict | None = None, timeout: float = 30.0) -> dict:
        self._next_id += 1
        request_id = self._next_id
        self.send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}})
        while True:
            message = self.messages.get(timeout=timeout)
            if message.get("id") == request_id:
                return message

    def notify(self, method: str, params: dict | None = None) -> None:
        self.send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def close(self) -> None:
        try:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


def tool_text(response: dict) -> str:
    result = response.get("result", {})
    parts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
    return "\n".join(parts)


def main() -> int:
    cmd, env = server_command()
    print(f"server command: {' '.join(cmd)}")
    client = StdioClient(cmd, env)
    try:
        # 1. initialize
        init = client.request("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "tang-mcp-smoke-test", "version": "0.1.0"},
        })
        server_info = init.get("result", {}).get("serverInfo", {})
        check("initialize", "result" in init, f"serverInfo={server_info}")
        client.notify("notifications/initialized")

        # 2. tools/list
        listing = client.request("tools/list")
        tools = listing.get("result", {}).get("tools", [])
        names = {t.get("name") for t in tools}
        check(
            "tools/list returns exactly the 4 specified tools",
            names == EXPECTED_TOOLS,
            f"got={sorted(names)}",
        )

        # 3. search 两税法
        resp = client.request("tools/call", {
            "name": "search_topics",
            "arguments": {"query": "两税法"},
        })
        payload = json.loads(tool_text(resp))
        first = payload["results"][0] if payload.get("results") else {}
        check(
            "search_topics(两税法) first hit is 卷四-02 tax topic",
            first.get("id") == "卷四/卷四-02-税制-租庸调到两税法",
            f"first={first.get('id')}",
        )
        first_id = first.get("id", "")

        # 4. get_topic on the first hit
        resp = client.request("tools/call", {
            "name": "get_topic",
            "arguments": {"id": first_id},
        })
        topic = json.loads(tool_text(resp))
        content = topic.get("content", "")
        check(
            "get_topic returns full text > 1000 chars",
            len(content) > 1000,
            f"len={len(content)}",
        )
        check(
            "get_topic carries evidence_note",
            topic.get("evidence_note") == EVIDENCE_NOTE,
            f"header keys={sorted(topic.get('header', {}))}",
        )

        # 5. get_volume_review 卷四
        resp = client.request("tools/call", {
            "name": "get_volume_review",
            "arguments": {"volume": "卷四"},
        })
        review = tool_text(resp)
        check(
            "get_volume_review(卷四) returns the review text",
            len(review) > 500 and "卷四" in review,
            f"len={len(review)}",
        )

        # 6. search 盛唐气象 must flag the constructed layer
        resp = client.request("tools/call", {
            "name": "search_topics",
            "arguments": {"query": "盛唐气象"},
        })
        payload = json.loads(tool_text(resp))
        flagged = [r for r in payload.get("results", []) if r.get("constructed_layer_warning")]
        check(
            "search_topics(盛唐气象) flags >= 1 constructed-layer hit",
            len(flagged) >= 1,
            f"hits={[(r['id'], bool(r.get('constructed_layer_warning'))) for r in payload.get('results', [])]}",
        )

        # extra: list_topics sanity
        resp = client.request("tools/call", {"name": "list_topics", "arguments": {}})
        listing_payload = json.loads(tool_text(resp))
        check(
            "list_topics returns 84 topics (extra check)",
            listing_payload.get("count") == 84,
            f"count={listing_payload.get('count')}",
        )
    finally:
        client.close()

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
