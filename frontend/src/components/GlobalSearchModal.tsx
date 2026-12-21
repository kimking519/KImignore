import React, { useEffect, useMemo, useRef, useState } from "react";
import { BookOpen, CornerDownLeft, FileText, Layers, Search, X } from "lucide-react";
import { api, CardOut, GlobalSearchCardHit, GlobalSearchNoteHit } from "../api/client";

interface Props {
  open: boolean;
  onClose: () => void;
  onSelectNote: (noteId: string) => void;
  onSelectCard: (card: CardOut) => void;
}

type FilterScope = "all" | "notes" | "cards";

type FlatHit =
  | { kind: "note"; data: GlobalSearchNoteHit }
  | { kind: "card"; data: GlobalSearchCardHit };

function highlightText(text: string, query: string): React.ReactNode {
  const q = query.trim();
  if (!q || !text) return text;
  const escaped = q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const parts = text.split(new RegExp(`(${escaped})`, "gi"));
  return parts.map((part, idx) =>
    part.toLowerCase() === q.toLowerCase() ? (
      <mark key={idx} className="rounded bg-amber-500/30 px-0.5 text-amber-300">
        {part}
      </mark>
    ) : (
      <React.Fragment key={idx}>{part}</React.Fragment>
    )
  );
}

export const GlobalSearchModal: React.FC<Props> = ({
  open,
  onClose,
  onSelectNote,
  onSelectCard,
}) => {
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState<FilterScope>("all");
  const [loading, setLoading] = useState(false);
  const [noteHits, setNoteHits] = useState<GlobalSearchNoteHit[]>([]);
  const [cardHits, setCardHits] = useState<GlobalSearchCardHit[]>([]);
  const [activeIdx, setActiveIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    window.setTimeout(() => {
      inputRef.current?.focus();
      inputRef.current?.select();
    }, 20);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const q = query.trim();
    if (!q) {
      setNoteHits([]);
      setCardHits([]);
      setLoading(false);
      setActiveIdx(0);
      return;
    }
    setLoading(true);
    let cancelled = false;
    const timer = window.setTimeout(() => {
      api
        .globalSearch(q, 20)
        .then((res) => {
          if (cancelled) return;
          setNoteHits(res.notes || []);
          setCardHits(res.cards || []);
          setActiveIdx(0);
        })
        .catch(() => {
          if (!cancelled) {
            setNoteHits([]);
            setCardHits([]);
          }
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    }, 140);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query, open]);

  const flatHits = useMemo<FlatHit[]>(() => {
    const out: FlatHit[] = [];
    if (scope === "all" || scope === "notes") {
      for (const n of noteHits) out.push({ kind: "note", data: n });
    }
    if (scope === "all" || scope === "cards") {
      for (const c of cardHits) out.push({ kind: "card", data: c });
    }
    return out;
  }, [scope, noteHits, cardHits]);

  useEffect(() => {
    if (activeIdx >= flatHits.length) {
      setActiveIdx(0);
    }
  }, [flatHits.length, activeIdx]);

  if (!open) return null;

  const activateHit = (hit: FlatHit) => {
    onClose();
    if (hit.kind === "note") {
      onSelectNote(hit.data.id);
    } else {
      onSelectCard(hit.data.card);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      onClose();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      if (flatHits.length > 0) setActiveIdx((i) => (i + 1) % flatHits.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (flatHits.length > 0) setActiveIdx((i) => (i - 1 + flatHits.length) % flatHits.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      const target = flatHits[activeIdx];
      if (target) activateHit(target);
    }
  };

  const totalCount = noteHits.length + cardHits.length;

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-[90] flex items-start justify-center bg-black/60 px-4 pt-[11vh] backdrop-blur-[3px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        onKeyDown={handleKeyDown}
        className="w-full max-w-2xl overflow-hidden rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-elevated)] text-[var(--text-primary)] shadow-2xl"
      >
        {/* Search Input Row */}
        <div className="flex items-center gap-3 border-b border-[var(--border-subtle)] px-4 py-3.5">
          <Search className="h-4 w-4 shrink-0 text-amber-400" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="全局查找所有笔记与知识卡片（支持关键词与语义检索）…"
            className="w-full bg-transparent text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
          />
          {query && (
            <button
              type="button"
              onClick={() => {
                setQuery("");
                inputRef.current?.focus();
              }}
              className="rounded-md p-1 text-[var(--text-muted)] hover:bg-white/10 hover:text-[var(--text-primary)] cursor-pointer"
            >
              <X className="h-4 w-4" />
            </button>
          )}
          <span className="kbd-cap shrink-0">Esc</span>
        </div>

        {/* Scope Filter Pills */}
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-white/[0.02] px-4 py-2 text-xs">
          <div className="flex items-center gap-1.5">
            {(
              [
                { id: "all", label: `全部 (${totalCount})` },
                { id: "notes", label: `笔记 (${noteHits.length})` },
                { id: "cards", label: `知识卡片 (${cardHits.length})` },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => {
                  setScope(tab.id);
                  setActiveIdx(0);
                }}
                className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold transition cursor-pointer ${
                  scope === tab.id
                    ? "bg-amber-500 text-zinc-950"
                    : "text-[var(--text-secondary)] hover:bg-white/8 hover:text-[var(--text-primary)]"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <div className="hidden items-center gap-2 text-[11px] text-[var(--text-muted)] sm:flex">
            <span>↑↓ 切换</span>
            <span className="inline-flex items-center gap-0.5">
              <CornerDownLeft className="h-3 w-3" /> 跳转
            </span>
          </div>
        </div>

        {/* Results List */}
        <div className="max-h-[56vh] overflow-y-auto p-2">
          {!query.trim() ? (
            <div className="py-14 text-center text-xs text-[var(--text-muted)]">
              <p className="text-sm font-semibold text-[var(--text-secondary)]">
                全库实时查找（Ctrl + F）
              </p>
              <p className="mt-1.5">
                输入关键词即可跨所有树状笔记与电子书摘卡片快速定位，纯本地离线毫秒响应。
              </p>
            </div>
          ) : loading && flatHits.length === 0 ? (
            <div className="py-12 text-center text-xs text-[var(--text-muted)]">正在检索全库…</div>
          ) : flatHits.length === 0 ? (
            <div className="py-12 text-center text-xs text-[var(--text-muted)]">
              未找到与「<span className="text-[var(--text-primary)]">{query}</span>」匹配的笔记或卡片
            </div>
          ) : (
            <div className="space-y-1">
              {flatHits.map((hit, idx) => {
                const isSelected = idx === activeIdx;
                if (hit.kind === "note") {
                  const n = hit.data;
                  return (
                    <button
                      key={`note-${n.id}`}
                      type="button"
                      onMouseEnter={() => setActiveIdx(idx)}
                      onClick={() => activateHit(hit)}
                      className={`flex w-full items-start gap-3 rounded-xl px-3 py-2.5 text-left transition cursor-pointer ${
                        isSelected
                          ? "bg-amber-500/18 ring-1 ring-amber-400/50"
                          : "hover:bg-white/6"
                      }`}
                    >
                      <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-sky-500/15 text-sky-400">
                        <FileText className="h-3.5 w-3.5" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-sm font-semibold text-[var(--text-primary)]">
                            {n.icon} {highlightText(n.title || "新页面", query)}
                          </span>
                          <span className="shrink-0 rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-sky-400">
                            笔记
                          </span>
                        </div>
                        {n.snippet && (
                          <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-[var(--text-secondary)]">
                            {highlightText(n.snippet, query)}
                          </p>
                        )}
                      </div>
                    </button>
                  );
                }

                const c = hit.data.card;
                return (
                  <button
                    key={`card-${c.id}`}
                    type="button"
                    onMouseEnter={() => setActiveIdx(idx)}
                    onClick={() => activateHit(hit)}
                    className={`flex w-full items-start gap-3 rounded-xl px-3 py-2.5 text-left transition cursor-pointer ${
                      isSelected
                        ? "bg-amber-500/18 ring-1 ring-amber-400/50"
                        : "hover:bg-white/6"
                    }`}
                  >
                    <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-amber-500/15 text-amber-400">
                      <Layers className="h-3.5 w-3.5" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-sm font-semibold text-[var(--text-primary)]">
                          {highlightText(c.title, query)}
                        </span>
                        <div className="flex shrink-0 items-center gap-1.5">
                          {c.source_book && (
                            <span className="inline-flex max-w-[120px] items-center gap-0.5 truncate text-[10px] text-sky-400">
                              <BookOpen className="h-3 w-3 shrink-0" />《{c.source_book}》
                            </span>
                          )}
                          <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-400">
                            卡片
                          </span>
                        </div>
                      </div>
                      {hit.data.snippet && (
                        <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-[var(--text-secondary)]">
                          {highlightText(hit.data.snippet, query)}
                        </p>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
