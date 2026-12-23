from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest
import typer

from lab_slides_cli import cli


def test_parse_media_scope():
    assert cli.parse_media_scope("team") == ("team", "team", "media:team")
    assert cli.parse_media_scope("/public/") == ("public", "public", "media:public")
    assert cli.parse_media_scope("me/alice") == ("me/alice", "me/alice", "media:me/alice")
    with pytest.raises(typer.BadParameter):
        cli.parse_media_scope("../bad")


def test_otp_and_browser_login_save_config(tmp_path: Path):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/otp/verify":
            body = json.loads(request.content)
            assert body == {"email": "alice@atomistics.ai", "code": "123456", "return_token": True}
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "token": "sess_alice_otp",
                    "owner": "alice",
                    "displayName": "Alice",
                    "email": "alice@atomistics.ai",
                    "isAdmin": False,
                    "expiresAt": "2027-01-15T00:00:00+00:00",
                },
            )
        if request.url.path == "/auth/cli/start":
            return httpx.Response(
                200,
                json={
                    "code": "cli_code_1234",
                    "pollSecret": "poll_sec_5678",
                    "verifyUrl": "https://slides.atomistics.ai/auth/cli?code=cli_code_1234",
                    "expiresIn": 600,
                },
            )
        if request.url.path == "/auth/cli/poll":
            assert request.headers.get("X-CLI-Poll-Secret") == "poll_sec_5678"
            return httpx.Response(
                200,
                json={
                    "status": "approved",
                    "token": "sess_alice_browser",
                    "owner": "alice",
                    "displayName": "Alice",
                    "email": "alice@atomistics.ai",
                    "isAdmin": False,
                    "expiresAt": "2027-01-15T00:00:00+00:00",
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        otp_cfg = tmp_path / "otp.json"
        r_otp = cli.login_via_otp(
            base_url="https://slides.atomistics.ai",
            email="alice@atomistics.ai",
            code="123456",
            client=client,
            config_path=otp_cfg,
        )
        assert r_otp["owner"] == "alice"
        assert json.loads(otp_cfg.read_text(encoding="utf-8"))["token"] == "sess_alice_otp"

        browser_cfg = tmp_path / "browser.json"
        seen_urls: list[str] = []
        r_browser = cli.login_via_browser(
            base_url="https://slides.atomistics.ai",
            device_name="alice-laptop",
            open_browser=False,
            poll_interval_s=0.0,
            client=client,
            config_path=browser_cfg,
            on_url=seen_urls.append,
        )
        assert seen_urls == ["https://slides.atomistics.ai/auth/cli?code=cli_code_1234"]
        assert r_browser["owner"] == "alice"
        assert json.loads(browser_cfg.read_text(encoding="utf-8"))["token"] == "sess_alice_browser"


def test_prepare_and_publish_private_html(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _: None)

    work = tmp_path / "work"
    work.mkdir()
    (work / "fig.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"X" * 32)
    vid = work / "traj.mp4"
    vid.write_bytes(b"VIDEODATA" * 20)
    vid_sha = hashlib.sha256(vid.read_bytes()).hexdigest()

    html_in = work / "demo.html"
    html_in.write_text(
        """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:; media-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'">
  <title>Demo Slide</title>
</head>
<body>
  <img src="fig.png" alt="fig">
  <video controls src="traj.mp4"></video>
</body>
</html>""",
        encoding="utf-8",
    )

    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/_api/media/me/alice/presign":
            return httpx.Response(
                200,
                json={
                    "mode": "presigned",
                    "deduplicated": False,
                    "url": f"/_media/me/alice/{vid_sha}.mp4",
                    "upload_url": "https://slides-media.atomistics.ai/upload/mock",
                    "headers": {"Content-Type": "video/mp4"},
                },
            )
        if request.url.path == "/_api/private/alice/publish":
            captured["publish_payload"] = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "owner": "alice",
                    "path": "pages/2026-12-16-demo.html",
                    "url": "/me/alice/pages/2026-12-16-demo.html",
                    "release": "abc1234",
                    "revisions": 1,
                    "sharedWith": ["bob"],
                    "allowPi": False,
                },
            )
        return httpx.Response(404)

    monkeypatch.setattr(cli.httpx, "put", lambda url, content=None, headers=None, timeout=None: httpx.Response(200))

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        res = cli.publish_private_html(
            input_path=html_in,
            owner="alice",
            base_url="https://slides.atomistics.ai",
            token="sess_alice",
            slug="demo",
            date="2026-12-16",
            share=["bob"],
            allow_pi=False,
            client=client,
        )

    assert res["fullUrl"] == "https://slides.atomistics.ai/me/alice/pages/2026-12-16-demo.html"
    assert res["prepared"] == {"uploaded": 1, "embedded": 1, "copied": 0}
    sent = captured["publish_payload"]
    assert isinstance(sent, dict)
    assert sent["share"] == ["bob"]
    assert sent["allow_pi"] is False
    assert f"/_media/me/alice/{vid_sha}.mp4" in sent["html"]
    assert "data:image/png;base64," in sent["html"]
    assert "https://slides-media.atomistics.ai" in sent["html"]


def test_prepare_extracts_base64_video_and_large_image_losslessly(tmp_path: Path, monkeypatch):
    import base64

    small_png = b"\x89PNG\r\n\x1a\n" + b"S" * 32
    large_png = b"\x89PNG\r\n\x1a\n" + b"L" * 2048
    large_png_sha = hashlib.sha256(large_png).hexdigest()
    poster_png = b"\x89PNG\r\n\x1a\n" + b"P" * 2048
    poster_sha = hashlib.sha256(poster_png).hexdigest()
    vid_bytes = b"\x00\x00\x00\x18ftypmp42" + b"V" * 100
    vid_sha = hashlib.sha256(vid_bytes).hexdigest()

    small_b64 = base64.b64encode(small_png).decode("ascii")
    large_b64 = base64.b64encode(large_png).decode("ascii")
    poster_b64 = base64.b64encode(poster_png).decode("ascii")
    vid_b64 = base64.b64encode(vid_bytes).decode("ascii")

    html_in = tmp_path / "embedded.html"
    html_out = tmp_path / "out.html"
    html_in.write_text(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:; media-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'">
  <title>Embedded Base64 Test</title>
</head>
<body>
  <img src="data:image/png;base64,{small_b64}" alt="small">
  <img src="data:image/png;base64,{large_b64}" alt="large1">
  <img src="data:image/png;base64,{large_b64}" alt="large2-dup">
  <video controls poster="data:image/png;base64,{poster_b64}" src="data:video/mp4;base64,{vid_b64}"></video>
</body>
</html>""",
        encoding="utf-8",
    )

    uploaded_payloads: dict[str, bytes] = {}
    presign_calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/_api/media/me/alice/presign":
            body = json.loads(request.content)
            sha = body["sha256"]
            presign_calls.append(sha)
            ext = Path(body["filename"]).suffix
            return httpx.Response(
                200,
                json={
                    "mode": "presigned",
                    "deduplicated": False,
                    "url": f"/_media/me/alice/{sha}{ext}",
                    "upload_url": f"https://slides-media.atomistics.ai/upload/{sha}{ext}",
                    "headers": {"Content-Type": "application/octet-stream"},
                },
            )
        return httpx.Response(404)

    def fake_put(url: str, content=None, headers=None, timeout=None) -> httpx.Response:
        key = url.rsplit("/", 1)[-1]
        data = content.read() if hasattr(content, "read") else content
        uploaded_payloads[key] = data
        return httpx.Response(200)

    monkeypatch.setattr(cli.httpx, "put", fake_put)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        res = cli.prepare_html_document(
            input_path=html_in,
            output_path=html_out,
            scope="me/alice",
            base_url="https://slides.atomistics.ai",
            token="sess_alice",
            embed_kb=1,
            transcode=False,
            client=client,
        )

    assert len(res["uploaded"]) == 3
    assert len(presign_calls) == 3
    assert uploaded_payloads[f"{large_png_sha}.png"] == large_png
    assert uploaded_payloads[f"{poster_sha}.png"] == poster_png
    assert uploaded_payloads[f"{vid_sha}.mp4"] == vid_bytes

    out_text = html_out.read_text(encoding="utf-8")
    assert f"data:image/png;base64,{small_b64}" in out_text
    assert large_b64 not in out_text
    assert poster_b64 not in out_text
    assert vid_b64 not in out_text
    assert f'src="/_media/me/alice/{large_png_sha}.png"' in out_text
    assert f'poster="/_media/me/alice/{poster_sha}.png"' in out_text
    assert f'src="/_media/me/alice/{vid_sha}.mp4"' in out_text
    assert "https://slides-media.atomistics.ai" in out_text


def test_prepare_hardens_https_iframe_and_updates_csp(tmp_path: Path):
    html_in = tmp_path / "iframe.html"
    html_out = tmp_path / "iframe.out.html"
    html_in.write_text(
        """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:; media-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'">
  <title>Live Demo</title>
</head>
<body>
  <iframe src="https://atomistics.ai/StudyGuide/" sandbox="allow-scripts allow-top-navigation allow-same-origin"></iframe>
  <iframe src="https://slides.atomistics.ai/"></iframe>
  <iframe src="https://www.youtube-nocookie.com/embed/oiyZ52RS5oo" referrerpolicy="strict-origin-when-cross-origin"></iframe>
  <iframe src="https://example.com/unsafe" referrerpolicy="unsafe-url"></iframe>
</body>
</html>""",
        encoding="utf-8",
    )

    cli.prepare_html_document(
        input_path=html_in,
        output_path=html_out,
        scope="public",
        base_url="https://slides.atomistics.ai",
        token="tok",
        client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(404))),
    )
    out = html_out.read_text(encoding="utf-8")
    assert "frame-src https:" in out
    assert cli.REPORT_IFRAME_CSP in out
    assert "allow-top-navigation" not in out
    assert 'referrerpolicy="no-referrer"' in out
    assert 'referrerpolicy="strict-origin-when-cross-origin"' in out
    assert 'referrerpolicy="unsafe-url"' not in out
    assert 'loading="lazy"' in out
    assert cli.DEFAULT_IFRAME_SANDBOX in out

    # When HTML also references /_media/, CSP upgrades to MEDIA_V2_IFRAME_CSP
    html_in_media = tmp_path / "iframe_media.html"
    html_out_media = tmp_path / "iframe_media.out.html"
    html_in_media.write_text(
        out.replace("</body>", f'<video src="/_media/public/{"a" * 64}.mp4"></video></body>'),
        encoding="utf-8",
    )
    cli.prepare_html_document(
        input_path=html_in_media,
        output_path=html_out_media,
        scope="public",
        base_url="https://slides.atomistics.ai",
        token="tok",
        client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(404))),
    )
    assert cli.MEDIA_V2_IFRAME_CSP in html_out_media.read_text(encoding="utf-8")


def test_prepare_copies_cross_scope_media_server_side(tmp_path: Path):
    img_sha = "1" * 64
    vid_sha = "2" * 64
    poster_sha = "3" * 64
    pdf_sha = "4" * 64
    pub_sha = "5" * 64

    html_in = tmp_path / "promote.html"
    html_out = tmp_path / "promote.out.html"
    html_in.write_text(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:; media-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'">
  <title>Promote Test</title>
</head>
<body>
  <img src="/_media/team/{img_sha}.png" alt="a">
  <img src="/_media/team/{img_sha}.png" alt="a-dup">
  <img src="/_media/public/{pub_sha}.png" alt="already-public">
  <video controls poster="/_media/me/alice/{poster_sha}.png" src="/_media/team/{vid_sha}.mp4"></video>
  <a href="/_media/team/{pdf_sha}.pdf">Paper</a>
</body>
</html>""",
        encoding="utf-8",
    )

    copy_calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/_api/media/public/copy":
            body = json.loads(request.content)
            copy_calls.append(body)
            items = []
            for entry in body["items"]:
                fn = entry["filename"]
                items.append(
                    {
                        "source_scope": entry["source_scope"],
                        "scope": "public",
                        "sha256": fn.split(".", 1)[0],
                        "filename": fn,
                        "bytes": 123,
                        "mime": "application/octet-stream",
                        "url": f"/_media/public/{fn}",
                        "deduplicated": False,
                    }
                )
            return httpx.Response(200, json={"scope": "public", "copied": len(items), "deduplicated": 0, "items": items})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        res = cli.prepare_html_document(
            input_path=html_in,
            output_path=html_out,
            scope="public",
            base_url="https://slides.atomistics.ai",
            token="sess_alice",
            client=client,
        )

    assert len(copy_calls) == 1
    assert copy_calls[0] == {
        "items": [
            {"source_scope": "team", "filename": f"{img_sha}.png"},
            {"source_scope": "team", "filename": f"{vid_sha}.mp4"},
            {"source_scope": "me/alice", "filename": f"{poster_sha}.png"},
            {"source_scope": "team", "filename": f"{pdf_sha}.pdf"},
        ]
    }
    assert len(res["uploaded"]) == 0
    assert len(res["copied"]) == 4

    out = html_out.read_text(encoding="utf-8")
    assert "/_media/team/" not in out
    assert "/_media/me/" not in out
    assert f'src="/_media/public/{img_sha}.png"' in out
    assert f'src="/_media/public/{pub_sha}.png"' in out
    assert f'poster="/_media/public/{poster_sha}.png"' in out
    assert f'src="/_media/public/{vid_sha}.mp4"' in out
    assert f'href="/_media/public/{pdf_sha}.pdf"' in out
    assert cli.MEDIA_V2_CSP in out
