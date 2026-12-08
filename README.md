# tang-dynasty-mcp · 《重建大唐》知识库 MCP Server

> **Summary (English):** *tang-dynasty-mcp* is a standard [Model Context Protocol](https://modelcontextprotocol.io) server (stdio transport) that exposes *Rebuilding the Tang* — a triple-reviewed, evidence-graded research knowledge base on Tang-dynasty China (618–907), 12 volumes / 84 topic studies — as four read-only tools any MCP client can call: `list_topics`, `search_topics`, `get_topic`, `get_volume_review`. Every claim in the corpus carries an evidence grade (A: primary-source attested / B: mainstream scholarly inference / C: disputed / D: later legend, collected only as a misconception). Volume 12 is a de-mythologizing layer about later imagination of the Tang and is flagged with a warning in every response that touches it — it is **not** historical fact. Server code is MIT; the corpus data is CC BY-NC-SA 4.0.

## 这是什么

《重建大唐》是一套把唐朝（618–907）当作一个完整文明来研究的考据知识库：十二卷、84 个专题，全部三审定稿，每条结论带证据等级（A 史料实证／B 学界主流推断／C 存疑争议／D 后世传说，仅作误解收录）。

本项目把这套知识库包装成一个标准 MCP Server：任何支持 MCP 的 AI 客户端（Claude Desktop、Muse 等）都能直接检索、阅读专题全文与各卷三审报告，把带等级标注的考据结论用作生成约束与事实校验。服务器全部只读，索引只在内存中建立，运行时不联网、不写盘。

- 知识库仓库：https://github.com/baldwinbaldwino9kyia4-dotcom/tang-dynasty-knowledge-base
- 在线检索站：https://baldwinbaldwino9kyia4-dotcom.github.io/tang-dynasty-knowledge-base/

## 工具

| 工具 | 参数 | 返回 |
| --- | --- | --- |
| `list_topics` | `volume`（可选，如 `"卷九"`） | 专题清单：`id`、`title`、`volume`（全部 84 个或指定卷） |
| `search_topics` | `query`（必填）、`limit`（可选，默认 5，上限 20） | 在标题、章节标题、正文中检索，按命中质量排序；每条含命中摘录；命中卷十二的条目带 `constructed_layer_warning: true` |
| `get_topic` | `id`（必填，如 `"卷九/卷九-01-长安城全解"`） | 专题全文 markdown ＋ `header`（时段／地域／人群／主要依据，解析自文件头）＋ `evidence_note`；卷十二专题另带 `warning` |
| `get_volume_review` | `volume`（必填，如 `"卷四"`） | 该卷三审报告全文 markdown |

**关于卷十二**：卷十二是「后世想象祛魅」建构层，研究的是后世影视符号与流行说法如何被嫁接到唐朝身上，不是历史实况。凡涉及卷十二的返回都带警示字段，引用时不得作为唐代事实。

## 安装与运行

需要 Python ≥ 3.10。语料已随本仓库放在 `data/` 目录下（84 专题＋12 份三审报告＋专项复核＋总研究地图，共 98 个文件），服务器默认读取自身旁边的 `data/`；也可以用环境变量 `TANG_MCP_DATA_DIR` 指向任意其他数据目录。

pip 方式：

```bash
cd tang-mcp-server
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/tang-dynasty-mcp   # 以 stdio 方式启动，等待 MCP 客户端连接
```

uv 方式（在项目目录内）：

```bash
uv run tang-dynasty-mcp
```

## 客户端配置示例

### Claude Desktop

编辑 `claude_desktop_config.json`，加入（`command` 用虚拟环境里的入口脚本，或按下方 uv 写法）：

```json
{
  "mcpServers": {
    "tang-dynasty": {
      "command": "/path/to/tang-mcp-server/.venv/bin/tang-dynasty-mcp"
    }
  }
}
```

uv 写法：

```json
{
  "mcpServers": {
    "tang-dynasty": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/tang-mcp-server", "tang-dynasty-mcp"]
    }
  }
}
```

### Muse

```bash
claude mcp add tang-dynasty -- /path/to/tang-mcp-server/.venv/bin/tang-dynasty-mcp
```

或在 `.mcp.json` 中写同样的 `mcpServers` 配置。

## 测试

```bash
.venv/bin/python tests/smoke_test.py
```

该脚本以子进程 stdio 方式启动服务器，走一遍 initialize → tools/list → 检索「两税法」「盛唐气象」→ 读专题全文 → 读卷四三审报告，并逐项断言结果。

## 授权（双授权）

- **代码**：MIT 许可，全文见 [LICENSE-CODE](LICENSE-CODE)。
- **数据**（`data/` 下的全部知识库文本）：CC BY-NC-SA 4.0（署名—非商业性使用—相同方式共享），全文许可见知识库仓库根目录的 LICENSE 文件：https://github.com/baldwinbaldwino9kyia4-dotcom/tang-dynasty-knowledge-base

数据来源：《重建大唐》知识库（十二卷 84 专题，三审定稿）。
