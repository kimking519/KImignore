"""Configuration management for KimIgnore (backed by vault/config.yaml)."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

DEFAULT_VAULT_DIR = Path(__file__).resolve().parents[2] / "vault"


class ProviderProfile(BaseModel):
    name: str
    base_url: str = ""
    api_key: str = ""
    model: str = ""


def default_providers() -> dict[str, ProviderProfile]:
    return {
        "deepseek": ProviderProfile(
            name="DeepSeek",
            base_url="https://api.deepseek.com/v1",
            model="deepseek-chat",
        ),
        "kimi": ProviderProfile(
            name="Kimi (Moonshot)",
            base_url="https://api.moonshot.cn/v1",
            model="moonshot-v1-8k",
        ),
        "gemini": ProviderProfile(
            name="Gemini (Google)",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai",
            model="gemini-2.5-flash",
        ),
        "qwen": ProviderProfile(
            name="通义千问 (DashScope)",
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            model="qwen-plus",
        ),
        "openai": ProviderProfile(
            name="OpenAI",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
        ),
        "custom": ProviderProfile(
            name="自定义 (Custom)",
            base_url="http://127.0.0.1:8000/v1",
            model="",
        ),
    }


class LLMSettings(BaseModel):
    enabled: bool = True
    active_provider: str = "deepseek"
    base_url: str = "https://api.deepseek.com/v1"
    api_key: str = ""
    model: str = "deepseek-chat"
    timeout_seconds: float = 45.0
    temperature: float = 0.2
    providers: dict[str, ProviderProfile] = Field(default_factory=default_providers)

    def ensure_providers_synced(self) -> None:
        defaults = default_providers()
        for pid, prof in defaults.items():
            if pid not in self.providers:
                self.providers[pid] = prof
        if self.active_provider not in self.providers:
            self.active_provider = "deepseek"
        # Migrate legacy top-level key/url if active provider has no key yet
        active = self.providers[self.active_provider]
        if self.api_key and not active.api_key:
            matched_id = self.active_provider
            for pid, prof in self.providers.items():
                if prof.base_url and prof.base_url.rstrip("/") == self.base_url.rstrip("/"):
                    matched_id = pid
                    break
            self.active_provider = matched_id
            target = self.providers[matched_id]
            target.base_url = self.base_url or target.base_url
            target.api_key = self.api_key
            target.model = self.model or target.model
        # Mirror active provider to top-level fields so downstream LLM client works seamlessly
        active = self.providers[self.active_provider]
        self.base_url = active.base_url
        self.api_key = active.api_key
        self.model = active.model


class EmbeddingSettings(BaseModel):
    model_name: str = "BAAI/bge-small-zh-v1.5"
    cache_dir: str = ""


class BaiduPanSettings(BaseModel):
    app_key: str = ""
    secret_key: str = ""
    remote_dir: str = "/apps/KimIgnore"
    access_token: str = ""
    refresh_token: str = ""
    expires_at: int = 0
    last_sync_at: str = ""


class NotionSyncSettings(BaseModel):
    api_token: str = ""
    overwrite_local: bool = False
    last_sync_at: str = ""


class SyncSettings(BaseModel):
    enable_lan: bool = True
    lan_token: str = Field(default_factory=lambda: secrets.token_urlsafe(18))
    cloud_sync_dir: str = ""
    auto_sync_on_startup: bool = True
    last_cloud_sync_at: str = ""
    baidu_pan: BaiduPanSettings = Field(default_factory=BaiduPanSettings)
    notion: NotionSyncSettings = Field(default_factory=NotionSyncSettings)


class AppConfig(BaseModel):
    vault_dir: str = str(DEFAULT_VAULT_DIR)
    host: str = "127.0.0.1"
    port: int = 8765
    current_book: str = ""
    hotkey: str = "alt+space"
    ui_view_mode: str = "grid"
    ui_theme: str = "dark"
    ui_font_family: str = "system"
    ui_font_custom: str = ""
    ui_font_size: int = 15
    topic_min_cards: int = 3
    topic_refresh_delta: int = 2
    llm: LLMSettings = Field(default_factory=LLMSettings)
    embedding: EmbeddingSettings = Field(default_factory=EmbeddingSettings)
    sync: SyncSettings = Field(default_factory=SyncSettings)

    @property
    def vault_path(self) -> Path:
        return Path(self.vault_dir).resolve()

    @property
    def db_path(self) -> Path:
        return self.vault_path / "kimignore.db"

    @property
    def config_file(self) -> Path:
        return self.vault_path / "config.yaml"

    @property
    def assets_dir(self) -> Path:
        return self.vault_path / "assets"

    @property
    def cards_dir(self) -> Path:
        return self.vault_path / "cards"

    @property
    def topics_dir(self) -> Path:
        return self.vault_path / "topics"

    @property
    def notes_dir(self) -> Path:
        return self.vault_path / "notes"

    @property
    def inbox_drop_dir(self) -> Path:
        return self.vault_path / "inbox_drop"

    @property
    def models_cache_dir(self) -> Path:
        if self.embedding.cache_dir:
            return Path(self.embedding.cache_dir).resolve()
        return self.vault_path / ".models"

    def ensure_dirs(self) -> None:
        for d in (
            self.vault_path,
            self.assets_dir,
            self.cards_dir,
            self.topics_dir,
            self.notes_dir,
            self.inbox_drop_dir,
            self.models_cache_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


class ConfigManager:
    """Thread-safe singleton-like config loader/saver backed by vault/config.yaml."""

    def __init__(self, vault_dir: str | Path | None = None) -> None:
        env_vault = os.environ.get("KIMIGNORE_VAULT_DIR")
        resolved_vault = Path(vault_dir or env_vault or DEFAULT_VAULT_DIR).resolve()
        self._vault_dir = resolved_vault
        self._config: AppConfig = self._load_or_create()

    def _load_or_create(self) -> AppConfig:
        self._vault_dir.mkdir(parents=True, exist_ok=True)
        cfg_file = self._vault_dir / "config.yaml"
        if cfg_file.exists():
            raw = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
            raw["vault_dir"] = str(self._vault_dir)
            cfg = AppConfig.model_validate(raw)
        else:
            cfg = AppConfig(vault_dir=str(self._vault_dir))
            self._write_yaml(cfg)
        cfg.llm.ensure_providers_synced()
        cfg.ensure_dirs()
        return cfg

    def _write_yaml(self, cfg: AppConfig) -> None:
        data = cfg.model_dump(exclude={"vault_dir"})
        cfg.config_file.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )

    @property
    def config(self) -> AppConfig:
        return self._config

    def update(self, patch: dict[str, Any]) -> AppConfig:
        current = self._config.model_dump()
        for key, value in patch.items():
            if key == "llm" and isinstance(value, dict):
                cur_llm = current["llm"]
                # Deep-merge providers dict so each provider retains its own api_key/url/model
                if "providers" in value and isinstance(value["providers"], dict):
                    cur_provs = cur_llm.setdefault("providers", {})
                    for pid, pdata in value["providers"].items():
                        if not isinstance(pdata, dict):
                            continue
                        existing = cur_provs.get(pid, {"name": pid, "base_url": "", "api_key": "", "model": ""})
                        for pk, pv in pdata.items():
                            if pv is None:
                                continue
                            if pk == "api_key" and "****" in str(pv):
                                continue
                            existing[pk] = pv
                        cur_provs[pid] = existing
                for lk, lv in value.items():
                    if lk == "providers" or lv is None:
                        continue
                    if lk == "api_key" and "****" in str(lv):
                        continue
                    cur_llm[lk] = lv
                # If caller patched flat llm fields (legacy/tests), sync into active provider too
                active_pid = cur_llm.get("active_provider", "deepseek")
                if active_pid in cur_llm.get("providers", {}):
                    ap = cur_llm["providers"][active_pid]
                    if "providers" not in value:
                        if "base_url" in value and value["base_url"] is not None:
                            ap["base_url"] = value["base_url"]
                        if "api_key" in value and value["api_key"] is not None and "****" not in str(value["api_key"]):
                            ap["api_key"] = value["api_key"]
                        if "model" in value and value["model"] is not None:
                            ap["model"] = value["model"]
            elif key == "sync" and isinstance(value, dict):
                cur_sync = current["sync"]
                if "baidu_pan" in value and isinstance(value["baidu_pan"], dict):
                    cur_bp = cur_sync.setdefault("baidu_pan", {})
                    for bk, bv in value["baidu_pan"].items():
                        if bv is None:
                            continue
                        if bk in ("secret_key", "access_token", "refresh_token") and "****" in str(bv):
                            continue
                        cur_bp[bk] = bv
                if "notion" in value and isinstance(value["notion"], dict):
                    cur_nt = cur_sync.setdefault("notion", {})
                    for nk, nv in value["notion"].items():
                        if nv is None:
                            continue
                        if nk == "api_token" and "****" in str(nv):
                            continue
                        cur_nt[nk] = nv
                for sk, sv in value.items():
                    if sk in ("baidu_pan", "notion") or sv is None:
                        continue
                    cur_sync[sk] = sv
            elif isinstance(value, dict) and isinstance(current.get(key), dict):
                current[key].update({k: v for k, v in value.items() if v is not None})
            elif value is not None:
                current[key] = value
        current["vault_dir"] = str(self._vault_dir)
        self._config = AppConfig.model_validate(current)
        self._config.llm.ensure_providers_synced()
        self._config.ensure_dirs()
        self._write_yaml(self._config)
        return self._config
