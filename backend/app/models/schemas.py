"""Pydantic schemas for KimIgnore REST API & internal AI pipeline."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CardType = Literal["quote", "concept", "case", "spark"]
InputKind = Literal["text", "screenshot", "mixed"]
AIStatus = Literal["raw", "ocr_done", "embedded", "enriched", "deferred", "failed"]
LinkRelation = Literal["similar", "supports", "contrasts"]


class InboxResponse(BaseModel):
    card_id: str
    ai_status: AIStatus
    input_kind: InputKind
    deduplicated: bool = False
    image_path: str = ""
    md_path: str = ""
    created_at: str


class CardLinkItem(BaseModel):
    target_card_id: str
    target_title: str = ""
    relation: LinkRelation = "similar"
    reason: str = ""
    score: float = 0.0


class CardOut(BaseModel):
    id: str
    input_kind: InputKind
    card_type: CardType
    ai_status: AIStatus
    title: str
    raw_text: str
    user_note: str
    ocr_text: str
    highlight_text: str
    cleaned_text: str
    source_book: str
    image_path: str
    image_url: str = ""
    md_path: str
    tags: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    links: list[CardLinkItem] = Field(default_factory=list)
    user_pinned_meta: bool = False
    created_at: str
    updated_at: str


class CardListResponse(BaseModel):
    total: int
    items: list[CardOut]


class CardPatchRequest(BaseModel):
    title: str | None = None
    card_type: CardType | None = None
    user_note: str | None = None
    source_book: str | None = None
    tags: list[str] | None = None
    topics: list[str] | None = None


class SearchRequest(BaseModel):
    query: str
    limit: int = Field(default=20, ge=1, le=100)
    card_type: CardType | None = None
    source_book: str | None = None
    tag: str | None = None
    has_image: bool | None = None


class SearchHit(BaseModel):
    card: CardOut
    score: float
    fts_rank: int | None = None
    vec_rank: int | None = None
    vec_similarity: float | None = None


class SearchResponse(BaseModel):
    query: str
    total: int
    hits: list[SearchHit]


class TopicSummaryOut(BaseModel):
    slug: str
    title: str
    summary: str
    card_count: int
    dirty: bool
    md_path: str
    updated_at: str


class TopicDetailOut(TopicSummaryOut):
    markdown_content: str
    cards: list[CardOut] = Field(default_factory=list)


class WritingAmmoRequest(BaseModel):
    prompt: str = Field(..., min_length=1, description="Writing topic, outline, or draft paragraph")
    limit: int = Field(default=24, ge=4, le=60)


class WritingAmmoResponse(BaseModel):
    prompt: str
    sparks: list[SearchHit] = Field(default_factory=list)
    concepts: list[SearchHit] = Field(default_factory=list)
    cases: list[SearchHit] = Field(default_factory=list)
    quotes: list[SearchHit] = Field(default_factory=list)
    related_topics: list[TopicSummaryOut] = Field(default_factory=list)


class SettingsPatchRequest(BaseModel):
    current_book: str | None = None
    hotkey: str | None = None
    ui_view_mode: str | None = None
    ui_theme: str | None = None
    ui_font_family: str | None = None
    ui_font_custom: str | None = None
    ui_font_size: int | None = None
    topic_min_cards: int | None = None
    topic_refresh_delta: int | None = None
    llm: dict | None = None
    sync: dict | None = None


class NoteCreateRequest(BaseModel):
    title: str = "未命名笔记"
    icon: str = "📝"
    parent_id: str = ""
    content_md: str = ""
    is_pinned: bool = False


class NotePatchRequest(BaseModel):
    title: str | None = None
    icon: str | None = None
    parent_id: str | None = None
    content_md: str | None = None
    sort_order: int | None = None
    is_pinned: bool | None = None


class NoteSummaryOut(BaseModel):
    id: str
    parent_id: str
    title: str
    icon: str
    sort_order: int
    is_pinned: bool
    md_path: str
    external_id: str = ""
    deleted_at: str = ""
    created_at: str
    updated_at: str


class NoteDetailOut(NoteSummaryOut):
    content_md: str

