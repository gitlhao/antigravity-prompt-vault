---
name: prompt-vault
description: >-
  本地 Prompt 收藏与分类剪贴板管理。当用户想要收藏、保存、查看、搜索、分类整理、修改、删除、打开剪贴板面板或选用 Prompt 到对话框时使用。
---

# Prompt Vault

提供本地分类存储与交互式剪贴板面板（`prompt_vault` MCP 服务，数据以 `<分类>/<id>.md` 保存在本地）：

- `open_prompt_vault`：打开 Prompt Vault 剪贴板侧边栏/全屏面板，支持浏览、检阅、变量填充并直接放入对话框或发送
- `save_prompt`：收藏新 Prompt
- `list_categories`：查看所有分类与数量
- `list_prompts`：按分类或标签列出 Prompt
- `get_prompt`：读取 Prompt 完整正文
- `search_prompts`：按关键词搜索
- `update_prompt`：修改内容、标签或移动分类
- `delete_prompt`：删除指定 Prompt

## 回复与操作准则

1. **打开剪贴板面板（`open_prompt_vault`）**：
   - 当用户说「打开 Prompt 剪贴板」「打开面板」「我想自己挑一个 Prompt」或希望直观浏览选用时，直接调用 `open_prompt_vault`（可附带 `category` 或 `query` 定位）。
2. **保持简洁**：不要输出冗长解释或把整段说明再重复一遍。
3. **收藏 Prompt（`save_prompt`）**：
   - 用户未指定分类时，根据内容自动归入简短的常用分类（如 `写作`、`编程`、`视频`、`翻译`、`分析`、`通用`）。
   - 保存后用 1–2 行确认：`标题`、`分类`、`id`（如有标签一并列出）。
4. **浏览列表（`list_categories` / `list_prompts`）**：
   - 按分类分组展示简洁列表或紧凑表格，包含 `id`、`标题`、标签和简短预览。
5. **调用 / 复用 Prompt（`get_prompt`）**：
   - 取出正文后，如果正文包含 `{{变量}}` 占位符且用户已提供对应信息，直接代换后使用或输出；若缺少关键变量，简要询问用户补充即可。
6. **删除（`delete_prompt`）**：
   - 明确删除单条时直接执行并反馈结果；若涉及批量删除多条，先向用户确认。
