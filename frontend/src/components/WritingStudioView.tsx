import React, { useState } from "react";
import { Copy, Feather, PlusCircle, Search } from "lucide-react";
import { api, CardOut, SearchHit, WritingAmmoResponse } from "../api/client";

interface Props {
  onSelectCard: (card: CardOut) => void;
}

export const WritingStudioView: React.FC<Props> = ({ onSelectCard }) => {
  const [prompt, setPrompt] = useState("");
  const [draft, setDraft] = useState("");
  const [ammo, setAmmo] = useState<WritingAmmoResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [copiedId, setCopiedId] = useState("");

  const handlePullAmmo = async () => {
    const q = prompt.trim() || draft.trim().slice(-300);
    if (!q) return;
    setLoading(true);
    try {
      const res = await api.writingAmmo(q);
      setAmmo(res);
    } finally {
      setLoading(false);
    }
  };

  const insertCardToDraft = (card: CardOut) => {
    const body = card.highlight_text || card.cleaned_text || card.raw_text || card.user_note;
    const cite = card.source_book ? ` ——《${card.source_book}》` : "";
    const snippet = `\n> ${body}${cite}\n`;
    setDraft((prev) => prev + snippet);
  };

  const copyCard = async (card: CardOut) => {
    const body = card.highlight_text || card.cleaned_text || card.raw_text || card.user_note;
    await navigator.clipboard.writeText(body);
    setCopiedId(card.id);
    window.setTimeout(() => setCopiedId(""), 1500);
  };

  const renderGroup = (title: string, hits: SearchHit[], badgeColor: string) => {
    if (hits.length === 0) return null;
    return (
      <div className="space-y-2">
        <div className="flex items-center gap-2">
          <span className={`rounded-md px-2 py-0.5 text-xs font-bold ${badgeColor}`}>{title}</span>
          <span className="text-xs text-[var(--text-muted)]">{hits.length} 条</span>
        </div>
        <div className="space-y-2">
          {hits.map(({ card }) => (
            <div
              key={card.id}
              className="glass-card rounded-xl p-3"
            >
              <div className="flex items-start justify-between gap-2">
                <button
                  type="button"
                  onClick={() => onSelectCard(card)}
                  className="text-left text-sm font-semibold text-[var(--text-primary)] hover:text-amber-400 cursor-pointer"
                >
                  {card.title}
                </button>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    onClick={() => insertCardToDraft(card)}
                    className="rounded p-1 text-[var(--text-muted)] hover:bg-amber-500/15 hover:text-amber-400 cursor-pointer"
                    title="插入左侧草稿"
                  >
                    <PlusCircle className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => void copyCard(card)}
                    className="rounded p-1 text-[var(--text-muted)] hover:bg-white/10 hover:text-[var(--text-primary)] cursor-pointer"
                    title="复制摘录"
                  >
                    <Copy className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
              {card.user_note && (
                <p className="mt-1 text-xs font-medium text-amber-400">{card.user_note}</p>
              )}
              <p className="mt-1 line-clamp-3 text-xs leading-relaxed text-[var(--text-secondary)]">
                {card.highlight_text || card.cleaned_text || card.raw_text || card.ocr_text}
              </p>
              <div className="mt-1.5 flex items-center justify-between text-[11px] text-[var(--text-muted)]">
                <span className="text-sky-400">{card.source_book ? `《${card.source_book}》` : "日常零碎"}</span>
                {copiedId === card.id && <span className="text-emerald-400">已复制</span>}
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  };

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
      <div className="flex flex-col gap-3 lg:col-span-7">
        <div className="flex gap-2">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[var(--text-muted)]" />
            <input
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void handlePullAmmo();
              }}
              placeholder="输入你想写的文章主题、观点或大纲关键词，拉取个人知识弹药…"
              className="glass-input w-full rounded-xl py-2 pl-9 pr-3 text-sm focus:outline-none"
            />
          </div>
          <button
            type="button"
            disabled={loading}
            onClick={() => void handlePullAmmo()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-amber-500 to-amber-600 px-4 py-2 text-sm font-bold text-zinc-950 hover:from-amber-400 hover:to-amber-500 disabled:opacity-50 cursor-pointer"
          >
            <Feather className="h-4 w-4" />
            {loading ? "召回中…" : "拉取弹药"}
          </button>
        </div>

        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          rows={18}
          placeholder="在这里起草你的文章大纲或正文……&#10;&#10;点击右侧任意知识卡的「+」号，即可把亲手截下的金句、案例与出处一键插入草稿中。"
          className="glass-input w-full flex-1 rounded-2xl p-5 text-[15px] leading-relaxed placeholder:text-[var(--text-muted)] focus:outline-none shadow-sm"
        />
      </div>

      <div className="space-y-4 lg:col-span-5">
        {!ammo ? (
          <div className="glass-panel flex h-full min-h-[360px] flex-col items-center justify-center rounded-2xl border-dashed p-8 text-center">
            <Feather className="h-9 w-9 text-amber-400/50" />
            <p className="mt-3 text-sm font-semibold text-[var(--text-primary)]">写作伴查弹药库</p>
            <p className="mt-1 text-xs leading-relaxed text-[var(--text-secondary)]">
              输入写作主题，系统通过本地全文 + ONNX 语义混合检索，自动将你的历史积累按「个人灵感 / 核心概念 / 案例数据 / 金句」分组呈现在手边。
            </p>
          </div>
        ) : (
          <div className="max-h-[72vh] space-y-5 overflow-y-auto pr-1">
            {renderGroup("我的灵感与批注", ammo.sparks, "bg-amber-500/15 text-amber-400")}
            {renderGroup("核心概念与规律", ammo.concepts, "bg-sky-500/15 text-sky-400")}
            {renderGroup("案例与实验数据", ammo.cases, "bg-emerald-500/15 text-emerald-400")}
            {renderGroup("金句与表达", ammo.quotes, "bg-rose-500/15 text-rose-400")}
            {ammo.sparks.length + ammo.concepts.length + ammo.cases.length + ammo.quotes.length === 0 && (
              <div className="glass-panel rounded-xl p-6 text-center text-xs text-[var(--text-secondary)]">
                暂未匹配到相关卡片，试着换个关键词或先多投喂几条素材吧。
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
