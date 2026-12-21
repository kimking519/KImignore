import React, { useEffect, useState } from "react";
import { BookOpen, Check, Link2, Lock, Trash2, X, ZoomIn } from "lucide-react";
import { api, CardOut, CardType } from "../api/client";

interface Props {
  card: CardOut | null;
  onClose: () => void;
  onUpdated: (card: CardOut) => void;
  onDeleted: (cardId: string) => void;
  onSelectCardId: (cardId: string) => void;
}

const TYPE_OPTIONS: { value: CardType; label: string }[] = [
  { value: "spark", label: "💡 灵感" },
  { value: "concept", label: "🧠 概念/规律" },
  { value: "case", label: "📊 案例/数据" },
  { value: "quote", label: "✨ 金句" },
];

export const CardDetailDrawer: React.FC<Props> = ({
  card,
  onClose,
  onUpdated,
  onDeleted,
  onSelectCardId,
}) => {
  const [title, setTitle] = useState("");
  const [cardType, setCardType] = useState<CardType>("spark");
  const [userNote, setUserNote] = useState("");
  const [sourceBook, setSourceBook] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [saving, setSaving] = useState(false);
  const [zoomImg, setZoomImg] = useState(false);

  useEffect(() => {
    if (!card) return;
    setTitle(card.title);
    setCardType(card.card_type);
    setUserNote(card.user_note);
    setSourceBook(card.source_book);
    setTagsText(card.tags.join(", "));
  }, [card]);

  if (!card) return null;

  const handleSave = async () => {
    setSaving(true);
    try {
      const tags = tagsText
        .split(/[,，\s]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      const updated = await api.patchCard(card.id, {
        title,
        card_type: cardType,
        user_note: userNote,
        source_book: sourceBook,
        tags,
      });
      onUpdated(updated);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    await api.deleteCard(card.id);
    onDeleted(card.id);
  };

  return (
    <>
      <div className="fixed inset-0 z-40 bg-black/55 backdrop-blur-[2px]" onClick={onClose} />
      <aside className="fixed right-0 top-0 z-50 flex h-full w-full max-w-xl flex-col border-l border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[var(--text-primary)] shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-5 py-3.5">
          <div className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
            <span className="font-mono">{card.id}</span>
            {card.user_pinned_meta && (
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-amber-400 font-medium">
                <Lock className="h-3 w-3" /> 人工锁定
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void handleDelete()}
              className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-red-500/15 hover:text-red-400 transition cursor-pointer"
              title="移入垃圾桶"
            >
              <Trash2 className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-[var(--text-secondary)] hover:bg-white/10 transition cursor-pointer"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {/* Original Screenshot Preview */}
          {card.image_url && (
            <div className="group relative overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-black/20 p-2">
              <img
                src={card.image_url}
                alt="原始书页截图"
                onClick={() => setZoomImg(true)}
                className="max-h-64 w-full cursor-zoom-in rounded-lg object-contain"
              />
              <button
                type="button"
                onClick={() => setZoomImg(true)}
                className="absolute bottom-3 right-3 inline-flex items-center gap-1 rounded-lg bg-black/75 px-2.5 py-1 text-xs text-white opacity-90 hover:bg-black cursor-pointer"
              >
                <ZoomIn className="h-3.5 w-3.5" /> 查看高清原图
              </button>
            </div>
          )}

          {/* Editable Metadata */}
          <div className="glass-panel space-y-3 rounded-xl p-4">
            <div>
              <label className="mb-1 block text-xs font-semibold text-[var(--text-secondary)]">观点标题</label>
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="glass-input w-full rounded-lg px-3 py-2 text-sm font-semibold focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-[var(--text-secondary)]">卡片角色</label>
                <select
                  value={cardType}
                  onChange={(e) => setCardType(e.target.value as CardType)}
                  className="glass-input w-full rounded-lg px-2.5 py-2 text-sm focus:outline-none"
                >
                  {TYPE_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 flex items-center gap-1 text-xs font-semibold text-[var(--text-secondary)]">
                  <BookOpen className="h-3 w-3" /> 来源书名
                </label>
                <input
                  value={sourceBook}
                  onChange={(e) => setSourceBook(e.target.value)}
                  placeholder="可选"
                  className="glass-input w-full rounded-lg px-2.5 py-2 text-sm focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-[var(--text-secondary)]">
                标签（逗号分隔）
              </label>
              <input
                value={tagsText}
                onChange={(e) => setTagsText(e.target.value)}
                className="glass-input w-full rounded-lg px-3 py-1.5 text-sm focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-amber-400">
                我的批注 / 灵感
              </label>
              <textarea
                rows={2}
                value={userNote}
                onChange={(e) => setUserNote(e.target.value)}
                placeholder="补充你对这段摘录的个人思考…"
                className="glass-input w-full rounded-lg border-amber-500/30 bg-amber-500/5 px-3 py-2 text-sm focus:outline-none"
              />
            </div>

            <div className="flex items-center justify-between pt-1">
              <span className="truncate max-w-[65%] text-[11px] text-[var(--text-muted)]">
                保存自动锁定元数据：{card.md_path}
              </span>
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleSave()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500 px-3 py-1.5 text-xs font-bold text-zinc-950 hover:bg-amber-400 disabled:opacity-50 cursor-pointer"
              >
                <Check className="h-3.5 w-3.5" />
                {saving ? "保存中…" : "保存修正"}
              </button>
            </div>
          </div>

          {/* Highlighted Excerpt */}
          {card.highlight_text && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4">
              <div className="mb-1.5 text-xs font-bold text-amber-400">截图荧光笔高亮重点</div>
              <p className="whitespace-pre-wrap text-sm leading-relaxed text-[var(--text-primary)]">
                {card.highlight_text}
              </p>
            </div>
          )}

          {/* Original / OCR Full Text */}
          <div className="glass-panel rounded-xl p-4">
            <div className="mb-1.5 text-xs font-bold text-[var(--text-secondary)]">原始摘录 / OCR 全文</div>
            <p className="whitespace-pre-wrap text-sm leading-relaxed text-[var(--text-primary)]">
              {card.cleaned_text || card.raw_text || card.ocr_text || "(无文本内容)"}
            </p>
          </div>

          {/* Semantic Links */}
          {card.links.length > 0 && (
            <div className="glass-panel rounded-xl p-4">
              <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-[var(--text-secondary)]">
                <Link2 className="h-3.5 w-3.5 text-sky-400" /> 语义关联卡片
              </div>
              <div className="space-y-2">
                {card.links.map((lk) => (
                  <button
                    key={lk.target_card_id}
                    type="button"
                    onClick={() => onSelectCardId(lk.target_card_id)}
                    className="w-full rounded-lg border border-[var(--border-subtle)] bg-white/5 p-2.5 text-left hover:border-amber-500/40 transition cursor-pointer"
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-[var(--text-primary)]">
                        {lk.target_title || lk.target_card_id}
                      </span>
                      <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-[var(--text-secondary)]">
                        {lk.relation}
                      </span>
                    </div>
                    {lk.reason && <p className="mt-1 text-xs text-[var(--text-muted)]">{lk.reason}</p>}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* Lightbox Zoom */}
      {zoomImg && card.image_url && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/80 p-6"
          onClick={() => setZoomImg(false)}
        >
          <img
            src={card.image_url}
            alt="原图放大"
            className="max-h-full max-w-full rounded-lg shadow-2xl"
          />
        </div>
      )}
    </>
  );
};
