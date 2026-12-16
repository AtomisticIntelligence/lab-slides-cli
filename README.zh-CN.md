**[English](./README.md)** | **简体中文**

# Lab Slides CLI (`slides-cli`) 与全局 Agent Skill

轻量纯客户端命令行工具（`slides-cli`）与跨工作区 AI Agent Skill（`lab-slides-publish`），用于将自包含 HTML 演示页、实验总结与视频一键发布到 [`https://slides.atomistics.ai`](https://slides.atomistics.ai)。

---

## 1. 一行安装（CLI + 全局 Agent Skill）

需要本机已安装 Python `>= 3.11` 与 [`uv`](https://docs.astral.sh/uv/)（或 `pipx`）：

```bash
curl -fsSL https://raw.githubusercontent.com/AtomisticIntelligence/lab-slides-cli/main/install.sh | bash
```

或从本地克隆安装：

```bash
git clone https://github.com/AtomisticIntelligence/lab-slides-cli.git /tmp/lab-slides-cli
/tmp/lab-slides-cli/install.sh
rm -rf /tmp/lab-slides-cli
```

安装完成后会同步配置好：
- 全局命令行工具 **`slides-cli`**（纯 HTTP 客户端，仅依赖 `beautifulsoup4`、`httpx`、`rich`、`typer`）
- 全局 AI Agent Skill **`lab-slides-publish`**（自动安装至 `~/.gemini/config/skills/`、`~/.claude/skills/`、`~/.agents/skills/`）

---

## 2. 邮箱验证码登录（免记永久 Token）

无需手动复制或保管永久密钥，使用课题组登记邮箱即可完成短期签名会话登录（定期自动过期重验，毕业改为 `alumni` 后立即失效）：

```bash
# 方式 A：Tailscale 风格浏览器弹窗/链接授权（推荐）
slides-cli login

# 方式 B：纯终端邮箱验证码输入（适合 SSH / 无桌面服务器）
slides-cli login --otp

# 查看当前登录身份与过期时间 / 退出登录
slides-cli whoami
slides-cli logout
```

---

## 3. 三档可见性与常用命令

| 档位 | 访问权限 | 使用方式 |
|---|---|---|
| **`private`** | 本人 + PI（导师）+ 可选指定的合作者（`--share`），可加 `--no-pi` 设为仅自己 | `slides-cli publish ./slide.html --visibility private [--share alice,bob]` |
| **`team`** | 全部在组成员（`slides.atomistics.ai/team/`） | 向 `AtomisticIntelligence/lab-slides` 提 PR（含视频先跑 `--scope team`） |
| **`public`** | 全网免登录展示（`slides.atomistics.ai/`） | 在 `lab-slides` 标 `"visibility": "public"` 并经审批合 PR |

### 常用命令

```bash
# 单页增量发布到 /me/<owner>/（默认原画质直传 OSS，自动拆分视频与大图/大 base64）
slides-cli publish ./analysis.html --visibility private --share alice,bob

# 管理已发布的私密页
slides-cli private-list
slides-cli private-share pages/2026-12-16-analysis.html --share "alice,carol"
slides-cli private-delete pages/2026-12-16-analysis.html

# 提交 team/public PR 前无损预处理 HTML 中的本地媒体或内嵌大 base64 媒体
slides-cli prepare path/to/report.html --scope team
```

> **说明**：视频和大图默认**无损原文件直传**（不压缩、不降分辨率）。仅当原始编码（如 `.mov`/HEVC）在浏览器无法播放时，再显式加 `--transcode`。

---

## 4. 跨目录 / 跨电脑直接让 Agent 上传

装完后，在**任何项目目录、任何新开对话**中，直接跟 Agent 说一句：

> 「把这个 HTML 对齐实验室模板上传到 lab slides，private（可选：分享给 alice 和 bob / 设为 team / 设为 public）」

Agent 会自动触发全局 `lab-slides-publish` Skill，按实验室黑白灰纸面 + `#816cff` Logo 紫、`中 | EN` 双语（`ail-lang`）与自包含 CSP 规范完成排版并发布上线。

---

## 开源协议

基于 [MIT License](./LICENSE) 开源。
