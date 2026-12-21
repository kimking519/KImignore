import React, { useEffect, useRef, useState } from "react";
import { BookOpen, CloudUpload, Image as ImageIcon, Send, Sparkles, WifiOff, X } from "lucide-react";

interface OfflineItem {
  id: string;
  raw_text: string;
  user_note: string;
  source_book: string;
  image_data_url?: string;
  created_at: string;
}

const QUEUE_KEY = "kimignore_mobile_offline_queue_v1";
const TOKEN_KEY = "kimignore_mobile_lan_token";

function loadQueue(): OfflineItem[] {
  try {
    return JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]");
  } catch {
    return [];
  }
}

function saveQueue(items: OfflineItem[]) {
  localStorage.setItem(QUEUE_KEY, JSON.stringify(items));
}

function dataUrlToBlob(dataUrl: string): Blob {
  const [header, b64] = dataUrl.split(",");
  const mime = header.match(/:(.*?);/)?.[1] || "image/png";
  const bin = atob(b64);
  const arr = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
  return new Blob([arr], { type: mime });
}

export const MobileCaptureView: React.FC = () => {
  const [rawText, setRawText] = useState("");
  const [userNote, setUserNote] = useState("");
  const [sourceBook, setSourceBook] = useState(() => localStorage.getItem("kimignore_mobile_book") || "");
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [queue, setQueue] = useState<OfflineItem[]>(loadQueue);
  const [submitting, setSubmitting] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");

  const fileRef = useRef<HTMLInputElement>(null);

  // Persist token from QR/URL query param if provided
  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("token");
    if (t) {
      localStorage.setItem(TOKEN_KEY, t);
    }
  }, []);

  useEffect(() => {
    if (!imageFile) {
      setPreviewUrl("");
      return;
    }
    const u = URL.createObjectURL(imageFile);
    setPreviewUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [imageFile]);

  const sendToPC = async (item: {
    raw_text: string;
    user_note: string;
    source_book: string;
    image?: Blob | File | null;
  }) => {
    const fd = new FormData();
    if (item.raw_text) fd.append("raw_text", item.raw_text);
    if (item.user_note) fd.append("user_note", item.user_note);
    if (item.source_book) fd.append("source_book", item.source_book);
    if (item.image) {
      const f =
        item.image instanceof File
          ? item.image
          : new File([item.image], "mobile_capture.png", { type: item.image.type || "image/png" });
      fd.append("image", f);
    }
    const token = localStorage.getItem(TOKEN_KEY) || "";
    const headers: Record<string, string> = {};
    if (token) headers["X-Kim-Token"] = token;

    const res = await fetch("/api/v1/inbox", { method: "POST", body: fd, headers });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    return res.json();
  };

  const enqueueOffline = async () => {
    let imgDataUrl: string | undefined;
    if (imageFile) {
      imgDataUrl = await new Promise<string>((resolve) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.readAsDataURL(imageFile);
      });
    }
    const next: OfflineItem[] = [
      {
        id: String(Date.now()),
        raw_text: rawText.trim(),
        user_note: userNote.trim(),
        source_book: sourceBook.trim(),
        image_data_url: imgDataUrl,
        created_at: new Date().toISOString(),
      },
      ...queue,
    ];
    saveQueue(next);
    setQueue(next);
  };

  const handleSubmit = async () => {
    if (submitting) return;
    if (!rawText.trim() && !userNote.trim() && !imageFile) return;

    localStorage.setItem("kimignore_mobile_book", sourceBook.trim());
    setSubmitting(true);
    setStatusMsg("");
    try {
      await sendToPC({
        raw_text: rawText.trim(),
        user_note: userNote.trim(),
        source_book: sourceBook.trim(),
        image: imageFile,
      });
      setRawText("");
      setUserNote("");
      setImageFile(null);
      setStatusMsg("✅ 已直达电脑端知识库，后台 AI 正在整编！");
    } catch {
      await enqueueOffline();
      setRawText("");
      setUserNote("");
      setImageFile(null);
      setStatusMsg("📦 电脑暂未连通，已存入手机离线队列（回家连 Wi-Fi 一键同步）");
    } finally {
      setSubmitting(false);
    }
  };

  const flushQueue = async () => {
    if (syncing || queue.length === 0) return;
    setSyncing(true);
    const remaining: OfflineItem[] = [];
    let synced = 0;
    for (const item of queue) {
      try {
        await sendToPC({
          raw_text: item.raw_text,
          user_note: item.user_note,
          source_book: item.source_book,
          image: item.image_data_url ? dataUrlToBlob(item.image_data_url) : null,
        });
        synced++;
      } catch {
        remaining.push(item);
      }
    }
    saveQueue(remaining);
    setQueue(remaining);
    setSyncing(false);
    setStatusMsg(
      remaining.length === 0
        ? `🚀 已将 ${synced} 条离线碎片全部同步至电脑！`
        : `已同步 ${synced} 条，仍有 ${remaining.length} 条待电脑上线`
    );
  };

  return (
    <div className="mx-auto flex min-h-screen max-w-md flex-col bg-[#FAF9F6] px-4 py-5 text-stone-900">
      <header className="mb-4 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-stone-900 text-sm font-black text-amber-400">
            K
          </div>
          <div>
            <h1 className="text-sm font-extrabold">KimIgnore 手机快投</h1>
            <p className="text-[11px] text-stone-400">支持离线暂存 · 直连你的本地电脑</p>
          </div>
        </div>
        {queue.length > 0 && (
          <button
            type="button"
            disabled={syncing}
            onClick={() => void flushQueue()}
            className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-3 py-1 text-xs font-bold text-amber-900"
          >
            <CloudUpload className="h-3.5 w-3.5" />
            {syncing ? "同步中…" : `同步 ${queue.length} 条`}
          </button>
        )}
      </header>

      <div className="space-y-3 rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
        <textarea
          rows={5}
          value={rawText}
          onChange={(e) => setRawText(e.target.value)}
          placeholder="粘贴电子书摘录、随手灵感，或下方选一张刚截的书页图…"
          className="w-full resize-none bg-transparent text-[15px] leading-relaxed text-stone-800 placeholder:text-stone-400 focus:outline-none"
        />

        {previewUrl && (
          <div className="relative inline-block overflow-hidden rounded-xl border border-stone-200">
            <img src={previewUrl} alt="书页截图" className="max-h-48 object-contain" />
            <button
              type="button"
              onClick={() => setImageFile(null)}
              className="absolute right-1.5 top-1.5 rounded-full bg-stone-900/75 p-1 text-white"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        <div className="flex items-center gap-2 rounded-xl border border-amber-200/80 bg-amber-50/60 px-3 py-2">
          <Sparkles className="h-4 w-4 shrink-0 text-amber-600" />
          <input
            value={userNote}
            onChange={(e) => setUserNote(e.target.value)}
            placeholder="顺手加一句批注（可选）"
            className="w-full bg-transparent text-sm focus:outline-none"
          />
        </div>

        <div className="flex items-center gap-2 rounded-xl border border-stone-200 bg-stone-50 px-3 py-2">
          <BookOpen className="h-4 w-4 shrink-0 text-indigo-600" />
          <input
            value={sourceBook}
            onChange={(e) => setSourceBook(e.target.value)}
            placeholder="当前在读书名（自动记忆）"
            className="w-full bg-transparent text-sm focus:outline-none"
          />
        </div>

        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) setImageFile(f);
          }}
        />

        <div className="flex items-center gap-2 pt-1">
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-stone-200 bg-stone-50 py-2.5 text-sm font-semibold text-stone-700"
          >
            <ImageIcon className="h-4 w-4" />
            选截图/拍照
          </button>
          <button
            type="button"
            disabled={submitting || (!rawText.trim() && !userNote.trim() && !imageFile)}
            onClick={() => void handleSubmit()}
            className="inline-flex flex-[1.4] items-center justify-center gap-1.5 rounded-xl bg-stone-900 py-2.5 text-sm font-bold text-white disabled:opacity-40"
          >
            <Send className="h-4 w-4" />
            {submitting ? "投喂中…" : "立即投喂"}
          </button>
        </div>
      </div>

      {statusMsg && (
        <div className="mt-3 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800">
          {statusMsg}
        </div>
      )}

      {queue.length > 0 && (
        <div className="mt-5 space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-bold text-stone-500">
            <WifiOff className="h-3.5 w-3.5" /> 待同步离线队列（{queue.length}）
          </div>
          {queue.map((q) => (
            <div key={q.id} className="rounded-xl border border-stone-200 bg-white p-3 text-xs text-stone-600">
              {q.raw_text || q.user_note || "[书页截图]"}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
