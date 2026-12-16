# Lab Slides CLI & Agent Skill (`slides.atomistics.ai`)

Lightweight pure-client CLI (`slides-cli`) and portable global AI Agent Skill (`lab-slides-publish`) for publishing self-contained HTML slides, experiment results, and videos to [`https://slides.atomistics.ai`](https://slides.atomistics.ai).

---

## 1. 一键安装 / One-Time Install (CLI + 全局 Agent Skill)

需要本机已安装 `gh` / `git` 与 [`uv`](https://docs.astral.sh/uv/)（或 `pipx`）：

```bash
gh repo clone AtomisticIntelligence/lab-slides-cli /tmp/lab-slides-cli
/tmp/lab-slides-cli/install.sh
rm -rf /tmp/lab-slides-cli
```

安装完成后会同步就绪：
- 全局命令行工具 **`slides-cli`**
- 跨工作区、跨对话自动触发的全局 Skill **`lab-slides-publish`**（自动写入 `~/.gemini/config/skills/`、`~/.claude/skills/`、`~/.agents/skills/`）

---

## 2. 免 Token 登录 / Email-OTP Login (No Static Tokens)

不需要手动复制或保管任何永久密钥，直接用课题组登记邮箱（`@atomistics.ai` 或成员档案里的邮箱）完成短期签名会话登录（定期自动重验，毕业后自动失效）：

```bash
# 方式 A：像 Tailscale 一样弹出/打印网页授权链接（推荐）
slides-cli login

# 方式 B：直接在终端输入邮箱与 6 位验证码（适合 SSH / 无桌面服务器）
slides-cli login --otp

# 查看当前身份与过期时间 / 退出登录
slides-cli whoami
slides-cli logout
```

---

## 3. 常用命令与三档可见性 / Commands & Three-Tier Visibility

| 档位 / Tier | 访问权限 / Who Can Read | 命令 / Workflow |
|---|---|---|
| **`private`** | 本人 + PI + 可选指定的组内合作者（可加 `--no-pi` 设为纯个人） | `slides-cli publish ./slide.html --visibility private [--share alice,bob]` |
| **`team`** | 全部在组成员（`slides.atomistics.ai/`） | 向 `AtomisticIntelligence/lab-slides` 提 PR；若含视频先跑 `slides-cli prepare <html_path> --scope team --transcode` |
| **`public`** | 全网免登录展示（`slides.atomistics.ai/public/`） | 在 `lab-slides` 显式标 `"visibility": "public"` 并经审批合 PR（视频先跑 `--scope public`） |

管理个人私密页：

```bash
slides-cli private-list
slides-cli private-share pages/2026-12-16-study.html --share "alice,bob"
slides-cli private-delete pages/2026-12-16-study.html
```

---

## 4. 跨目录 / 跨电脑让 AI Agent 直接使用

装完后，在**任何项目目录、任何新开对话**中，直接把本地实验 HTML、Markdown 或图表交给你的 Agent 并说一句：

> 「把这个 HTML 对齐实验室模板上传到 lab slides，private（可选：分享给 alice 和 bob / 设为 team / 设为 public）」

Agent 会自动加载全局 **`lab-slides-publish`** Skill，统一排版为黑白灰纸面 + `#816cff` 双语模板，自动处理图片与视频，并调用 `slides-cli` 完成发布。
