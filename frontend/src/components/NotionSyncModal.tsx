import React, { useEffect, useRef, useState } from "react";
import { CloudDownload, FileArchive, RefreshCw, Upload, X } from "lucide-react";
import { api } from "../api/client";

interface Props {
  open: boolean;
  onClose: () => void;
  onImported: () => void;
}

export const NotionSyncModal: React.FC<Props> = ({ open, onClose, onImported }) => {
  const [mode, setMode] = useState<"zip" | "api">("zip");
  const [zipFiles, setZipFiles] = useState<File[]>([]);
  const [apiToken, setApiToken] = useState("");
  const [overwriteLocal, setOverwriteLocal] = useState(false);
  const [lastSyncAt, setLastSyncAt] = useState("");
  const [busy, setBusy] = useState(false);
  const [progressText, setProgressText] = useState("");
  const [resultMsg, setResultMsg] = useState("");
  const [errMsg, setErrMsg] = useState("");

  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setResultMsg("");
    setErrMsg("");
    api
      .getSettings()
      .then((s) => {
        const nt = s.sync.notion;
        if (nt) {
          setApiToken(nt.api_token || "");
          setOverwriteLocal(Boolean(nt.overwrite_local));
          setLastSyncAt(nt.last_sync_at || "");
        }
      })
      .catch(() => {});
  }, [open]);

  if (!open) return null;

  const parseError = (err: unknown) => {
    let detail = err instanceof Error ? err.message : String(err);
    try {
      const parsed = JSON.parse(detail);
      if (parsed.detail) detail = parsed.detail;
    } catch {
      // plain string
    }
    return detail;
  };

  const addZipFiles = (incoming: FileList | File[]) => {
    const valid = Array.from(incoming).filter((f) => f.name.toLowerCase().endsWith(".zip"));
    if (valid.length === 0) return;
    setZipFiles((prev) => {
      const seen = new Set(prev.map((f) => `${f.name}:${f.size}`));
      const next = [...prev];
      for (const f of valid) {
        const key = `${f.name}:${f.size}`;
        if (!seen.has(key)) {
          seen.add(key);
          next.push(f);
        }
      }
      return next;
    });
  };

  const handleImportZip = async () => {
    if (zipFiles.length === 0 || busy) return;
    setBusy(true);
    setResultMsg("");
    setErrMsg("");
    let totalFound = 0;
    let totalImported = 0;
    let totalUpdated = 0;
    let totalSkipped = 0;
    let totalImages = 0;
    const failedNames: string[] = [];

    try {
      for (let i = 0; i < zipFiles.length; i++) {
        const f = zipFiles[i];
        setProgressText(`正在导入 (${i + 1}/${zipFiles.length})：${f.name}…`);
        try {
          const res = await api.importNotionZip(f, overwriteLocal);
          totalFound += res.total_found;
          totalImported += res.imported;
          totalUpdated += res.updated;
          totalSkipped += res.skipped;
          totalImages += res.images_saved;
        } catch (err) {
          failedNames.push(`${f.name} (${parseError(err)})`);
        }
      }
      setProgressText("");
      setResultMsg(
        `已完成 ${zipFiles.length - failedNames.length}/${zipFiles.length} 个压缩包导入：扫描 ${totalFound} 篇 · 新增 ${totalImported} · 更新 ${totalUpdated} · 跳过 ${totalSkipped} · 本地化 ${totalImages} 张图片`
      );
      if (failedNames.length > 0) {
        setErrMsg(`部分文件导入失败：${failedNames.join("；")}`);
      } else {
        setZipFiles([]);
      }
      onImported();
    } finally {
      setProgressText("");
      setBusy(false);
    }
  };

  const handleSyncApi = async () => {
    if (busy) return;
    setBusy(true);
    setResultMsg("");
    setErrMsg("");
    try {
      const res = await api.syncNotionApi({
        api_token: apiToken.trim() || undefined,
        overwrite_local: overwriteLocal,
      });
      setLastSyncAt(res.synced_at);
      setResultMsg(
        `同步完成：扫描 ${res.total_found} 页 · 新增 ${res.imported} · 更新 ${res.updated} · 未变跳过 ${res.skipped} · 抢救本地化 ${res.images_saved} 张图片`
      );
      onImported();
    } catch (err) {
      setErrMsg(parseError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-[3px]">
      <div className="w-full max-w-lg rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-elevated)] text-[var(--text-primary)] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-5 py-4">
          <div className="flex items-center gap-2 font-bold">
            <CloudDownload className="h-4 w-4 text-amber-400" />
            批量导入 & 增量同步 Notion 笔记
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-white/10 cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 p-5">
          {/* Channel Switcher */}
          <div className="grid grid-cols-2 gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-black/20 p-1">
            <button
              type="button"
              onClick={() => {
                setMode("zip");
                setErrMsg("");
                setResultMsg("");
              }}
              className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-semibold transition cursor-pointer ${
                mode === "zip"
                  ? "bg-amber-500 text-zinc-950 font-bold"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              <FileArchive className="h-3.5 w-3.5" />
              导出 ZIP 批量搬家
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("api");
                setErrMsg("");
                setResultMsg("");
              }}
              className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-semibold transition cursor-pointer ${
                mode === "api"
                  ? "bg-amber-500 text-zinc-950 font-bold"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Notion API 增量同步
            </button>
          </div>

          {mode === "zip" ? (
            <div className="space-y-3">
              <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
                在 Notion 中点击 <strong>Export → Markdown &amp; CSV</strong>（勾选 Include subpages），直接拖入或选择导出的 <code>.zip</code> 压缩包。系统会自动清洗 32 位乱码后缀、还原完整父子页面树，并将所有内嵌图片转存到本地 <code>vault/assets/</code>。
              </p>

              <input
                ref={fileRef}
                type="file"
                accept=".zip,application/zip"
                multiple
                className="hidden"
                onChange={(e) => {
                  if (e.target.files) addZipFiles(e.target.files);
                  e.target.value = "";
                }}
              />

              <div
                onClick={() => fileRef.current?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  if (e.dataTransfer.files) addZipFiles(e.dataTransfer.files);
                }}
                className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-amber-500/40 bg-amber-500/5 py-6 text-center hover:bg-amber-500/10 transition"
              >
                <Upload className="h-7 w-7 text-amber-400" />
                <p className="mt-2 text-xs font-semibold text-[var(--text-primary)]">
                  点击多选或一次拖入多个 Notion 导出的 .zip 压缩包
                </p>
                <p className="mt-0.5 text-[11px] text-[var(--text-muted)]">
                  支持按住 Ctrl / Shift 多选，自动合并去重并还原页面树
                </p>
              </div>

              {zipFiles.length > 0 && (
                <div className="max-h-32 space-y-1.5 overflow-y-auto rounded-xl border border-[var(--border-subtle)] bg-black/15 p-2">
                  {zipFiles.map((f, idx) => (
                    <div
                      key={`${f.name}-${idx}`}
                      className="flex items-center justify-between gap-2 rounded-lg bg-white/5 px-2.5 py-1.5 text-xs"
                    >
                      <span className="truncate text-[var(--text-primary)]">
                        {f.name}{" "}
                        <span className="text-[10px] text-[var(--text-muted)]">
                          ({(f.size / 1024).toFixed(1)} KB)
                        </span>
                      </span>
                      <button
                        type="button"
                        onClick={() => setZipFiles((prev) => prev.filter((_, i) => i !== idx))}
                        className="rounded p-0.5 text-[var(--text-muted)] hover:bg-red-500/15 hover:text-red-400 cursor-pointer"
                        title="移除"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {progressText && (
                <div className="text-xs font-medium text-amber-400">{progressText}</div>
              )}
            </div>
          ) : (
            <div className="space-y-3">
              <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
                在 Notion 开发者后台创建免费 Internal Integration 获取 Token（<code>ntn_...</code> 或 <code>secret_...</code>），并在 Notion 页面右上角 <strong>Connections</strong> 中授权该 Integration。同步时会自动把 1 小时过期的 Notion 图片永久转存本地。
              </p>

              <div>
                <label className="mb-1 block text-xs font-semibold text-[var(--text-secondary)]">
                  Notion Integration Token
                </label>
                <input
                  type="password"
                  value={apiToken}
                  onChange={(e) => setApiToken(e.target.value)}
                  placeholder="ntn_... 或 secret_..."
                  className="glass-input w-full rounded-lg px-3 py-2 text-sm focus:outline-none"
                />
              </div>

              {lastSyncAt && (
                <div className="text-[11px] text-[var(--text-muted)]">
                  上次 API 同步：{lastSyncAt.slice(0, 19).replace("T", " ")}
                </div>
              )}
            </div>
          )}

          <label className="inline-flex items-center gap-2 text-xs text-[var(--text-secondary)] cursor-pointer">
            <input
              type="checkbox"
              checked={overwriteLocal}
              onChange={(e) => setOverwriteLocal(e.target.checked)}
            />
            强制覆盖本地已修改过的同 ID 笔记（默认关闭，保护你的本地修改）
          </label>

          {resultMsg && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs font-medium text-emerald-400">
              {resultMsg}
            </div>
          )}
          {errMsg && (
            <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs font-medium text-red-400">
              {errMsg}
            </div>
          )}
        </div>

        <div className="flex justify-end gap-2 border-t border-[var(--border-subtle)] px-5 py-3.5">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl px-4 py-2 text-xs font-medium text-[var(--text-secondary)] hover:bg-white/10 cursor-pointer"
          >
            关闭
          </button>
          {mode === "zip" ? (
            <button
              type="button"
              disabled={busy || zipFiles.length === 0}
              onClick={() => void handleImportZip()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500 px-4 py-2 text-xs font-bold text-zinc-950 hover:bg-amber-400 disabled:opacity-40 cursor-pointer"
            >
              <Upload className="h-3.5 w-3.5" />
              {busy ? "批量导入中…" : `开始批量导入${zipFiles.length > 0 ? ` (${zipFiles.length} 个)` : ""}`}
            </button>
          ) : (
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleSyncApi()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500 px-4 py-2 text-xs font-bold text-zinc-950 hover:bg-amber-400 disabled:opacity-40 cursor-pointer"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
              {busy ? "增量同步中…" : "立即增量同步"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
