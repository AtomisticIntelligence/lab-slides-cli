from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import tarfile
import tempfile
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, unquote

import httpx
import typer
from bs4 import BeautifulSoup
from rich.console import Console

SCOPE_ME_RE = re.compile(r"^me/([a-z0-9][a-z0-9-]{0,38})$")
ALLOWED_EXTS = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".webp": "image/webp",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".avif": "image/avif",
    ".svg": "image/svg+xml",
    ".pdf": "application/pdf",
}


def parse_media_scope(scope: str) -> tuple[str, str, str]:
    """Return (normalized_scope, relative_dir_posix, required_api_scope)."""
    clean = scope.strip("/")
    if clean == "team":
        return "team", "team", "media:team"
    if clean == "public":
        return "public", "public", "media:public"
    match = SCOPE_ME_RE.match(clean)
    if match:
        user = match.group(1)
        return f"me/{user}", f"me/{user}", f"media:me/{user}"
    raise typer.BadParameter(f"Invalid media scope '{scope}'. Expected: team | public | me/<user>.")

app = typer.Typer(
    help="Student & Agent CLI for uploading media/videos, preparing HTML slides, and deploying to slides.atomistics.ai."
)
config_app = typer.Typer(help="Manage slides-cli connection settings.")
app.add_typer(config_app, name="config")
console = Console(stderr=True)

VIDEO_EXTS = {".mp4", ".webm", ".mov"}
IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".avif": "image/avif",
    ".svg": "image/svg+xml",
}
MIME_TO_EXT = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
    "image/svg+xml": ".svg",
}
DATA_URI_RE = re.compile(
    r"^data:([a-z0-9.+-]+/[a-z0-9.+-]+)(?:;[a-z0-9.=+-]+)*;base64,(.+)$",
    re.I | re.S,
)
GATEWAY_MEDIA_URL_RE = re.compile(
    r"^/_media/(team|public|me/[a-z0-9][a-z0-9-]{0,38})/([0-9a-f]{64}\.(?:mp4|webm|mov|webp|png|jpe?g|gif|avif|svg|pdf))$"
)
MEDIA_V2_CSP = (
    "default-src 'none'; img-src 'self' https://slides-media.atomistics.ai data:; "
    "style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "font-src 'self' data:; media-src 'self' https://slides-media.atomistics.ai data:; "
    "connect-src 'none'; base-uri 'none'; form-action 'none'"
)
REPORT_IFRAME_CSP = (
    "default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "font-src data:; media-src data:; frame-src https:; "
    "connect-src 'none'; base-uri 'none'; form-action 'none'"
)
MEDIA_V2_IFRAME_CSP = (
    "default-src 'none'; img-src 'self' https://slides-media.atomistics.ai data:; "
    "style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "font-src 'self' data:; media-src 'self' https://slides-media.atomistics.ai data:; "
    "frame-src https:; connect-src 'none'; base-uri 'none'; form-action 'none'"
)
DEFAULT_IFRAME_SANDBOX = "allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox"


def default_config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "lab-slides" / "config.json"


def load_cli_config(config_path: Path | None = None) -> dict[str, str]:
    path = config_path or default_config_path()
    data: dict[str, str] = {}
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = {str(k): str(v) for k, v in raw.items() if v is not None}
        except (OSError, json.JSONDecodeError):
            pass
    if os.environ.get("SLIDES_GATEWAY_URL"):
        data["url"] = os.environ["SLIDES_GATEWAY_URL"].strip()
    if os.environ.get("SLIDES_TOKEN"):
        data["token"] = os.environ["SLIDES_TOKEN"].strip()
    if os.environ.get("SLIDES_SCOPE"):
        data["scope"] = os.environ["SLIDES_SCOPE"].strip()
    if os.environ.get("SLIDES_OWNER"):
        data["owner"] = os.environ["SLIDES_OWNER"].strip().lower()
    return data


def save_cli_config(data: dict[str, str], config_path: Path | None = None) -> Path:
    path = config_path or default_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def resolve_connection(url: str | None, token: str | None, scope: str | None = None) -> tuple[str, str, str]:
    cfg = load_cli_config()
    final_url = (url or cfg.get("url") or "https://slides.atomistics.ai").rstrip("/")
    final_token = (token or cfg.get("token") or "").strip()
    final_scope = (scope or cfg.get("scope") or "team").strip("/")
    if not final_token:
        raise typer.BadParameter(
            "Missing credentials. Run `slides-cli login` (browser) or `slides-cli login --otp` (terminal email code), "
            "or pass `--token` / set SLIDES_TOKEN."
        )
    return final_url, final_token, final_scope


def _raise_http_error(resp: httpx.Response, action: str) -> None:
    if resp.status_code == 401:
        raise RuntimeError(
            f"{action} failed (401): {resp.text}\n"
            "Session expired or unauthenticated. Run `slides-cli login` (browser) or `slides-cli login --otp` (terminal email code)."
        )
    raise RuntimeError(f"{action} failed ({resp.status_code}): {resp.text}")


def _can_open_browser() -> bool:
    if os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_CLIENT"):
        return False
    if os.name == "posix" and sys_platform_is_linux() and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    return True


def sys_platform_is_linux() -> bool:
    import sys

    return sys.platform.startswith("linux")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def maybe_transcode_video(src: Path, *, require_transcode: bool = False) -> tuple[Path, bool]:
    """Transcode video to mobile-safe H.264 + faststart MP4 if ffmpeg is present.

    Returns (path_to_upload, is_temp_file).
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        if require_transcode:
            raise RuntimeError("ffmpeg is not installed on PATH and --require-transcode was specified.")
        console.print(
            f"[yellow]Warning: ffmpeg not found; uploading original video {src.name} without H.264/faststart transcode.[/yellow]"
        )
        return src, False

    fd, tmp_name = tempfile.mkstemp(prefix="slides-transcode-", suffix=".mp4")
    os.close(fd)
    tmp_path = Path(tmp_name)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(src),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "medium",
        "-crf",
        "23",
        "-movflags",
        "+faststart",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        str(tmp_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        tmp_path.unlink(missing_ok=True)
        if require_transcode:
            raise RuntimeError(f"ffmpeg failed for {src.name}: {proc.stderr.strip()}")
        console.print(
            f"[yellow]Warning: ffmpeg transcode failed for {src.name}; uploading original file.[/yellow]"
        )
        return src, False
    return tmp_path, True


def upload_media_file(
    client: httpx.Client,
    *,
    base_url: str,
    token: str,
    scope: str,
    file_path: Path,
    transcode: bool = False,
    require_transcode: bool = False,
) -> dict[str, Any]:
    norm_scope, _, _ = parse_media_scope(scope)
    if not file_path.is_file():
        raise FileNotFoundError(f"File not found: {file_path}")

    ext = file_path.suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise ValueError(f"Unsupported extension '{ext}' for {file_path.name}")

    upload_src = file_path
    is_temp = False
    if transcode and ext in VIDEO_EXTS:
        upload_src, is_temp = maybe_transcode_video(file_path, require_transcode=require_transcode)
        ext = upload_src.suffix.lower()

    try:
        digest = sha256_file(upload_src)
        hashed_name = f"{digest}{ext}"
        headers = {"Authorization": f"Bearer {token}"}

        # Prefer presigned upload flow (supports presigned direct PUT for large videos >32MB)
        presign_resp = client.post(
            f"{base_url}/_api/media/{norm_scope}/presign",
            headers=headers,
            json={"filename": upload_src.name, "sha256": digest},
        )
        if presign_resp.status_code < 400:
            pdata = presign_resp.json()
            if pdata.get("deduplicated"):
                return {
                    "scope": norm_scope,
                    "sha256": digest,
                    "filename": hashed_name,
                    "bytes": pdata.get("bytes", upload_src.stat().st_size),
                    "mime": ALLOWED_EXTS[ext],
                    "url": pdata["url"],
                    "deduplicated": True,
                    "source": str(file_path),
                }
            if pdata.get("mode") == "presigned" and pdata.get("upload_url"):
                put_headers = dict(pdata.get("headers") or {})
                file_size = upload_src.stat().st_size
                put_headers["Content-Length"] = str(file_size)
                with upload_src.open("rb") as fh:
                    put_resp = httpx.put(
                        pdata["upload_url"],
                        content=fh,
                        headers=put_headers,
                        timeout=httpx.Timeout(connect=30.0, read=120.0, write=600.0, pool=30.0),
                    )
                if put_resp.status_code >= 400:
                    raise RuntimeError(f"Direct upload failed ({put_resp.status_code}): {put_resp.text}")
                return {
                    "scope": norm_scope,
                    "sha256": digest,
                    "filename": hashed_name,
                    "bytes": upload_src.stat().st_size,
                    "mime": ALLOWED_EXTS[ext],
                    "url": pdata["url"],
                    "deduplicated": False,
                    "source": str(file_path),
                }

        head_resp = client.head(f"{base_url}/_api/media/{norm_scope}/{hashed_name}", headers=headers)
        if head_resp.status_code == 200:
            return {
                "scope": norm_scope,
                "sha256": digest,
                "filename": hashed_name,
                "bytes": upload_src.stat().st_size,
                "mime": ALLOWED_EXTS[ext],
                "url": f"/_media/{norm_scope}/{hashed_name}",
                "deduplicated": True,
                "source": str(file_path),
            }

        with upload_src.open("rb") as fh:
            resp = client.post(
                f"{base_url}/_api/media/{norm_scope}",
                headers=headers,
                data={"expected_sha256": digest},
                files={"file": (hashed_name, fh, ALLOWED_EXTS[ext])},
            )
        if resp.status_code >= 400:
            _raise_http_error(resp, "Upload")
        payload = resp.json()
        payload["source"] = str(file_path)
        return payload
    finally:
        if is_temp:
            upload_src.unlink(missing_ok=True)


def copy_media_items(
    client: httpx.Client,
    *,
    base_url: str,
    token: str,
    target_scope: str,
    items: list[tuple[str, str]],
    batch_size: int = 100,
) -> list[dict[str, Any]]:
    norm_scope, _, _ = parse_media_scope(target_scope)
    if not items:
        return []
    unique_items: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for src_scope, filename in items:
        key = (src_scope, filename)
        if key not in seen:
            seen.add(key)
            unique_items.append(key)

    copied_results: list[dict[str, Any]] = []
    for idx in range(0, len(unique_items), batch_size):
        chunk = unique_items[idx : idx + batch_size]
        resp = client.post(
            f"{base_url}/_api/media/{norm_scope}/copy",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "items": [
                    {"source_scope": src_scope, "filename": filename}
                    for src_scope, filename in chunk
                ]
            },
        )
        if resp.status_code >= 400:
            _raise_http_error(resp, f"Media copy ({norm_scope})")
        data = resp.json()
        copied_results.extend(data.get("items", []))
    return copied_results


def _is_local_ref(ref: str | None) -> bool:
    if not ref:
        return False
    val = ref.strip()
    if not val or val.startswith(("#", "data:", "http://", "https://", "blob:", "//", "/_media/")):
        return False
    return True


def prepare_html_document(
    *,
    input_path: Path,
    output_path: Path,
    scope: str,
    base_url: str,
    token: str,
    embed_kb: int = 300,
    transcode: bool = False,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    norm_scope, _, _ = parse_media_scope(scope)
    raw_html = input_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(raw_html, "html.parser")
    base_dir = input_path.parent

    uploaded: list[dict[str, Any]] = []
    embedded: list[str] = []
    copied: list[dict[str, Any]] = []
    cross_scope_refs: list[tuple[Any, str, str, str]] = []
    cache: dict[Path, str] = {}
    data_cache: dict[tuple[str, str], str] = {}

    own_client = client is None
    http_client = client or httpx.Client(timeout=120.0)
    try:
        with tempfile.TemporaryDirectory(prefix="slides-embedded-") as embed_tmp:
            embed_dir = Path(embed_tmp)

            def resolve_asset(attr_val: str, *, force_upload: bool) -> str:
                rel_str = unquote(attr_val.split("?", 1)[0].split("#", 1)[0])
                asset_path = (base_dir / rel_str).resolve()
                if not asset_path.is_file():
                    raise FileNotFoundError(f"Referenced local asset not found: {attr_val} (resolved {asset_path})")
                if asset_path in cache:
                    return cache[asset_path]

                ext = asset_path.suffix.lower()
                size_bytes = asset_path.stat().st_size
                if not force_upload and ext in IMAGE_MIME and size_bytes <= embed_kb * 1024:
                    b64 = base64.b64encode(asset_path.read_bytes()).decode("ascii")
                    data_uri = f"data:{IMAGE_MIME[ext]};base64,{b64}"
                    cache[asset_path] = data_uri
                    embedded.append(str(asset_path))
                    return data_uri

                res = upload_media_file(
                    http_client,
                    base_url=base_url,
                    token=token,
                    scope=norm_scope,
                    file_path=asset_path,
                    transcode=transcode,
                )
                cache[asset_path] = res["url"]
                uploaded.append(res)
                return res["url"]

            def resolve_data_uri(attr_val: str, *, force_upload: bool) -> str:
                trimmed = attr_val.strip()
                match = DATA_URI_RE.match(trimmed)
                if not match:
                    return attr_val
                mime = match.group(1).lower()
                ext = MIME_TO_EXT.get(mime)
                if not ext:
                    return attr_val
                try:
                    raw = base64.b64decode(re.sub(r"\s+", "", match.group(2)), validate=True)
                except Exception:
                    return attr_val

                if not force_upload and ext in IMAGE_MIME and len(raw) <= embed_kb * 1024:
                    return attr_val

                digest = hashlib.sha256(raw).hexdigest()
                cache_key = (digest, ext)
                if cache_key in data_cache:
                    return data_cache[cache_key]

                tmp_file = embed_dir / f"embedded-{digest[:12]}{ext}"
                tmp_file.write_bytes(raw)
                res = upload_media_file(
                    http_client,
                    base_url=base_url,
                    token=token,
                    scope=norm_scope,
                    file_path=tmp_file,
                    transcode=transcode,
                )
                res["source"] = f"data:{mime};base64"
                data_cache[cache_key] = res["url"]
                uploaded.append(res)
                return res["url"]

            def record_cross_scope_ref(tag: Any, attr_name: str, attr_val: str | None) -> None:
                if not isinstance(attr_val, str):
                    return
                match = GATEWAY_MEDIA_URL_RE.match(attr_val.strip())
                if not match:
                    return
                src_scope, filename = match.group(1), match.group(2)
                if src_scope != norm_scope:
                    cross_scope_refs.append((tag, attr_name, src_scope, filename))

            for tag in soup.find_all(["video", "source", "img"]):
                src = tag.get("src")
                if _is_local_ref(src):
                    is_vid = tag.name in ("video", "source") or Path(src).suffix.lower() in VIDEO_EXTS
                    tag["src"] = resolve_asset(src, force_upload=is_vid)
                elif isinstance(src, str) and src.strip().lower().startswith("data:"):
                    is_vid = tag.name in ("video", "source") or src.strip().lower().startswith("data:video/")
                    tag["src"] = resolve_data_uri(src, force_upload=is_vid)
                else:
                    record_cross_scope_ref(tag, "src", src)

                poster = tag.get("poster") if tag.name == "video" else None
                if _is_local_ref(poster):
                    tag["poster"] = resolve_asset(poster, force_upload=False)
                elif isinstance(poster, str) and poster.strip().lower().startswith("data:"):
                    tag["poster"] = resolve_data_uri(poster, force_upload=False)
                elif poster is not None:
                    record_cross_scope_ref(tag, "poster", poster)

            for tag in soup.find_all("a"):
                record_cross_scope_ref(tag, "href", tag.get("href"))

            if cross_scope_refs:
                copied = copy_media_items(
                    http_client,
                    base_url=base_url,
                    token=token,
                    target_scope=norm_scope,
                    items=[(src_scope, filename) for _, _, src_scope, filename in cross_scope_refs],
                )
                url_map = {
                    (item["source_scope"], item["filename"]): item["url"]
                    for item in copied
                }
                for tag, attr_name, src_scope, filename in cross_scope_refs:
                    tag[attr_name] = url_map.get((src_scope, filename), f"/_media/{norm_scope}/{filename}")

            has_https_iframe = False
            for tag in soup.find_all("iframe"):
                src = str(tag.get("src") or "").strip()
                if not src.lower().startswith("https://"):
                    continue
                has_https_iframe = True
                raw_sandbox = tag.get("sandbox")
                if raw_sandbox is None:
                    tag["sandbox"] = DEFAULT_IFRAME_SANDBOX
                else:
                    tokens = raw_sandbox if isinstance(raw_sandbox, list) else str(raw_sandbox).split()
                    filtered = [t for t in tokens if not t.lower().startswith("allow-top-navigation")]
                    tag["sandbox"] = " ".join(filtered) if filtered else DEFAULT_IFRAME_SANDBOX
                if str(tag.get("referrerpolicy") or "").strip().lower() not in (
                    "no-referrer",
                    "strict-origin-when-cross-origin",
                ):
                    tag["referrerpolicy"] = "no-referrer"
                if not tag.get("loading"):
                    tag["loading"] = "lazy"

            # Ensure CSP matches media (/_media/) and/or sandboxed https:// iframe needs
            uses_media = bool(uploaded) or bool(copied) or "/_media/" in str(soup)
            if uploaded or copied or has_https_iframe:
                csp_meta = soup.find("meta", attrs={"http-equiv": re.compile(r"^Content-Security-Policy$", re.I)})
                if csp_meta is not None:
                    if uses_media and has_https_iframe:
                        csp_meta["content"] = MEDIA_V2_IFRAME_CSP
                    elif uploaded or copied:
                        csp_meta["content"] = MEDIA_V2_CSP
                    elif has_https_iframe:
                        csp_meta["content"] = REPORT_IFRAME_CSP

            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(str(soup), encoding="utf-8")
    finally:
        if own_client:
            http_client.close()

    return {
        "input": str(input_path),
        "output": str(output_path),
        "scope": norm_scope,
        "uploaded": uploaded,
        "embedded": embedded,
        "copied": copied,
    }


def deploy_directory(
    *,
    dist_dir: Path,
    target: str,
    base_url: str,
    token: str,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    if not dist_dir.is_dir():
        raise FileNotFoundError(f"Directory does not exist: {dist_dir}")

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for item in sorted(dist_dir.rglob("*")):
            if item.is_symlink():
                continue
            rel = item.relative_to(dist_dir).as_posix()
            if any(part.startswith(".") for part in Path(rel).parts):
                continue
            tf.add(item, arcname=rel, recursive=False)
    tar_bytes = buf.getvalue()

    own_client = client is None
    http_client = client or httpx.Client(timeout=180.0)
    try:
        clean_target = target.strip("/")
        resp = http_client.post(
            f"{base_url}/_api/sync/{clean_target}",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("release.tar.gz", tar_bytes, "application/gzip")},
        )
        if resp.status_code >= 400:
            _raise_http_error(resp, "Deploy")
        return resp.json()
    finally:
        if own_client:
            http_client.close()


def resolve_owner(owner: str | None) -> str:
    cfg = load_cli_config()
    val = (owner or cfg.get("owner") or "").strip().lower()
    if not val:
        raise typer.BadParameter(
            "Missing owner slug. Pass --owner <slug> or run `slides-cli config set --owner <slug>`."
        )
    return val


def _parse_csv_list(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    return [item.strip() for item in raw.split(",") if item.strip()]


def publish_private_html(
    *,
    input_path: Path,
    owner: str,
    base_url: str,
    token: str,
    rel_path: str | None = None,
    slug: str | None = None,
    title: str | None = None,
    summary: str | None = None,
    tags: list[str] | None = None,
    date: str | None = None,
    share: list[str] | None = None,
    allow_pi: bool | None = None,
    message: str | None = None,
    embed_kb: int = 300,
    transcode: bool = False,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    if not input_path.is_file():
        raise FileNotFoundError(f"HTML file does not exist: {input_path}")

    clean_owner = owner.strip().lower()
    if not rel_path:
        raw_slug = (slug or input_path.stem).lower()
        clean_slug = re.sub(r"[^a-z0-9-]+", "-", raw_slug).strip("-") or "slide"
        eff_date = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        rel_path = f"pages/{eff_date}-{clean_slug}.html"

    own_client = client is None
    http_client = client or httpx.Client(timeout=180.0)
    try:
        with tempfile.TemporaryDirectory(prefix="slides-pub-") as tmp_dir:
            prepared_path = Path(tmp_dir) / "prepared.html"
            prep_res = prepare_html_document(
                input_path=input_path,
                output_path=prepared_path,
                scope=f"me/{clean_owner}",
                base_url=base_url,
                token=token,
                embed_kb=embed_kb,
                transcode=transcode,
                client=http_client,
            )
            html_text = prepared_path.read_text(encoding="utf-8")

        payload: dict[str, Any] = {
            "path": rel_path.lstrip("/"),
            "html": html_text,
        }
        if title is not None:
            payload["title"] = title
        if summary is not None:
            payload["summary"] = summary
        if tags is not None:
            payload["tags"] = tags
        if date is not None:
            payload["date"] = date
        if share is not None:
            payload["share"] = share
        if allow_pi is not None:
            payload["allow_pi"] = allow_pi
        if message is not None:
            payload["message"] = message

        resp = http_client.post(
            f"{base_url}/_api/private/{quote(clean_owner, safe='')}/publish",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
        )
        if resp.status_code >= 400:
            _raise_http_error(resp, "Private publish")
        res = resp.json()
        res["prepared"] = {
            "uploaded": len(prep_res["uploaded"]),
            "embedded": len(prep_res["embedded"]),
            "copied": len(prep_res["copied"]),
        }
        res["fullUrl"] = f"{base_url.rstrip('/')}{res['url']}"
        res["hubUrl"] = f"{base_url.rstrip('/')}/me/"
        return res
    finally:
        if own_client:
            http_client.close()


def _save_login_session(
    base_url: str,
    data: dict[str, Any],
    *,
    auth_mode: str,
    config_path: Path | None = None,
) -> dict[str, Any]:
    cfg = load_cli_config(config_path)
    cfg["url"] = base_url.rstrip("/")
    cfg["token"] = str(data["token"]).strip()
    owner = str(data.get("owner") or "").strip().lower()
    if owner:
        cfg["owner"] = owner
    if data.get("email"):
        cfg["email"] = str(data["email"]).strip().lower()
    if data.get("expiresAt"):
        cfg["expires_at"] = str(data["expiresAt"])
    cfg["auth_mode"] = auth_mode
    saved_path = save_cli_config(cfg, config_path=config_path)
    return {
        "ok": True,
        "url": cfg["url"],
        "owner": cfg.get("owner") or "",
        "displayName": data.get("displayName") or owner,
        "email": cfg.get("email") or "",
        "isAdmin": bool(data.get("isAdmin")),
        "expiresAt": cfg.get("expires_at") or "",
        "configPath": str(saved_path),
    }


def login_via_otp(
    *,
    base_url: str,
    email: str,
    code: str,
    client: httpx.Client | None = None,
    config_path: Path | None = None,
) -> dict[str, Any]:
    clean_base = base_url.rstrip("/")
    own_client = client is None
    http_client = client or httpx.Client(timeout=30.0)
    try:
        resp = http_client.post(
            f"{clean_base}/auth/otp/verify",
            json={"email": email.strip().lower(), "code": code.strip(), "return_token": True},
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"OTP verification failed ({resp.status_code}): {resp.text}")
        data = resp.json()
        if not data.get("token"):
            raise RuntimeError("Gateway did not return a CLI session token; please upgrade the gateway bundle.")
        return _save_login_session(clean_base, data, auth_mode="otp", config_path=config_path)
    finally:
        if own_client:
            http_client.close()


def login_via_browser(
    *,
    base_url: str,
    device_name: str | None = None,
    open_browser: bool = True,
    timeout_s: int = 300,
    poll_interval_s: float = 2.0,
    client: httpx.Client | None = None,
    config_path: Path | None = None,
    on_url: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    clean_base = base_url.rstrip("/")
    dev = (device_name or socket.gethostname() or "slides-cli").strip()
    own_client = client is None
    http_client = client or httpx.Client(timeout=30.0)
    try:
        start_resp = http_client.post(
            f"{clean_base}/auth/cli/start",
            json={"device_name": dev},
        )
        if start_resp.status_code >= 400:
            raise RuntimeError(f"CLI login start failed ({start_resp.status_code}): {start_resp.text}")
        started = start_resp.json()
        code = str(started["code"])
        poll_secret = str(started["pollSecret"])
        verify_url = str(started.get("verifyUrl") or f"{clean_base}/auth/cli?code={code}")
        if clean_base.startswith("http://") and verify_url.startswith("https://"):
            # Local HTTP dev/test server: keep verify_url pointing at clean_base so users/browsers can open it locally
            verify_url = f"{clean_base}/auth/cli?code={code}"

        if on_url is not None:
            on_url(verify_url)
        else:
            console.print(f"[bold]Open this link to authenticate slides-cli:[/bold]\n  {verify_url}")

        if open_browser and _can_open_browser():
            try:
                webbrowser.open(verify_url)
            except Exception:
                pass

        deadline = time.monotonic() + max(5, timeout_s)
        poll_headers = {"X-CLI-Poll-Secret": poll_secret}
        while time.monotonic() < deadline:
            poll_resp = http_client.get(
                f"{clean_base}/auth/cli/poll",
                params={"code": code},
                headers=poll_headers,
            )
            if poll_resp.status_code == 410:
                raise RuntimeError("Login link expired or was already consumed. Please run `slides-cli login` again.")
            if poll_resp.status_code >= 400:
                raise RuntimeError(f"CLI login poll failed ({poll_resp.status_code}): {poll_resp.text}")
            pdata = poll_resp.json()
            if pdata.get("status") == "approved":
                return _save_login_session(clean_base, pdata, auth_mode="browser", config_path=config_path)
            if poll_interval_s > 0:
                time.sleep(poll_interval_s)

        raise RuntimeError(f"Timed out waiting for browser authorization after {timeout_s}s.")
    finally:
        if own_client:
            http_client.close()


@app.command("login")
def login_cmd(
    url: str | None = typer.Option(None, "--url", help="Gateway base URL (default https://slides.atomistics.ai)"),
    email: str | None = typer.Option(None, "--email", help="Lab member email (switches to terminal OTP mode)"),
    otp: bool = typer.Option(False, "--otp", help="Use inline terminal email OTP instead of browser approval link"),
    code: str | None = typer.Option(None, "--code", help="6-digit OTP code (non-interactive OTP mode)"),
    no_browser: bool = typer.Option(False, "--no-browser", help="Print approval link without opening a browser"),
    timeout: int = typer.Option(300, "--timeout", help="Seconds to wait for browser authorization"),
    as_json: bool = typer.Option(False, "--json", help="Print JSON summary"),
) -> None:
    """Authenticate slides-cli via browser login or terminal email verification code (no static tokens needed)."""
    cfg = load_cli_config()
    base_url = (url or cfg.get("url") or "https://slides.atomistics.ai").rstrip("/")

    if otp or email or code:
        eff_email = (email or cfg.get("email") or "").strip().lower()
        if not eff_email:
            eff_email = typer.prompt("Lab email (@atomistics.ai or registered email)").strip().lower()
        if not code:
            with httpx.Client(timeout=30.0) as client:
                req_resp = client.post(f"{base_url}/auth/otp/request", json={"email": eff_email})
                if req_resp.status_code >= 400:
                    raise RuntimeError(f"OTP request failed ({req_resp.status_code}): {req_resp.text}")
            console.print(f"[green]Verification code sent to {eff_email}. Check your inbox.[/green]")
            eff_code = typer.prompt("6-digit verification code").strip()
        else:
            eff_code = code.strip()
        res = login_via_otp(base_url=base_url, email=eff_email, code=eff_code)
    else:
        res = login_via_browser(
            base_url=base_url,
            open_browser=not no_browser,
            timeout_s=timeout,
        )

    if as_json:
        typer.echo(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        exp = res["expiresAt"][:10] if res.get("expiresAt") else "periodic"
        typer.echo(f"Logged in as {res['displayName']} (@{res['owner']}) · valid until {exp}")


@app.command("whoami")
def whoami_cmd(
    url: str | None = typer.Option(None, "--url", help="Override gateway URL"),
    token: str | None = typer.Option(None, "--token", help="Override API/session token"),
    as_json: bool = typer.Option(False, "--json", help="Print JSON summary"),
) -> None:
    """Verify current slides-cli login identity, active status, and session expiry."""
    cfg = load_cli_config()
    base_url, api_token, _ = resolve_connection(url, token)
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(f"{base_url}/auth/me", headers={"Authorization": f"Bearer {api_token}"})
    if resp.status_code >= 400:
        _raise_http_error(resp, "whoami")
    info = resp.json()
    info["url"] = base_url
    info["expiresAt"] = cfg.get("expires_at") or ""
    if as_json:
        typer.echo(json.dumps(info, indent=2, ensure_ascii=False))
    else:
        role = "PI / Admin" if info.get("isAdmin") else "Member"
        exp = info["expiresAt"][:10] if info["expiresAt"] else "(static/unspecified)"
        typer.echo(f"{info.get('displayName')} (@{info.get('slug')}) [{role}] · {info.get('email') or ''} · expires {exp}")


@app.command("logout")
def logout_cmd(
    url: str | None = typer.Option(None, "--url", help="Override gateway URL"),
    token: str | None = typer.Option(None, "--token", help="Override API/session token"),
    as_json: bool = typer.Option(False, "--json", help="Print JSON summary"),
) -> None:
    """Clear local slides-cli session and notify the gateway."""
    cfg = load_cli_config()
    base_url = (url or cfg.get("url") or "https://slides.atomistics.ai").rstrip("/")
    tok = (token or cfg.get("token") or "").strip()
    if tok:
        try:
            with httpx.Client(timeout=15.0) as client:
                client.post(f"{base_url}/auth/logout", headers={"Authorization": f"Bearer {tok}"})
        except Exception:
            pass
    for key in ("token", "email", "expires_at", "auth_mode"):
        cfg.pop(key, None)
    saved = save_cli_config(cfg)
    out = {"ok": True, "loggedOut": True, "configPath": str(saved)}
    if as_json:
        typer.echo(json.dumps(out, indent=2))
    else:
        typer.echo(f"Logged out cleanly ({saved}).")


@config_app.command("set")
def config_set(
    url: str | None = typer.Option(None, "--url", help="Gateway base URL (default https://slides.atomistics.ai)"),
    token: str | None = typer.Option(None, "--token", help="Bearer API token"),
    scope: str | None = typer.Option(None, "--scope", help="Default media scope: team | public | me/<user>"),
    owner: str | None = typer.Option(None, "--owner", help="Default member slug for private slides (e.g. bowen)"),
) -> None:
    """Save slides-cli defaults to ~/.config/lab-slides/config.json."""
    cfg = load_cli_config()
    if url is not None:
        cfg["url"] = url.rstrip("/")
    if token is not None:
        cfg["token"] = token.strip()
    if scope is not None:
        norm_scope, _, _ = parse_media_scope(scope)
        cfg["scope"] = norm_scope
    if owner is not None:
        cfg["owner"] = owner.strip().lower()
    saved = save_cli_config(cfg)
    console.print(f"[green]Saved config to {saved}[/green]")


@config_app.command("show")
def config_show() -> None:
    """Display active slides-cli configuration (token masked)."""
    cfg = load_cli_config()
    tok = cfg.get("token", "")
    masked = f"{tok[:8]}...{tok[-4:]}" if len(tok) > 12 else ("(set)" if tok else "(unset)")
    typer.echo(
        json.dumps(
            {
                "url": cfg.get("url", "https://slides.atomistics.ai"),
                "scope": cfg.get("scope", "team"),
                "owner": cfg.get("owner") or "(unset)",
                "email": cfg.get("email") or "(unset)",
                "expires_at": cfg.get("expires_at") or "(unset)",
                "token": masked,
            },
            indent=2,
        )
    )


@app.command("upload-media")
def upload_media_cmd(
    files: list[Path] = typer.Argument(..., help="Video or image file(s) to upload"),
    scope: str | None = typer.Option(None, "--scope", help="Target visibility scope: team | public | me/<user>"),
    url: str | None = typer.Option(None, "--url", help="Override gateway URL"),
    token: str | None = typer.Option(None, "--token", help="Override API token"),
    transcode: bool = typer.Option(False, "--transcode", help="Transcode videos to H.264/yuv420p/faststart via ffmpeg if available"),
    require_transcode: bool = typer.Option(False, "--require-transcode", help="Fail if ffmpeg is unavailable or transcode fails"),
    as_json: bool = typer.Option(False, "--json", help="Print machine-readable JSON"),
) -> None:
    """Upload large videos or images to content-addressed gateway storage."""
    base_url, api_token, default_scope = resolve_connection(url, token, scope)
    results = []
    with httpx.Client(timeout=180.0) as client:
        for file_path in files:
            res = upload_media_file(
                client,
                base_url=base_url,
                token=api_token,
                scope=default_scope,
                file_path=file_path,
                transcode=transcode or require_transcode,
                require_transcode=require_transcode,
            )
            results.append(res)

    if as_json:
        typer.echo(json.dumps(results, indent=2, ensure_ascii=False))
        return

    for r in results:
        status_note = "deduplicated" if r["deduplicated"] else "uploaded"
        typer.echo(f"{r['url']}  ({r['bytes']} bytes, {status_note})")
        if r["mime"].startswith("video/"):
            typer.echo(f'  HTML: <video controls playsinline preload="metadata" src="{r["url"]}"></video>')
        else:
            typer.echo(f'  HTML: <img src="{r["url"]}" alt="描述图片" loading="lazy">')


@app.command("prepare")
def prepare_cmd(
    input_html: Path = typer.Argument(..., help="Source HTML file with local video/image paths"),
    out: Path | None = typer.Option(None, "--out", help="Output HTML path (defaults to overwriting input)"),
    scope: str | None = typer.Option(None, "--scope", help="Target visibility scope: team | public | me/<user>"),
    embed_kb: int = typer.Option(300, "--embed-kb", help="Inline images <= N KiB as data URIs; upload larger ones"),
    transcode: bool = typer.Option(False, "--transcode", help="Transcode videos to H.264/faststart via ffmpeg if available"),
    url: str | None = typer.Option(None, "--url", help="Override gateway URL"),
    token: str | None = typer.Option(None, "--token", help="Override API token"),
    as_json: bool = typer.Option(False, "--json", help="Print JSON summary"),
) -> None:
    """Upload referenced local videos/large images and rewrite HTML links & CSP."""
    base_url, api_token, default_scope = resolve_connection(url, token, scope)
    output_path = out or input_html
    res = prepare_html_document(
        input_path=input_html,
        output_path=output_path,
        scope=default_scope,
        base_url=base_url,
        token=api_token,
        embed_kb=embed_kb,
        transcode=transcode,
    )
    if as_json:
        typer.echo(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        typer.echo(
            f"Prepared {res['output']} (scope={res['scope']}, "
            f"uploaded={len(res['uploaded'])}, embedded={len(res['embedded'])}, "
            f"copied={len(res['copied'])})"
        )


@app.command("deploy")
def deploy_cmd(
    dist_dir: Path = typer.Option(..., "--dir", help="Built dist/ directory to upload"),
    target: str = typer.Option("team", "--target", help="Target site: team | me/<user>"),
    url: str | None = typer.Option(None, "--url", help="Override gateway URL"),
    token: str | None = typer.Option(None, "--token", help="Override API token"),
    as_json: bool = typer.Option(False, "--json", help="Print JSON summary"),
) -> None:
    """Package and atomically deploy a built static dist/ directory to the gateway."""
    base_url, api_token, _ = resolve_connection(url, token)
    res = deploy_directory(dist_dir=dist_dir, target=target, base_url=base_url, token=api_token)
    if as_json:
        typer.echo(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        typer.echo(f"Deployed {res['target']} -> release {res['release']} ({res['files']} files)")


@app.command("publish")
def publish_cmd(
    input_html: Path = typer.Argument(..., help="HTML slide/report file to publish"),
    visibility: str = typer.Option("private", "--visibility", help="private | team | public"),
    owner: str | None = typer.Option(None, "--owner", help="Member slug owning the private workspace"),
    rel_path: str | None = typer.Option(None, "--path", help="Destination path inside /me/<owner>/ (e.g. pages/exp1.html)"),
    slug: str | None = typer.Option(None, "--slug", help="Page slug when --path is omitted"),
    title: str | None = typer.Option(None, "--title", help="Override display title"),
    summary: str | None = typer.Option(None, "--summary", help="Override summary"),
    tags: str | None = typer.Option(None, "--tags", help="Comma-separated tags"),
    date: str | None = typer.Option(None, "--date", help="Date YYYY-MM-DD"),
    share: str | None = typer.Option(None, "--share", help="Comma-separated collaborator slugs or emails"),
    no_pi: bool = typer.Option(False, "--no-pi", help="Hide even from PI/admin (owner + explicit --share only)"),
    message: str | None = typer.Option(None, "--message", help="Revision commit note"),
    embed_kb: int = typer.Option(300, "--embed-kb", help="Inline images <= N KiB as data URIs"),
    transcode: bool = typer.Option(False, "--transcode", help="Transcode videos via ffmpeg if available"),
    url: str | None = typer.Option(None, "--url", help="Override gateway URL"),
    token: str | None = typer.Option(None, "--token", help="Override API token"),
    as_json: bool = typer.Option(False, "--json", help="Print JSON summary"),
) -> None:
    """Publish a single HTML slide incrementally to private workspace (/me/<owner>/)."""
    vis = visibility.strip().lower()
    if vis in ("team", "public"):
        raise typer.BadParameter(
            f"`slides-cli publish` is for `private` incremental publishing. "
            f"For `{vis}`, place the HTML under members/<slug>/... in the lab-slides repository and open a PR."
        )
    if vis != "private":
        raise typer.BadParameter(f"Unsupported visibility `{visibility}`; expected private | team | public.")

    base_url, api_token, _ = resolve_connection(url, token)
    eff_owner = resolve_owner(owner)
    res = publish_private_html(
        input_path=input_html,
        owner=eff_owner,
        base_url=base_url,
        token=api_token,
        rel_path=rel_path,
        slug=slug,
        title=title,
        summary=summary,
        tags=_parse_csv_list(tags),
        date=date,
        share=_parse_csv_list(share),
        allow_pi=False if no_pi else None,
        message=message,
        embed_kb=embed_kb,
        transcode=transcode,
    )
    if as_json:
        typer.echo(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        typer.echo(f"Published: {res['fullUrl']}  (rev {res['release']}, hub {res['hubUrl']})")


@app.command("private-list")
def private_list_cmd(
    owner: str | None = typer.Option(None, "--owner", help="Member slug"),
    url: str | None = typer.Option(None, "--url", help="Override gateway URL"),
    token: str | None = typer.Option(None, "--token", help="Override API token"),
    as_json: bool = typer.Option(False, "--json", help="Print JSON summary"),
) -> None:
    """List incrementally published private pages in /me/<owner>/."""
    base_url, api_token, _ = resolve_connection(url, token)
    eff_owner = resolve_owner(owner)
    with httpx.Client(timeout=60.0) as client:
        resp = client.get(
            f"{base_url}/_api/private/{quote(eff_owner, safe='')}/pages",
            headers={"Authorization": f"Bearer {api_token}"},
        )
        if resp.status_code >= 400:
            _raise_http_error(resp, "List")
        data = resp.json()
    if as_json:
        typer.echo(json.dumps(data, indent=2, ensure_ascii=False))
        return
    for p in data.get("pages", []):
        shared = ",".join(p.get("sharedWith") or []) or ("owner+PI" if p.get("allowPi", True) else "owner-only")
        typer.echo(f"{p['path']}  [{shared}]  {p.get('title', '')}")


@app.command("private-share")
def private_share_cmd(
    rel_path: str = typer.Argument(..., help="Relative page path under /me/<owner>/"),
    owner: str | None = typer.Option(None, "--owner", help="Member slug"),
    share: str | None = typer.Option(None, "--share", help="Comma-separated collaborator slugs/emails"),
    allow_pi: bool | None = typer.Option(None, "--allow-pi/--no-pi", help="Toggle PI/admin visibility"),
    url: str | None = typer.Option(None, "--url", help="Override gateway URL"),
    token: str | None = typer.Option(None, "--token", help="Override API token"),
    as_json: bool = typer.Option(False, "--json", help="Print JSON summary"),
) -> None:
    """Update collaborator sharing settings on an existing private page."""
    base_url, api_token, _ = resolve_connection(url, token)
    eff_owner = resolve_owner(owner)
    body: dict[str, Any] = {}
    if share is not None:
        body["share"] = _parse_csv_list(share) or []
    if allow_pi is not None:
        body["allow_pi"] = allow_pi
    with httpx.Client(timeout=60.0) as client:
        resp = client.patch(
            f"{base_url}/_api/private/{quote(eff_owner, safe='')}/pages/{rel_path.lstrip('/')}",
            headers={"Authorization": f"Bearer {api_token}"},
            json=body,
        )
        if resp.status_code >= 400:
            _raise_http_error(resp, "Share update")
        data = resp.json()
    if as_json:
        typer.echo(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        typer.echo(f"Updated sharing for {data['url']}: sharedWith={data['sharedWith']} allowPi={data['allowPi']}")


@app.command("private-delete")
def private_delete_cmd(
    rel_path: str = typer.Argument(..., help="Relative page path under /me/<owner>/"),
    owner: str | None = typer.Option(None, "--owner", help="Member slug"),
    url: str | None = typer.Option(None, "--url", help="Override gateway URL"),
    token: str | None = typer.Option(None, "--token", help="Override API token"),
    as_json: bool = typer.Option(False, "--json", help="Print JSON summary"),
) -> None:
    """Delete an incrementally published private page and its revision snapshots."""
    base_url, api_token, _ = resolve_connection(url, token)
    eff_owner = resolve_owner(owner)
    with httpx.Client(timeout=60.0) as client:
        resp = client.delete(
            f"{base_url}/_api/private/{quote(eff_owner, safe='')}/pages/{rel_path.lstrip('/')}",
            headers={"Authorization": f"Bearer {api_token}"},
        )
        if resp.status_code >= 400:
            _raise_http_error(resp, "Delete")
        data = resp.json()
    if as_json:
        typer.echo(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        typer.echo(f"Deleted /me/{eff_owner}/{data['path']}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
