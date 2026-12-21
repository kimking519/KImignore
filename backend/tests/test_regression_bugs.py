"""Dedicated automated regression tests for every historical bug recorded in BUGS_REGRESSION.md."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api.routes import _detect_lan_ip
from app.config import DEFAULT_VAULT_DIR
from app.main import create_app

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_bug001_bat_scripts_ascii_and_crlf():
    """BUG-001: Windows .bat launchers must be pure ASCII + CRLF so cmd.exe never garbles commands."""
    for name in ("start.bat", "start_web.bat"):
        bat = PROJECT_ROOT / name
        assert bat.exists(), f"Missing launcher: {name}"
        raw = bat.read_bytes()
        # Pure ASCII check (no multi-byte UTF-8 characters that break GBK cmd.exe)
        raw.decode("ascii")
        # Must use CRLF line endings (no bare LF without CR)
        assert b"\r\n" in raw
        stripped_crlf = raw.replace(b"\r\n", b"")
        assert b"\n" not in stripped_crlf, f"{name} contains bare LF line endings"


def test_bug002_root_spa_and_vault_path(tmp_path: Path):
    """BUG-002: Project root path calculation must resolve to KimIgnore/vault and serve frontend SPA at '/'."""
    assert DEFAULT_VAULT_DIR.resolve() == (PROJECT_ROOT / "vault").resolve()
    frontend_index = PROJECT_ROOT / "frontend" / "dist" / "index.html"
    assert frontend_index.exists(), "frontend/dist/index.html must exist for integrated SPA hosting"

    isolated_app = create_app(vault_dir=tmp_path / "spa_vault", start_worker=False)
    with TestClient(isolated_app) as tc:
        r = tc.get("/")
        assert r.status_code == 200
        assert "KimIgnore" in r.text


def test_bug004_lan_ip_excludes_tun_virtual_ranges():
    """BUG-004: Detected LAN IP for mobile QR code must never return proxy TUN 198.18.x.x or link-local 169.254.x.x."""
    ip = _detect_lan_ip()
    assert not ip.startswith("198.18."), f"Returned proxy TUN IP: {ip}"
    assert not ip.startswith("169.254."), f"Returned link-local IP: {ip}"


def test_bug007_baidu_oauth_uses_oob_mode(tmp_path: Path):
    """BUG-007: Baidu Pan OAuth2 must default to official `oob` redirect_uri to avoid redirect_uri_mismatch."""
    isolated_app = create_app(vault_dir=tmp_path / "baidu_oob_vault", start_worker=False)
    with TestClient(isolated_app) as tc:
        r = tc.get("/api/v1/sync/baidu/auth-url?app_key=demo_key")
        assert r.status_code == 200
        data = r.json()
        assert data["callback_url"] == "oob"
        assert "redirect_uri=oob" in data["authorize_url"]


def test_bug008_ui_view_mode_persists_in_config_and_webview_not_private(tmp_path: Path):
    """BUG-008: View mode (list/grid) & theme must persist in vault/config.yaml and pywebview must disable private_mode."""
    launcher_src = (PROJECT_ROOT / "desktop" / "launcher.py").read_text(encoding="utf-8")
    assert "private_mode=False" in launcher_src
    assert "storage_path=" in launcher_src

    vault = tmp_path / "persist_vault"
    app1 = create_app(vault_dir=vault, start_worker=False)
    with TestClient(app1) as tc1:
        r = tc1.put("/api/v1/settings", json={"ui_view_mode": "list", "ui_theme": "light"})
        assert r.status_code == 200

    # Simulate full app restart reading from the same vault/config.yaml
    app2 = create_app(vault_dir=vault, start_worker=False)
    with TestClient(app2) as tc2:
        s = tc2.get("/api/v1/settings").json()
        assert s["ui_view_mode"] == "list"
        assert s["ui_theme"] == "light"


def test_bug009_notion_zip_parent_subpage_links_cleaned_and_linked(tmp_path: Path):
    """BUG-009: Notion parent pages exporting relative `.md` child links must link children via parent_id without leaving dead text links."""
    import io
    import zipfile

    app = create_app(vault_dir=tmp_path / "notion_subpage_vault", start_worker=False)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "6_Youtube 11111111222222223333333344444444.md",
            "# 6_Youtube\n\n[Suno作业Prompt](6_Youtube%2011111111222222223333333344444444/Suno%E4%BD%9C%E4%B8%9APrompt%20aaaa1111bbbb2222cccc3333dddd4444.md)\n",
        )
        zf.writestr(
            "6_Youtube 11111111222222223333333344444444/Suno作业Prompt aaaa1111bbbb2222cccc3333dddd4444.md",
            "# Suno作业Prompt\n\n这里是具体内容。\n",
        )

    with TestClient(app) as tc:
        res = tc.post(
            "/api/v1/notes/import/notion-zip",
            files={"file": ("export.zip", buf.getvalue(), "application/zip")},
        ).json()
        assert res["imported"] == 2
        notes = {n["title"]: n for n in tc.get("/api/v1/notes").json()}
        assert notes["Suno作业Prompt"]["parent_id"] == notes["6_Youtube"]["id"]
        parent_detail = tc.get(f"/api/v1/notes/{notes['6_Youtube']['id']}").json()
        assert "Suno作业Prompt" not in parent_detail["content_md"]


def test_bug010_notes_list_exposes_external_id_for_notion_link_resolution(tmp_path: Path):
    """BUG-010: Notes list API must expose `external_id` and NoteEditor must include @tiptap/extension-link for Notion URLs."""
    editor_src = (PROJECT_ROOT / "frontend" / "src" / "components" / "NoteEditor.tsx").read_text(encoding="utf-8")
    assert "@tiptap/extension-link" in editor_src
    assert "window.open(" in editor_src

    import io
    import zipfile

    app = create_app(vault_dir=tmp_path / "notion_link_vault", start_worker=False)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "Suno作业Prompt 3e5a6341caeb801195e5ce3ebe736bd8.md",
            "# Suno作业Prompt\n\nPrompt 内容。\n",
        )
    with TestClient(app) as tc:
        tc.post("/api/v1/notes/import/notion-zip", files={"file": ("e.zip", buf.getvalue(), "application/zip")})
        items = tc.get("/api/v1/notes").json()
        assert len(items) == 1
        assert items[0]["external_id"] == "3e5a6341caeb801195e5ce3ebe736bd8"


def test_bug011_desktop_bridge_exposes_open_external_for_links():
    """BUG-011: pywebview DesktopBridge must expose open_external(url) so external links open in system browser."""
    launcher_src = (PROJECT_ROOT / "desktop" / "launcher.py").read_text(encoding="utf-8")
    editor_src = (PROJECT_ROOT / "frontend" / "src" / "components" / "NoteEditor.tsx").read_text(encoding="utf-8")
    assert "def open_external(" in launcher_src
    assert "webbrowser.open(" in launcher_src
    assert "open_external" in editor_src





