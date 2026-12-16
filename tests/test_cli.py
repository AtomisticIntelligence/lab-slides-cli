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
    assert res["prepared"] == {"uploaded": 1, "embedded": 1}
    sent = captured["publish_payload"]
    assert isinstance(sent, dict)
    assert sent["share"] == ["bob"]
    assert sent["allow_pi"] is False
    assert f"/_media/me/alice/{vid_sha}.mp4" in sent["html"]
    assert "data:image/png;base64," in sent["html"]
    assert "https://slides-media.atomistics.ai" in sent["html"]
