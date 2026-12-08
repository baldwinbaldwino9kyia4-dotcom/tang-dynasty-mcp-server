"""MCP server exposing the 《重建大唐》 Tang-dynasty knowledge base as read-only tools.

Data lives in a local ``data/`` directory (copied from the knowledge-base
repository). The directory can be overridden with the ``TANG_MCP_DATA_DIR``
environment variable. The index is built in memory at startup; the server
never writes to disk and never uses the network.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from mcp.server.mcpserver import MCPServer

EVIDENCE_NOTE = (
    "本库结论按 A 史料实证／B 学界主流推断／C 存疑争议／D 后世传说四级标注，"
    "引用时请连等级一并引用。"
)
VOL12_WARNING = (
    "卷十二为后世想象祛魅建构层，所述形象不是唐代史实，不得作为事实引用。"
)
CONSTRUCTED_VOLUME = "卷十二"

_CN_NUM = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
    "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12,
}

_LABEL_MAP = {
    "时段": "时段",
    "时期": "时段",
    "地域": "地域",
    "人群": "人群",
    "主要依据": "主要依据",
}
_LABEL_RE = re.compile(r"(时段|时期|地域|人群|主要依据)：")
_HEADING_RE = re.compile(r"^#{2,4}\s+(.+?)\s*$", re.MULTILINE)
_TITLE_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)


def find_data_dir() -> Path:
    """Resolve the data directory: env override, else bundled ``data/``."""
    env = os.environ.get("TANG_MCP_DATA_DIR")
    if env:
        path = Path(env).expanduser()
        if not path.is_dir():
            raise RuntimeError(f"TANG_MCP_DATA_DIR is not a directory: {path}")
        return path
    here = Path(__file__).resolve()
    for parent in (here.parent, *here.parents):
        candidate = parent / "data"
        if candidate.is_dir():
            return candidate
    cwd_candidate = Path.cwd() / "data"
    if cwd_candidate.is_dir():
        return cwd_candidate
    raise RuntimeError(
        "data directory not found; set TANG_MCP_DATA_DIR to the knowledge-base data folder"
    )


def parse_header(text: str) -> dict:
    """Parse 时段/地域/人群/主要依据 out of the leading blockquote of a topic file."""
    blockquote_lines: list[str] = []
    started = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith(">"):
            blockquote_lines.append(line.lstrip(">").strip())
            started = True
        elif started:
            break
    header: dict[str, str] = {}
    for line in blockquote_lines:
        matches = list(_LABEL_RE.finditer(line))
        for i, match in enumerate(matches):
            key = _LABEL_MAP[match.group(1)]
            if key in header:
                continue
            end = matches[i + 1].start() if i + 1 < len(matches) else len(line)
            value = line[match.end():end].strip().rstrip("。").strip()
            if value:
                header[key] = value
    return header


class Topic:
    __slots__ = ("id", "title", "volume", "headings", "body", "header")

    def __init__(self, topic_id: str, volume: str, text: str, fallback_title: str):
        self.id = topic_id
        self.volume = volume
        self.body = text
        title_match = _TITLE_RE.search(text)
        self.title = title_match.group(1) if title_match else fallback_title
        self.headings = _HEADING_RE.findall(text)
        self.header = parse_header(text)


def load_index(data_dir: Path) -> tuple[list[Topic], dict[str, str]]:
    topics: list[Topic] = []
    reviews: dict[str, str] = {}
    volume_dirs = sorted(
        (p for p in data_dir.iterdir() if p.is_dir() and p.name.startswith("卷")),
        key=lambda p: _CN_NUM.get(p.name[1:], 99),
    )
    for volume_dir in volume_dirs:
        for file in sorted(volume_dir.glob("*.md")):
            text = file.read_text(encoding="utf-8")
            if "三审报告" in file.name:
                reviews[volume_dir.name] = text
                continue
            topic_id = f"{volume_dir.name}/{file.stem}"
            topics.append(Topic(topic_id, volume_dir.name, text, file.stem))
    return topics, reviews


DATA_DIR = find_data_dir()
TOPICS, VOLUME_REVIEWS = load_index(DATA_DIR)
TOPICS_BY_ID = {t.id: t for t in TOPICS}

mcp = MCPServer("tang-dynasty-mcp", version="0.1.0")


def _json(payload) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


@mcp.tool()
def list_topics(volume: str | None = None) -> str:
    """列出《重建大唐》知识库的专题清单。可选参数 volume（如 "卷九"）只列该卷；不传则列全部 84 个专题。每条含 id、title、volume。"""
    selected = [t for t in TOPICS if volume is None or t.volume == volume]
    if volume is not None and not selected:
        raise ValueError(f"未知卷名：{volume}（应为 卷一 至 卷十二 之一）")
    return _json({
        "count": len(selected),
        "topics": [
            {"id": t.id, "title": t.title, "volume": t.volume} for t in selected
        ],
    })


@mcp.tool()
def search_topics(query: str, limit: int = 5) -> str:
    """在《重建大唐》知识库的标题、章节标题与正文中检索 query，返回按命中质量排序的专题（id、title、volume、命中摘录）。命中卷十二（后世想象祛魅建构层）的条目带 constructed_layer_warning: true，不得作为唐代史实引用。"""
    if not query or not query.strip():
        raise ValueError("query 不能为空")
    limit = max(1, min(int(limit), 20))
    scored: list[tuple[int, Topic]] = []
    for topic in TOPICS:
        score = 0
        if query in topic.title:
            score += 100 + 10 * topic.title.count(query)
        score += 20 * sum(h.count(query) for h in topic.headings)
        score += min(topic.body.count(query), 50)
        if score > 0:
            scored.append((score, topic))
    scored.sort(key=lambda pair: (-pair[0], pair[1].id))
    results = []
    for _score, topic in scored[:limit]:
        item = {
            "id": topic.id,
            "title": topic.title,
            "volume": topic.volume,
            "excerpt": _excerpt(topic, query),
        }
        if topic.volume == CONSTRUCTED_VOLUME:
            item["constructed_layer_warning"] = True
        results.append(item)
    return _json({"query": query, "count": len(results), "results": results})


def _excerpt(topic: Topic, query: str, window: int = 80) -> str:
    idx = topic.body.find(query)
    if idx < 0:
        for heading in topic.headings:
            if query in heading:
                idx = topic.body.find(heading)
                if idx >= 0:
                    break
    if idx < 0:
        snippet = re.sub(r"\s+", " ", topic.body).strip()
        return snippet[: window * 2]
    start = max(0, idx - window)
    end = min(len(topic.body), idx + len(query) + window)
    snippet = re.sub(r"\s+", " ", topic.body[start:end]).strip()
    if start > 0:
        snippet = "…" + snippet
    if end < len(topic.body):
        snippet = snippet + "…"
    return snippet


@mcp.tool()
def get_topic(id: str) -> str:
    """按 id 读取《重建大唐》某个专题的全文 markdown，并附从文件头解析出的 header（时段/地域/人群/主要依据）与 evidence_note（证据等级引用说明）。id 形如 "卷九/卷九-01-长安城全解"，可由 list_topics 或 search_topics 获得。卷十二专题另带 warning：其内容是后世想象祛魅建构层，不是唐代史实。"""
    topic = TOPICS_BY_ID.get(id)
    if topic is None:
        raise ValueError(f"未知专题 id：{id}（先用 list_topics 或 search_topics 查询）")
    payload = {
        "id": topic.id,
        "title": topic.title,
        "volume": topic.volume,
        "header": topic.header,
        "evidence_note": EVIDENCE_NOTE,
        "content": topic.body,
    }
    if topic.volume == CONSTRUCTED_VOLUME:
        payload["warning"] = VOL12_WARNING
    return _json(payload)


@mcp.tool()
def get_volume_review(volume: str) -> str:
    """返回《重建大唐》某一卷（如 "卷四"）的三审报告全文 markdown，记录该卷的审校结论与口径修订。"""
    review = VOLUME_REVIEWS.get(volume)
    if review is None:
        raise ValueError(f"未知卷名或该卷无三审报告：{volume}（应为 卷一 至 卷十二 之一）")
    return review


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
