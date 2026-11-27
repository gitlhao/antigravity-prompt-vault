# Prompt Vault

简洁的本地 Prompt 收藏与剪贴板插件（Antigravity MCP App），基于纯 Markdown 文件按分类存储，内置列表内展开检阅与直接编辑的交互面板，零外部依赖。

## 换电脑一键安装

在新电脑上执行以下两行命令即可自动安装插件并恢复 `prompts/` 目录下备份的 Prompt：

```bash
git clone https://github.com/gitlhao/antigravity-prompt-vault.git ~/.gemini/config/plugins/prompt-vault
bash ~/.gemini/config/plugins/prompt-vault/install.sh
```

> 依赖环境：macOS / Linux，已安装 Python 3（3.10+）。插件会自动被 Antigravity 加载，无需重启即可使用。

## 更新与同步备份

- **拉取插件更新**：
  ```bash
  git -C ~/.gemini/config/plugins/prompt-vault pull
  ```
- **把新增或修改的 Prompt 同步到 GitHub 备份**：
  ```bash
  rm -rf ~/.gemini/config/plugins/prompt-vault/prompts/*
  cp -R ~/.gemini/antigravity/plugin_data/prompt-vault/. ~/.gemini/config/plugins/prompt-vault/prompts/
  git -C ~/.gemini/config/plugins/prompt-vault add -A
  git -C ~/.gemini/config/plugins/prompt-vault commit -m "Backup prompts"
  git -C ~/.gemini/config/plugins/prompt-vault push
  ```

## 剪贴板面板功能

可以通过右侧边栏 `+` 菜单中的 **Prompt Vault**、左侧导航栏 **Prompt Vault**，或在对话中说「打开 Prompt 剪贴板」唤起：

- **点击即展开**：列表内就地展开全文，可直接修改标题、分类、标签与正文，修改后按 `⌘S` 或点「保存」即可持久化。
- **分类筛选与实时搜索**：按分类胶囊筛选或搜索标题、正文与标签。
- **变量填充**：自动识别 `{{变量}}` 占位符，输入后实时填入。
- **三种选用方式**：
  - **放入对话框**：附着到当前输入框上下文，发送下一条消息时自动带上
  - **直接发送**：立刻把选中的 Prompt 作为消息发送
  - **复制**：复制到系统剪贴板

## 存储结构

数据保存在插件持久目录 `${PLUGIN_DATA}`（默认 `~/.gemini/antigravity/plugin_data/prompt-vault`）：

```text
<data_dir>/
├── 默认/
│   └── 专家会诊.md
└── 写作/
    └── 润色文章.md
```

每个 Prompt 都是独立的 Markdown 文件，顶部包含结构化 Frontmatter（`id`、`title`、`category`、`tags`、`created_at`、`updated_at`），正文即为 Prompt 内容。
