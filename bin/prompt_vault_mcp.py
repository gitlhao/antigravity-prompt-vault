#!/usr/bin/env python3
"""Zero-dependency stdio MCP server + MCP App for categorized local Prompt storage."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any


SERVER_NAME = "prompt-vault"
SERVER_VERSION = "1.3.0"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"
DEFAULT_CATEGORY = "默认"

APP_URI = "ui://prompt-vault/app-v3.html"
LEGACY_APP_URI = "ui://prompt-vault/app.html"
APP_MIME = "text/html;profile=mcp-app"
UI_DIR = Path(__file__).resolve().parent.parent / "ui"

FRONTMATTER_FIELDS = ("id", "title", "category", "tags", "created_at", "updated_at")


class VaultError(Exception):
    """Domain or validation error surfaced as an MCP tool error."""


def now_iso() -> str:
    """Return current local timestamp with timezone offset in ISO-8601 format."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def validate_segment(value: str, field_name: str) -> str:
    """Validate a single path segment (category or id) to prevent traversal."""
    if not isinstance(value, str):
        raise VaultError(f"{field_name} 必须是字符串")
    cleaned = value.strip()
    if not cleaned:
        raise VaultError(f"{field_name} 不能为空")
    if cleaned in {".", ".."} or cleaned.startswith("."):
        raise VaultError(f"{field_name} 不能以 '.' 开头或为 '.'/'..'")
    if any(ch in cleaned for ch in ("/", "\\", "\x00")) or ".." in cleaned:
        raise VaultError(f"{field_name} 包含非法路径字符")
    return cleaned


def normalize_tags(tags: Any) -> list[str]:
    """Normalize and deduplicate tag strings while preserving order."""
    if tags is None:
        return []
    if isinstance(tags, str):
        items = [tags]
    elif isinstance(tags, list):
        items = tags
    else:
        raise VaultError("tags 必须是字符串数组")

    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if not isinstance(item, str):
            raise VaultError("tags 中的每一项都必须是字符串")
        tag = item.strip()
        if tag and tag not in seen:
            seen.add(tag)
            result.append(tag)
    return result


def slugify_title(title: str) -> str:
    """Generate a safe filename id from title, keeping CJK/Unicode word chars."""
    lowered = title.strip().lower()
    slug = re.sub(r"[^\w-]+", "-", lowered, flags=re.UNICODE)
    slug = re.sub(r"-{2,}", "-", slug).strip("-_")
    if not slug or slug.startswith("."):
        slug = f"prompt-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    return slug


def resolve_inside(base_dir: Path, *parts: str) -> Path:
    """Resolve child path and enforce strict containment inside base_dir."""
    root = base_dir.resolve()
    target = root.joinpath(*parts).resolve()
    if target == root or not target.is_relative_to(root):
        raise VaultError("非法路径：越界访问被拒绝")
    return target


def unique_prompt_path(data_dir: Path, category: str, base_id: str) -> tuple[str, Path]:
    """Return a non-colliding (id, path) pair inside the target category directory."""
    candidate = base_id
    suffix = 2
    while True:
        path = resolve_inside(data_dir, category, f"{candidate}.md")
        if not path.exists():
            return candidate, path
        candidate = f"{base_id}-{suffix}"
        suffix += 1


def serialize_prompt(meta: dict[str, Any], content: str) -> str:
    """Serialize metadata (JSON-encoded values in YAML frontmatter) and body."""
    lines = ["---"]
    for key in FRONTMATTER_FIELDS:
        lines.append(f"{key}: {json.dumps(meta[key], ensure_ascii=False)}")
    lines.append("---")
    lines.append("")
    body = content.rstrip("\n")
    if body:
        lines.append(body)
        lines.append("")
    return "\n".join(lines)


def parse_prompt_file(path: Path) -> dict[str, Any]:
    """Parse a Markdown prompt file with JSON-valued YAML frontmatter."""
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise VaultError(f"读取文件失败: {path} ({exc})") from exc

    meta: dict[str, Any] = {}
    body = raw

    if raw.startswith("---\n"):
        end_idx = raw.find("\n---\n", 4)
        if end_idx != -1:
            fm_block = raw[4:end_idx]
            body = raw[end_idx + 5 :]
            if body.startswith("\n"):
                body = body[1:]
            for line in fm_block.splitlines():
                if not line.strip() or ":" not in line:
                    continue
                key, raw_val = line.split(":", 1)
                key = key.strip()
                raw_val = raw_val.strip()
                try:
                    meta[key] = json.loads(raw_val)
                except json.JSONDecodeError:
                    meta[key] = raw_val.strip("\"'")

    prompt_id = str(meta.get("id") or path.stem)
    category = str(meta.get("category") or path.parent.name)
    title = str(meta.get("title") or prompt_id)
    tags = meta.get("tags") if isinstance(meta.get("tags"), list) else []
    created_at = str(meta.get("created_at") or "")
    updated_at = str(meta.get("updated_at") or "")

    return {
        "id": prompt_id,
        "title": title,
        "category": category,
        "tags": [str(t) for t in tags],
        "created_at": created_at,
        "updated_at": updated_at,
        "content": body.rstrip("\n"),
        "path": str(path),
    }


def write_atomic(path: Path, text: str) -> None:
    """Atomically write UTF-8 text via a temporary file in the target directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=".md", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def cleanup_empty_category(data_dir: Path, category_dir: Path) -> None:
    """Remove category_dir if it exists, is inside data_dir, and is empty."""
    root = data_dir.resolve()
    resolved = category_dir.resolve()
    if resolved == root or not resolved.is_relative_to(root):
        return
    if resolved.is_dir() and not any(resolved.iterdir()):
        resolved.rmdir()


def make_preview(content: str, limit: int = 60) -> str:
    """Collapse whitespace into a single-line preview snippet."""
    collapsed = " ".join(content.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[:limit] + "…"


def _export_block_to_consts(match: re.Match[str]) -> str:
    """Convert trailing ES `export{a as b,...}` into inline `const b=a;` bindings."""
    bindings: list[str] = []
    for part in match.group(1).split(","):
        item = part.strip()
        if not item:
            continue
        if " as " in item:
            local_name, exported_name = (x.strip() for x in item.split(" as ", 1))
            if local_name and exported_name and local_name != exported_name:
                bindings.append(f"const {exported_name}={local_name};")
    return "\n" + "\n".join(bindings)


def build_app_html() -> str:
    """Assemble self-contained MCP App HTML with the vendored ext-apps SDK inlined."""
    html_path = UI_DIR / "app.html"
    sdk_path = UI_DIR / "ext-apps.bundle.mjs"
    html_template = html_path.read_text(encoding="utf-8")
    sdk_js = sdk_path.read_text(encoding="utf-8")

    sdk_js = re.sub(
        r"export\s*\{([^}]*)\}\s*;?\s*$",
        _export_block_to_consts,
        sdk_js,
    )
    if "const App=" not in sdk_js:
        raise VaultError("SDK bundle export transformation failed: App binding missing")

    sdk_js = re.sub(
        r"</script",
        lambda m: "<\\/" + m.group(0)[2:],
        sdk_js,
        flags=re.IGNORECASE,
    )

    placeholder = "/*__EXT_APPS_SDK__*/"
    if placeholder not in html_template:
        raise VaultError("app.html 缺少 SDK 注入占位符")
    return html_template.replace(placeholder, sdk_js, 1)


class PromptVault:
    """Categorized Markdown prompt store."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir.expanduser().resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _iter_category_dirs(self) -> list[Path]:
        if not self.data_dir.exists():
            return []
        return sorted(
            (
                p
                for p in self.data_dir.iterdir()
                if p.is_dir() and not p.name.startswith(".")
            ),
            key=lambda p: p.name,
        )

    def _iter_prompts(self, category: str | None = None) -> list[dict[str, Any]]:
        if category is not None:
            cat = validate_segment(category, "category")
            cat_dir = resolve_inside(self.data_dir, cat)
            if not cat_dir.is_dir():
                return []
            dirs = [cat_dir]
        else:
            dirs = self._iter_category_dirs()

        items: list[dict[str, Any]] = []
        for cat_dir in dirs:
            for md_file in sorted(cat_dir.glob("*.md"), key=lambda p: p.name):
                if md_file.name.startswith("."):
                    continue
                items.append(parse_prompt_file(md_file))
        return items

    def _find_prompt_path(self, prompt_id: str, category: str | None = None) -> Path:
        pid = validate_segment(prompt_id, "id")
        if category is not None:
            cat = validate_segment(category, "category")
            target = resolve_inside(self.data_dir, cat, f"{pid}.md")
            if not target.is_file():
                raise VaultError(f"在分类「{cat}」中未找到 ID 为「{pid}」的 Prompt")
            return target

        matches = [
            cat_dir / f"{pid}.md"
            for cat_dir in self._iter_category_dirs()
            if (cat_dir / f"{pid}.md").is_file()
        ]
        if not matches:
            raise VaultError(f"未找到 ID 为「{pid}」的 Prompt")
        if len(matches) > 1:
            cats = "、".join(m.parent.name for m in matches)
            raise VaultError(
                f"ID「{pid}」存在于多个分类中（{cats}），请指定 category 参数"
            )
        return matches[0]

    def save_prompt(
        self,
        title: str,
        content: str,
        category: str | None = None,
        tags: Any = None,
        prompt_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(title, str) or not title.strip():
            raise VaultError("title 不能为空")
        if not isinstance(content, str) or not content.strip():
            raise VaultError("content 不能为空")

        clean_title = title.strip()
        clean_cat = validate_segment(category or DEFAULT_CATEGORY, "category")
        clean_tags = normalize_tags(tags)

        if prompt_id is not None and str(prompt_id).strip():
            base_id = validate_segment(str(prompt_id), "id")
        else:
            base_id = slugify_title(clean_title)

        final_id, target_path = unique_prompt_path(self.data_dir, clean_cat, base_id)
        timestamp = now_iso()
        meta = {
            "id": final_id,
            "title": clean_title,
            "category": clean_cat,
            "tags": clean_tags,
            "created_at": timestamp,
            "updated_at": timestamp,
        }
        write_atomic(target_path, serialize_prompt(meta, content))
        return {**meta, "path": str(target_path)}

    def list_prompts(
        self, category: str | None = None, tag: str | None = None
    ) -> dict[str, Any]:
        items = self._iter_prompts(category=category)
        if tag is not None and tag.strip():
            target_tag = tag.strip().lower()
            items = [
                item
                for item in items
                if any(t.lower() == target_tag for t in item["tags"])
            ]

        grouped: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            entry = {
                "id": item["id"],
                "title": item["title"],
                "category": item["category"],
                "tags": item["tags"],
                "updated_at": item["updated_at"],
                "preview": make_preview(item["content"]),
            }
            grouped.setdefault(item["category"], []).append(entry)

        return {
            "total": len(items),
            "categories": [
                {"category": cat, "count": len(entries), "prompts": entries}
                for cat, entries in grouped.items()
            ],
        }

    def get_prompt(self, prompt_id: str, category: str | None = None) -> dict[str, Any]:
        path = self._find_prompt_path(prompt_id, category=category)
        return parse_prompt_file(path)

    def search_prompts(
        self, query: str, category: str | None = None
    ) -> dict[str, Any]:
        if not isinstance(query, str) or not query.strip():
            raise VaultError("query 不能为空")
        needle = query.strip().lower()
        items = self._iter_prompts(category=category)

        matches: list[dict[str, Any]] = []
        for item in items:
            haystack = "\n".join(
                [item["id"], item["title"], item["category"], *item["tags"], item["content"]]
            ).lower()
            if needle in haystack:
                matches.append(
                    {
                        "id": item["id"],
                        "title": item["title"],
                        "category": item["category"],
                        "tags": item["tags"],
                        "updated_at": item["updated_at"],
                        "preview": make_preview(item["content"], limit=80),
                    }
                )

        return {"query": query.strip(), "total": len(matches), "matches": matches}

    def update_prompt(
        self,
        prompt_id: str,
        category: str | None = None,
        new_title: str | None = None,
        new_content: str | None = None,
        new_category: str | None = None,
        new_tags: Any = None,
    ) -> dict[str, Any]:
        old_path = self._find_prompt_path(prompt_id, category=category)
        existing = parse_prompt_file(old_path)

        updated_title = existing["title"]
        if new_title is not None:
            if not isinstance(new_title, str) or not new_title.strip():
                raise VaultError("new_title 不能为空")
            updated_title = new_title.strip()

        updated_content = existing["content"]
        if new_content is not None:
            if not isinstance(new_content, str) or not new_content.strip():
                raise VaultError("new_content 不能为空")
            updated_content = new_content

        updated_tags = (
            existing["tags"] if new_tags is None else normalize_tags(new_tags)
        )

        old_category = old_path.parent.name
        updated_category = (
            validate_segment(new_category, "new_category")
            if new_category is not None
            else old_category
        )

        updated_id = existing["id"]
        if updated_category != old_category:
            updated_id, target_path = unique_prompt_path(
                self.data_dir, updated_category, updated_id
            )
        else:
            target_path = old_path

        meta = {
            "id": updated_id,
            "title": updated_title,
            "category": updated_category,
            "tags": updated_tags,
            "created_at": existing["created_at"] or now_iso(),
            "updated_at": now_iso(),
        }
        write_atomic(target_path, serialize_prompt(meta, updated_content))

        if target_path != old_path and old_path.exists():
            old_path.unlink()
            cleanup_empty_category(self.data_dir, old_path.parent)

        return {**meta, "path": str(target_path)}

    def delete_prompt(
        self, prompt_id: str, category: str | None = None
    ) -> dict[str, Any]:
        target = self._find_prompt_path(prompt_id, category=category)
        cat_dir = target.parent
        deleted_cat = cat_dir.name
        deleted_id = target.stem
        target.unlink()
        cleanup_empty_category(self.data_dir, cat_dir)
        return {
            "deleted": True,
            "id": deleted_id,
            "category": deleted_cat,
            "path": str(target),
        }

    def list_categories(self) -> dict[str, Any]:
        categories: list[dict[str, Any]] = []
        total_prompts = 0
        for cat_dir in self._iter_category_dirs():
            count = sum(
                1 for p in cat_dir.glob("*.md") if not p.name.startswith(".")
            )
            if count > 0:
                categories.append({"name": cat_dir.name, "count": count})
                total_prompts += count
        return {
            "data_dir": str(self.data_dir),
            "total_prompts": total_prompts,
            "categories": categories,
        }

    def snapshot(
        self, initial_category: str = "", initial_query: str = ""
    ) -> dict[str, Any]:
        """Return full vault snapshot for the MCP App UI."""
        cats_info = self.list_categories()
        prompts = self._iter_prompts()
        prompts.sort(key=lambda item: item.get("updated_at") or "", reverse=True)
        return {
            "dataDir": str(self.data_dir),
            "initialCategory": initial_category.strip(),
            "initialQuery": initial_query.strip(),
            "categories": cats_info["categories"],
            "prompts": prompts,
        }


TOOLS: list[dict[str, Any]] = [
    {
        "name": "open_prompt_vault",
        "title": "Prompt Vault",
        "description": "打开 Prompt Vault 交互式剪贴板面板，按分类浏览、检索、填充变量并选用 Prompt。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "description": "可选，初始定位分类"},
                "query": {"type": "string", "description": "可选，初始搜索关键词"},
            },
        },
        "_meta": {
            "ui": {
                "resourceUri": APP_URI,
                "visibility": ["model", "app"],
            },
            "com.google.antigravity/ui": {
                "entrypoints": [
                    {"type": "aux_pane", "title": "Prompt Vault"},
                    {"type": "global", "title": "Prompt Vault"},
                ]
            },
        },
    },
    {
        "name": "app_get_vault_state",
        "title": "Get Prompt Vault State",
        "description": "App-only snapshot refresh for Prompt Vault UI.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
        "_meta": {
            "ui": {
                "visibility": ["app"],
            }
        },
    },
    {
        "name": "save_prompt",
        "description": "收藏一条新的 Prompt 到指定分类（本地 Markdown 存储）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Prompt 标题"},
                "content": {"type": "string", "description": "Prompt 完整正文"},
                "category": {
                    "type": "string",
                    "description": "分类名称（默认「默认」）",
                },
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "可选标签列表",
                },
                "id": {
                    "type": "string",
                    "description": "可选自定义 ID（不填则自动根据标题生成）",
                },
            },
            "required": ["title", "content"],
        },
    },
    {
        "name": "list_prompts",
        "description": "按分类列出已收藏的 Prompt，可按分类或标签过滤。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "description": "可选，只看指定分类"},
                "tag": {"type": "string", "description": "可选，按标签筛选"},
            },
        },
    },
    {
        "name": "get_prompt",
        "description": "根据 ID（及可选分类）读取完整 Prompt 内容与元数据。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Prompt ID"},
                "category": {
                    "type": "string",
                    "description": "可选，同名 ID 在多分类存在时用于消歧",
                },
            },
            "required": ["id"],
        },
    },
    {
        "name": "search_prompts",
        "description": "按关键词搜索 Prompt 的标题、正文、分类和标签。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"},
                "category": {"type": "string", "description": "可选，限定分类范围"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "update_prompt",
        "description": "更新已收藏 Prompt 的标题、正文、标签或移动到新分类。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Prompt ID"},
                "category": {"type": "string", "description": "可选，当前所在分类"},
                "new_title": {"type": "string", "description": "可选，新标题"},
                "new_content": {"type": "string", "description": "可选，新正文"},
                "new_category": {
                    "type": "string",
                    "description": "可选，移动到目标分类",
                },
                "new_tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "可选，替换标签列表",
                },
            },
            "required": ["id"],
        },
    },
    {
        "name": "delete_prompt",
        "description": "删除指定的 Prompt 文件，并在分类为空时清理空目录。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Prompt ID"},
                "category": {
                    "type": "string",
                    "description": "可选，同名 ID 在多分类存在时用于消歧",
                },
            },
            "required": ["id"],
        },
    },
    {
        "name": "list_categories",
        "description": "列出所有 Prompt 分类、每个分类的数量及总收藏数。",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


def dispatch_tool(vault: PromptVault, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Execute one MCP tool call and return a serializable dict result."""
    if name == "open_prompt_vault":
        snap = vault.snapshot(
            initial_category=str(args.get("category") or ""),
            initial_query=str(args.get("query") or ""),
        )
        return {
            "_envelope": True,
            "text": f"已打开 Prompt Vault 剪贴板（{len(snap['categories'])} 个分类，共 {len(snap['prompts'])} 条 Prompt）。",
            "structuredContent": snap,
        }
    if name == "app_get_vault_state":
        snap = vault.snapshot()
        return {
            "_envelope": True,
            "text": f"共 {len(snap['categories'])} 个分类，{len(snap['prompts'])} 条 Prompt。",
            "structuredContent": snap,
        }
    if name == "save_prompt":
        return vault.save_prompt(
            title=args.get("title", ""),
            content=args.get("content", ""),
            category=args.get("category"),
            tags=args.get("tags"),
            prompt_id=args.get("id"),
        )
    if name == "list_prompts":
        return vault.list_prompts(
            category=args.get("category"),
            tag=args.get("tag"),
        )
    if name == "get_prompt":
        return vault.get_prompt(
            prompt_id=args.get("id", ""),
            category=args.get("category"),
        )
    if name == "search_prompts":
        return vault.search_prompts(
            query=args.get("query", ""),
            category=args.get("category"),
        )
    if name == "update_prompt":
        return vault.update_prompt(
            prompt_id=args.get("id", ""),
            category=args.get("category"),
            new_title=args.get("new_title"),
            new_content=args.get("new_content"),
            new_category=args.get("new_category"),
            new_tags=args.get("new_tags"),
        )
    if name == "delete_prompt":
        return vault.delete_prompt(
            prompt_id=args.get("id", ""),
            category=args.get("category"),
        )
    if name == "list_categories":
        return vault.list_categories()
    raise VaultError(f"未知工具: {name}")


def send_json(payload: dict[str, Any]) -> None:
    """Write a single JSON-RPC line to stdout and flush immediately."""
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle_message(vault: PromptVault, msg: dict[str, Any]) -> None:
    """Process one JSON-RPC 2.0 request or notification."""
    if "id" not in msg:
        return

    req_id = msg["id"]
    method = msg.get("method")
    params = msg.get("params") or {}

    if method == "initialize":
        proto = params.get("protocolVersion") or DEFAULT_PROTOCOL_VERSION
        send_json(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": proto,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                },
            }
        )
        return

    if method == "ping":
        send_json({"jsonrpc": "2.0", "id": req_id, "result": {}})
        return

    if method == "tools/list":
        send_json({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        return

    if method == "resources/list":
        send_json(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "resources": [
                        {
                            "uri": APP_URI,
                            "name": "Prompt Vault",
                            "description": "Prompt Vault 交互式剪贴板界面",
                            "mimeType": APP_MIME,
                            "_meta": {"ui": {"prefersBorder": False}},
                        }
                    ]
                },
            }
        )
        return

    if method == "resources/read":
        uri = params.get("uri")
        if uri not in {APP_URI, LEGACY_APP_URI}:
            send_json(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32002, "message": f"Resource not found: {uri}"},
                }
            )
            return
        try:
            html_text = build_app_html()
        except Exception as exc:
            send_json(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {
                        "code": -32603,
                        "message": f"Failed to read UI resource: {exc}",
                    },
                }
            )
            return
        send_json(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": APP_MIME,
                            "text": html_text,
                            "_meta": {"ui": {"prefersBorder": False}},
                        }
                    ]
                },
            }
        )
        return

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            arguments = {}
        try:
            data = dispatch_tool(vault, tool_name, arguments)
            if isinstance(data, dict) and data.get("_envelope"):
                result = {
                    "content": [{"type": "text", "text": data["text"]}],
                    "structuredContent": data["structuredContent"],
                    "isError": False,
                }
            else:
                result = {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(data, ensure_ascii=False, indent=2),
                        }
                    ],
                    "structuredContent": data,
                    "isError": False,
                }
        except VaultError as exc:
            result = {
                "content": [{"type": "text", "text": str(exc)}],
                "isError": True,
            }
        except Exception as exc:
            print(f"[prompt-vault] unexpected error: {exc}", file=sys.stderr, flush=True)
            result = {
                "content": [{"type": "text", "text": f"内部错误: {exc}"}],
                "isError": True,
            }
        send_json({"jsonrpc": "2.0", "id": req_id, "result": result})
        return

    send_json(
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    )


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prompt Vault MCP server")
    parser.add_argument(
        "--data-dir",
        default="~/.gemini/prompt-vault",
        help="Directory for categorized Markdown prompt storage",
    )
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args(sys.argv[1:])
    raw_dir = (args.data_dir or "").strip() or "~/.gemini/prompt-vault"
    vault = PromptVault(Path(raw_dir))

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            send_json(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
            )
            continue

        if isinstance(msg, dict):
            handle_message(vault, msg)


if __name__ == "__main__":
    main()
