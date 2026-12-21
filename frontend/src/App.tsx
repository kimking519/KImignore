import React, { useCallback, useEffect, useState } from "react";
import {
  BarChart3,
  BookMarked,
  BookOpen,
  Brain,
  Cloud,
  Feather,
  FileText,
  Image as ImageIcon,
  Layers,
  LayoutGrid,
  Lightbulb,
  List,
  Moon,
  Quote,
  Search,
  Settings,
  Sparkles,
  Sun,
  Tag,
  Trash2,
  X,
} from "lucide-react";
import {
  api,
  CardOut,
  CardType,
  connectEventsWS,
  HealthInfo,
  NoteSummary,
  TopicSummary,
} from "./api/client";
import { CardDetailDrawer } from "./components/CardDetailDrawer";
import { MobileCaptureView } from "./components/MobileCaptureView";
import { NotesWorkspace } from "./components/NotesWorkspace";
import { QuickCaptureBox } from "./components/QuickCaptureBox";
import { SettingsModal } from "./components/SettingsModal";
import { GlobalSearchModal } from "./components/GlobalSearchModal";
import { PageFindBar } from "./components/PageFindBar";
import { TopicWikiView } from "./components/TopicWikiView";
import { TrashView } from "./components/TrashView";
import { WritingStudioView } from "./components/WritingStudioView";
import { applyGlobalFont, initGlobalFontFromCache } from "./utils/fonts";

type TabKey = "cards" | "notes" | "topics" | "writing" | "trash";
type ViewMode = "grid" | "list";
type ThemeMode = "dark" | "light";

const ZOOM_STORAGE_KEY = "kimignore_ui_zoom";
const VIEW_MODE_STORAGE_KEY = "kimignore_view_mode";
const THEME_STORAGE_KEY = "kimignore_theme";

function formatLocalSyncTime(iso: string): { short: string; full: string } | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) {
    const clean = iso.slice(0, 19).replace("T", " ");
    return { short: clean.slice(5, 16), full: clean };
  }
  const pad = (n: number) => String(n).padStart(2, "0");
  const yyyy = d.getFullYear();
  const mm = pad(d.getMonth() + 1);
  const dd = pad(d.getDate());
  const hh = pad(d.getHours());
  const mi = pad(d.getMinutes());
  const ss = pad(d.getSeconds());
  const now = new Date();
  const isToday =
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate();
  return {
    short: isToday ? `${hh}:${mi}` : `${mm}-${dd} ${hh}:${mi}`,
    full: `${yyyy}-${mm}-${dd} ${hh}:${mi}:${ss}`,
  };
}

const TYPE_META: Record<CardType, { label: string; cls: string; icon: React.ComponentType<{ className?: string }> }> = {
  spark: {
    label: "灵感",
    cls: "bg-amber-500/15 text-amber-400 border border-amber-500/30",
    icon: Lightbulb,
  },
  concept: {
    label: "概念",
    cls: "bg-sky-500/15 text-sky-400 border border-sky-500/30",
    icon: Brain,
  },
  case: {
    label: "案例",
    cls: "bg-emerald-500/15 text-emerald-400 border border-emerald-500/30",
    icon: BarChart3,
  },
  quote: {
    label: "金句",
    cls: "bg-rose-500/15 text-rose-400 border border-rose-500/30",
    icon: Quote,
  },
};

const STATUS_BADGE: Record<string, { text: string; cls: string }> = {
  raw: { text: "排队识别中", cls: "bg-zinc-500/15 text-[var(--text-secondary)]" },
  ocr_done: { text: "向量化中", cls: "bg-sky-500/15 text-sky-400" },
  embedded: { text: "AI 整编中", cls: "bg-indigo-500/15 text-indigo-400" },
  deferred: { text: "本地可搜", cls: "bg-amber-500/15 text-amber-400" },
  enriched: { text: "已整编", cls: "bg-emerald-500/15 text-emerald-400" },
  failed: { text: "整编异常", cls: "bg-red-500/15 text-red-400" },
};

export default function App() {
  const mode = new URLSearchParams(window.location.search).get("mode");
  const isQuickMode = mode === "quick";
  const isMobileMode = mode === "mobile";

  const [theme, setTheme] = useState<ThemeMode>(() =>
    localStorage.getItem(THEME_STORAGE_KEY) === "light" ? "light" : "dark"
  );

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem(THEME_STORAGE_KEY, theme);
  }, [theme]);

  useEffect(() => {
    initGlobalFontFromCache();
  }, []);

  if (isMobileMode) {
    return <MobileCaptureView />;
  }

  const [tab, setTab] = useState<TabKey>("cards");
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [currentBook, setCurrentBook] = useState("");
  const [cloudSyncDir, setCloudSyncDir] = useState("");
  const [baiduAuthorized, setBaiduAuthorized] = useState(false);
  const [lastSyncAt, setLastSyncAt] = useState("");
  const [syncingCloud, setSyncingCloud] = useState(false);
  const [cards, setCards] = useState<CardOut[]>([]);
  const [trashItems, setTrashItems] = useState<CardOut[]>([]);
  const [trashNotes, setTrashNotes] = useState<NoteSummary[]>([]);
  const [topics, setTopics] = useState<TopicSummary[]>([]);
  const [tags, setTags] = useState<{ name: string; usage_count: number }[]>([]);
  const [books, setBooks] = useState<{ name: string; card_count: number }[]>([]);
  const [zoomToast, setZoomToast] = useState("");

  // Global Ctrl + Plus / Minus / 0 zoom controller (persisted across sessions)
  useEffect(() => {
    const saved = Number(localStorage.getItem(ZOOM_STORAGE_KEY) || "100");
    let currentZoom = Number.isFinite(saved) && saved >= 70 && saved <= 160 ? saved : 100;
    document.documentElement.style.zoom = `${currentZoom}%`;

    let hideTimer: number | undefined;
    const applyZoom = (next: number) => {
      currentZoom = Math.min(160, Math.max(70, next));
      document.documentElement.style.zoom = `${currentZoom}%`;
      localStorage.setItem(ZOOM_STORAGE_KEY, String(currentZoom));
      setZoomToast(`缩放 ${currentZoom}%（Ctrl+0 重置）`);
      if (hideTimer) window.clearTimeout(hideTimer);
      hideTimer = window.setTimeout(() => setZoomToast(""), 1400);
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      if (e.key.toLowerCase() === "f") {
        e.preventDefault();
        if (e.shiftKey) {
          setGlobalSearchOpen(false);
          setPageFindOpen(true);
        } else {
          setPageFindOpen(false);
          setGlobalSearchOpen(true);
        }
        return;
      }
      if (e.key === "=" || e.key === "+" || e.code === "Equal" || e.code === "NumpadAdd") {
        e.preventDefault();
        applyZoom(currentZoom + 10);
      } else if (e.key === "-" || e.key === "_" || e.code === "Minus" || e.code === "NumpadSubtract") {
        e.preventDefault();
        applyZoom(currentZoom - 10);
      } else if (e.key === "0" || e.code === "Digit0" || e.code === "Numpad0") {
        e.preventDefault();
        applyZoom(100);
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      if (hideTimer) window.clearTimeout(hideTimer);
    };
  }, []);

  // Filters & search
  const [searchQuery, setSearchQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState<string>("");
  const [tagFilter, setTagFilter] = useState<string>("");
  const [bookFilter, setBookFilter] = useState<string>("");
  const [viewMode, setViewMode] = useState<ViewMode>(() =>
    localStorage.getItem(VIEW_MODE_STORAGE_KEY) === "list" ? "list" : "grid"
  );
  const [searching, setSearching] = useState(false);

  const toggleViewMode = (next: ViewMode) => {
    setViewMode(next);
    localStorage.setItem(VIEW_MODE_STORAGE_KEY, next);
    void api.updateSettings({ ui_view_mode: next }).catch(() => {});
  };

  const toggleTheme = () => {
    setTheme((prev) => {
      const next: ThemeMode = prev === "dark" ? "light" : "dark";
      void api.updateSettings({ ui_theme: next }).catch(() => {});
      return next;
    });
  };

  // Modals / Drawers
  const [selectedCard, setSelectedCard] = useState<CardOut | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [globalSearchOpen, setGlobalSearchOpen] = useState(false);
  const [pageFindOpen, setPageFindOpen] = useState(false);
  const [jumpNote, setJumpNote] = useState<{ id: string; nonce: number }>({ id: "", nonce: 0 });

  const loadMetadata = useCallback(async () => {
    try {
      const [h, s, tList, tgList, bList, trRes, trNotes] = await Promise.all([
        api.health(),
        api.getSettings(),
        api.listTopics(),
        api.listTags(),
        api.listBooks(),
        api.listTrash(),
        api.listTrashNotes(),
      ]);
      setHealth(h);
      setCurrentBook(s.current_book || "");
      if (s.ui_view_mode === "list" || s.ui_view_mode === "grid") {
        setViewMode(s.ui_view_mode);
        localStorage.setItem(VIEW_MODE_STORAGE_KEY, s.ui_view_mode);
      }
      if (s.ui_theme === "dark" || s.ui_theme === "light") {
        setTheme(s.ui_theme);
        localStorage.setItem(THEME_STORAGE_KEY, s.ui_theme);
      }
      if (s.ui_font_family) {
        applyGlobalFont(s.ui_font_family, s.ui_font_custom || "", s.ui_font_size || 15);
      }
      setCloudSyncDir(s.sync.cloud_sync_dir || "");
      setBaiduAuthorized(Boolean(s.sync.baidu_pan?.authorized));
      const bpAt = s.sync.baidu_pan?.last_sync_at || "";
      const dirAt = s.sync.last_cloud_sync_at || "";
      const latestAt =
        bpAt && dirAt ? (new Date(bpAt) >= new Date(dirAt) ? bpAt : dirAt) : bpAt || dirAt;
      setLastSyncAt(latestAt);
      setTopics(tList);
      setTags(tgList);
      setBooks(bList);
      setTrashItems(trRes.items);
      setTrashNotes(trNotes);
    } catch {
      // backend may still be starting
    }
  }, []);

  const loadCards = useCallback(async () => {
    setSearching(true);
    try {
      if (searchQuery.trim()) {
        const res = await api.search(searchQuery.trim(), {
          card_type: typeFilter || undefined,
          tag: tagFilter || undefined,
          source_book: bookFilter || undefined,
        });
        setCards(res.hits.map((h) => h.card));
      } else {
        const res = await api.listCards({
          limit: 60,
          card_type: typeFilter || undefined,
          tag: tagFilter || undefined,
          source_book: bookFilter || undefined,
        });
        setCards(res.items);
      }
    } finally {
      setSearching(false);
    }
  }, [searchQuery, typeFilter, tagFilter, bookFilter]);

  useEffect(() => {
    void loadMetadata();
  }, [loadMetadata]);

  useEffect(() => {
    if (isQuickMode) return;
    const timer = window.setTimeout(() => {
      void loadCards();
    }, 180);
    return () => window.clearTimeout(timer);
  }, [loadCards, isQuickMode]);

  useEffect(() => {
    if (isQuickMode) return;
    return connectEventsWS((ev) => {
      const eventName = String(ev.event || "");
      if (
        eventName === "card_ocr_done" ||
        eventName === "card_embedded" ||
        eventName === "card_enriched" ||
        eventName === "topic_updated"
      ) {
        void loadCards();
        void loadMetadata();
        if (selectedCard && ev.card_id === selectedCard.id) {
          api.getCard(selectedCard.id).then(setSelectedCard).catch(() => {});
        }
      }
    });
  }, [isQuickMode, loadCards, loadMetadata, selectedCard]);

  const handleQuickTrash = async (e: React.MouseEvent, cardId: string) => {
    e.stopPropagation();
    await api.deleteCard(cardId);
    setCards((prev) => prev.filter((c) => c.id !== cardId));
    if (selectedCard?.id === cardId) setSelectedCard(null);
    void loadMetadata();
  };

  if (isQuickMode) {
    return (
      <div className="aurora-canvas flex min-h-screen items-center justify-center p-3">
        <div className="w-full max-w-lg">
          <QuickCaptureBox
            compact
            currentBook={currentBook}
            onBookChange={setCurrentBook}
            onCaptured={() => {
              const w = window as unknown as { pywebview?: { api?: { hide_quick?: () => void } } };
              w.pywebview?.api?.hide_quick?.();
            }}
          />
        </div>
      </div>
    );
  }

  const totalTrash = trashItems.length + trashNotes.length;

  return (
    <div className="aurora-canvas min-h-screen text-[var(--text-primary)]">
      {/* Floating Glass Header */}
      <header className="sticky top-0 z-30 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] backdrop-blur-xl">
        <div className="mx-auto flex h-14 max-w-[1440px] items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-3.5">
            {/* Brand Emblem */}
            <div className="flex shrink-0 items-center gap-2.5">
              <div className="relative flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-amber-400 via-amber-500 to-orange-600 text-zinc-950 font-black text-sm shadow-lg shadow-amber-500/25">
                K
              </div>
              <div className="hidden sm:block">
                <h1 className="whitespace-nowrap text-sm font-extrabold leading-tight tracking-tight text-[var(--text-primary)]">
                  KimIgnore
                </h1>
                <p className="hidden whitespace-nowrap text-[10px] font-medium text-[var(--text-muted)] xl:block">
                  Local AI Knowledge Studio
                </p>
              </div>
            </div>

            {/* Segmented Nav */}
            <nav className="flex shrink-0 items-center gap-0.5 rounded-xl border border-[var(--border-subtle)] bg-black/15 p-1">
              {[
                { key: "cards", label: "知识卡片", icon: Layers },
                { key: "notes", label: "笔记", icon: FileText },
                { key: "topics", label: `专题 (${topics.length})`, icon: BookMarked },
                { key: "writing", label: "写作弹药", icon: Feather },
                {
                  key: "trash",
                  label: totalTrash > 0 ? `垃圾桶 (${totalTrash})` : "垃圾桶",
                  icon: Trash2,
                },
              ].map(({ key, label, icon: Icon }) => {
                const active = tab === key;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setTab(key as TabKey)}
                    className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-xs font-semibold transition cursor-pointer ${
                      active
                        ? "bg-gradient-to-r from-amber-500/20 to-sky-500/15 text-[var(--text-primary)] ring-1 ring-amber-500/40 shadow-sm"
                        : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    <Icon className={`h-3.5 w-3.5 shrink-0 ${active ? "text-amber-400" : ""}`} />
                    {label}
                  </button>
                );
              })}
            </nav>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {health && (
              <button
                type="button"
                onClick={() => setSettingsOpen(true)}
                className={`hidden shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-1 text-[11px] font-medium xl:inline-flex cursor-pointer ${
                  health.llm_enabled === false
                    ? "border-[var(--border-subtle)] bg-white/5 text-[var(--text-muted)]"
                    : health.llm_configured
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                      : "border-amber-500/30 bg-amber-500/10 text-amber-400"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                    health.llm_enabled === false
                      ? "bg-zinc-500"
                      : health.llm_configured
                        ? "bg-emerald-400 shadow-[0_0_8px_#34d399]"
                        : "bg-amber-400"
                  }`}
                />
                {health.llm_enabled === false
                  ? `AI 已停用 · ${health.cards_count} 卡`
                  : health.llm_configured
                    ? `${health.llm_model} · ${health.cards_count} 卡`
                    : "本地离线 · 点击配 AI"}
              </button>
            )}

            {(baiduAuthorized || cloudSyncDir) && (() => {
              const syncFmt = formatLocalSyncTime(lastSyncAt);
              const baseTitle = baiduAuthorized
                ? "百度网盘 Open API 双向同步"
                : `同步至目录：${cloudSyncDir}`;
              return (
                <button
                  type="button"
                  disabled={syncingCloud}
                  onClick={async () => {
                    setSyncingCloud(true);
                    try {
                      if (baiduAuthorized) {
                        const res = await api.syncBaiduNow();
                        setZoomToast(
                          `百度 API 同步完成：拉取 ${res.pulled_cards} 卡 · 上传 ${res.uploaded_files} 文件`
                        );
                      } else {
                        const res = await api.syncCloud();
                        setZoomToast(
                          `目录同步完成：拉取 ${res.pulled_cards} 卡 · 推送 ${res.pushed_files} 文件`
                        );
                      }
                      setLastSyncAt(new Date().toISOString());
                      window.setTimeout(() => setZoomToast(""), 2600);
                      void loadCards();
                      void loadMetadata();
                    } finally {
                      setSyncingCloud(false);
                    }
                  }}
                  title={
                    syncFmt
                      ? `${baseTitle}\n上次同步：${syncFmt.full}`
                      : `${baseTitle}\n尚未同步，点击立即同步`
                  }
                  className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border border-sky-500/35 bg-sky-500/12 px-2.5 py-1.5 text-xs font-semibold text-sky-400 hover:bg-sky-500/20 disabled:opacity-50 transition cursor-pointer"
                >
                  <Cloud className={`h-3.5 w-3.5 shrink-0 ${syncingCloud ? "animate-pulse" : ""}`} />
                  <span>{syncingCloud ? "同步中" : "云同步"}</span>
                  {!syncingCloud && syncFmt && (
                    <span className="hidden text-[10px] font-normal opacity-80 lg:inline">
                      · {syncFmt.short}
                    </span>
                  )}
                </button>
              );
            })()}

            <button
              type="button"
              onClick={() => setGlobalSearchOpen(true)}
              title="全局查找所有笔记与知识卡片 (Ctrl+F)"
              aria-label="全局查找"
              className="shrink-0 rounded-xl border border-[var(--border-subtle)] p-1.5 text-[var(--text-secondary)] hover:border-amber-500/40 hover:text-amber-400 transition cursor-pointer"
            >
              <Search className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={toggleTheme}
              title={theme === "dark" ? "切换至护眼浅色纸感模式" : "切换至黑曜石酷炫暗夜模式"}
              aria-label="切换深浅主题"
              className="shrink-0 rounded-xl border border-[var(--border-subtle)] p-1.5 text-[var(--text-secondary)] hover:border-amber-500/40 hover:text-amber-400 transition cursor-pointer"
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>

            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:border-amber-500/40 hover:text-[var(--text-primary)] transition cursor-pointer"
            >
              <Settings className="h-3.5 w-3.5 shrink-0" />
              <span className="hidden sm:inline">设置</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Content (Notes tab uses authentic full-bleed Notion canvas) */}
      <main className={tab === "notes" ? "w-full" : "mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6"}>
        {tab === "cards" && (
          <>
            <QuickCaptureBox
              currentBook={currentBook}
              onBookChange={setCurrentBook}
              onCaptured={() => {
                void loadCards();
                void loadMetadata();
              }}
            />

            {/* Hybrid Search & Filters */}
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2.5">
                {/* Grid / List View Switcher (placed on the left before search bar, persisted in localStorage) */}
                <div className="glass-panel inline-flex items-center rounded-xl p-1">
                  <button
                    type="button"
                    onClick={() => toggleViewMode("grid")}
                    title="卡片视图"
                    className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-semibold transition cursor-pointer ${
                      viewMode === "grid"
                        ? "bg-amber-500 text-zinc-950 shadow-xs"
                        : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    <LayoutGrid className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">卡片</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => toggleViewMode("list")}
                    title="一行一条列表视图"
                    className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-semibold transition cursor-pointer ${
                      viewMode === "list"
                        ? "bg-amber-500 text-zinc-950 shadow-xs"
                        : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    <List className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">列表</span>
                  </button>
                </div>

                <div className="relative flex-1 min-w-[240px]">
                  <Search className="pointer-events-none absolute left-3.5 top-2.5 h-4 w-4 text-[var(--text-muted)]" />
                  <input
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="本地毫秒级混合搜索（关键词 + ONNX 语义联想）…"
                    className="glass-input w-full rounded-xl py-2 pl-10 pr-8 text-sm placeholder:text-[var(--text-muted)] focus:outline-none"
                  />
                  {searchQuery && (
                    <button
                      type="button"
                      onClick={() => setSearchQuery("")}
                      className="absolute right-2.5 top-2.5 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  )}
                </div>

                {/* Type Filter Pills */}
                <div className="flex flex-wrap items-center gap-1">
                  {[
                    { val: "", label: "全部" },
                    { val: "spark", label: "灵感" },
                    { val: "concept", label: "概念" },
                    { val: "case", label: "案例" },
                    { val: "quote", label: "金句" },
                  ].map((opt) => (
                    <button
                      key={opt.val}
                      type="button"
                      onClick={() => setTypeFilter(opt.val)}
                      className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold transition cursor-pointer ${
                        typeFilter === opt.val
                          ? "bg-amber-500 text-zinc-950 shadow-sm shadow-amber-500/20"
                          : "glass-panel text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Active Tag & Book Pills */}
              {(tags.length > 0 || books.length > 0) && (
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  {books.slice(0, 6).map((b) => (
                    <button
                      key={b.name}
                      type="button"
                      onClick={() => setBookFilter((prev) => (prev === b.name ? "" : b.name))}
                      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 transition cursor-pointer ${
                        bookFilter === b.name
                          ? "border-sky-400 bg-sky-500 text-zinc-950 font-semibold"
                          : "border-sky-500/25 bg-sky-500/10 text-sky-400 hover:bg-sky-500/20"
                      }`}
                    >
                      <BookOpen className="h-3 w-3" />《{b.name}》({b.card_count})
                    </button>
                  ))}
                  {tags.slice(0, 10).map((t) => (
                    <button
                      key={t.name}
                      type="button"
                      onClick={() => setTagFilter((prev) => (prev === t.name ? "" : t.name))}
                      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 transition cursor-pointer ${
                        tagFilter === t.name
                          ? "border-amber-400 bg-amber-500 text-zinc-950 font-semibold"
                          : "border-[var(--border-subtle)] bg-white/5 text-[var(--text-secondary)] hover:border-amber-500/40"
                      }`}
                    >
                      <Tag className="h-3 w-3" />#{t.name}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Card Grid / List */}
            {searching && cards.length === 0 ? (
              <div className="py-16 text-center text-sm text-[var(--text-muted)]">检索中…</div>
            ) : cards.length === 0 ? (
              <div className="glass-panel rounded-2xl border-dashed py-20 text-center">
                <Sparkles className="mx-auto h-9 w-9 text-amber-400/60" />
                <p className="mt-3 text-sm font-semibold text-[var(--text-primary)]">知识库还是空的</p>
                <p className="mt-1 text-xs text-[var(--text-secondary)]">
                  在上方输入框随手粘一句电子书摘录，或者直接 Ctrl+V 贴一张书页截图试试
                </p>
              </div>
            ) : viewMode === "list" ? (
              <div className="glass-panel overflow-hidden rounded-2xl divide-y divide-[var(--border-subtle)]">
                {cards.map((card) => {
                  const tm = TYPE_META[card.card_type] || TYPE_META.spark;
                  const TypeIcon = tm.icon;
                  const sb = STATUS_BADGE[card.ai_status] || STATUS_BADGE.raw;
                  const inlinePreview =
                    card.user_note ||
                    card.highlight_text ||
                    card.cleaned_text ||
                    card.raw_text ||
                    card.ocr_text ||
                    "";

                  return (
                    <div
                      key={card.id}
                      onClick={() => setSelectedCard(card)}
                      className="group flex cursor-pointer items-center gap-3 px-4 py-2.5 hover:bg-amber-500/8 transition"
                    >
                      <span className={`inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-bold ${tm.cls}`}>
                        <TypeIcon className="h-3 w-3" />
                        {tm.label}
                      </span>

                      <span className="max-w-[34%] shrink-0 truncate text-sm font-semibold text-[var(--text-primary)] group-hover:text-amber-400 transition">
                        {card.title}
                      </span>

                      <span className="min-w-0 flex-1 truncate text-xs text-[var(--text-muted)]">
                        {inlinePreview}
                      </span>

                      <div className="flex shrink-0 items-center gap-2 text-[11px]">
                        {card.image_url && (
                          <span title="含原始截图" className="inline-flex items-center text-sky-400">
                            <ImageIcon className="h-3.5 w-3.5" />
                          </span>
                        )}
                        {card.source_book && (
                          <span className="hidden max-w-[110px] truncate font-medium text-sky-400 md:inline">
                            《{card.source_book}》
                          </span>
                        )}
                        {card.tags.slice(0, 2).map((tg) => (
                          <span
                            key={tg}
                            className="hidden rounded bg-white/8 px-1.5 py-0.5 text-[var(--text-secondary)] lg:inline"
                          >
                            #{tg}
                          </span>
                        ))}
                        <span className={`hidden rounded-full px-2 py-0.5 text-[10px] font-medium xl:inline ${sb.cls}`}>
                          {sb.text}
                        </span>
                        <span className="w-[74px] text-right font-mono text-[10px] text-[var(--text-muted)]">
                          {card.created_at.slice(5, 16).replace("T", " ")}
                        </span>
                        <button
                          type="button"
                          onClick={(e) => void handleQuickTrash(e, card.id)}
                          title="移入垃圾桶"
                          aria-label="移入垃圾桶"
                          className="rounded-md p-1 text-[var(--text-muted)] hover:bg-red-500/15 hover:text-red-400 transition cursor-pointer"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                {cards.map((card) => {
                  const tm = TYPE_META[card.card_type] || TYPE_META.spark;
                  const TypeIcon = tm.icon;
                  const sb = STATUS_BADGE[card.ai_status] || STATUS_BADGE.raw;
                  const previewBody =
                    card.cleaned_text || card.raw_text || card.ocr_text || "";

                  return (
                    <article
                      key={card.id}
                      onClick={() => setSelectedCard(card)}
                      className="glass-card group flex cursor-pointer flex-col justify-between rounded-2xl p-4"
                    >
                      <div className="space-y-2.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-bold ${tm.cls}`}>
                            <TypeIcon className="h-3 w-3" />
                            {tm.label}
                          </span>
                          <div className="flex items-center gap-1.5">
                            <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${sb.cls}`}>
                              {sb.text}
                            </span>
                            <button
                              type="button"
                              onClick={(e) => void handleQuickTrash(e, card.id)}
                              title="移入垃圾桶"
                              aria-label="移入垃圾桶"
                              className="rounded-md p-1 text-[var(--text-muted)] hover:bg-red-500/15 hover:text-red-400 transition cursor-pointer"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>

                        <h3 className="text-[15px] font-bold leading-snug text-[var(--text-primary)] group-hover:text-amber-400 transition">
                          {card.title}
                        </h3>

                        {card.user_note && (
                          <p className="rounded-lg border border-amber-500/20 bg-amber-500/10 px-2.5 py-1.5 text-xs leading-relaxed text-amber-300">
                            {card.user_note}
                          </p>
                        )}

                        {card.highlight_text && (
                          <p className="border-l-2 border-amber-500 pl-2.5 text-xs font-medium leading-relaxed text-[var(--text-secondary)] line-clamp-3">
                            {card.highlight_text}
                          </p>
                        )}

                        {!card.highlight_text && previewBody && (
                          <p className="line-clamp-3 text-xs leading-relaxed text-[var(--text-secondary)]">
                            {previewBody}
                          </p>
                        )}

                        {card.image_url && (
                          <div className="relative overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-black/20">
                            <img
                              src={card.image_url}
                              alt="书页截图"
                              loading="lazy"
                              className="h-32 w-full object-cover object-top"
                            />
                            <span className="absolute bottom-1.5 right-1.5 inline-flex items-center gap-1 rounded bg-black/75 px-1.5 py-0.5 text-[10px] text-white backdrop-blur-sm">
                              <ImageIcon className="h-2.5 w-2.5" /> 原图
                            </span>
                          </div>
                        )}
                      </div>

                      <div className="mt-3.5 flex flex-wrap items-center justify-between gap-1.5 border-t border-[var(--border-subtle)] pt-2.5 text-[11px] text-[var(--text-muted)]">
                        <div className="flex flex-wrap items-center gap-1">
                          {card.source_book && (
                            <span className="font-medium text-sky-400">《{card.source_book}》</span>
                          )}
                          {card.tags.slice(0, 3).map((tg) => (
                            <span
                              key={tg}
                              className="rounded bg-white/8 px-1.5 py-0.5 text-[var(--text-secondary)]"
                            >
                              #{tg}
                            </span>
                          ))}
                        </div>
                        <span className="font-mono text-[10px]">
                          {card.created_at.slice(5, 16).replace("T", " ")}
                        </span>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </>
        )}

        {tab === "notes" && (
          <NotesWorkspace
            onSelectCard={setSelectedCard}
            onTrashChanged={() => void loadMetadata()}
            targetNoteId={jumpNote.id || undefined}
            targetNoteNonce={jumpNote.nonce}
          />
        )}

        {tab === "topics" && (
          <TopicWikiView
            topics={topics}
            onSelectCard={setSelectedCard}
            onRefreshList={() => void loadMetadata()}
          />
        )}

        {tab === "writing" && <WritingStudioView onSelectCard={setSelectedCard} />}

        {tab === "trash" && (
          <TrashView
            items={trashItems}
            trashedNotes={trashNotes}
            onChanged={() => {
              void loadCards();
              void loadMetadata();
            }}
          />
        )}
      </main>

      {zoomToast && (
        <div className="glass-panel fixed bottom-4 right-4 z-[70] rounded-xl border-amber-500/40 px-3.5 py-2 text-xs font-semibold text-amber-400 shadow-2xl">
          {zoomToast}
        </div>
      )}

      <CardDetailDrawer
        card={selectedCard}
        onClose={() => setSelectedCard(null)}
        onUpdated={(updated) => {
          setSelectedCard(updated);
          void loadCards();
          void loadMetadata();
        }}
        onDeleted={(id) => {
          setSelectedCard(null);
          setCards((prev) => prev.filter((c) => c.id !== id));
          void loadMetadata();
        }}
        onSelectCardId={(id) => {
          api.getCard(id).then(setSelectedCard).catch(() => {});
        }}
      />

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={() => {
          void loadMetadata();
          void loadCards();
        }}
      />

      <GlobalSearchModal
        open={globalSearchOpen}
        onClose={() => setGlobalSearchOpen(false)}
        onSelectNote={(noteId) => {
          setTab("notes");
          setJumpNote((prev) => ({ id: noteId, nonce: prev.nonce + 1 }));
        }}
        onSelectCard={(card) => {
          setTab("cards");
          setSelectedCard(card);
        }}
      />

      <PageFindBar
        open={pageFindOpen}
        onClose={() => setPageFindOpen(false)}
      />
    </div>
  );
}
