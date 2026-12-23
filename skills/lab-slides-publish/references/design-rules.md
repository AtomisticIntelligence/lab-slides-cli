# Atomistic Intelligence Lab · Design Rules (`slides.atomistics.ai`)

## 1. Strict Monochrome + Exact Logo Purple Palette (`#816cff`)

All slides, portals, and agent outputs follow the visual system of `atomistics.ai`:

```css
:root {
  --paper: #ffffff;          /* Default page canvas (crisp white paper) */
  --paper-deep: #f7f8fa;     /* Soft neutral card / section tint */
  --ink: #111827;            /* Primary headings & ink */
  --ink-soft: #374151;       /* Body prose */
  --muted: #6b7280;          /* Secondary captions, metadata, dates */
  --line: #e5e7eb;           /* Card & table borders */
  --accent: #816cff;         /* EXACT logo purple (top accent bar, orbital SVG) */
  --accent-btn: #6b54f2;     /* Primary button fill */
  --accent-ink: #5b45e6;     /* Accessible text/link shade on white */
  --accent-soft: #f4f2ff;    /* Soft purple badge & callout fill */
}

:root[data-theme="dark"] {
  --paper: #111318;
  --paper-deep: #1b1f2a;
  --ink: #f3f4f6;
  --ink-soft: #d1d5db;
  --muted: #9ca3af;
  --line: rgba(255, 255, 255, 0.10);
  --accent: #816cff;
  --accent-btn: #6b54f2;
  --accent-ink: #b9adff;
  --accent-soft: rgba(129, 108, 255, 0.16);
}
```

### Mandatory Discipline
1. **No extra decorative colors**: Never introduce extra blues, teals, oranges, rainbow borders, or neon glow shadows/gradients in UI chrome.
2. **Scientific data exception only**: Additional colors are allowed **only when strictly required to encode scientific data** (e.g., multi-series curves, error bars, heatmaps, element legends).
3. **Always light by default**: Never emit `@media (prefers-color-scheme: dark)` automatic dark overrides. Support manual `data-theme="dark"` via `localStorage['lab-portal-theme']`.

---

## 2. Bilingual Toggle (`ail-lang`)

```css
html[data-lang="en"] .l-zh,
html[data-lang="zh"] .l-en { display: none !important; }
```

- Wrap bilingual prose/headings in `<span class="l-zh">...</span><span class="l-en">...</span>`.
- Initialize `data-lang` from `?lang=` > `.atomistics.ai` `ail_lang` cookie > `localStorage.getItem("ail-lang")` > default `"en"`, and write both `localStorage['ail-lang']` and the `ail_lang` cookie on toggle so language choice persists across subdomains.

---

## 3. Self-Contained Security & Metadata

- **Zero external CDNs or Google Fonts (sandboxed `https://` `<iframe>` allowed)**: No external CSS, JS, Google Fonts, MathJax/KaTeX CDNs, or remote images. Use system sans (`-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Noto Sans CJK SC", sans-serif`) + `ui-monospace` and MathML/Unicode equations. Sandboxed `https://` `<iframe>` embeds are allowed for interactive web demos and YouTube players (`sandbox` excluding `allow-top-navigation*`, `referrerpolicy="no-referrer"` by default or `"strict-origin-when-cross-origin"` for YouTube embeds, `loading="lazy"`, `frame-src https:` CSP, plus an "Open in new tab" link; fall back to a static screenshot + link if the target site sets `X-Frame-Options` / `frame-ancestors`).
- **Lossless media separation & lazy loading**: Keep full original video/image quality (never downscale 4K video or compress images by default; never convert compact H.264 `.mp4` videos into `.gif`). Always use `preload="none"` + `playsinline` + `poster` on `<video>` (no HTML `autoplay` on off-screen slides) and `loading="lazy"` on off-screen `<img>` tags. `slides-cli prepare` / `slides-cli publish` automatically uploads original videos and large/base64-embedded media (`> 300 KiB`) via OSS presigned PUT to `/_media/<scope>/<sha256>.<ext>`, and server-side copies cross-scope `/_media/...` references with zero re-upload (`v0.3.2+`).
- **Public reader-only decks & YouTube facade**: Separate `...-public.html` decks must strip backup slides (and backup hints), speaker notes (and Notes drawer/button/`[N]`), `Core/Full` mode toggle (`[M]`), bottom shortcut hint bar, Fullscreen (`[F]`), Hide Bars (`[H]`), and top-right theme/style switcher (`[T]`). For large demo videos hosted on YouTube, render a click-to-play high-res `poster` facade (`loading="lazy"`) that injects `youtube-nocookie.com/embed/<id>?autoplay=1&rel=0` (`referrerpolicy="strict-origin-when-cross-origin"`) on click and removes the iframe when navigating away.
- **Metadata block in `<head>`**:
  ```html
  <script type="application/json" id="report-meta">
  {
    "schemaVersion": 1,
    "kind": "page",
    "visibility": "team",
    "title": "Descriptive Title / 中文标题",
    "date": "2026-12-16",
    "period": "2026-12-09 to 2026-12-16",
    "tags": ["MLIP", "Simulation"],
    "summary": "One concise sentence describing objective, quantitative result, and next step."
  }
  </script>
  ```
- **CSP Meta**:
  - Without `/_media/`: `default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:; media-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'`
  - With `/_media/` (`slides-cli prepare` / `slides-cli publish` updates this automatically): `default-src 'none'; img-src 'self' https://slides-media.atomistics.ai data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src 'self' data:; media-src 'self' https://slides-media.atomistics.ai data:; connect-src 'none'; base-uri 'none'; form-action 'none'`
  - With sandboxed `https://` `<iframe>` (`slides-cli prepare` adds `frame-src https:` automatically when an `https://` `<iframe>` is present): add `frame-src https:` to either CSP above (`default-src 'none'; ... frame-src https:; connect-src 'none'; base-uri 'none'; form-action 'none'`).
