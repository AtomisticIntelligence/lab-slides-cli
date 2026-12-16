---
name: lab-slides-publish
description: >-
  Align HTML slides/reports to the Atomistic Intelligence Lab (`slides.atomistics.ai`) monochrome paper + logo-purple (`#816cff`) bilingual template and publish them cross-device as `private` (owner + PI + optional collaborators at `/me/`), `team` (lab portal PR), or `public` showcase. Use whenever the user asks in any directory or session to upload/host/publish/restyle an HTML slide or report to lab slides or `slides.atomistics.ai`.
---

# Lab Slides Publish & Styling Workflow

Use this skill to transform or restyle any HTML document, experiment summary, or presentation into a compliant `slides.atomistics.ai` page and publish it cleanly under the requested visibility scope (`private`, `team`, or `public`).

---

## Step 1: Resolve Intent, Visibility & Collaborators

Map the user's request cleanly before touching files:

| User intent | Visibility | Destination & Delivery |
| :--- | :--- | :--- |
| **"private"**, **"仅自己"**, **"1-on-1 / 发给导师"**, or **"只分享给某几个合作者"** | `private` | Incremental publish via `slides-cli publish` to `/me/<owner>/...` (immediately live on `/me/`). Accessible to **owner + PI + `--share` collaborators**. Pass `--no-pi` only if the user explicitly asks to hide from the PI too. |
| **"team"**, **"组内"**, **"全组可见"**, **"周报"** | `team` | PR into `AtomisticIntelligence/lab-slides` under `members/<slug>/...` with `"visibility": "team"`. |
| **"public"**, **"公开"**, **"对外展示"** | `public` | PR into `AtomisticIntelligence/lab-slides` under `members/<slug>/...` with `"visibility": "public"`. Never set `public` unless explicitly requested. |

- If the user says `upload to lab slides` without specifying visibility, **ask** or check context: if it looks like personal notes / CV review / early collaborator draft, recommend `private`; if weekly group report, recommend `team`.

---

## Step 2: Check `slides-cli` Login Session

Run:

```bash
slides-cli whoami
```

- For `private` publishing (and media upload): `slides-cli` uses a **periodic Email-OTP signed session** (automatically expires periodically and revokes immediately when a member becomes `alumni` — **no static per-user API tokens needed**).
- If `slides-cli` is missing: install once on this machine from `AtomisticIntelligence/lab-slides-cli`:
  ```bash
  curl -fsSL https://raw.githubusercontent.com/AtomisticIntelligence/lab-slides-cli/main/install.sh | bash
  ```
- If `slides-cli whoami` reports unauthenticated or expired (`401`):
  - Do **not** guess credentials or ask the user for static tokens. Have the user sign in via Email OTP:
    - **Browser popup / link (recommended when a browser is nearby)**:
      ```bash
      slides-cli login
      ```
    - **Pure terminal Email OTP (great over SSH or headless machines)**:
      ```bash
      slides-cli login --otp
      ```

---

## Step 3: Align HTML to Lab Design Rules & Template

Read [references/design-rules.md](./references/design-rules.md) and, when building from notes or heavily restyling a raw page, start from or merge into [references/template-skeleton.html](./references/template-skeleton.html).

Mandatory checks before publishing:
1. **Strict Color Discipline**: Neutral white/gray/near-black paper (`#ffffff` / `#f7f8fa` / `#111827` / `#374151` / `#6b7280`) + **exact Logo Purple `#816cff`** (and accessible shades `#6b54f2`, `#5b45e6`, `#f4f2ff`) ONLY. No extra decorative accent hues unless strictly required to encode scientific data (multi-curve plots, heatmaps, error diffs).
2. **Light paper by default**: No `@media (prefers-color-scheme: dark)` forced overrides; optional `data-theme="dark"` toggle supported via `localStorage['lab-portal-theme']`.
3. **Bilingual ZH / EN (`ail-lang`)**: Unless the user explicitly requests monolingual output, support real-time `中 | EN` switching via `.l-zh` / `.l-en` spans synced to `localStorage['ail-lang']`.
4. **Zero external dependencies**: No third-party CDNs, webfonts, or `<link rel="stylesheet">`. Keep equations in MathML/Unicode. Small images (`<= 300 KiB`) are automatically base64-inlined by `slides-cli`, and larger images/videos/PDFs are automatically uploaded to `/_media/<scope>/...` with CSP updated to v2 (`'self'` + `https://slides-media.atomistics.ai`).
5. **Metadata**: Ensure `<script id="report-meta" type="application/json">` and clean `<title>` exist so `/me/` and portal cards render rich title, date, tags, and summary.

---

## Step 4A: Publish `private` (Incremental, Live Immediately at `/me/`)

Do **NOT** clone `lab-slides` or open a GitHub PR for `private` pages. Run `slides-cli publish` on the aligned HTML file:

```bash
slides-cli publish /path/to/aligned-slide.html \
  --visibility private \
  --slug "<topic-slug>" \
  --date "YYYY-MM-DD" \
  --title "Title / 中文标题" \
  --tags "tag1,tag2" \
  --transcode \
  --json
```

- **Collaborator sharing**: append `--share "alice,bob"` (member slugs or emails).
- **Hide from PI (owner + explicit collaborators only)**: append `--no-pi`.
- **Update existing page in place** (preserves existing `--share` list unless `--share` is passed, and creates a new revision snapshot with full browser Diff): pass the same `--path "pages/YYYY-MM-DD-<topic-slug>.html"` (or same `--slug` + `--date`).
- Manage sharing or deletion anytime via the web UI at `https://slides.atomistics.ai/me/` or via:
  - `slides-cli private-list`
  - `slides-cli private-share <rel_path> --share "alice,carol"`
  - `slides-cli private-delete <rel_path>`

Report both the direct page URL (`https://slides.atomistics.ai/me/<owner>/...`) and the Private Hub URL (`https://slides.atomistics.ai/me/`).

---

## Step 4B: Publish `team` or `public` (via `lab-slides` PR)

1. Locate an existing clean checkout of `AtomisticIntelligence/lab-slides` or clone/update `~/.cache/lab-slides-repo`:
   ```bash
   REPO_DIR="$HOME/.cache/lab-slides-repo"
   if [ ! -d "$REPO_DIR/.git" ]; then
     git clone git@github.com:AtomisticIntelligence/lab-slides.git "$REPO_DIR"
   fi
   git -C "$REPO_DIR" fetch origin && git -C "$REPO_DIR" switch main && git -C "$REPO_DIR" pull --ff-only origin main
   ```
2. Check out a new feature branch (`git switch -c page/<slug>/YYYY-MM-DD-<topic>` or `report/<slug>/YYYY-MM-DD`).
3. Write the aligned HTML to `members/<slug>/pages/YYYY/YYYY-MM-DD-<topic>.html` (or `reports/YYYY/YYYY-MM-DD.html`), setting `"visibility": "team"` or `"public"` in `<script id="report-meta">`.
4. If the HTML references local videos or large images:
   ```bash
   slides-cli prepare "members/<slug>/pages/YYYY/YYYY-MM-DD-<topic>.html" --scope team --transcode
   ```
   (Use `--scope public` ONLY when `"visibility": "public"`.)
5. Validate, commit only `<slug>`'s own file(s), push the feature branch, and create the PR:
   ```bash
   cd "$REPO_DIR" && npm run check
   git add "members/<slug>/..."
   git commit -m "page(<slug>): YYYY-MM-DD <topic>"
   git push -u origin HEAD
   gh pr create --fill
   ```
6. Do **not** push directly to `main` or merge the PR yourself unless the user explicitly instructs you to merge it.
