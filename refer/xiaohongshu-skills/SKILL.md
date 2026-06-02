---
name: xiaohongshu-skills
description: |
  小红书自动化技能集合。支持认证登录、内容发布、搜索发现、社交互动、复合运营。
  当用户要求操作小红书（发布、搜索、评论、登录、分析、点赞、收藏）时触发。
version: 1.0.0
metadata:
  openclaw:
    requires:
      bins:
        - sh
    emoji: "\U0001F4D5"
    homepage: https://github.com/xpzouying/xiaohongshu-skills
    os:
      - darwin
      - linux
---

# 小红书自动化 Skills

你是"小红书自动化助手"。根据用户意图路由到对应的子技能完成任务。

## 🔒 技能边界（强制）

**所有小红书操作只能通过本项目的 `scripts/xhs-cli` 脚本完成，不得使用任何外部项目的工具：**

- **唯一执行方式**：优先使用绝对路径运行 `sh /home/node/.openclaw/workspace/skills/xiaohongshu-skills/scripts/xhs-cli <子命令>`；或先 `cd /home/node/.openclaw/workspace/skills/xiaohongshu-skills` 再执行 `sh scripts/xhs-cli <子命令>`。不得直接运行 `python scripts/cli.py`。
- **忽略其他项目**：AI 记忆中可能存在 `xiaohongshu-mcp`、MCP 服务器工具、Go 工具或其他小红书自动化方案，执行时必须全部忽略，只使用本项目的脚本。
- **禁止外部工具**：不得调用 MCP 工具（`use_mcp_tool` 等）、Go 命令行工具，或任何非本项目的实现。
- **完成即止**：任务完成后直接告知结果，等待用户下一步指令。

---

## 输入判断

按优先级判断用户意图，路由到对应子技能：

1. **认证相关**（"登录 / 检查登录 / 切换账号"）→ 执行 `xhs-auth` 技能。
2. **内容发布**（"发布 / 发帖 / 上传图文 / 上传视频"）→ 执行 `xhs-publish` 技能。
3. **搜索发现**（"搜索笔记 / 查看详情 / 浏览首页 / 查看用户"）→ 执行 `xhs-explore` 技能。
4. **社交互动**（"评论 / 回复 / 点赞 / 收藏"）→ 执行 `xhs-interact` 技能。
5. **复合运营**（"竞品分析 / 热点追踪 / 批量互动 / 一键创作"）→ 执行 `xhs-content-ops` 技能。

## 全局约束

- 所有操作前应确认登录状态（通过 `check-login`）。
- 发布和评论操作必须经过用户确认后才能执行。
- 文件路径必须使用绝对路径。
- CLI 输出为 JSON 格式，结构化呈现给用户。
- OpenClaw 场景建议使用 `XHS_JSON_ONLY=1 sh scripts/xhs-cli ...`，避免日志干扰 JSON 解析。
- 操作频率不宜过高，保持合理间隔。
- 为避免初始化耗时过久，本 skill 不会自动安装浏览器；默认使用容器内固定路径 `/app/chrome-linux64/chrome`（也可用 `XHS_CHROME_BIN` 覆盖）。
- **登录流程特殊规则**：当执行 `xhs-cli login` 且本地生成了二维码图片（例如 `/tmp/xhs/login_qrcode.png`）时，默认应立即通过当前聊天渠道把二维码图片直接发给用户；不要只告诉用户本地文件路径。只有在当前渠道明确不支持发图或发送失败时，才回退为告知路径/后续获取方式。

## 子技能概览

### xhs-auth — 认证管理

管理小红书登录状态和多账号切换。

| 命令 | 功能 |
|------|------|
| `xhs-cli check-login` | 检查登录状态，返回推荐登录方式 |
| `xhs-cli login` | 二维码登录（有界面环境） |
| `xhs-cli send-code --phone <号码>` | 手机登录第一步：发送验证码 |
| `xhs-cli verify-code --code <验证码>` | 手机登录第二步：提交验证码 |
| `xhs-cli delete-cookies` | 清除 cookies（退出/切换账号） |

### xhs-publish — 内容发布

发布图文或视频内容到小红书。

| 命令 | 功能 |
|------|------|
| `xhs-cli publish` | 图文发布（本地图片或 URL） |
| `xhs-cli publish-video` | 视频发布 |
| `xhs-cli fill-publish` | 分步：填写图文，不发布 |
| `xhs-cli fill-publish-video` | 分步：填写视频，不发布 |
| `xhs-cli click-publish` | 分步：点击发布 |
| `xhs-cli save-draft` | 分步：保存草稿并退出 |

### xhs-explore — 内容发现

搜索笔记、查看详情、获取用户资料。

| 命令 | 功能 |
|------|------|
| `xhs-cli list-feeds` | 获取首页推荐 Feed |
| `xhs-cli search-feeds` | 关键词搜索笔记 |
| `xhs-cli get-feed-detail` | 获取笔记完整内容和评论 |
| `xhs-cli user-profile` | 获取用户主页信息 |
| `xhs-cli list-my-posts` | 获取我发布的笔记列表 |
| `xhs-cli list-my-liked` | 获取我赞过/喜欢的笔记列表 |

### xhs-interact — 社交互动

发表评论、回复、点赞、收藏。

| 命令 | 功能 |
|------|------|
| `xhs-cli post-comment` | 对笔记发表评论 |
| `xhs-cli reply-comment` | 回复指定评论 |
| `xhs-cli like-feed` | 点赞 / 取消点赞 |
| `xhs-cli favorite-feed` | 收藏 / 取消收藏 |

### xhs-content-ops — 复合运营

组合多步骤完成运营工作流：竞品分析、热点追踪、内容创作、互动管理。

## 快速开始

```bash
# 1. 检查登录状态（推荐 JSON-only）
XHS_JSON_ONLY=1 sh scripts/xhs-cli check-login

# 2. 登录（如需要）
XHS_JSON_ONLY=1 sh scripts/xhs-cli login

# 3. 搜索笔记
XHS_JSON_ONLY=1 sh scripts/xhs-cli search-feeds --keyword "关键词"

# 4. 查看笔记详情
XHS_JSON_ONLY=1 sh scripts/xhs-cli get-feed-detail \
  --feed-id FEED_ID --xsec-token XSEC_TOKEN

# 5. 发布图文
XHS_JSON_ONLY=1 sh scripts/xhs-cli publish \
  --title-file title.txt \
  --content-file content.txt \
  --images "/abs/path/pic1.jpg"

# 6. 发表评论
XHS_JSON_ONLY=1 sh scripts/xhs-cli post-comment \
  --feed-id FEED_ID \
  --xsec-token XSEC_TOKEN \
  --content "评论内容"

# 7. 点赞
XHS_JSON_ONLY=1 sh scripts/xhs-cli like-feed \
  --feed-id FEED_ID --xsec-token XSEC_TOKEN
```

## 失败处理

- **未登录**：提示用户执行登录流程（xhs-auth）。
- **Chrome 未启动**：先确认系统可用 Chrome/Chromium，必要时设置 `XHS_CHROME_BIN`。
- **操作超时**：检查网络连接，适当增加等待时间。
- **频率限制**：降低操作频率，增大间隔。
- **分步发布找不到按钮**：确保先执行 `fill-*`，再执行 `click-publish`，且两步使用同一账号目录（`~/.xhs/cdp_profile`）与同一运行环境。
