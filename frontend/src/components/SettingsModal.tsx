import React, { useCallback, useEffect, useState } from "react";
import QRCode from "qrcode";
import { Check, Cloud, KeyRound, Power, RefreshCw, Smartphone, Type, X } from "lucide-react";
import { api, AppSettings, ProviderProfile } from "../api/client";
import { applyGlobalFont, FONT_PRESETS } from "../utils/fonts";

interface Props {
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}

const PROVIDER_ORDER = ["deepseek", "kimi", "gemini", "qwen", "openai", "custom"];

function fmtLocalTime(iso?: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 19).replace("T", " ");
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

export const SettingsModal: React.FC<Props> = ({ open, onClose, onSaved }) => {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [aiEnabled, setAiEnabled] = useState(true);
  const [activeProvider, setActiveProvider] = useState("deepseek");
  const [providers, setProviders] = useState<Record<string, ProviderProfile>>({});
  const [availableModels, setAvailableModels] = useState<string[]>([]);
  const [loadingModels, setLoadingModels] = useState(false);
  const [modelErr, setModelErr] = useState("");
  const [enableLan, setEnableLan] = useState(true);
  const [syncTab, setSyncTab] = useState<"baidu_api" | "folder">("baidu_api");
  const [cloudSyncDir, setCloudSyncDir] = useState("");
  const [autoSyncStartup, setAutoSyncStartup] = useState(true);
  const [baiduAppKey, setBaiduAppKey] = useState("");
  const [baiduSecretKey, setBaiduSecretKey] = useState("");
  const [baiduRemoteDir, setBaiduRemoteDir] = useState("/apps/KimIgnore");
  const [baiduAuthCode, setBaiduAuthCode] = useState("");
  const [baiduAuthorized, setBaiduAuthorized] = useState(false);
  const [bindingCode, setBindingCode] = useState(false);
  const [fontPreset, setFontPreset] = useState("system");
  const [fontCustom, setFontCustom] = useState("");
  const [fontSize, setFontSize] = useState(15);
  const [syncingCloud, setSyncingCloud] = useState(false);
  const [cloudSyncMsg, setCloudSyncMsg] = useState("");
  const [mobileUrl, setMobileUrl] = useState("");
  const [qrDataUrl, setQrDataUrl] = useState("");
  const [copiedUrl, setCopiedUrl] = useState(false);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState("");

  const loadModelsForProvider = useCallback(
    async (pid: string, prof: ProviderProfile, silent = false) => {
      if (!prof.api_key && !prof.api_key_set) {
        setAvailableModels([]);
        if (!silent) setModelErr("请先为当前平台填写 API Key");
        return;
      }
      setLoadingModels(true);
      setModelErr("");
      try {
        const res = await api.fetchModels({
          provider: pid,
          base_url: prof.base_url.trim(),
          api_key: prof.api_key.trim(),
        });
        setAvailableModels(res.models);
        if (res.models.length > 0 && !res.models.includes(prof.model)) {
          setProviders((prev) => ({
            ...prev,
            [pid]: { ...prev[pid], model: res.models[0] },
          }));
        }
      } catch (err) {
        setAvailableModels([]);
        if (!silent) {
          let detail = err instanceof Error ? err.message : String(err);
          try {
            const parsed = JSON.parse(detail);
            if (parsed.detail) detail = parsed.detail;
          } catch {
            // plain string
          }
          setModelErr(detail);
        }
      } finally {
        setLoadingModels(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!open) return;
    api.getSettings().then((s) => {
      setSettings(s);
      setAiEnabled(s.llm.enabled ?? true);
      const pid = s.llm.active_provider || "deepseek";
      setActiveProvider(pid);
      setProviders(s.llm.providers || {});
      setEnableLan(s.sync.enable_lan);
      setCloudSyncDir(s.sync.cloud_sync_dir || "");
      setAutoSyncStartup(s.sync.auto_sync_on_startup ?? true);
      setFontPreset(s.ui_font_family || "system");
      setFontCustom(s.ui_font_custom || "");
      setFontSize(s.ui_font_size || 15);
      const bp = s.sync.baidu_pan;
      if (bp) {
        setBaiduAppKey(bp.app_key || "");
        setBaiduSecretKey(bp.secret_key || "");
        setBaiduRemoteDir(bp.remote_dir || "/apps/KimIgnore");
        setBaiduAuthorized(Boolean(bp.authorized));
      }
      setCloudSyncMsg(
        bp?.last_sync_at
          ? `上次百度 API 同步：${fmtLocalTime(bp.last_sync_at)}`
          : s.sync.last_cloud_sync_at
            ? `上次目录同步：${fmtLocalTime(s.sync.last_cloud_sync_at)}`
            : "尚未进行过云同步"
      );
      setMsg("");
      setModelErr("");
      const activeProf = s.llm.providers?.[pid];
      if (activeProf && (activeProf.api_key_set || activeProf.api_key)) {
        void loadModelsForProvider(pid, activeProf, true);
      } else {
        setAvailableModels([]);
      }
    });
    fetch("/api/v1/network/info")
      .then((r) => r.json())
      .then((d) => {
        const url = d.mobile_pwa_url || "";
        setMobileUrl(url);
        if (url) {
          QRCode.toDataURL(url, { width: 156, margin: 1, color: { dark: "#1E2022", light: "#FFFFFF" } })
            .then(setQrDataUrl)
            .catch(() => setQrDataUrl(""));
        }
      })
      .catch(() => {});
  }, [open, loadModelsForProvider]);

  if (!open || !settings) return null;

  const currentProf: ProviderProfile = providers[activeProvider] || {
    name: activeProvider,
    base_url: "",
    api_key: "",
    model: "",
  };

  const updateCurrentField = (field: keyof ProviderProfile, value: string) => {
    setProviders((prev) => ({
      ...prev,
      [activeProvider]: {
        ...(prev[activeProvider] || currentProf),
        [field]: value,
      },
    }));
  };

  const handleSelectProvider = (pid: string) => {
    setActiveProvider(pid);
    setModelErr("");
    setAvailableModels([]);
    const nextProf = providers[pid];
    if (nextProf && (nextProf.api_key_set || nextProf.api_key)) {
      void loadModelsForProvider(pid, nextProf, true);
    }
  };

  const handleCloudSyncNow = async () => {
    const dir = cloudSyncDir.trim();
    if (!dir) {
      setCloudSyncMsg("请先填写你的百度网盘本地同步文件夹路径");
      return;
    }
    setSyncingCloud(true);
    setCloudSyncMsg("正在双向同步与热备份数据库…");
    try {
      await api.updateSettings({
        sync: { cloud_sync_dir: dir, auto_sync_on_startup: autoSyncStartup },
      });
      const res = await api.syncCloud(dir);
      setCloudSyncMsg(
        `✅ 同步完成：拉取 ${res.pulled_cards} 张新卡 / ${res.ingested_drops} 条网盘投喂 · 推送 ${res.pushed_files} 个文件 · SQLite 快照已热备`
      );
      onSaved();
    } catch (err) {
      setCloudSyncMsg(`同步失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSyncingCloud(false);
    }
  };

  const handleBaiduAuthorize = async () => {
    if (!baiduAppKey.trim() || (!baiduSecretKey.trim() && !settings?.sync.baidu_pan?.secret_key_set)) {
      setCloudSyncMsg("请先填写百度网盘开放平台的 AppKey 和 SecretKey");
      return;
    }
    try {
      await api.updateSettings({
        sync: {
          baidu_pan: {
            app_key: baiduAppKey.trim(),
            secret_key: baiduSecretKey.trim(),
            remote_dir: baiduRemoteDir.trim() || "/apps/KimIgnore",
          },
        },
      });
      const res = await api.getBaiduAuthUrl(baiduAppKey.trim());
      window.open(res.authorize_url, "_blank");
      setCloudSyncMsg("已打开百度授权页（oob 免回调模式）：点击同意后，将网页显示的授权码粘贴到下方并点「确认绑定」");
    } catch (err) {
      setCloudSyncMsg(`获取授权链接失败：${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleBindBaiduCode = async () => {
    const code = baiduAuthCode.trim();
    if (!code) {
      setCloudSyncMsg("请先粘贴百度授权页显示的授权码");
      return;
    }
    setBindingCode(true);
    try {
      await api.updateSettings({
        sync: {
          baidu_pan: {
            app_key: baiduAppKey.trim(),
            secret_key: baiduSecretKey.trim(),
            remote_dir: baiduRemoteDir.trim() || "/apps/KimIgnore",
          },
        },
      });
      await api.exchangeBaiduCode(code);
      setBaiduAuthorized(true);
      setBaiduAuthCode("");
      setCloudSyncMsg("✅ 百度网盘授权绑定成功！现在可以直接点击「立即同步」（后续自动续期）");
      onSaved();
    } catch (err) {
      let detail = err instanceof Error ? err.message : String(err);
      try {
        const parsed = JSON.parse(detail);
        if (parsed.detail) detail = parsed.detail;
      } catch {
        // plain string
      }
      setCloudSyncMsg(`绑定失败：${detail}`);
    } finally {
      setBindingCode(false);
    }
  };

  const handleBaiduSyncNow = async () => {
    setSyncingCloud(true);
    setCloudSyncMsg("正在通过百度网盘 Open API 双向同步与热备份…");
    try {
      await api.updateSettings({
        sync: {
          baidu_pan: {
            app_key: baiduAppKey.trim(),
            secret_key: baiduSecretKey.trim(),
            remote_dir: baiduRemoteDir.trim() || "/apps/KimIgnore",
          },
        },
      });
      const res = await api.syncBaiduNow();
      setBaiduAuthorized(true);
      setCloudSyncMsg(
        `✅ 百度 API 同步完成：拉取 ${res.pulled_cards} 张新卡 / ${res.ingested_drops} 条网盘投喂 · 上传 ${res.uploaded_files} 个文件（含 SQLite 热备）`
      );
      onSaved();
    } catch (err) {
      let detail = err instanceof Error ? err.message : String(err);
      try {
        const parsed = JSON.parse(detail);
        if (parsed.detail) detail = parsed.detail;
      } catch {
        // plain string
      }
      setCloudSyncMsg(`同步失败：${detail}`);
    } finally {
      setSyncingCloud(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      applyGlobalFont(fontPreset, fontCustom, fontSize);
      const res = await api.updateSettings({
        ui_font_family: fontPreset,
        ui_font_custom: fontCustom.trim(),
        ui_font_size: fontSize,
        llm: {
          enabled: aiEnabled,
          active_provider: activeProvider,
          providers,
        },
        sync: {
          enable_lan: enableLan,
          cloud_sync_dir: cloudSyncDir.trim(),
          auto_sync_on_startup: autoSyncStartup,
          baidu_pan: {
            app_key: baiduAppKey.trim(),
            secret_key: baiduSecretKey.trim(),
            remote_dir: baiduRemoteDir.trim() || "/apps/KimIgnore",
          },
        },
      });
      setMsg(
        !aiEnabled
          ? "已保存（已停用云端 AI，当前为纯本地离线模式）"
          : res.resumed_deferred_jobs > 0
            ? `已保存所有平台配置，并唤醒 ${res.resumed_deferred_jobs} 条待整编卡片！`
            : "已保存（各平台 API Key 与模型已独立存储）"
      );
      onSaved();
      window.setTimeout(onClose, 900);
    } finally {
      setSaving(false);
    }
  };

  const orderedIds = [
    ...PROVIDER_ORDER.filter((id) => id in providers),
    ...Object.keys(providers).filter((id) => !PROVIDER_ORDER.includes(id)),
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-[3px]">
      <div className="w-full max-w-lg rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-elevated)] text-[var(--text-primary)] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-5 py-4">
          <div className="flex items-center gap-2 font-bold text-[var(--text-primary)]">
            <KeyRound className="h-4 w-4 text-amber-400" />
            系统与多平台 AI 整编配置
          </div>
          <button type="button" onClick={onClose} className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-white/10 cursor-pointer">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-[78vh] space-y-4 overflow-y-auto p-5">
          {/* Master AI Enable / Disable Switch */}
          <div
            className={`flex items-center justify-between gap-3 rounded-xl border p-3.5 transition ${
              aiEnabled
                ? "border-emerald-500/30 bg-emerald-500/8"
                : "border-[var(--border-subtle)] bg-white/5"
            }`}
          >
            <div className="min-w-0">
              <div className="flex items-center gap-2 text-xs font-bold text-[var(--text-primary)]">
                <Power className={`h-3.5 w-3.5 ${aiEnabled ? "text-emerald-400" : "text-[var(--text-muted)]"}`} />
                云端 AI 自动整编开关
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                    aiEnabled
                      ? "bg-emerald-500/20 text-emerald-400"
                      : "bg-white/10 text-[var(--text-muted)]"
                  }`}
                >
                  {aiEnabled ? "已启用" : "已停用"}
                </span>
              </div>
              <p className="mt-1 text-[11px] leading-relaxed text-[var(--text-muted)]">
                {aiEnabled
                  ? "已开启：新入库卡片将自动调用下方云端模型提炼标题、标签与主题百科。"
                  : "已停用：仅使用纯本地离线 OCR 与向量检索，不调用云端 AI 接口、不消耗 API 额度。"}
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={aiEnabled}
              onClick={() => setAiEnabled((v) => !v)}
              className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition cursor-pointer ${
                aiEnabled ? "bg-emerald-500" : "bg-zinc-600"
              }`}
            >
              <span
                className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
                  aiEnabled ? "translate-x-6" : "translate-x-1"
                }`}
              />
            </button>
          </div>

          {/* Multi-provider independent profile switcher */}
          <div className={aiEnabled ? "space-y-4" : "space-y-4 opacity-50 transition"}>
          <div>
            <div className="mb-1.5 text-xs font-semibold text-[var(--text-secondary)]">
              选择当前平台（各平台独立保存 API Key 与模型，切换即同步）
            </div>
            <div className="flex flex-wrap gap-1.5">
              {orderedIds.map((pid) => {
                const p = providers[pid];
                const isActive = pid === activeProvider;
                const hasKey = Boolean(p?.api_key_set || (p?.api_key && p.api_key.trim()));
                return (
                  <button
                    key={pid}
                    type="button"
                    onClick={() => handleSelectProvider(pid)}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition cursor-pointer ${
                      isActive
                        ? "border-amber-500 bg-amber-500 text-zinc-950 font-bold shadow-xs"
                        : "border-[var(--border-subtle)] bg-white/5 text-[var(--text-secondary)] hover:border-amber-500/40"
                    }`}
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        hasKey ? "bg-emerald-400" : isActive ? "bg-zinc-900/40" : "bg-zinc-500"
                      }`}
                    />
                    {p?.name || pid}
                  </button>
                );
              })}
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-[var(--text-secondary)]">
              {currentProf.name} — API Base URL
            </label>
            <input
              value={currentProf.base_url}
              onChange={(e) => updateCurrentField("base_url", e.target.value)}
              className="glass-input w-full rounded-lg px-3 py-2 text-sm focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-[var(--text-secondary)]">
                {currentProf.name} API Key
              </label>
              <input
                type="password"
                value={currentProf.api_key}
                onChange={(e) => updateCurrentField("api_key", e.target.value)}
                placeholder="sk-..."
                className="glass-input w-full rounded-lg px-3 py-2 text-sm focus:outline-none"
              />
            </div>
            <div>
              <div className="mb-1 flex items-center justify-between">
                <label className="text-xs font-semibold text-[var(--text-secondary)]">
                  模型名称{availableModels.length > 0 ? `（共 ${availableModels.length} 个）` : ""}
                </label>
                <button
                  type="button"
                  disabled={loadingModels}
                  onClick={() => void loadModelsForProvider(activeProvider, currentProf, false)}
                  className="inline-flex items-center gap-1 rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] font-semibold text-amber-400 hover:bg-amber-500/25 disabled:opacity-50 cursor-pointer"
                >
                  <RefreshCw className={`h-3 w-3 ${loadingModels ? "animate-spin" : ""}`} />
                  {loadingModels ? "获取中…" : "获取模型"}
                </button>
              </div>
              {availableModels.length > 0 ? (
                <select
                  value={currentProf.model}
                  onChange={(e) => updateCurrentField("model", e.target.value)}
                  className="glass-input w-full rounded-lg px-2.5 py-2 text-sm focus:outline-none"
                >
                  {!availableModels.includes(currentProf.model) && currentProf.model && (
                    <option value={currentProf.model}>{currentProf.model}（当前）</option>
                  )}
                  {availableModels.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  value={currentProf.model}
                  onChange={(e) => updateCurrentField("model", e.target.value)}
                  placeholder="填完 Key 后点「获取模型」"
                  className="glass-input w-full rounded-lg px-3 py-2 text-sm focus:outline-none"
                />
              )}
            </div>
          </div>
          {modelErr && <div className="text-xs text-red-400">{modelErr}</div>}
          </div>

          <p className="rounded-lg border border-[var(--border-subtle)] bg-white/5 px-3 py-2 text-[11px] leading-relaxed text-[var(--text-muted)]">
            隐私说明：截图原图与离线 OCR / ONNX 向量 100% 留在你本地电脑（{settings.vault_dir}）；仅将提炼后的纯文本发往当前选中的平台接口。
          </p>

          {/* Global Typography & Font Settings */}
          <div className="rounded-xl border border-amber-500/25 bg-amber-500/5 p-3.5 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-bold text-amber-400">
                <Type className="h-3.5 w-3.5" />
                全局字体与正文字号（点击即时预览）
              </div>
              <div className="inline-flex items-center gap-1 text-[11px]">
                {[14, 15, 16, 18].map((sz) => (
                  <button
                    key={sz}
                    type="button"
                    onClick={() => {
                      setFontSize(sz);
                      applyGlobalFont(fontPreset, fontCustom, sz);
                    }}
                    className={`rounded-md px-2 py-0.5 font-semibold transition cursor-pointer ${
                      fontSize === sz
                        ? "bg-amber-500 text-zinc-950"
                        : "bg-white/8 text-[var(--text-secondary)] hover:bg-white/15"
                    }`}
                  >
                    {sz}px
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
              {FONT_PRESETS.map((fp) => {
                const active = fontPreset === fp.id;
                return (
                  <button
                    key={fp.id}
                    type="button"
                    onClick={() => {
                      setFontPreset(fp.id);
                      applyGlobalFont(fp.id, fontCustom, fontSize);
                    }}
                    style={{ fontFamily: fp.stack }}
                    className={`rounded-lg border px-2.5 py-2 text-left transition cursor-pointer ${
                      active
                        ? "border-amber-500 bg-amber-500/20 text-amber-300"
                        : "border-[var(--border-subtle)] bg-white/5 text-[var(--text-primary)] hover:border-amber-500/40"
                    }`}
                  >
                    <div className="text-xs font-bold">{fp.label}</div>
                    <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">{fp.sample}</div>
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-2">
              <input
                value={fontCustom}
                onChange={(e) => {
                  const val = e.target.value;
                  setFontCustom(val);
                  if (val.trim()) {
                    setFontPreset("custom");
                    applyGlobalFont("custom", val, fontSize);
                  }
                }}
                placeholder="或输入本机已安装的自定义字体名（如 LXGW WenKai、HarmonyOS Sans SC）"
                className="glass-input flex-1 rounded-lg px-2.5 py-1.5 text-xs focus:outline-none"
              />
            </div>
          </div>

          {/* Baidu Netdisk Cloud Backup & Multi-Device Sync (API + Local Folder dual-mode) */}
          <div className="rounded-xl border border-sky-500/30 bg-sky-500/8 p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-bold text-sky-400">
                <Cloud className="h-3.5 w-3.5" />
                百度网盘云备份 & 双向同步
              </div>
              <div className="inline-flex rounded-lg border border-sky-500/30 bg-black/20 p-0.5 text-[11px]">
                <button
                  type="button"
                  onClick={() => setSyncTab("baidu_api")}
                  className={`rounded-md px-2 py-0.5 font-semibold cursor-pointer ${
                    syncTab === "baidu_api" ? "bg-sky-500 text-zinc-950" : "text-[var(--text-secondary)]"
                  }`}
                >
                  Open API 直连
                </button>
                <button
                  type="button"
                  onClick={() => setSyncTab("folder")}
                  className={`rounded-md px-2 py-0.5 font-semibold cursor-pointer ${
                    syncTab === "folder" ? "bg-sky-500 text-zinc-950" : "text-[var(--text-secondary)]"
                  }`}
                >
                  本地同步目录
                </button>
              </div>
            </div>

            {syncTab === "baidu_api" ? (
              <div className="space-y-2">
                <div className="grid grid-cols-2 gap-2">
                  <input
                    value={baiduAppKey}
                    onChange={(e) => setBaiduAppKey(e.target.value)}
                    placeholder="百度开放平台 AppKey"
                    className="glass-input rounded-lg px-2.5 py-1.5 text-xs focus:outline-none"
                  />
                  <input
                    type="password"
                    value={baiduSecretKey}
                    onChange={(e) => setBaiduSecretKey(e.target.value)}
                    placeholder="SecretKey"
                    className="glass-input rounded-lg px-2.5 py-1.5 text-xs focus:outline-none"
                  />
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    value={baiduRemoteDir}
                    onChange={(e) => setBaiduRemoteDir(e.target.value)}
                    placeholder="/apps/你的应用名"
                    className="glass-input flex-1 min-w-[140px] rounded-lg px-2.5 py-1.5 text-xs focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => void handleBaiduAuthorize()}
                    className={`shrink-0 rounded-lg border px-2.5 py-1.5 text-xs font-semibold cursor-pointer ${
                      baiduAuthorized
                        ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-400"
                        : "border-sky-500/40 bg-sky-500/15 text-sky-400 hover:bg-sky-500/25"
                    }`}
                  >
                    {baiduAuthorized ? "已授权（重授）" : "1. 获取授权码"}
                  </button>
                  <button
                    type="button"
                    disabled={syncingCloud}
                    onClick={() => void handleBaiduSyncNow()}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-bold text-zinc-950 hover:bg-sky-400 disabled:opacity-50 cursor-pointer"
                  >
                    <RefreshCw className={`h-3 w-3 ${syncingCloud ? "animate-spin" : ""}`} />
                    {syncingCloud ? "同步中…" : "立即同步"}
                  </button>
                </div>
                <div className="flex items-center gap-2">
                  <input
                    value={baiduAuthCode}
                    onChange={(e) => setBaiduAuthCode(e.target.value)}
                    placeholder="2. 粘贴百度页面显示的授权码 (code) 后点右侧绑定"
                    className="glass-input flex-1 rounded-lg px-2.5 py-1.5 text-xs focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={bindingCode || !baiduAuthCode.trim()}
                    onClick={() => void handleBindBaiduCode()}
                    className="shrink-0 rounded-lg bg-amber-500 px-3 py-1.5 text-xs font-bold text-zinc-950 hover:bg-amber-400 disabled:opacity-40 cursor-pointer"
                  >
                    {bindingCode ? "绑定中…" : "确认绑定"}
                  </button>
                </div>
                <p className="text-[10px] leading-relaxed text-[var(--text-muted)]">
                  采用百度官方 <code>oob</code> 免回调授权模式：无需在百度后台配置回调域名，一次绑定后自动续期。
                </p>
              </div>
            ) : (
              <div className="space-y-2">
                <div className="flex gap-2">
                  <input
                    value={cloudSyncDir}
                    onChange={(e) => setCloudSyncDir(e.target.value)}
                    placeholder="填写百度网盘本地同步文件夹路径，如 D:\BaiduSyncdisk\KimIgnore"
                    className="glass-input flex-1 rounded-lg px-2.5 py-1.5 text-xs focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={syncingCloud}
                    onClick={() => void handleCloudSyncNow()}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-bold text-zinc-950 hover:bg-sky-400 disabled:opacity-50 cursor-pointer"
                  >
                    <RefreshCw className={`h-3 w-3 ${syncingCloud ? "animate-spin" : ""}`} />
                    {syncingCloud ? "同步中…" : "立即同步"}
                  </button>
                </div>
                <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)]">
                  <input
                    type="checkbox"
                    checked={autoSyncStartup}
                    onChange={(e) => setAutoSyncStartup(e.target.checked)}
                  />
                  启动 KimIgnore 时自动双向同步本地目录
                </label>
              </div>
            )}
            {cloudSyncMsg && <div className="text-[11px] font-medium text-sky-400">{cloudSyncMsg}</div>}
          </div>

          {/* Mobile PWA LAN Sync & QR Code */}
          <div className="rounded-xl border border-[var(--border-subtle)] bg-white/5 p-3.5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5 text-xs font-bold text-[var(--text-primary)]">
                <Smartphone className="h-3.5 w-3.5 text-sky-400" />
                手机扫码快投（零安装 PWA · 离线队列）
              </div>
              <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
                <input
                  type="checkbox"
                  checked={enableLan}
                  onChange={(e) => setEnableLan(e.target.checked)}
                />
                允许局域网手机连接
              </label>
            </div>
            <div className="mt-3 flex items-center gap-3.5">
              {qrDataUrl && (
                <img
                  src={qrDataUrl}
                  alt="手机扫码直连"
                  className="h-28 w-28 shrink-0 rounded-xl border border-white/20 bg-white p-1.5 shadow-sm"
                />
              )}
              <div className="min-w-0 flex-1 space-y-2">
                <p className="text-[11px] leading-relaxed text-[var(--text-secondary)]">
                  手机连上同一 Wi-Fi，扫码打开后点浏览器菜单<strong>「添加到主屏幕」</strong>，即可变身桌面快投 App（出门断网也能先暂存，回家一键同步）。
                </p>
                {mobileUrl && (
                  <div className="flex items-center justify-between gap-2 rounded-lg border border-[var(--border-subtle)] bg-black/20 px-2.5 py-1.5">
                    <span className="truncate font-mono text-[10px] text-sky-400">{mobileUrl}</span>
                    <button
                      type="button"
                      onClick={() => {
                        void navigator.clipboard.writeText(mobileUrl);
                        setCopiedUrl(true);
                        window.setTimeout(() => setCopiedUrl(false), 1500);
                      }}
                      className="shrink-0 rounded bg-sky-500/15 px-2 py-0.5 text-[11px] font-semibold text-sky-400 hover:bg-sky-500/25 cursor-pointer"
                    >
                      {copiedUrl ? "已复制" : "复制"}
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>

          {msg && <div className="text-xs font-semibold text-emerald-400">{msg}</div>}
        </div>

        <div className="flex justify-end gap-2 border-t border-[var(--border-subtle)] px-5 py-3.5">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl px-4 py-2 text-xs font-medium text-[var(--text-secondary)] hover:bg-white/10 cursor-pointer"
          >
            取消
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => void handleSave()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500 px-4 py-2 text-xs font-bold text-zinc-950 hover:bg-amber-400 disabled:opacity-50 cursor-pointer"
          >
            <Check className="h-3.5 w-3.5" />
            {saving ? "保存中…" : "保存配置"}
          </button>
        </div>
      </div>
    </div>
  );
};
