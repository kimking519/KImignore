import React, { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { BookMarked, RefreshCw } from "lucide-react";
import { api, CardOut, TopicDetail, TopicSummary } from "../api/client";

interface Props {
  topics: TopicSummary[];
  onSelectCard: (card: CardOut) => void;
  onRefreshList: () => void;
}

function stripFrontmatter(md: string): string {
  return md.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, "");
}

export const TopicWikiView: React.FC<Props> = ({ topics, onSelectCard, onRefreshList }) => {
  const [selectedSlug, setSelectedSlug] = useState<string>(topics[0]?.slug ?? "");
  const [detail, setDetail] = useState<TopicDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    if (!selectedSlug && topics.length > 0) {
      setSelectedSlug(topics[0].slug);
    }
  }, [topics, selectedSlug]);

  useEffect(() => {
    if (!selectedSlug) {
      setDetail(null);
      return;
    }
    setLoading(true);
    api
      .getTopic(selectedSlug)
      .then(setDetail)
      .catch(() => setDetail(null))
      .finally(() => setLoading(false));
  }, [selectedSlug]);

  const handleRefreshWiki = async () => {
    if (!selectedSlug) return;
    setRefreshing(true);
    try {
      await api.refreshTopic(selectedSlug);
      window.setTimeout(() => {
        onRefreshList();
        api.getTopic(selectedSlug).then(setDetail).catch(() => {});
        setRefreshing(false);
      }, 1500);
    } catch {
      setRefreshing(false);
    }
  };

  if (topics.length === 0) {
    return (
      <div className="glass-panel flex flex-col items-center justify-center rounded-2xl border-dashed py-20 text-center">
        <BookMarked className="h-10 w-10 text-amber-400/50" />
        <p className="mt-3 text-sm font-semibold text-[var(--text-primary)]">还没有自动生成的专题知识页</p>
        <p className="mt-1 max-w-md text-xs text-[var(--text-secondary)]">
          配置好云端 API Key 后，随着你随手投喂书摘与截图，AI 会自动把同主题碎片聚沙成塔，生长出结构化的专题百科页。
        </p>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
      <div className="space-y-2 lg:col-span-4">
        {topics.map((t) => (
          <button
            key={t.slug}
            type="button"
            onClick={() => setSelectedSlug(t.slug)}
            className={`w-full rounded-xl border p-3.5 text-left transition cursor-pointer ${
              selectedSlug === t.slug
                ? "border-amber-500/50 bg-amber-500/12 shadow-sm"
                : "glass-panel hover:border-amber-500/30"
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-bold text-[var(--text-primary)]">{t.title}</span>
              <span className="rounded-full bg-white/10 px-2 py-0.5 text-xs font-medium text-[var(--text-secondary)]">
                {t.card_count} 卡
              </span>
            </div>
            {t.summary && (
              <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-[var(--text-secondary)]">
                {t.summary}
              </p>
            )}
          </button>
        ))}
      </div>

      <div className="lg:col-span-8">
        {loading || !detail ? (
          <div className="glass-panel rounded-2xl p-10 text-center text-sm text-[var(--text-muted)]">
            加载专题百科中…
          </div>
        ) : (
          <div className="space-y-5">
            <div className="glass-panel rounded-2xl p-6 shadow-sm">
              <div className="flex items-start justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
                <div>
                  <h2 className="text-xl font-bold text-[var(--text-primary)]">{detail.title}</h2>
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    共收录 {detail.card_count} 张卡片 · 本地文件：{detail.md_path}
                  </p>
                </div>
                <button
                  type="button"
                  disabled={refreshing}
                  onClick={() => void handleRefreshWiki()}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:border-amber-500/40 hover:text-[var(--text-primary)] disabled:opacity-50 cursor-pointer"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
                  {refreshing ? "队列刷新中…" : "刷新 AI 综述"}
                </button>
              </div>

              <div className="wiki-markdown mt-3 text-sm">
                <ReactMarkdown>{stripFrontmatter(detail.markdown_content)}</ReactMarkdown>
              </div>
            </div>

            <div>
              <h3 className="mb-3 text-xs font-bold uppercase tracking-wider text-[var(--text-muted)]">
                本专题收录的原始卡片（{detail.cards.length}）
              </h3>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {detail.cards.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => onSelectCard(c)}
                    className="glass-card rounded-xl p-3.5 text-left cursor-pointer"
                  >
                    <div className="text-sm font-semibold text-[var(--text-primary)]">{c.title}</div>
                    <p className="mt-1 line-clamp-2 text-xs text-[var(--text-secondary)]">
                      {c.user_note || c.highlight_text || c.cleaned_text || c.raw_text}
                    </p>
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
