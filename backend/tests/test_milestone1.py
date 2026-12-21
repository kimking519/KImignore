"""End-to-end tests for KimIgnore Milestone 1: Inbox, real RapidOCR + highlight detection, hybrid search, and LLM weaving."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path
from unittest.mock import AsyncMock, patch

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app import main as app_main


def _make_deterministic_vec(text: str, dim: int = 64) -> np.ndarray:
    """Fast deterministic unit vector for tests so CI doesn't depend on HuggingFace download."""
    rng = np.random.default_rng(abs(hash(text[:40])) % (2**32))
    v = rng.standard_normal(dim).astype(np.float32)
    # Inject topic signal for semantic similarity tests
    if any(k in text for k in ("留存", "增长", "Aha", "产品")):
        v[:8] += 3.0
    if any(k in text for k in ("直觉", "决策", "思考", "系统")):
        v[8:16] += 3.0
    return v / np.linalg.norm(v)


def _render_ebook_screenshot_with_highlight() -> bytes:
    """Render a crisp synthetic eBook page with a yellow-highlighted key sentence."""
    img = Image.new("RGB", (820, 320), color=(252, 250, 244))
    draw = ImageDraw.Draw(img)

    # Pick a Windows Chinese font if available, else default
    font_candidates = [
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
    ]
    font = None
    for fp in font_candidates:
        if fp.exists():
            font = ImageFont.truetype(str(fp), 28)
            break
    if font is None:
        font = ImageFont.load_default()

    # Normal line 1
    draw.text((40, 40), "Chapter 3: Product Growth Principles", fill=(30, 30, 30), font=font)

    # Yellow highlighter band behind line 2
    draw.rectangle([32, 118, 780, 170], fill=(255, 242, 110))
    draw.text((40, 126), "User retention depends on fast Aha moment.", fill=(20, 20, 20), font=font)

    # Normal line 3
    draw.text((40, 215), "Adding too many features increases friction.", fill=(35, 35, 35), font=font)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    vault_dir = tmp_path / "test_vault"
    app = app_main.create_app(vault_dir=vault_dir, start_worker=False)
    # Use deterministic fast embedder in unit tests (real RapidOCR still runs!)
    monkeypatch.setattr(
        app_main.app_state.embed_engine,
        "encode_one",
        lambda text: _make_deterministic_vec(text),
    )
    with TestClient(app) as tc:
        yield tc, app_main.app_state


def _drain_worker(state) -> int:
    async def _run():
        count = 0
        while await state.worker.process_one_job():
            count += 1
        return count

    return asyncio.run(_run())


def test_text_inbox_dedup_and_offline_search(client):
    tc, state = client

    # 1. Health check
    h = tc.get("/api/v1/health").json()
    assert h["status"] == "ok"
    assert h["llm_configured"] is False

    # 2. Drop a text excerpt + personal note
    resp = tc.post(
        "/api/v1/inbox",
        data={
            "raw_text": "真正决定留存的不是功能列表的长度，而是新用户在3分钟内感受到核心价值的概率。",
            "user_note": "做个人知识库也一样，不能让用户先配半小时环境。",
            "source_book": "增长黑客",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["deduplicated"] is False
    assert body["input_kind"] == "text"
    card_id = body["card_id"]

    # Markdown file exists immediately
    md_abs = state.vault_fs.vault_path / body["md_path"]
    assert md_abs.exists()
    assert "做个人知识库也一样" in md_abs.read_text(encoding="utf-8")

    # 3. Duplicate paste should deduplicate cleanly
    dup = tc.post(
        "/api/v1/inbox",
        data={
            "raw_text": "真正决定留存的不是功能列表的长度，而是新用户在3分钟内感受到核心价值的概率。",
            "user_note": "做个人知识库也一样，不能让用户先配半小时环境。",
            "source_book": "增长黑客",
        },
    ).json()
    assert dup["deduplicated"] is True
    assert dup["card_id"] == card_id

    # 4. Run offline worker (embed -> enrich deferred because no API key)
    _drain_worker(state)
    card = tc.get(f"/api/v1/cards/{card_id}").json()
    assert card["ai_status"] == "deferred"

    # 5. Hybrid search works completely offline!
    s_res = tc.post("/api/v1/search", json={"query": "留存 核心价值"}).json()
    assert s_res["total"] == 1
    assert s_res["hits"][0]["card"]["id"] == card_id


def test_real_offline_rapidocr_and_highlight_detection(client):
    tc, state = client
    png_bytes = _render_ebook_screenshot_with_highlight()

    resp = tc.post(
        "/api/v1/inbox",
        data={"user_note": "核心留存规律", "source_book": "Growth Playbook"},
        files={"image": ("page.png", png_bytes, "image/png")},
    )
    assert resp.status_code == 200
    card_id = resp.json()["card_id"]
    assert resp.json()["input_kind"] == "mixed"

    # Run real RapidOCR + OpenCV highlight detection + embed
    _drain_worker(state)

    card = tc.get(f"/api/v1/cards/{card_id}").json()
    assert "Aha" in card["ocr_text"] or "retention" in card["ocr_text"].lower()
    assert "Aha" in card["highlight_text"] or "retention" in card["highlight_text"].lower()
    # Non-highlighted line should not pollute highlight_text
    assert "Chapter 3" not in card["highlight_text"]
    # Screenshot asset is persisted as WebP
    assert (state.vault_fs.vault_path / card["image_path"]).exists()


def test_cloud_llm_enrichment_topic_synthesis_and_writing_ammo(client):
    tc, state = client

    # Configure mock API key & lower topic threshold to 2 for fast test
    tc.put(
        "/api/v1/settings",
        json={
            "topic_min_cards": 2,
            "topic_refresh_delta": 2,
            "llm": {"api_key": "sk-test-fake-key", "model": "deepseek-chat"},
        },
    )

    mock_enrich_responses = [
        {
            "title": "留存的关键在于缩短首次 Aha 时刻",
            "card_type": "concept",
            "cleaned_text": "真正决定留存的不是功能多，而是新用户尽快感受到核心价值。",
            "inferred_book": "",
            "tags": ["产品增长", "用户留存"],
            "topic": {"action": "create_new", "slug": "product-growth", "new_topic_title": "产品设计与用户留存"},
            "links": [],
        },
        {
            "title": "功能膨胀会显著提高产品使用摩擦",
            "card_type": "case",
            "cleaned_text": "许多笔记软件一上来要求建目录打标签，导致灵感还没记下就流失了。",
            "inferred_book": "",
            "tags": ["产品增长", "减法设计"],
            "topic": {"action": "attach_existing", "slug": "product-growth", "new_topic_title": ""},
            "links": [],
        },
    ]

    mock_wiki_md = (
        "## 🧭 专题核心脉络\n两张卡片共同指向“降低首次摩擦、直达核心价值”的产品底层原则。\n\n"
        "## 💡 我的零碎洞察汇总\n- 本地工具要开箱即用。\n\n"
        "## 🧠 核心概念与规律\n- 缩短首次 Aha 时刻。\n\n"
        "## 📊 可用案例与金句弹药\n- 笔记软件过度分类导致灵感流失。"
    )

    with (
        patch("app.services.llm_client.CloudLLMClient.chat_json", new_callable=AsyncMock) as m_json,
        patch("app.services.llm_client.CloudLLMClient.chat_text", new_callable=AsyncMock) as m_text,
    ):
        m_json.side_effect = mock_enrich_responses
        m_text.return_value = mock_wiki_md

        c1 = tc.post(
            "/api/v1/inbox",
            data={"raw_text": "真正决定留存的不是功能多，而是新用户尽快感受到核心价值。", "source_book": "增长黑客"},
        ).json()["card_id"]
        c2 = tc.post(
            "/api/v1/inbox",
            data={"raw_text": "许多笔记软件一上来要求建目录打标签，导致灵感还没记下就流失了。"},
        ).json()["card_id"]

        _drain_worker(state)

    card1 = tc.get(f"/api/v1/cards/{c1}").json()
    card2 = tc.get(f"/api/v1/cards/{c2}").json()
    assert card1["ai_status"] == "enriched"
    assert card2["ai_status"] == "enriched"
    assert card1["title"] == "留存的关键在于缩短首次 Aha 时刻"
    assert "产品增长" in card1["tags"]
    assert "product-growth" in card1["topics"]

    # Auto-Wiki topic should have been synthesized automatically!
    topic = tc.get("/api/v1/topics/product-growth").json()
    assert topic["card_count"] == 2
    assert topic["dirty"] is False
    assert "降低首次摩擦" in topic["markdown_content"]
    assert (state.vault_fs.vault_path / topic["md_path"]).exists()

    # Writing ammo endpoint groups cards by type + related topics
    ammo = tc.post("/api/v1/writing/ammo", json={"prompt": "如何做一款高留存的产品"}).json()
    assert len(ammo["concepts"]) >= 1
    assert len(ammo["cases"]) >= 1
    assert any(t["slug"] == "product-growth" for t in ammo["related_topics"])

    # Manual user patch sets user_pinned_meta = True
    patched = tc.patch(f"/api/v1/cards/{c1}", json={"title": "我的手动精修标题"}).json()
    assert patched["user_pinned_meta"] is True
    assert patched["title"] == "我的手动精修标题"


def test_inbox_drop_folder_watcher(client):
    tc, state = client
    drop_file = state.config_manager.config.inbox_drop_dir / "android_sync_note.txt"
    drop_file.write_text("同步自未来安卓端的一条阅读灵感：好工具应当像空气一样无感。", encoding="utf-8")

    state.drop_watcher._ingest_path_safe(drop_file)
    assert not drop_file.exists()  # moved to .processed/

    cards = tc.get("/api/v1/cards").json()["items"]
    assert len(cards) == 1
    assert "同步自未来安卓端" in cards[0]["raw_text"]


def test_trash_soft_delete_restore_and_empty(client):
    tc, state = client
    res = tc.post(
        "/api/v1/inbox",
        data={"raw_text": "这是一条测试垃圾桶恢复与清空功能的卡片。"},
    ).json()
    cid = res["card_id"]
    md_file = state.vault_fs.vault_path / res["md_path"]
    assert md_file.exists()

    # Soft delete -> moves to Trash, hidden from cards & search, file still preserved
    d = tc.delete(f"/api/v1/cards/{cid}").json()
    assert d["trashed"] is True
    assert tc.get("/api/v1/cards").json()["total"] == 0
    assert tc.post("/api/v1/search", json={"query": "垃圾桶"}).json()["total"] == 0
    assert tc.get("/api/v1/trash").json()["total"] == 1
    assert md_file.exists()

    # Restore -> back to active cards & searchable
    assert tc.post(f"/api/v1/trash/{cid}/restore").json()["restored"] is True
    assert tc.get("/api/v1/cards").json()["total"] == 1
    assert tc.get("/api/v1/trash").json()["total"] == 0

    # Delete again & Empty Trash -> permanently removes DB row and local file
    tc.delete(f"/api/v1/cards/{cid}")
    emptied = tc.post("/api/v1/trash/empty").json()
    assert emptied["emptied"] is True
    assert emptied["purged_count"] == 1
    assert tc.get("/api/v1/trash").json()["total"] == 0
    assert not md_file.exists()


def test_multi_provider_independent_api_keys(client):
    tc, state = client
    # Save distinct keys for deepseek and kimi
    tc.put(
        "/api/v1/settings",
        json={
            "llm": {
                "active_provider": "deepseek",
                "providers": {
                    "deepseek": {
                        "name": "DeepSeek",
                        "base_url": "https://api.deepseek.com/v1",
                        "api_key": "sk-deepseek-secret-1111",
                        "model": "deepseek-chat",
                    },
                    "kimi": {
                        "name": "Kimi (Moonshot)",
                        "base_url": "https://api.moonshot.cn/v1",
                        "api_key": "sk-kimi-secret-2222",
                        "model": "moonshot-v1-8k",
                    },
                },
            }
        },
    )
    assert state.config_manager.config.llm.api_key == "sk-deepseek-secret-1111"
    assert state.config_manager.config.llm.model == "deepseek-chat"

    # Switch to kimi (sending masked keys back as UI does) -> active key switches to kimi while deepseek stays intact!
    masked = tc.get("/api/v1/settings").json()["llm"]["providers"]
    assert masked["deepseek"]["api_key_set"] is True
    assert masked["kimi"]["api_key_set"] is True

    tc.put(
        "/api/v1/settings",
        json={"llm": {"active_provider": "kimi", "providers": masked}},
    )
    assert state.config_manager.config.llm.active_provider == "kimi"
    assert state.config_manager.config.llm.api_key == "sk-kimi-secret-2222"
    assert state.config_manager.config.llm.providers["deepseek"].api_key == "sk-deepseek-secret-1111"

    # Toggle AI master switch off -> health reports disabled & not configured, but saved API keys stay intact
    tc.put("/api/v1/settings", json={"llm": {"enabled": False}})
    health_off = tc.get("/api/v1/health").json()
    assert health_off["llm_enabled"] is False
    assert health_off["llm_configured"] is False
    assert state.config_manager.config.llm.api_key == "sk-kimi-secret-2222"

    # Toggle AI master switch back on -> immediately active again
    tc.put("/api/v1/settings", json={"llm": {"enabled": True}})
    health_on = tc.get("/api/v1/health").json()
    assert health_on["llm_enabled"] is True
    assert health_on["llm_configured"] is True


def test_baidu_netdisk_cloud_backup_and_two_way_sync(client, tmp_path: Path):
    tc, state = client
    cloud_dir = tmp_path / "BaiduSyncdisk_KimIgnore"
    (cloud_dir / "cards" / "2026" / "12").mkdir(parents=True, exist_ok=True)
    (cloud_dir / "inbox_drop").mkdir(parents=True, exist_ok=True)

    # 1. Local PC creates a card
    local_res = tc.post(
        "/api/v1/inbox",
        data={"raw_text": "本地电脑记录的一条知识卡片。", "source_book": "原则"},
    ).json()

    # 2. Simulate another PC syncing a Markdown card into the Baidu Netdisk folder
    remote_md = cloud_dir / "cards" / "2026" / "12" / "card_REMOTE001.md"
    remote_md.write_text(
        """---
id: "card_REMOTE001"
title: "来自公司电脑的同步卡片"
type: "concept"
input_kind: "text"
ai_status: "enriched"
source_book: "思考，快与慢"
tags: ["决策", "心理学"]
topics: []
image_asset: ""
created_at: "2026-12-21T20:00:00+08:00"
updated_at: "2026-12-21T20:05:00+08:00"
user_pinned_meta: false
---

## 💡 我的批注 / 灵感
跨设备同步测试成功。

## 📖 原始摘录 / 正文
系统1运行迅速且无意识，系统2则负责需要集中注意力的费力计算。
""",
        encoding="utf-8",
    )

    # 3. Simulate mobile Baidu Netdisk dropping a note into inbox_drop/
    (cloud_dir / "inbox_drop" / "mobile_netdisk.txt").write_text(
        "从手机百度网盘丢进 inbox_drop 的灵感碎片。", encoding="utf-8"
    )

    # 4. Run two-way sync + SQLite hot backup
    sync_res = tc.post("/api/v1/sync/cloud", json={"cloud_sync_dir": str(cloud_dir)}).json()
    assert sync_res["ok"] is True
    assert sync_res["pulled_cards"] == 1
    assert sync_res["ingested_drops"] == 1
    assert sync_res["pushed_files"] >= 1
    assert Path(sync_res["backup_snapshot"]).exists()

    # Local card was pushed to Baidu Netdisk folder
    assert (cloud_dir / local_res["md_path"]).exists()

    # Remote card & mobile drop are now in local DB and searchable!
    all_cards = tc.get("/api/v1/cards").json()
    assert all_cards["total"] == 3
    search_remote = tc.post("/api/v1/search", json={"query": "系统1 运行迅速"}).json()
    assert search_remote["total"] >= 1
    assert search_remote["hits"][0]["card"]["id"] == "card_REMOTE001"


def test_baidu_pan_open_api_auth_url_and_sync(client):
    tc, state = client
    tc.put(
        "/api/v1/settings",
        json={
            "sync": {
                "baidu_pan": {
                    "app_key": "test_baidu_app_key",
                    "secret_key": "test_baidu_secret_key",
                    "remote_dir": "/apps/KimIgnore",
                    "access_token": "fake_access_token_123456",
                }
            }
        },
    )

    auth = tc.get("/api/v1/sync/baidu/auth-url").json()
    assert "openapi.baidu.com/oauth/2.0/authorize" in auth["authorize_url"]
    assert "client_id=test_baidu_app_key" in auth["authorize_url"]
    assert auth["callback_url"] == "oob"
    assert "redirect_uri=oob" in auth["authorize_url"]

    # Create a local card and verify mocked Baidu Pan Open API uploads both the card and SQLite snapshot
    tc.post("/api/v1/inbox", data={"raw_text": "百度网盘 Open API 直传测试卡片。"})
    uploaded_paths: list[str] = []

    async def fake_upload(local_path: Path, remote_path: str):
        uploaded_paths.append(remote_path)
        return {"errno": 0, "path": remote_path}

    with (
        patch.object(state.baidu_client, "list_all_files", new_callable=AsyncMock, return_value=[]),
        patch.object(state.baidu_client, "upload_file", side_effect=fake_upload),
    ):
        res = tc.post("/api/v1/sync/baidu/now").json()
        assert res["ok"] is True
        assert res["uploaded_files"] >= 2
        assert any(p.endswith(".md") for p in uploaded_paths)
        assert "/apps/KimIgnore/backups/kimignore_snapshot.db" in uploaded_paths


def test_notion_notes_tree_assets_trash_and_cloud_sync(client, tmp_path: Path):
    tc, state = client

    # 1. Create root page and child page
    root = tc.post(
        "/api/v1/notes",
        json={"title": "2027 写作大纲", "icon": "📓", "content_md": "# 第一章\n- [ ] 完成初稿"},
    ).json()
    child = tc.post(
        "/api/v1/notes",
        json={"title": "案例收集", "icon": "📊", "parent_id": root["id"], "content_md": "| 案例 | 来源 |\n| --- | --- |\n| A | 书 |"},
    ).json()
    assert child["parent_id"] == root["id"]
    assert (state.vault_fs.vault_path / root["md_path"]).exists()

    # 2. Cycle prevention: cannot move root under its own child
    cycle_resp = tc.patch(f"/api/v1/notes/{root['id']}", json={"parent_id": child["id"]})
    assert cycle_resp.status_code == 400

    # 2b. Reorder siblings persists exact sort_order
    s2 = tc.post("/api/v1/notes", json={"title": "第二篇顶层"}).json()
    re_res = tc.post("/api/v1/notes/reorder", json={"parent_id": "", "ordered_ids": [s2["id"], root["id"]]}).json()
    assert re_res["ok"] is True
    top_ids = [n["id"] for n in tc.get("/api/v1/notes").json() if n["parent_id"] == ""]
    assert top_ids[:2] == [s2["id"], root["id"]]
    # Clean up extra test note before count checks below
    tc.delete(f"/api/v1/notes/{s2['id']}")
    tc.post("/api/v1/trash/empty")

    # 3. Upload pasted image asset for note
    png_bytes = _render_ebook_screenshot_with_highlight()
    img_res = tc.post("/api/v1/notes/assets", files={"image": ("clip.png", png_bytes, "image/png")}).json()
    assert img_res["url"].startswith("/vault/assets/")
    assert (state.vault_fs.vault_path / img_res["path"]).exists()

    # 4. Cloud sync pushes local notes and pulls remote note from another PC
    cloud_dir = tmp_path / "BaiduNotesSync"
    (cloud_dir / "notes").mkdir(parents=True, exist_ok=True)
    (cloud_dir / "notes" / "note_REMOTE_01.md").write_text(
        """---
id: "note_REMOTE_01"
title: "另一台电脑写的笔记"
icon: "🚀"
parent_id: ""
sort_order: 100
is_pinned: true
deleted_at: ""
created_at: "2026-12-21T21:00:00+08:00"
updated_at: "2026-12-21T21:10:00+08:00"
---

## 同步测试
- [x] 通过百度网盘双向同步成功
""",
        encoding="utf-8",
    )
    sync_res = tc.post("/api/v1/sync/cloud", json={"cloud_sync_dir": str(cloud_dir)}).json()
    assert sync_res["pulled_notes"] == 1
    assert (cloud_dir / root["md_path"]).exists()
    assert len(tc.get("/api/v1/notes").json()) == 3

    # 5. Soft delete root cascades to child -> both appear in trash -> restore -> empty trash
    del_res = tc.delete(f"/api/v1/notes/{root['id']}").json()
    assert del_res["trashed"] is True
    assert del_res["affected_count"] == 2
    assert len(tc.get("/api/v1/trash/notes").json()) == 2

    tc.post(f"/api/v1/trash/notes/{child['id']}/restore")
    restored_child = tc.get(f"/api/v1/notes/{child['id']}").json()
    assert restored_child["parent_id"] == ""  # orphan parent automatically cleared on restore

    emptied = tc.post("/api/v1/trash/empty").json()
    assert emptied["purged_count"] == 1
    assert not (state.vault_fs.vault_path / root["md_path"]).exists()


def test_notion_zip_batch_import_and_api_incremental_sync(client):
    import zipfile

    tc, state = client

    # ---- Channel A: Build a realistic Notion Export ZIP with 32-hex IDs, child page & embedded image ----
    png_bytes = _render_ebook_screenshot_with_highlight()
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "读书体系 11112222333344445555666677778888.md",
            "# 读书体系\n\n这是顶层父页面。\n",
        )
        zf.writestr(
            "读书体系 11112222333344445555666677778888/书页截图.png",
            png_bytes,
        )
        zf.writestr(
            "读书体系 11112222333344445555666677778888/增长笔记 aaaabbbbccccddddeeeeffff00001111.md",
            "# 增长笔记\n\n- [x] 提取核心模型\n\n![图示](%E4%B9%A6%E9%A1%B5%E6%88%AA%E5%9B%BE.png)\n",
        )
    zip_bytes = zip_buf.getvalue()

    res1 = tc.post(
        "/api/v1/notes/import/notion-zip",
        files={"file": ("notion_export.zip", zip_bytes, "application/zip")},
    ).json()
    assert res1["ok"] is True
    assert res1["imported"] == 2
    assert res1["images_saved"] == 1

    notes = tc.get("/api/v1/notes").json()
    by_title = {n["title"]: n for n in notes}
    assert "读书体系" in by_title
    assert "增长笔记" in by_title
    # Child page is accurately linked under parent page!
    assert by_title["增长笔记"]["parent_id"] == by_title["读书体系"]["id"]

    # Image link was localized to /vault/assets/...
    child_detail = tc.get(f"/api/v1/notes/{by_title['增长笔记']['id']}").json()
    assert "/vault/assets/" in child_detail["content_md"]

    # Re-importing the same ZIP is idempotent (0 duplicates!)
    res2 = tc.post(
        "/api/v1/notes/import/notion-zip",
        files={"file": ("notion_export.zip", zip_bytes, "application/zip")},
    ).json()
    assert res2["imported"] == 0
    assert res2["skipped"] == 2

    # ---- Channel B: Mocked Notion Official API incremental sync ----
    fake_search_resp = {
        "results": [
            {
                "id": "99998888-7777-6666-5555-444433332222",
                "last_edited_time": "2026-12-21T20:00:00.000Z",
                "icon": {"type": "emoji", "emoji": "🚀"},
                "parent": {"type": "workspace", "workspace": True},
                "properties": {"title": {"type": "title", "title": [{"plain_text": "Notion API 同步页"}]}},
            }
        ],
        "has_more": False,
    }
    fake_blocks_resp = {
        "results": [
            {
                "id": "blk-1",
                "type": "heading_2",
                "has_children": False,
                "heading_2": {"rich_text": [{"plain_text": "核心观点"}]},
            },
            {
                "id": "blk-2",
                "type": "to_do",
                "has_children": False,
                "to_do": {"checked": True, "rich_text": [{"plain_text": "完成增量同步"}]},
            },
        ],
        "has_more": False,
    }

    class _FakeResp:
        def __init__(self, data: dict):
            self.status_code = 200
            self._data = data
            self.text = ""

        def json(self):
            return self._data

    async def fake_post(self_client, url, **kwargs):
        return _FakeResp(fake_search_resp)

    async def fake_get(self_client, url, **kwargs):
        return _FakeResp(fake_blocks_resp)

    with (
        patch("httpx.AsyncClient.post", new=fake_post),
        patch("httpx.AsyncClient.get", new=fake_get),
    ):
        api_res1 = tc.post(
            "/api/v1/notes/sync/notion-api",
            json={"api_token": "ntn_fake_test_token"},
        ).json()
        assert api_res1["ok"] is True
        assert api_res1["imported"] == 1

        # Second sync with same last_edited_time skips unchanged page!
        api_res2 = tc.post("/api/v1/notes/sync/notion-api", json={}).json()
        assert api_res2["imported"] == 0
        assert api_res2["skipped"] == 1

    all_notes = tc.get("/api/v1/notes").json()
    synced = next(n for n in all_notes if n["title"] == "Notion API 同步页")
    assert synced["icon"] == "🚀"
    synced_detail = tc.get(f"/api/v1/notes/{synced['id']}").json()
    assert "## 核心观点" in synced_detail["content_md"]
    assert "- [x] 完成增量同步" in synced_detail["content_md"]


def test_global_search_across_notes_and_cards(client):
    tc, _state = client
    tc.post(
        "/api/v1/inbox",
        data={"raw_text": "关于复利思维与长期主义的一段电子书摘录。", "source_book": "纳瓦尔宝典"},
    )
    tc.post(
        "/api/v1/notes",
        json={
            "title": "复利笔记草稿",
            "content_md": "每天坚持输出高质量笔记，感受复利思维的力量。",
        },
    )

    res = tc.get("/api/v1/global-search", params={"q": "复利"}).json()
    assert res["total"] >= 2
    assert any(n["title"] == "复利笔记草稿" and "复利" in n["snippet"] for n in res["notes"])
    assert any("复利" in c["card"]["raw_text"] for c in res["cards"])








