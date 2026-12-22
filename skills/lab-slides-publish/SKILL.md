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
3. **Bilingual ZH / EN (`ail-lang`)**: Unless the user explicitly requests monolingual output, support real-time `中 | EN` switching via `.l-zh` / `.l-en` spans synced to `localStorage['ail-lang']` and `.atomistics.ai` `ail_lang` cookie (default `en`).
4. **Zero external dependencies, no Google Fonts, sandboxed `<iframe>` allowed**: Strip Google Fonts (`fonts.googleapis.com` / `fonts.gstatic.com`) and third-party CSS/JS CDNs. Use system fonts + MathML/Unicode equations. Live `https://` `<iframe>` embeds (e.g., interactive web demos or docs portals) **are allowed** as long as they use `sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox"` (never `allow-top-navigation`), `referrerpolicy="no-referrer"`, `loading="lazy"`, `frame-src https:` CSP (`slides-cli prepare`/`publish` sets this automatically), and a fallback "Open in new tab" link; only fall back to a static screenshot + link if the target site itself blocks framing (`X-Frame-Options: DENY` / `frame-ancestors`).
5. **Metadata**: Ensure `<script id="report-meta" type="application/json">` and clean `<title>` exist so `/me/` and portal cards render rich title, date, tags, and summary.

---

## Media, Video & Embedded Base64 Rules (Lossless by Default)

1. **NEVER compress, downscale, or re-encode videos or images by default**:
   - Do **not** run `ffmpeg` to downscale (e.g. 4K -> 1080p) or reduce bitrate, do **not** compress images, and do **not** pass `--transcode` by default.
   - `slides-cli` automatically splits and uploads original media via presigned PUT directly to Aliyun OSS (bypassing the 32 MB gateway body limit; verified with 300+ MB 4K MP4s, Range 206 streaming, and SHA-256 deduplication).
   - Only use `--transcode` if the raw video codec/container fails to play in browsers (e.g. `.mov` / HEVC / `yuv444p`) **and** the user explicitly agrees.
2. **How HTML media & already-inlined base64 (`data:`) are handled**:
   - `slides-cli publish` and `slides-cli prepare` (`v0.3.0+`) scan `<video>`, `<source>`, and `<img>` (`src` plus `<video poster>`) for **both** local file paths **and** already-inlined base64 `data:` URIs:
     - Small images (`<= 300 KiB`) stay inlined as base64.
     - **ALL videos** (regardless of size, whether local file or `data:video/...;base64,...`) and **all large images/posters (`> 300 KiB`)** are uploaded **losslessly** to `/_media/<scope>/<sha256>.<ext>` and rewritten in HTML along with the v2 CSP (`'self' https://slides-media.atomistics.ai data:`).
   - **Fallback for JS/CSS-embedded base64 (or older CLI)**: if base64 media is embedded inside inline `<script>` JS objects/strings, `<button data-*>`, or CSS `url(...)` (outside HTML `src`/`poster` attributes), extract the exact raw bytes losslessly to local `assets/` files (zero re-encoding/resizing), point HTML `<video>`/`<img>` tags at those local files, or upload via `slides-cli upload-media <file> --scope <scope>` and reference the returned `/_media/<scope>/<sha256>.<ext>` URL.
   - Remove duplicate `data:video/...;base64,...` copies when both a local file and a base64 fallback copy exist.

---

## Step 4A: Publish `private` (Incremental, Live Immediately at `/me/`)

Do **NOT** clone `lab-slides` or open a GitHub PR for `private` pages. Keep the original video/image quality untouched and run `slides-cli publish`:

```bash
slides-cli publish /path/to/aligned-slide.html \
  --visibility private \
  --slug "<topic-slug>" \
  --date "YYYY-MM-DD" \
  --title "Title / 中文标题" \
  --tags "tag1,tag2" \
  --json
```

- **Collaborator sharing**: append `--share "alice,bob"` (member slugs or emails).
- **Hide from PI (owner + explicit collaborators only)**: append `--no-pi`.
- **Update existing page in place** (preserves existing `--share` list unless `--share` is passed, and creates a new revision snapshot with full browser Diff): pass the same `--path "pages/YYYY-MM-DD-<topic-slug>.html"` (or same `--slug` + `--date`).
- **Private review -> Public core subset**: when the user asks to review a full deck (e.g. core + backup slides + speaker notes) in `private` first before publishing a `public` core-only version:
  1. Publish the complete deck first via `slides-cli publish --visibility private` (`/me/<owner>/...`).
  2. Later, when promoting to `public` (or from `team` -> `public`), generate the clean `public` HTML (stripping backup slides, speaker notes, Notes buttons/hotkeys, and internal metadata — sandboxed `https://` `<iframe>` demos with `referrerpolicy="no-referrer"` can be kept if the target site allows framing, alongside a fallback "Open in new tab" link), and run `slides-cli prepare <public.html> --scope public`. `slides-cli prepare` (`v0.3.2+`) automatically performs **lossless, zero-upload server-side OSS copy** for `/_media/team/...` and `/_media/me/<owner>/...` assets still referenced in the cleaned HTML (so stripped backup-slide assets are never copied), rewrites URLs to `/_media/public/<sha256>.<ext>`, and upgrades the CSP (**never** reference `/_media/team/...` or `/_media/me/<owner>/...` in a `public` page).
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
4. If the HTML references local videos/large images, has large/video base64 URIs, or promotes cross-scope `/_media/team/...` or `/_media/me/<owner>/...` links (copied server-side in OSS with zero re-upload):
   ```bash
   slides-cli prepare "members/<slug>/pages/YYYY/YYYY-MM-DD-<topic>.html" --scope team
   ```
   (Use `--scope public` ONLY when `"visibility": "public"`. Only media actually referenced in the cleaned HTML is copied. Never pass `--transcode` unless explicitly needed for unsupported video codecs and confirmed by the user.)
5. Validate, commit only `<slug>`'s own file(s), push the feature branch, and create the PR:
   ```bash
   cd "$REPO_DIR" && npm run check
   git add "members/<slug>/..."
   git commit -m "page(<slug>): YYYY-MM-DD <topic>"
   git push -u origin HEAD
   gh pr create --fill
   ```
6. Do **not** push directly to `main` or merge the PR yourself unless the user explicitly instructs you to merge it.
