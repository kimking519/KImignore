export type CardType = "quote" | "concept" | "case" | "spark";
export type AIStatus = "raw" | "ocr_done" | "embedded" | "enriched" | "deferred" | "failed";

export interface CardLinkItem {
  target_card_id: string;
  target_title: string;
  relation: "similar" | "supports" | "contrasts";
  reason: string;
  score: number;
}

export interface CardOut {
  id: string;
  input_kind: "text" | "screenshot" | "mixed";
  card_type: CardType;
  ai_status: AIStatus;
  title: string;
  raw_text: string;
  user_note: string;
  ocr_text: string;
  highlight_text: string;
  cleaned_text: string;
  source_book: string;
  image_path: string;
  image_url: string;
  md_path: string;
  tags: string[];
  topics: string[];
  links: CardLinkItem[];
  user_pinned_meta: boolean;
  created_at: string;
  updated_at: string;
}

export interface SearchHit {
  card: CardOut;
  score: number;
  fts_rank: number | null;
  vec_rank: number | null;
  vec_similarity: number | null;
}

export interface TopicSummary {
  slug: string;
  title: string;
  summary: string;
  card_count: number;
  dirty: boolean;
  md_path: string;
  updated_at: string;
}

export interface TopicDetail extends TopicSummary {
  markdown_content: string;
  cards: CardOut[];
}

export interface WritingAmmoResponse {
  prompt: string;
  sparks: SearchHit[];
  concepts: SearchHit[];
  cases: SearchHit[];
  quotes: SearchHit[];
  related_topics: TopicSummary[];
}

export interface HealthInfo {
  status: string;
  vault_dir: string;
  llm_enabled?: boolean;
  llm_configured: boolean;
  llm_model: string;
  cards_count: number;
  notes_count?: number;
  trash_count: number;
  topics_count: number;
  pending_jobs: number;
}

export interface ProviderProfile {
  name: string;
  base_url: string;
  api_key: string;
  api_key_set?: boolean;
  model: string;
}

export interface BaiduPanSettings {
  app_key: string;
  secret_key: string;
  secret_key_set?: boolean;
  remote_dir: string;
  authorized?: boolean;
  last_sync_at: string;
}

export interface NotionSyncSettings {
  api_token: string;
  api_token_set?: boolean;
  overwrite_local: boolean;
  last_sync_at: string;
}

export interface AppSettings {
  vault_dir: string;
  current_book: string;
  hotkey: string;
  ui_view_mode?: "grid" | "list";
  ui_theme?: "dark" | "light";
  ui_font_family?: string;
  ui_font_custom?: string;
  ui_font_size?: number;
  topic_min_cards: number;
  topic_refresh_delta: number;
  llm: {
    enabled?: boolean;
    active_provider: string;
    base_url: string;
    api_key: string;
    api_key_set?: boolean;
    model: string;
    timeout_seconds: number;
    temperature: number;
    providers: Record<string, ProviderProfile>;
  };
  sync: {
    enable_lan: boolean;
    lan_token: string;
    cloud_sync_dir: string;
    auto_sync_on_startup: boolean;
    last_cloud_sync_at: string;
    baidu_pan: BaiduPanSettings;
    notion?: NotionSyncSettings;
  };
}

export interface GlobalSearchNoteHit {
  id: string;
  parent_id: string;
  title: string;
  icon: string;
  snippet: string;
  updated_at: string;
}

export interface GlobalSearchCardHit {
  card: CardOut;
  score: number;
  snippet: string;
}

export interface GlobalSearchResponse {
  query: string;
  notes: GlobalSearchNoteHit[];
  cards: GlobalSearchCardHit[];
  total: number;
}

export interface NoteSummary {
  id: string;
  parent_id: string;
  title: string;
  icon: string;
  sort_order: number;
  is_pinned: boolean;
  md_path: string;
  external_id?: string;
  deleted_at: string;
  created_at: string;
  updated_at: string;
}

export interface NoteDetail extends NoteSummary {
  content_md: string;
}

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => reqJson<HealthInfo>("/api/v1/health"),

  ingest: async (params: {
    raw_text?: string;
    user_note?: string;
    source_book?: string;
    image?: File | Blob | null;
  }) => {
    const fd = new FormData();
    if (params.raw_text) fd.append("raw_text", params.raw_text);
    if (params.user_note) fd.append("user_note", params.user_note);
    if (params.source_book) fd.append("source_book", params.source_book);
    if (params.image) {
      const file =
        params.image instanceof File
          ? params.image
          : new File([params.image], "paste.png", { type: params.image.type || "image/png" });
      fd.append("image", file);
    }
    return reqJson<{
      card_id: string;
      ai_status: AIStatus;
      deduplicated: boolean;
      created_at: string;
    }>("/api/v1/inbox", { method: "POST", body: fd });
  },

  listCards: (params?: {
    limit?: number;
    card_type?: string;
    source_book?: string;
    tag?: string;
    topic?: string;
  }) => {
    const q = new URLSearchParams();
    q.set("limit", String(params?.limit ?? 60));
    if (params?.card_type) q.set("card_type", params.card_type);
    if (params?.source_book) q.set("source_book", params.source_book);
    if (params?.tag) q.set("tag", params.tag);
    if (params?.topic) q.set("topic", params.topic);
    return reqJson<{ total: number; items: CardOut[] }>(`/api/v1/cards?${q.toString()}`);
  },

  getCard: (id: string) => reqJson<CardOut>(`/api/v1/cards/${id}`),

  patchCard: (
    id: string,
    patch: {
      title?: string;
      card_type?: CardType;
      user_note?: string;
      source_book?: string;
      tags?: string[];
    }
  ) =>
    reqJson<CardOut>(`/api/v1/cards/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),

  deleteCard: (id: string) =>
    reqJson<{ trashed: boolean; card_id: string }>(`/api/v1/cards/${id}`, { method: "DELETE" }),

  listTrash: () => reqJson<{ total: number; items: CardOut[] }>("/api/v1/trash"),

  restoreTrash: (id: string) =>
    reqJson<{ restored: boolean; card_id: string }>(`/api/v1/trash/${id}/restore`, {
      method: "POST",
    }),

  purgeTrashCard: (id: string) =>
    reqJson<{ purged: boolean; card_id: string }>(`/api/v1/trash/${id}`, {
      method: "DELETE",
    }),

  emptyTrash: () =>
    reqJson<{ emptied: boolean; purged_count: number }>("/api/v1/trash/empty", {
      method: "POST",
    }),

  globalSearch: (q: string, limit = 20) =>
    reqJson<GlobalSearchResponse>(
      `/api/v1/global-search?q=${encodeURIComponent(q)}&limit=${limit}`
    ),

  search: (query: string, filters?: { card_type?: string; tag?: string; source_book?: string }) =>
    reqJson<{ query: string; total: number; hits: SearchHit[] }>("/api/v1/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query,
        limit: 30,
        card_type: filters?.card_type || undefined,
        tag: filters?.tag || undefined,
        source_book: filters?.source_book || undefined,
      }),
    }),

  writingAmmo: (prompt: string) =>
    reqJson<WritingAmmoResponse>("/api/v1/writing/ammo", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt, limit: 30 }),
    }),

  listTopics: () => reqJson<TopicSummary[]>("/api/v1/topics"),
  getTopic: (slug: string) => reqJson<TopicDetail>(`/api/v1/topics/${slug}`),
  refreshTopic: (slug: string) =>
    reqJson<{ queued: boolean }>(`/api/v1/topics/${slug}/refresh`, { method: "POST" }),

  listTags: () => reqJson<{ name: string; usage_count: number }[]>("/api/v1/tags"),
  listBooks: () => reqJson<{ name: string; card_count: number }[]>("/api/v1/books"),

  getSettings: () => reqJson<AppSettings>("/api/v1/settings"),
  updateSettings: (patch: Record<string, unknown>) =>
    reqJson<{ updated: boolean; resumed_deferred_jobs: number }>("/api/v1/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),
  fetchModels: (params: { provider?: string; base_url?: string; api_key?: string }) =>
    reqJson<{ models: string[]; count: number }>("/api/v1/settings/models", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    }),
  syncCloud: (cloud_sync_dir?: string) =>
    reqJson<{
      ok: boolean;
      pulled_cards: number;
      pulled_topics: number;
      pulled_assets: number;
      ingested_drops: number;
      pushed_files: number;
      backup_snapshot: string;
      synced_at: string;
    }>("/api/v1/sync/cloud", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cloud_sync_dir ? { cloud_sync_dir } : {}),
    }),
  getBaiduAuthUrl: (appKey?: string) => {
    const q = appKey ? `?app_key=${encodeURIComponent(appKey)}` : "";
    return reqJson<{ authorize_url: string; callback_url: string }>(`/api/v1/sync/baidu/auth-url${q}`);
  },
  exchangeBaiduCode: (code: string) =>
    reqJson<{ authorized: boolean; expires_at: number }>("/api/v1/sync/baidu/exchange", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    }),
  syncBaiduNow: () =>
    reqJson<{
      ok: boolean;
      remote_dir: string;
      downloaded_files: number;
      pulled_cards: number;
      pulled_notes?: number;
      ingested_drops: number;
      uploaded_files: number;
      synced_at: string;
    }>("/api/v1/sync/baidu/now", { method: "POST" }),

  // Notion-like Notes API
  listNotes: (q?: string) => {
    const qs = q ? `?q=${encodeURIComponent(q)}` : "";
    return reqJson<NoteSummary[]>(`/api/v1/notes${qs}`);
  },
  createNote: (body: { title?: string; icon?: string; parent_id?: string; content_md?: string }) =>
    reqJson<NoteDetail>("/api/v1/notes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  getNote: (id: string) => reqJson<NoteDetail>(`/api/v1/notes/${id}`),
  patchNote: (
    id: string,
    patch: {
      title?: string;
      icon?: string;
      parent_id?: string;
      content_md?: string;
      is_pinned?: boolean;
      sort_order?: number;
    }
  ) =>
    reqJson<NoteDetail>(`/api/v1/notes/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),
  deleteNote: (id: string) =>
    reqJson<{ trashed: boolean; note_id: string; affected_count: number }>(`/api/v1/notes/${id}`, {
      method: "DELETE",
    }),
  reorderNotes: (parent_id: string, ordered_ids: string[]) =>
    reqJson<{ ok: boolean; parent_id: string; count: number }>("/api/v1/notes/reorder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ parent_id, ordered_ids }),
    }),
  uploadNoteImage: async (file: File | Blob) => {
    const fd = new FormData();
    const f =
      file instanceof File
        ? file
        : new File([file], "note_paste.png", { type: file.type || "image/png" });
    fd.append("image", f);
    return reqJson<{ url: string; path: string }>("/api/v1/notes/assets", {
      method: "POST",
      body: fd,
    });
  },
  listTrashNotes: () => reqJson<NoteSummary[]>("/api/v1/trash/notes"),
  restoreTrashNote: (id: string) =>
    reqJson<{ restored: boolean; note_id: string }>(`/api/v1/trash/notes/${id}/restore`, {
      method: "POST",
    }),
  purgeTrashNote: (id: string) =>
    reqJson<{ purged: boolean; note_id: string }>(`/api/v1/trash/notes/${id}`, {
      method: "DELETE",
    }),

  importNotionZip: async (file: File, overwriteLocal = false) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("overwrite_local", String(overwriteLocal));
    return reqJson<{
      ok: boolean;
      total_found: number;
      imported: number;
      updated: number;
      skipped: number;
      images_saved: number;
    }>("/api/v1/notes/import/notion-zip", { method: "POST", body: fd });
  },

  syncNotionApi: (params: { api_token?: string; overwrite_local?: boolean }) =>
    reqJson<{
      ok: boolean;
      total_found: number;
      imported: number;
      updated: number;
      skipped: number;
      images_saved: number;
      synced_at: string;
    }>("/api/v1/notes/sync/notion-api", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    }),
};

export function connectEventsWS(onEvent: (data: Record<string, unknown>) => void): () => void {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = `${proto}//${window.location.host}/ws/events`;
  let ws: WebSocket | null = null;
  let closed = false;
  let timer: number | undefined;

  const connect = () => {
    if (closed) return;
    ws = new WebSocket(wsUrl);
    ws.onmessage = (ev) => {
      try {
        onEvent(JSON.parse(ev.data));
      } catch {
        // ignore non-JSON
      }
    };
    ws.onclose = () => {
      if (!closed) {
        timer = window.setTimeout(connect, 3000);
      }
    };
  };

  connect();
  return () => {
    closed = true;
    if (timer) window.clearTimeout(timer);
    ws?.close();
  };
}
