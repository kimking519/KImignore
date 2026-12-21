import React, { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp, Search, X } from "lucide-react";

interface Props {
  open: boolean;
  onClose: () => void;
}

type HighlightRegistryLike = {
  set: (name: string, highlight: unknown) => void;
  delete: (name: string) => void;
};

type HighlightCtor = new (...ranges: Range[]) => unknown;

function getHighlightApi(): { registry: HighlightRegistryLike; Ctor: HighlightCtor } | null {
  const cssObj = (window as unknown as { CSS?: { highlights?: HighlightRegistryLike } }).CSS;
  const ctor = (window as unknown as { Highlight?: HighlightCtor }).Highlight;
  if (cssObj?.highlights && typeof ctor === "function") {
    return { registry: cssObj.highlights, Ctor: ctor };
  }
  return null;
}

function collectTextRanges(root: Node, query: string): Range[] {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  const ranges: Range[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      const parent = node.parentElement;
      if (!parent) return NodeFilter.FILTER_REJECT;
      if (parent.closest("[data-page-find-ignore='true']")) {
        return NodeFilter.FILTER_REJECT;
      }
      const tag = parent.tagName;
      if (tag === "SCRIPT" || tag === "STYLE" || tag === "NOSCRIPT") {
        return NodeFilter.FILTER_REJECT;
      }
      const style = window.getComputedStyle(parent);
      if (style.display === "none" || style.visibility === "hidden") {
        return NodeFilter.FILTER_REJECT;
      }
      return node.nodeValue && node.nodeValue.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
    },
  });

  let current: Node | null = walker.nextNode();
  while (current) {
    const text = (current.nodeValue || "").toLowerCase();
    let idx = text.indexOf(q);
    while (idx !== -1) {
      const range = document.createRange();
      range.setStart(current, idx);
      range.setEnd(current, idx + q.length);
      ranges.push(range);
      idx = text.indexOf(q, idx + q.length);
    }
    current = walker.nextNode();
  }
  return ranges;
}

function scrollRangeIntoView(range: Range) {
  const rect = range.getBoundingClientRect();
  if (rect.width === 0 && rect.height === 0) return;

  // Find nearest vertically scrollable ancestor
  let el: HTMLElement | null =
    range.startContainer.nodeType === Node.ELEMENT_NODE
      ? (range.startContainer as HTMLElement)
      : range.startContainer.parentElement;

  while (el && el !== document.body) {
    const style = window.getComputedStyle(el);
    const overflowY = style.overflowY;
    if ((overflowY === "auto" || overflowY === "scroll") && el.scrollHeight > el.clientHeight + 4) {
      const containerRect = el.getBoundingClientRect();
      const targetTop = el.scrollTop + (rect.top - containerRect.top) - el.clientHeight * 0.35;
      el.scrollTo({ top: Math.max(0, targetTop), behavior: "smooth" });
      return;
    }
    el = el.parentElement;
  }

  // Fallback to window scroll
  const winTop = window.scrollY + rect.top - window.innerHeight * 0.35;
  window.scrollTo({ top: Math.max(0, winTop), behavior: "smooth" });
}

export const PageFindBar: React.FC<Props> = ({ open, onClose }) => {
  const [query, setQuery] = useState("");
  const [total, setTotal] = useState(0);
  const [activeIdx, setActiveIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const rangesRef = useRef<Range[]>([]);

  const clearHighlights = useCallback(() => {
    const api = getHighlightApi();
    if (api) {
      api.registry.delete("page-find-all");
      api.registry.delete("page-find-active");
    }
    rangesRef.current = [];
  }, []);

  const applyHighlights = useCallback(
    (ranges: Range[], currentIndex: number, scrollToActive: boolean) => {
      const api = getHighlightApi();
      if (!api) return;
      if (ranges.length === 0) {
        api.registry.delete("page-find-all");
        api.registry.delete("page-find-active");
        return;
      }
      api.registry.set("page-find-all", new api.Ctor(...ranges));
      const safeIdx = ((currentIndex % ranges.length) + ranges.length) % ranges.length;
      const target = ranges[safeIdx];
      api.registry.set("page-find-active", new api.Ctor(target));
      if (scrollToActive) {
        scrollRangeIntoView(target);
      }
    },
    []
  );

  useEffect(() => {
    if (!open) {
      clearHighlights();
      return;
    }
    window.setTimeout(() => {
      inputRef.current?.focus();
      inputRef.current?.select();
    }, 20);
  }, [open, clearHighlights]);

  useEffect(() => {
    return () => clearHighlights();
  }, [clearHighlights]);

  useEffect(() => {
    if (!open) return;
    const q = query.trim();
    if (!q) {
      clearHighlights();
      setTotal(0);
      setActiveIdx(0);
      return;
    }

    const root = document.querySelector("main") || document.body;
    const ranges = collectTextRanges(root, q);
    rangesRef.current = ranges;
    setTotal(ranges.length);
    setActiveIdx(0);
    applyHighlights(ranges, 0, true);
  }, [query, open, clearHighlights, applyHighlights]);

  const jump = (delta: number) => {
    const ranges = rangesRef.current;
    if (ranges.length === 0) {
      // Fallback for environments without CSS Highlight API
      const winFind = (window as unknown as { find?: (...args: unknown[]) => boolean }).find;
      if (query.trim() && typeof winFind === "function") {
        winFind(query.trim(), false, delta < 0, true, false, false, false);
      }
      return;
    }
    const next = (activeIdx + delta + ranges.length) % ranges.length;
    setActiveIdx(next);
    applyHighlights(ranges, next, true);
  };

  if (!open) return null;

  return (
    <div
      data-page-find-ignore="true"
      className="fixed right-5 top-16 z-[85] flex items-center gap-1.5 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-elevated)] px-3 py-2 text-xs text-[var(--text-primary)] shadow-2xl backdrop-blur-xl"
    >
      <Search className="h-3.5 w-3.5 shrink-0 text-amber-400" />
      <input
        ref={inputRef}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault();
            onClose();
          } else if (e.key === "Enter") {
            e.preventDefault();
            jump(e.shiftKey ? -1 : 1);
          }
        }}
        placeholder="在当前页面查找…"
        className="w-48 bg-transparent text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none sm:w-56"
      />
      <span className="min-w-[44px] text-right font-mono text-[11px] text-[var(--text-muted)]">
        {query.trim() ? (total > 0 ? `${activeIdx + 1}/${total}` : "0/0") : ""}
      </span>
      <span className="mx-0.5 h-3.5 w-px bg-[var(--border-subtle)]" />
      <button
        type="button"
        disabled={total === 0}
        onClick={() => jump(-1)}
        title="上一个 (Shift+Enter)"
        className="rounded-md p-1 text-[var(--text-secondary)] hover:bg-white/10 hover:text-[var(--text-primary)] disabled:opacity-35 cursor-pointer"
      >
        <ChevronUp className="h-3.5 w-3.5" />
      </button>
      <button
        type="button"
        disabled={total === 0}
        onClick={() => jump(1)}
        title="下一个 (Enter)"
        className="rounded-md p-1 text-[var(--text-secondary)] hover:bg-white/10 hover:text-[var(--text-primary)] disabled:opacity-35 cursor-pointer"
      >
        <ChevronDown className="h-3.5 w-3.5" />
      </button>
      <button
        type="button"
        onClick={onClose}
        title="关闭 (Esc)"
        className="rounded-md p-1 text-[var(--text-muted)] hover:bg-white/10 hover:text-[var(--text-primary)] cursor-pointer"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  );
};
