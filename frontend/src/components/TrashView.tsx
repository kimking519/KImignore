import React, { useState } from "react";
import { RotateCcw, Trash2 } from "lucide-react";
import { api, CardOut, NoteSummary } from "../api/client";

interface Props {
  items: CardOut[];
  trashedNotes: NoteSummary[];
  onChanged: () => void;
}

export const TrashView: React.FC<Props> = ({ items, trashedNotes, onChanged }) => {
  const [busy, setBusy] = useState(false);
  const totalCount = items.length + trashedNotes.length;

  const handleRestore = async (id: string) => {
    setBusy(true);
    try {
      await api.restoreTrash(id);
      onChanged();
    } finally {
      setBusy(false);
    }
  };

  const handleRestoreNote = async (id: string) => {
    setBusy(true);
    try {
      await api.restoreTrashNote(id);
      onChanged();
    } finally {
      setBusy(false);
    }
  };

  const handlePurgeOne = async (id: string) => {
    if (!window.confirm("彻底删除后将同时移除本地 Markdown 文件与截图原图，无法恢复。确认吗？")) {
      return;
    }
    setBusy(true);
    try {
      await api.purgeTrashCard(id);
      onChanged();
    } finally {
      setBusy(false);
    }
  };

  const handlePurgeNote = async (id: string) => {
    if (!window.confirm("彻底删除后将移除该笔记的本地 Markdown 文件，无法恢复。确认吗？")) {
      return;
    }
    setBusy(true);
    try {
      await api.purgeTrashNote(id);
      onChanged();
    } finally {
      setBusy(false);
    }
  };

  const handleEmptyAll = async () => {
    if (totalCount === 0) return;
    if (
      !window.confirm(
        `确认清空垃圾桶中的全部 ${totalCount} 项（${items.length} 张卡片 + ${trashedNotes.length} 篇笔记）吗？对应的本地文件将被永久删除！`
      )
    ) {
      return;
    }
    setBusy(true);
    try {
      await api.emptyTrash();
      onChanged();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="glass-panel flex flex-wrap items-center justify-between gap-3 rounded-2xl px-5 py-4">
        <div>
          <h2 className="text-base font-bold text-[var(--text-primary)]">垃圾桶（{totalCount}）</h2>
          <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
            删除的知识卡片与笔记会先暂存在这里；你可以随时恢复或一键清空释放本地空间。
          </p>
        </div>
        <button
          type="button"
          disabled={busy || totalCount === 0}
          onClick={() => void handleEmptyAll()}
          className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-red-500 disabled:opacity-40 transition cursor-pointer"
        >
          <Trash2 className="h-3.5 w-3.5" />
          清空垃圾桶
        </button>
      </div>

      {totalCount === 0 ? (
        <div className="glass-panel rounded-2xl border-dashed py-20 text-center">
          <Trash2 className="mx-auto h-9 w-9 text-[var(--text-muted)]" />
          <p className="mt-3 text-sm font-semibold text-[var(--text-secondary)]">垃圾桶是空的</p>
        </div>
      ) : (
        <div className="space-y-5">
          {trashedNotes.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-xs font-bold text-[var(--text-muted)]">已删除的笔记（{trashedNotes.length}）</h3>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
                {trashedNotes.map((n) => (
                  <div
                    key={n.id}
                    className="glass-panel flex items-center justify-between rounded-xl p-3.5"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-sm font-bold text-[var(--text-primary)]">
                        {n.icon} {n.title || "新页面"}
                      </div>
                      <div className="mt-0.5 text-[11px] text-[var(--text-muted)]">
                        删除于 {n.deleted_at.slice(5, 16).replace("T", " ")}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleRestoreNote(n.id)}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/15 px-2.5 py-1 text-xs font-semibold text-emerald-400 hover:bg-emerald-500/25 cursor-pointer"
                      >
                        <RotateCcw className="h-3 w-3" /> 恢复
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handlePurgeNote(n.id)}
                        className="inline-flex items-center gap-1 rounded-lg bg-red-500/15 px-2 py-1 text-xs font-semibold text-red-400 hover:bg-red-500/25 cursor-pointer"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {items.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-xs font-bold text-[var(--text-muted)]">已删除的知识卡片（{items.length}）</h3>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                {items.map((card) => (
                  <article
                    key={card.id}
                    className="glass-panel flex flex-col justify-between rounded-2xl p-4 opacity-90"
                  >
                    <div className="space-y-2">
                      <h3 className="text-sm font-bold text-[var(--text-primary)] line-clamp-2">{card.title}</h3>
                      <p className="line-clamp-3 text-xs leading-relaxed text-[var(--text-secondary)]">
                        {card.user_note || card.highlight_text || card.cleaned_text || card.raw_text || card.ocr_text}
                      </p>
                      {card.image_url && (
                        <img
                          src={card.image_url}
                          alt="已删截图"
                          className="h-24 w-full rounded-lg border border-[var(--border-subtle)] object-cover object-top opacity-75"
                        />
                      )}
                    </div>

                    <div className="mt-4 flex items-center justify-between border-t border-[var(--border-subtle)] pt-3">
                      <span className="text-[11px] text-[var(--text-muted)]">
                        {card.source_book ? `《${card.source_book}》` : card.created_at.slice(5, 16).replace("T", " ")}
                      </span>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleRestore(card.id)}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/15 px-2.5 py-1 text-xs font-semibold text-emerald-400 hover:bg-emerald-500/25 transition cursor-pointer"
                        >
                          <RotateCcw className="h-3 w-3" />
                          恢复
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handlePurgeOne(card.id)}
                          className="inline-flex items-center gap-1 rounded-lg bg-red-500/15 px-2.5 py-1 text-xs font-semibold text-red-400 hover:bg-red-500/25 transition cursor-pointer"
                        >
                          <Trash2 className="h-3 w-3" />
                          彻底删除
                        </button>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
