"""FastAPI application entrypoint, lifecycle hooks, WebSocket hub, and static vault serving."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.config import ConfigManager
from app.db.database import Database
from app.services.baidu_pan import BaiduPanClient, BaiduPanSyncService
from app.services.embed_engine import LocalEmbeddingEngine
from app.services.notion_import import NotionImportService
from app.services.ocr_engine import LocalOCREngine
from app.services.search import HybridSearchService
from app.services.vault_fs import VaultFS
from app.services.vault_sync import CloudSyncService
from app.workers.drop_watcher import InboxDropWatcher
from app.workers.queue_worker import QueueWorker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("kimignore")


class WebSocketHub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)


class AppState:
    def __init__(self, vault_dir: str | Path | None = None) -> None:
        self.config_manager = ConfigManager(vault_dir=vault_dir)
        cfg = self.config_manager.config
        self.db = Database(cfg.db_path)
        self.vault_fs = VaultFS(cfg.vault_path)
        self.ocr_engine = LocalOCREngine()
        self.embed_engine = LocalEmbeddingEngine(cfg.embedding.model_name, cfg.models_cache_dir)
        self.search_service = HybridSearchService(self.db, self.embed_engine)
        self.ws_hub = WebSocketHub()
        self.worker = QueueWorker(
            db=self.db,
            vault_fs=self.vault_fs,
            ocr_engine=self.ocr_engine,
            embed_engine=self.embed_engine,
            config_manager=self.config_manager,
            on_event=self.ws_hub.broadcast,
        )
        self.drop_watcher = InboxDropWatcher(
            db=self.db,
            vault_fs=self.vault_fs,
            config_manager=self.config_manager,
            wake_worker=self.worker.wake,
        )
        self.cloud_sync = CloudSyncService(
            db=self.db,
            vault_fs=self.vault_fs,
            config_manager=self.config_manager,
            wake_worker=self.worker.wake,
            ingest_drop_file=self.drop_watcher._ingest_path_safe,
        )
        self.baidu_client = BaiduPanClient(self.config_manager)
        self.baidu_sync = BaiduPanSyncService(self.baidu_client, self.cloud_sync, self.config_manager)
        self.notion_import = NotionImportService(self.db, self.vault_fs, self.config_manager)


app_state: AppState = AppState()


def create_app(vault_dir: str | Path | None = None, start_worker: bool = True) -> FastAPI:
    global app_state
    if vault_dir is not None:
        app_state = AppState(vault_dir=vault_dir)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if start_worker:
            app_state.worker.start()
            app_state.drop_watcher.start()
            cfg = app_state.config_manager.config
            if cfg.sync.cloud_sync_dir.strip() and cfg.sync.auto_sync_on_startup:
                import asyncio

                asyncio.create_task(asyncio.to_thread(app_state.cloud_sync.sync_now))
        try:
            yield
        finally:
            if start_worker:
                app_state.drop_watcher.stop()
                await app_state.worker.stop()

    app = FastAPI(
        title="KimIgnore Local AI Knowledge Base",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)

    # Serve original screenshots under /vault/assets/...
    assets_dir = app_state.config_manager.config.assets_dir
    assets_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/vault/assets", StaticFiles(directory=str(assets_dir)), name="vault-assets")

    @app.websocket("/ws/events")
    async def ws_events(ws: WebSocket):
        await app_state.ws_hub.connect(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            app_state.ws_hub.disconnect(ws)

    # Serve built frontend SPA when frontend/dist exists (single-command self-contained mode)
    frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if frontend_dist.exists() and (frontend_dist / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend-spa")

    return app


app = create_app()
