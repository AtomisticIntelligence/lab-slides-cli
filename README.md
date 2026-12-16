**English** | **[简体中文](./README.zh-CN.md)**

# Lab Slides CLI (`slides-cli`) & Agent Skill

Lightweight pure-client CLI (`slides-cli`) and portable global AI Agent Skill (`lab-slides-publish`) for publishing self-contained HTML slides, experiment summaries, and videos to [`https://slides.atomistics.ai`](https://slides.atomistics.ai).

---

## 1. One-Line Install (CLI + Global Agent Skill)

Requires Python `>= 3.11` and [`uv`](https://docs.astral.sh/uv/) (or `pipx`):

```bash
curl -fsSL https://raw.githubusercontent.com/AtomisticIntelligence/lab-slides-cli/main/install.sh | bash
```

Or install from a local clone:

```bash
git clone https://github.com/AtomisticIntelligence/lab-slides-cli.git /tmp/lab-slides-cli
/tmp/lab-slides-cli/install.sh
rm -rf /tmp/lab-slides-cli
```

This installs two things:
- **`slides-cli`** — standalone client CLI (only depends on `beautifulsoup4`, `httpx`, `rich`, and `typer`)
- **`lab-slides-publish`** — portable global AI Agent Skill installed into `~/.gemini/config/skills/`, `~/.claude/skills/`, and `~/.agents/skills/`

---

## 2. Tokenless Email-OTP Login

Lab members never need to manage or store static API tokens. Sign in with your registered lab email (`@atomistics.ai` or member roster email) using a temporary signed session that expires periodically and revokes immediately upon `alumni` status:

```bash
# Option A: Tailscale-style browser authorization link (recommended)
slides-cli login

# Option B: Inline terminal Email OTP prompt (for SSH / headless machines)
slides-cli login --otp

# Check current session identity & expiry / sign out
slides-cli whoami
slides-cli logout
```

---

## 3. Three-Tier Visibility & Commands

| Tier | Who can access | Workflow / Command |
| :--- | :--- | :--- |
| **`private`** | Owner + PI + optional collaborators (`--share`), or owner-only (`--no-pi`) | `slides-cli publish ./slide.html --visibility private [--share alice,bob]` |
| **`team`** | All active lab members (`slides.atomistics.ai/team/`) | Open a PR in `AtomisticIntelligence/lab-slides` (prep media with `--scope team`) |
| **`public`** | Public web showcase (`slides.atomistics.ai/`) | Open a PR in `AtomisticIntelligence/lab-slides` with `"visibility": "public"` |

### Common CLI Commands

```bash
# Publish incrementally to /me/<owner>/ (keeps original video/image quality; auto-offloads large/video assets)
slides-cli publish ./analysis.html --visibility private --share alice,bob

# Manage existing private pages
slides-cli private-list
slides-cli private-share pages/2026-12-16-analysis.html --share "alice,carol"
slides-cli private-delete pages/2026-12-16-analysis.html

# Prepare local or base64-embedded videos/images cleanly before opening a team/public PR (lossless by default)
slides-cli prepare path/to/report.html --scope team
```

> **Note:** Original videos and large images are uploaded **losslessly** by default (no compression or downscaling). Only pass `--transcode` explicitly if an incompatible codec (e.g. `.mov`/HEVC) fails browser playback.

---

## 4. Cross-Workspace AI Agent Usage

Once installed, open a session in **any** project directory on your machine and ask your coding agent:

> "Align this HTML with the lab template and upload it to lab slides as `private` (optionally: share with `alice` and `bob` / publish as `team` or `public`)."

The global `lab-slides-publish` skill automatically enforces the lab's monochrome scientific-paper + exact logo-purple (`#816cff`) styling, `ZH | EN` bilingual toggle (`ail-lang`), self-contained CSP, and `slides-cli` publishing.

---

## License

Released under the [MIT License](./LICENSE).
