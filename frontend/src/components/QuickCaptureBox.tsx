import React, { useEffect, useRef, useState } from "react";
import { BookOpen, Image as ImageIcon, Send, Sparkles, X } from "lucide-react";
import { api } from "../api/client";

interface Props {
  currentBook: string;
  onBookChange: (book: string) => void;
  onCaptured: (cardId: string, deduplicated: boolean) => void;
  compact?: boolean;
}

export const QuickCaptureBox: React.FC<Props> = ({
  currentBook,
  onBookChange,
  onCaptured,
  compact = false,
}) => {
  const [rawText, setRawText] = useState("");
  const [userNote, setUserNote] = useState("");
  const [showNote, setShowNote] = useState(false);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string>("");
  const [editingBook, setEditingBook] = useState(false);
  const [bookInput, setBookInput] = useState(currentBook);
  const [submitting, setSubmitting] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [toast, setToast] = useState("");

  const fileInputRef = useRef<HTMLInputElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    setBookInput(currentBook);
  }, [currentBook]);

  useEffect(() => {
    if (!compact) return;
    const onFocusQuick = () => {
      textareaRef.current?.focus();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        const w = window as unknown as { pywebview?: { api?: { hide_quick?: () => void } } };
        w.pywebview?.api?.hide_quick?.();
      }
    };
    window.addEventListener("kimignore:focus-quick", onFocusQuick);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("kimignore:focus-quick", onFocusQuick);
      window.removeEventListener("keydown", onKey);
    };
  }, [compact]);

  useEffect(() => {
    if (!imageFile) {
      setPreviewUrl("");
      return;
    }
    const url = URL.createObjectURL(imageFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [imageFile]);

  const handlePaste = (e: React.ClipboardEvent) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    for (const item of items) {
      if (item.type.startsWith("image/")) {
        const blob = item.getAsFile();
        if (blob) {
          e.preventDefault();
          setImageFile(blob);
          setShowNote(true);
          return;
        }
      }
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file && file.type.startsWith("image/")) {
      setImageFile(file);
      setShowNote(true);
    }
  };

  const saveBook = async () => {
    const trimmed = bookInput.trim();
    setEditingBook(false);
    onBookChange(trimmed);
    try {
      await api.updateSettings({ current_book: trimmed });
    } catch {
      // non-fatal
    }
  };

  const handleSubmit = async () => {
    if (submitting) return;
    if (!rawText.trim() && !userNote.trim() && !imageFile) return;

    setSubmitting(true);
    try {
      const res = await api.ingest({
        raw_text: rawText.trim(),
        user_note: userNote.trim(),
        source_book: currentBook,
        image: imageFile,
      });
      setRawText("");
      setUserNote("");
      setImageFile(null);
      setShowNote(false);
      setToast(res.deduplicated ? "已存在相同内容，已自动去重" : "已秒速入箱，后台 AI 静默整编中");
      window.setTimeout(() => setToast(""), 2600);
      onCaptured(res.card_id, res.deduplicated);
      textareaRef.current?.focus();
    } catch (err) {
      setToast(`投喂失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      void handleSubmit();
    }
  };

  return (
    <div
      onPaste={handlePaste}
      onDragOver={(e) => {
        e.preventDefault();
        setDragOver(true);
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={handleDrop}
      className={`glass-panel relative overflow-hidden rounded-2xl shadow-lg transition-all ${
        dragOver ? "ring-2 ring-amber-400 border-amber-400" : ""
      } ${compact ? "p-3.5" : "p-4 sm:p-5"}`}
    >
      {/* Subtle luminous hairline top accent */}
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[2px] bg-gradient-to-r from-transparent via-amber-500/75 to-sky-400/75" />

      <textarea
        ref={textareaRef}
        value={rawText}
        onChange={(e) => setRawText(e.target.value)}
        onKeyDown={handleKeyDown}
        rows={compact ? 3 : 2}
        placeholder="随手丢入一句话、电子书摘录段落，或直接 Ctrl+V 粘贴书页截图…"
        className="w-full resize-none bg-transparent text-[15px] leading-relaxed text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
      />

      {previewUrl && (
        <div className="relative mt-2.5 inline-block overflow-hidden rounded-xl border border-[var(--border-strong)] bg-black/20">
          <img src={previewUrl} alt="待投喂截图" className="max-h-40 max-w-full object-contain" />
          <button
            type="button"
            onClick={() => setImageFile(null)}
            className="absolute right-1.5 top-1.5 rounded-full bg-black/75 p-1 text-white hover:bg-black cursor-pointer"
            title="移除截图"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {showNote && (
        <div className="mt-2.5 flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2">
          <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <input
            type="text"
            value={userNote}
            onChange={(e) => setUserNote(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="顺手记一句你的批注或灵感（可选）…"
            className="w-full bg-transparent text-sm text-[var(--text-primary)] placeholder:text-amber-500/60 focus:outline-none"
          />
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-3">
        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) {
                setImageFile(f);
                setShowNote(true);
              }
            }}
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:border-amber-500/40 hover:text-[var(--text-primary)] transition cursor-pointer"
          >
            <ImageIcon className="h-3.5 w-3.5 text-sky-400" />
            上传/粘图
          </button>

          <button
            type="button"
            onClick={() => setShowNote((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition cursor-pointer ${
              showNote
                ? "border-amber-500/40 bg-amber-500/15 text-amber-400"
                : "border-[var(--border-subtle)] text-[var(--text-secondary)] hover:border-amber-500/40 hover:text-[var(--text-primary)]"
            }`}
          >
            <Sparkles className="h-3.5 w-3.5 text-amber-400" />
            加句批注
          </button>

          {editingBook ? (
            <div className="inline-flex items-center gap-1 rounded-full border border-sky-400/50 bg-sky-500/15 px-2.5 py-0.5">
              <BookOpen className="h-3.5 w-3.5 text-sky-400" />
              <input
                autoFocus
                value={bookInput}
                onChange={(e) => setBookInput(e.target.value)}
                onBlur={() => void saveBook()}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void saveBook();
                  if (e.key === "Escape") setEditingBook(false);
                }}
                placeholder="输入当前在读书名"
                className="w-32 bg-transparent text-xs text-[var(--text-primary)] focus:outline-none"
              />
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setEditingBook(true)}
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition cursor-pointer ${
                currentBook
                  ? "border-sky-500/35 bg-sky-500/12 text-sky-400 hover:bg-sky-500/20"
                  : "border-[var(--border-subtle)] text-[var(--text-secondary)] hover:border-sky-500/40"
              }`}
              title="点击锁定当前正在阅读的电子书，后续截屏/文字自动挂靠来源"
            >
              <BookOpen className="h-3.5 w-3.5" />
              {currentBook ? `在读：《${currentBook}》` : "锁定在读书名"}
            </button>
          )}
        </div>

        <div className="flex items-center gap-2.5">
          {toast ? (
            <span className="text-xs font-semibold text-emerald-400">{toast}</span>
          ) : (
            <span className="hidden items-center gap-1 text-[11px] text-[var(--text-muted)] sm:inline-flex">
              <span className="kbd-cap">Ctrl</span>+<span className="kbd-cap">Enter</span>
            </span>
          )}
          <button
            type="button"
            disabled={submitting || (!rawText.trim() && !userNote.trim() && !imageFile)}
            onClick={() => void handleSubmit()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-amber-500 to-amber-600 px-4 py-1.5 text-xs font-bold text-zinc-950 shadow-md shadow-amber-500/20 hover:from-amber-400 hover:to-amber-500 disabled:opacity-35 transition cursor-pointer"
          >
            <Send className="h-3.5 w-3.5" />
            {submitting ? "入箱中…" : "秒投入库"}
          </button>
        </div>
      </div>
    </div>
  );
};
