import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  CloudDownload,
  Feather,
  FilePlus2,
  FileText,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  PlusCircle,
  Search,
  Star,
  StarOff,
  Trash2,
  X,
} from "lucide-react";
import { api, CardOut, NoteDetail, NoteSummary, SearchHit } from "../api/client";
import { NoteEditor, NoteEditorHandle, NoteWordStats } from "./NoteEditor";
import { NotionSyncModal } from "./NotionSyncModal";

interface Props {
  onSelectCard: (card: CardOut) => void;
  onTrashChanged: () => void;
  targetNoteId?: string;
  targetNoteNonce?: number;
}

const EMOJI_CHOICES = ["📝", "📓", "💡", "📚", "🧠", "🎯", "🚀", "📌", "🛠️", "📊", "✨", "🔥", "🗂️", "🌱"];

const LEGACY_UNTITLED_TITLES = new Set(["", "未命名笔记", "未命名子页面", "新页面"]);

function isUntitledTitle(title?: string | null): boolean {
  return LEGACY_UNTITLED_TITLES.has((title || "").trim());
}

function getDisplayTitle(title?: string | null): string {
  const clean = (title || "").trim();
  return isUntitledTitle(clean) ? "新页面" : clean;
}

const LAST_NOTE_STORAGE_KEY = "kimignore_last_note_id";

interface TreeNode extends NoteSummary {
  children: TreeNode[];
}

function buildTree(items: NoteSummary[]): TreeNode[] {
  const map = new Map<string, TreeNode>();
  for (const it of items) {
    map.set(it.id, { ...it, children: [] });
  }
  const roots: TreeNode[] = [];
  for (const node of map.values()) {
    if (node.parent_id && map.has(node.parent_id)) {
      map.get(node.parent_id)!.children.push(node);
    } else {
      roots.push(node);
    }
  }
  return roots;
}

export const NotesWorkspace: React.FC<Props> = ({
  onSelectCard,
  onTrashChanged,
  targetNoteId,
  targetNoteNonce,
}) => {
  const [notes, setNotes] = useState<NoteSummary[]>([]);
  const [initialLoading, setInitialLoading] = useState(true);
  const [filterQ, setFilterQ] = useState("");
  const [activeId, setActiveId] = useState<string>(
    () => targetNoteId || localStorage.getItem(LAST_NOTE_STORAGE_KEY) || ""
  );
  const [activeNote, setActiveNote] = useState<NoteDetail | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [anchorId, setAnchorId] = useState<string>("");
  const [bulkBusy, setBulkBusy] = useState(false);
  const [draggingIds, setDraggingIds] = useState<string[]>([]);
  const [dropTarget, setDropTarget] = useState<{
    id: string;
    position: "before" | "inside" | "after";
  } | null>(null);
  const [shortcutsOpen, setShortcutsOpen] = useState(true);
  const [contextMenu, setContextMenu] = useState<{
    x: number;
    y: number;
    note: NoteSummary;
  } | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [notionModalOpen, setNotionModalOpen] = useState(false);
  const [saveState, setSaveState] = useState<"saved" | "saving" | "dirty">("saved");
  const [wordStats, setWordStats] = useState<NoteWordStats>({
    words: 0,
    charsNoSpaces: 0,
    paragraphs: 0,
    readMinutes: 0,
    selectedWords: 0,
    selectedChars: 0,
  });
  const [statsPopoverOpen, setStatsPopoverOpen] = useState(false);
  const [notice, setNotice] = useState("");

  // Right-side Knowledge Ammo companion drawer
  const [ammoOpen, setAmmoOpen] = useState(false);
  const [ammoQuery, setAmmoQuery] = useState("");
  const [ammoHits, setAmmoHits] = useState<SearchHit[]>([]);
  const [ammoLoading, setAmmoLoading] = useState(false);

  const editorRef = useRef<NoteEditorHandle>(null);
  const titleInputRef = useRef<HTMLInputElement>(null);
  const saveTimerRef = useRef<number | undefined>(undefined);
  const latestDraftRef = useRef<{ title: string; content_md: string } | null>(null);

  const loadList = useCallback(async () => {
    const list = await api.listNotes(filterQ.trim() || undefined);
    setNotes(list);
    return list;
  }, [filterQ]);

  useEffect(() => {
    let cancelled = false;
    const delay = filterQ.trim() ? 150 : 0;
    const t = window.setTimeout(() => {
      void loadList()
        .then((list) => {
          if (cancelled) return;
          if (list.length > 0) {
            setActiveId((prev) => {
              if (prev && list.some((n) => n.id === prev)) return prev;
              const saved = localStorage.getItem(LAST_NOTE_STORAGE_KEY) || "";
              if (saved && list.some((n) => n.id === saved)) return saved;
              return list[0].id;
            });
          } else {
            setActiveId("");
          }
        })
        .finally(() => {
          if (!cancelled) setInitialLoading(false);
        });
    }, delay);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
    };
  }, [loadList, filterQ]);

  useEffect(() => {
    if (activeId) {
      localStorage.setItem(LAST_NOTE_STORAGE_KEY, activeId);
    }
  }, [activeId]);

  useEffect(() => {
    if (!targetNoteId) return;
    setActiveId(targetNoteId);
    if (notes.length > 0) {
      const target = notes.find((n) => n.id === targetNoteId);
      if (target?.parent_id) {
        expandOnlyBranch(target.parent_id);
      }
    }
  }, [targetNoteId, targetNoteNonce, notes.length]);

  useEffect(() => {
    if (!activeId) {
      setActiveNote(null);
      return;
    }
    api
      .getNote(activeId)
      .then((detail) => {
        setActiveNote(detail);
        latestDraftRef.current = { title: detail.title, content_md: detail.content_md };
        setSaveState("saved");
      })
      .catch(() => setActiveNote(null));
  }, [activeId]);

  const flushSave = useCallback(
    async (noteId: string, patch: { title?: string; content_md?: string }) => {
      setSaveState("saving");
      try {
        const updated = await api.patchNote(noteId, patch);
        setNotes((prev) =>
          prev.map((n) =>
            n.id === noteId
              ? { ...n, title: updated.title, updated_at: updated.updated_at }
              : n
          )
        );
        setSaveState("saved");
      } catch {
        setSaveState("dirty");
      }
    },
    []
  );

  const scheduleSave = (noteId: string, patch: { title?: string; content_md?: string }) => {
    setSaveState("dirty");
    if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
    saveTimerRef.current = window.setTimeout(() => {
      void flushSave(noteId, patch);
    }, 650);
  };

  // Accordion expand: only keep the target node & its ancestor chain open; auto-collapse all other branches
  const expandOnlyBranch = useCallback(
    (nodeId: string) => {
      const byId = new Map(notes.map((n) => [n.id, n]));
      const next: Record<string, boolean> = {};
      let curr: NoteSummary | undefined = byId.get(nodeId);
      const seen = new Set<string>();
      while (curr && !seen.has(curr.id)) {
        seen.add(curr.id);
        next[curr.id] = true;
        curr = curr.parent_id ? byId.get(curr.parent_id) : undefined;
      }
      setExpanded(next);
    },
    [notes]
  );

  const toggleExpandAccordion = useCallback(
    (nodeId: string) => {
      if (expanded[nodeId]) {
        setExpanded((prev) => ({ ...prev, [nodeId]: false }));
      } else {
        expandOnlyBranch(nodeId);
      }
    },
    [expanded, expandOnlyBranch]
  );

  const handleCreateNote = async (parentId = "") => {
    const created = await api.createNote({
      title: "",
      icon: parentId ? "📄" : "📝",
      parent_id: parentId,
    });
    if (parentId) {
      expandOnlyBranch(parentId);
    }
    await loadList();
    setActiveId(created.id);
    setActiveNote(created);
  };

  const handleTrashNote = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    const res = await api.deleteNote(id);
    const nextList = await loadList();
    if (activeId === id) {
      setActiveId(nextList[0]?.id || "");
    }
    onTrashChanged();
    setNotice(
      res.affected_count > 1
        ? `已将该笔记及 ${res.affected_count - 1} 篇子页面移入垃圾桶，可随时恢复`
        : "已移入垃圾桶，可在「垃圾桶」中随时恢复"
    );
    window.setTimeout(() => setNotice(""), 2600);
  };

  const handleToggleShortcut = async (target: NoteSummary | NoteDetail) => {
    const nextPinned = !target.is_pinned;
    const updated = await api.patchNote(target.id, { is_pinned: nextPinned });
    if (activeNote && activeNote.id === target.id) {
      setActiveNote(updated);
    }
    await loadList();
    setNotice(
      nextPinned
        ? `已将「${getDisplayTitle(target.title)}」添加到快捷方式`
        : `已从快捷方式移除「${getDisplayTitle(target.title)}」`
    );
    window.setTimeout(() => setNotice(""), 2000);
  };

  const handleTogglePin = async () => {
    if (!activeNote) return;
    await handleToggleShortcut(activeNote);
  };

  const handleBulkShortcut = async (pin: boolean) => {
    if (selectedIds.length === 0 || bulkBusy) return;
    setBulkBusy(true);
    try {
      for (const id of selectedIds) {
        await api.patchNote(id, { is_pinned: pin });
      }
      if (activeNote && selectedIds.includes(activeNote.id)) {
        setActiveNote((prev) => (prev ? { ...prev, is_pinned: pin } : prev));
      }
      await loadList();
      setNotice(pin ? `已将 ${selectedIds.length} 篇笔记添加到快捷方式` : `已从快捷方式移除 ${selectedIds.length} 篇笔记`);
      window.setTimeout(() => setNotice(""), 2000);
    } finally {
      setBulkBusy(false);
    }
  };

  // Close word-stats popover on outside click or Escape
  useEffect(() => {
    if (!statsPopoverOpen) return;
    const close = () => setStatsPopoverOpen(false);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setStatsPopoverOpen(false);
    };
    window.addEventListener("click", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("click", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [statsPopoverOpen]);

  // Close right-click context menu on outside click or Escape
  useEffect(() => {
    if (!contextMenu) return;
    const close = () => setContextMenu(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setContextMenu(null);
    };
    window.addEventListener("click", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("click", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [contextMenu]);

  const handleChangeIcon = async (icon: string) => {
    if (!activeNote) return;
    setEmojiOpen(false);
    const updated = await api.patchNote(activeNote.id, { icon });
    setActiveNote(updated);
    void loadList();
  };

  const handleMoveParent = async (newParentId: string) => {
    if (!activeNote) return;
    try {
      const updated = await api.patchNote(activeNote.id, { parent_id: newParentId });
      setActiveNote(updated);
      void loadList();
    } catch {
      // ignore cycle attempt
    }
  };

  const pullAmmo = async (qOverride?: string) => {
    const q = (qOverride ?? ammoQuery).trim() || activeNote?.title || "";
    if (!q) return;
    setAmmoLoading(true);
    try {
      const res = await api.search(q);
      setAmmoHits(res.hits);
    } finally {
      setAmmoLoading(false);
    }
  };

  const treeRoots = useMemo(() => buildTree(notes), [notes]);
  const pinnedNotes = useMemo(() => notes.filter((n) => n.is_pinned), [notes]);
  const activeChildNotes = useMemo(
    () => (activeNote ? notes.filter((n) => n.parent_id === activeNote.id) : []),
    [notes, activeNote]
  );

  // Flattened visible tree order so Shift+Click selects exact contiguous visible rows
  const visibleNoteIds = useMemo(() => {
    const order: string[] = [];
    const walk = (nodes: TreeNode[]) => {
      for (const n of nodes) {
        order.push(n.id);
        if (n.children.length > 0 && Boolean(expanded[n.id])) {
          walk(n.children);
        }
      }
    };
    walk(treeRoots);
    return order;
  }, [treeRoots, expanded]);

  // Esc clears multi-selection
  useEffect(() => {
    if (selectedIds.length <= 1) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSelectedIds([]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectedIds.length]);

  const handleTreeItemClick = (e: React.MouseEvent, nodeId: string) => {
    if (e.shiftKey) {
      e.preventDefault();
      const startId = anchorId || activeId || nodeId;
      const startIdx = visibleNoteIds.indexOf(startId);
      const endIdx = visibleNoteIds.indexOf(nodeId);
      if (startIdx !== -1 && endIdx !== -1) {
        const lo = Math.min(startIdx, endIdx);
        const hi = Math.max(startIdx, endIdx);
        const range = visibleNoteIds.slice(lo, hi + 1);
        if (e.ctrlKey || e.metaKey) {
          setSelectedIds((prev) => Array.from(new Set([...prev, ...range])));
        } else {
          setSelectedIds(range);
        }
      } else {
        setSelectedIds([nodeId]);
      }
      return;
    }

    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      setSelectedIds((prev) => {
        const base = prev.length > 0 ? prev : activeId ? [activeId] : [];
        if (base.includes(nodeId)) {
          return base.filter((id) => id !== nodeId);
        }
        return [...base, nodeId];
      });
      setAnchorId(nodeId);
      return;
    }

    // Normal click: open note and reset selection anchor
    setSelectedIds([nodeId]);
    setAnchorId(nodeId);
    setActiveId(nodeId);
  };

  const handleBulkTrash = async () => {
    if (selectedIds.length === 0 || bulkBusy) return;
    setBulkBusy(true);
    try {
      const targets = [...selectedIds];
      let totalAffected = 0;
      for (const id of targets) {
        try {
          const res = await api.deleteNote(id);
          totalAffected += res.affected_count || 1;
        } catch {
          // child may already have been trashed with its parent
        }
      }
      setSelectedIds([]);
      const nextList = await loadList();
      if (targets.includes(activeId)) {
        setActiveId(nextList[0]?.id || "");
      }
      onTrashChanged();
      setNotice(`已批量将 ${totalAffected} 篇笔记移入垃圾桶，可在「垃圾桶」中随时恢复`);
      window.setTimeout(() => setNotice(""), 2600);
    } finally {
      setBulkBusy(false);
    }
  };

  const handleBulkMove = async (targetParentId: string, overrideIds?: string[]) => {
    const sourceIds = overrideIds && overrideIds.length > 0 ? overrideIds : selectedIds;
    if (sourceIds.length === 0 || bulkBusy) return;
    setBulkBusy(true);
    try {
      const targets = sourceIds.filter((id) => id !== targetParentId);
      let moved = 0;
      for (const id of targets) {
        try {
          await api.patchNote(id, { parent_id: targetParentId });
          moved++;
        } catch {
          // ignore cycle conflicts
        }
      }
      if (targetParentId) {
        expandOnlyBranch(targetParentId);
      }
      setSelectedIds([]);
      await loadList();
      if (moved > 0) {
        const targetTitle = targetParentId
          ? getDisplayTitle(notes.find((n) => n.id === targetParentId)?.title)
          : "顶层页面";
        setNotice(
          moved === 1
            ? `已移入「${targetTitle}」`
            : `已批量将 ${moved} 篇笔记移入「${targetTitle}」`
        );
        window.setTimeout(() => setNotice(""), 2200);
      }
    } finally {
      setBulkBusy(false);
    }
  };

  // Check if candidateParentId is a descendant of any dragged note (prevents cycle)
  const isInvalidDropTarget = (candidateParentId: string, dragged: string[]): boolean => {
    if (!candidateParentId || dragged.length === 0) return false;
    if (dragged.includes(candidateParentId)) return true;
    const byId = new Map(notes.map((n) => [n.id, n]));
    let curr = byId.get(candidateParentId);
    const seen = new Set<string>();
    while (curr && !seen.has(curr.id)) {
      seen.add(curr.id);
      if (dragged.includes(curr.parent_id)) return true;
      curr = curr.parent_id ? byId.get(curr.parent_id) : undefined;
    }
    return false;
  };

  const breadcrumb = useMemo(() => {
    if (!activeNote) return [];
    const byId = new Map(notes.map((n) => [n.id, n]));
    const chain: NoteSummary[] = [];
    let curr: NoteSummary | undefined = activeNote;
    const seen = new Set<string>();
    while (curr && !seen.has(curr.id)) {
      seen.add(curr.id);
      chain.unshift(curr);
      curr = curr.parent_id ? byId.get(curr.parent_id) : undefined;
    }
    return chain;
  }, [activeNote, notes]);

  const handleDropReorder = async (
    targetNode: TreeNode,
    position: "before" | "inside" | "after",
    dragged: string[]
  ) => {
    if (dragged.length === 0 || bulkBusy) return;
    if (position === "inside") {
      if (!isInvalidDropTarget(targetNode.id, dragged)) {
        await handleBulkMove(targetNode.id, dragged);
      }
      return;
    }

    // Reorder before/after targetNode among siblings sharing targetNode.parent_id
    const targetParentId = targetNode.parent_id || "";
    if (targetParentId && isInvalidDropTarget(targetParentId, dragged)) return;

    const existingSiblings = notes
      .filter((n) => (n.parent_id || "") === targetParentId && !dragged.includes(n.id))
      .map((n) => n.id);
    const anchorIdx = existingSiblings.indexOf(targetNode.id);
    if (anchorIdx === -1) return;

    const insertAt = position === "before" ? anchorIdx : anchorIdx + 1;
    const newOrder = [
      ...existingSiblings.slice(0, insertAt),
      ...dragged,
      ...existingSiblings.slice(insertAt),
    ];

    setBulkBusy(true);
    try {
      await api.reorderNotes(targetParentId, newOrder);
      setSelectedIds([]);
      await loadList();
    } finally {
      setBulkBusy(false);
    }
  };

  const renderTreeNode = (node: TreeNode, depth = 0) => {
    const hasChildren = node.children.length > 0;
    const isExp = Boolean(expanded[node.id]);
    const isActive = node.id === activeId;
    const isSelected = selectedIds.includes(node.id);
    const isMulti = selectedIds.length > 1;
    const isDropBefore = dropTarget?.id === node.id && dropTarget.position === "before";
    const isDropInside = dropTarget?.id === node.id && dropTarget.position === "inside";
    const isDropAfter = dropTarget?.id === node.id && dropTarget.position === "after";
    const isBeingDragged = draggingIds.includes(node.id);

    return (
      <div key={node.id} className="relative">
        {isDropBefore && (
          <div className="pointer-events-none absolute inset-x-1 top-0 z-20 h-[2px] rounded-full bg-amber-400 shadow-[0_0_8px_#f59e0b]" />
        )}
        <div
          draggable
          onDragStart={(e) => {
            const ids = selectedIds.length > 1 && selectedIds.includes(node.id) ? selectedIds : [node.id];
            setDraggingIds(ids);
            e.dataTransfer.effectAllowed = "move";
            e.dataTransfer.setData("text/plain", ids.join(","));
          }}
          onDragEnd={() => {
            setDraggingIds([]);
            setDropTarget(null);
          }}
          onDragOver={(e) => {
            if (draggingIds.length === 0 || draggingIds.includes(node.id)) return;
            const rect = e.currentTarget.getBoundingClientRect();
            const ratio = (e.clientY - rect.top) / Math.max(rect.height, 1);
            let pos: "before" | "inside" | "after" = "inside";
            if (ratio < 0.28) pos = "before";
            else if (ratio > 0.72) pos = "after";

            if (pos === "inside" && isInvalidDropTarget(node.id, draggingIds)) return;
            if (pos !== "inside" && node.parent_id && isInvalidDropTarget(node.parent_id, draggingIds)) return;

            e.preventDefault();
            e.dataTransfer.dropEffect = "move";
            if (dropTarget?.id !== node.id || dropTarget.position !== pos) {
              setDropTarget({ id: node.id, position: pos });
            }
          }}
          onDragLeave={() => {
            if (dropTarget?.id === node.id) setDropTarget(null);
          }}
          onDrop={(e) => {
            e.preventDefault();
            const ids = [...draggingIds];
            const pos = dropTarget?.id === node.id ? dropTarget.position : "inside";
            setDraggingIds([]);
            setDropTarget(null);
            if (ids.length > 0 && !ids.includes(node.id)) {
              void handleDropReorder(node, pos, ids);
            }
          }}
          onClick={(e) => handleTreeItemClick(e, node.id)}
          onDoubleClick={(e) => {
            if (!hasChildren) return;
            e.preventDefault();
            e.stopPropagation();
            toggleExpandAccordion(node.id);
          }}
          onContextMenu={(e) => {
            e.preventDefault();
            e.stopPropagation();
            const menuW = 196;
            const menuH = 180;
            const x = Math.min(e.clientX, window.innerWidth - menuW - 12);
            const y = Math.min(e.clientY, window.innerHeight - menuH - 12);
            setContextMenu({ x, y, note: node });
          }}
          style={{ paddingLeft: `${depth * 16 + 8}px` }}
          className={`group flex h-8 cursor-pointer select-none items-center justify-between gap-1 rounded-lg pr-1.5 text-[13px] transition ${
            isBeingDragged ? "opacity-45" : ""
          } ${
            isDropInside
              ? "bg-amber-500/25 font-bold text-amber-300 ring-2 ring-amber-400"
              : isMulti && isSelected
                ? "bg-sky-500/22 font-semibold text-sky-300 ring-1 ring-sky-400/45"
                : isActive
                  ? "bg-amber-500/18 font-semibold text-amber-400"
                  : "text-[var(--text-secondary)] hover:bg-white/6 hover:text-[var(--text-primary)]"
          }`}
        >
          <div className="flex min-w-0 items-center gap-1.5">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                toggleExpandAccordion(node.id);
              }}
              className={`rounded p-0.5 text-[var(--text-muted)] hover:bg-white/10 ${
                hasChildren ? "visible" : "invisible"
              }`}
            >
              {isExp ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            </button>
            <span className="shrink-0 text-sm">{node.icon}</span>
            <span
              className={`truncate ${
                isUntitledTitle(node.title) ? "text-[var(--text-muted)] opacity-60 font-normal" : ""
              }`}
            >
              {getDisplayTitle(node.title)}
            </span>
          </div>

          <div className="flex shrink-0 items-center gap-0.5 opacity-0 group-hover:opacity-100 transition">
            <button
              type="button"
              title="新建子页面"
              onClick={(e) => {
                e.stopPropagation();
                void handleCreateNote(node.id);
              }}
              className="rounded p-1 text-[var(--text-muted)] hover:bg-white/10 hover:text-[var(--text-primary)] cursor-pointer"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              title="移入垃圾桶"
              onClick={(e) => void handleTrashNote(e, node.id)}
              className="rounded p-1 text-[var(--text-muted)] hover:bg-red-500/15 hover:text-red-400 cursor-pointer"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {isDropAfter && (
          <div className="pointer-events-none absolute inset-x-1 bottom-0 z-20 h-[2px] rounded-full bg-amber-400 shadow-[0_0_8px_#f59e0b]" />
        )}

        {hasChildren && isExp && (
          <div>{node.children.map((ch) => renderTreeNode(ch, depth + 1))}</div>
        )}
      </div>
    );
  };

  return (
    <div className="flex h-[calc(100vh-58px)] w-full overflow-hidden">
      {/* Authentic Notion Collapsible Left Sidebar (independently scrollable) */}
      {sidebarOpen && (
        <aside className="flex h-full w-64 shrink-0 flex-col overflow-hidden border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-4 backdrop-blur-xl">
          <div className="mb-3 flex items-center justify-between gap-1.5">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[var(--text-muted)]" />
              <input
                value={filterQ}
                onChange={(e) => setFilterQ(e.target.value)}
                placeholder="快速跳转或搜索…"
                className="glass-input w-full rounded-lg py-1.5 pl-7 pr-2 text-xs focus:outline-none"
              />
            </div>
            <button
              type="button"
              onClick={() => void handleCreateNote("")}
              title="新建页面"
              className="rounded-lg bg-amber-500 p-1.5 text-zinc-950 hover:bg-amber-400 transition cursor-pointer"
            >
              <FilePlus2 className="h-4 w-4" />
            </button>
          </div>

          <button
            type="button"
            onClick={() => setNotionModalOpen(true)}
            className="mb-4 flex w-full items-center justify-center gap-1.5 rounded-lg border border-sky-500/30 bg-sky-500/10 py-1.5 text-xs font-semibold text-sky-400 hover:bg-sky-500/20 transition cursor-pointer"
          >
            <CloudDownload className="h-3.5 w-3.5" />
            批量导入 / 同步 Notion
          </button>

          {/* Evernote-style Shortcuts Section (快捷方式) */}
          {!filterQ && (
            <div className="mb-3 border-b border-[var(--border-subtle)] pb-3">
              <button
                type="button"
                onClick={() => setShortcutsOpen((v) => !v)}
                className="mb-1 flex w-full items-center justify-between rounded-md px-2 py-0.5 text-[11px] font-bold tracking-wide text-amber-400 hover:bg-white/5 cursor-pointer"
              >
                <span className="inline-flex items-center gap-1.5">
                  <Star className="h-3 w-3" fill="currentColor" />
                  快捷方式{pinnedNotes.length > 0 ? ` (${pinnedNotes.length})` : ""}
                </span>
                {shortcutsOpen ? (
                  <ChevronDown className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                )}
              </button>
              {shortcutsOpen &&
                (pinnedNotes.length === 0 ? (
                  <div className="px-2 py-1.5 text-[11px] text-[var(--text-muted)]">
                    右键任意笔记可添加到快捷方式
                  </div>
                ) : (
                  <div className="space-y-0.5">
                    {pinnedNotes.map((n) => (
                      <div
                        key={`pin-${n.id}`}
                        onClick={() => {
                          setSelectedIds([n.id]);
                          setAnchorId(n.id);
                          setActiveId(n.id);
                        }}
                        onContextMenu={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          setContextMenu({
                            x: Math.min(e.clientX, window.innerWidth - 208),
                            y: Math.min(e.clientY, window.innerHeight - 190),
                            note: n,
                          });
                        }}
                        className={`group flex h-8 cursor-pointer select-none items-center justify-between gap-1.5 rounded-lg px-2 text-[13px] transition ${
                          activeId === n.id
                            ? "bg-amber-500/18 font-semibold text-amber-400"
                            : "text-[var(--text-secondary)] hover:bg-white/6 hover:text-[var(--text-primary)]"
                        }`}
                      >
                        <div className="flex min-w-0 items-center gap-1.5">
                          <Star className="h-3 w-3 shrink-0 text-amber-400/80" fill="currentColor" />
                          <span
                            className={`truncate ${
                              isUntitledTitle(n.title) ? "text-[var(--text-muted)] opacity-60 font-normal" : ""
                            }`}
                          >
                            {getDisplayTitle(n.title)}
                          </span>
                        </div>
                        <button
                          type="button"
                          title="移出快捷方式"
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleToggleShortcut(n);
                          }}
                          className="rounded p-0.5 text-[var(--text-muted)] opacity-0 group-hover:opacity-100 hover:bg-white/10 hover:text-amber-400 transition cursor-pointer"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </div>
                    ))}
                  </div>
                ))}
            </div>
          )}

          <div className="min-h-0 flex-1 overflow-y-auto pr-0.5">
            <div
              onDragOver={(e) => {
                if (draggingIds.length === 0) return;
                e.preventDefault();
                e.dataTransfer.dropEffect = "move";
                if (dropTarget?.id !== "__root__") {
                  setDropTarget({ id: "__root__", position: "inside" });
                }
              }}
              onDragLeave={() => {
                if (dropTarget?.id === "__root__") setDropTarget(null);
              }}
              onDrop={(e) => {
                e.preventDefault();
                const ids = [...draggingIds];
                setDraggingIds([]);
                setDropTarget(null);
                if (ids.length > 0) void handleBulkMove("", ids);
              }}
              className={`mb-1 flex items-center justify-between rounded-lg px-2 py-1 transition ${
                dropTarget?.id === "__root__"
                  ? "bg-amber-500/20 text-amber-300 ring-1 ring-amber-400"
                  : draggingIds.length > 0
                    ? "border border-dashed border-amber-500/40 bg-amber-500/5"
                    : ""
              }`}
            >
              <span className="text-[11px] font-semibold tracking-wide text-[var(--text-muted)]">
                {draggingIds.length > 0 ? "拖到这里 → 移回顶层页面" : `私人页面（${notes.length}）`}
              </span>
              <button
                type="button"
                onClick={() => void handleCreateNote("")}
                title="新建顶层页面"
                className="rounded p-0.5 text-[var(--text-muted)] hover:bg-white/10 hover:text-[var(--text-primary)] cursor-pointer"
              >
                <Plus className="h-3.5 w-3.5" />
              </button>
            </div>
            {initialLoading ? (
              <div className="space-y-1.5 px-2 py-2">
                {[72, 58, 84, 64, 52].map((w, i) => (
                  <div
                    key={i}
                    style={{ width: `${w}%` }}
                    className="h-6 animate-pulse rounded-lg bg-white/6"
                  />
                ))}
              </div>
            ) : treeRoots.length === 0 ? (
              <div className="py-12 text-center text-xs text-[var(--text-muted)]">
                暂无笔记，点上方按钮新建或导入 Notion
              </div>
            ) : (
              <div className="space-y-0.5">{treeRoots.map((r) => renderTreeNode(r, 0))}</div>
            )}
          </div>

          {/* Multi-select Bulk Action Bar (Shift+Click contiguous / Ctrl+Click individual) */}
          {selectedIds.length > 1 && (
            <div className="mt-2.5 space-y-2 rounded-xl border border-sky-500/35 bg-sky-500/12 p-2.5 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-bold text-sky-400">已选中 {selectedIds.length} 篇</span>
                <button
                  type="button"
                  onClick={() => setSelectedIds([])}
                  className="text-[11px] text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  取消 (Esc)
                </button>
              </div>
              <div className="flex items-center gap-1.5">
                <select
                  defaultValue="__none__"
                  disabled={bulkBusy}
                  onChange={(e) => {
                    const val = e.target.value;
                    if (val === "__none__") return;
                    e.target.value = "__none__";
                    void handleBulkMove(val);
                  }}
                  className="glass-input min-w-0 flex-1 rounded-lg px-2 py-1 text-[11px] focus:outline-none"
                >
                  <option value="__none__" disabled>
                    批量移动到…
                  </option>
                  <option value="">移至顶层页面</option>
                  {notes
                    .filter((n) => !selectedIds.includes(n.id))
                    .map((n) => (
                      <option key={n.id} value={n.id}>
                        移入：{getDisplayTitle(n.title)}
                      </option>
                    ))}
                </select>
                <button
                  type="button"
                  disabled={bulkBusy}
                  onClick={() => void handleBulkTrash()}
                  title="批量移入垃圾桶"
                  className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-red-500/20 px-2.5 py-1 text-[11px] font-semibold text-red-400 hover:bg-red-500/30 disabled:opacity-40 cursor-pointer"
                >
                  <Trash2 className="h-3 w-3" />
                  删除
                </button>
              </div>
            </div>
          )}
        </aside>
      )}

      {/* Center Authentic Notion Writing Canvas (independently scrollable) */}
      <section className="flex h-full min-w-0 flex-1 flex-col overflow-hidden">
        {/* Minimalist Notion Top Page Header Bar */}
        <div className="flex h-11 shrink-0 items-center justify-between gap-3 border-b border-[var(--border-subtle)] px-4 text-xs">
          <div className="flex min-w-0 items-center gap-2">
            <button
              type="button"
              onClick={() => setSidebarOpen((v) => !v)}
              title={sidebarOpen ? "收起左侧目录树" : "展开左侧目录树"}
              className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-white/10 hover:text-[var(--text-primary)] transition cursor-pointer"
            >
              {sidebarOpen ? (
                <PanelLeftClose className="h-4 w-4" />
              ) : (
                <PanelLeftOpen className="h-4 w-4" />
              )}
            </button>

            <div className="flex min-w-0 items-center gap-1.5 text-[var(--text-secondary)]">
              {breadcrumb.map((b, i) => (
                <React.Fragment key={b.id}>
                  {i > 0 && <span className="text-[var(--text-muted)]">/</span>}
                  <button
                    type="button"
                    onClick={() => setActiveId(b.id)}
                    className={`truncate hover:text-[var(--text-primary)] transition cursor-pointer ${
                      isUntitledTitle(b.title) ? "text-[var(--text-muted)] opacity-65" : ""
                    }`}
                  >
                    {b.icon} {getDisplayTitle(b.title)}
                  </button>
                </React.Fragment>
              ))}
            </div>
          </div>

          {activeNote && (
            <div className="flex shrink-0 items-center gap-2">
              <div className="relative" onClick={(e) => e.stopPropagation()}>
                <button
                  type="button"
                  onClick={() => setStatsPopoverOpen((v) => !v)}
                  title="点击查看详细字数统计"
                  className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] text-[var(--text-muted)] hover:bg-white/8 hover:text-[var(--text-secondary)] transition cursor-pointer"
                >
                  <span>
                    {saveState === "saving"
                      ? "保存中…"
                      : saveState === "dirty"
                        ? "编辑中…"
                        : "已保存"}
                  </span>
                  <span className="opacity-50">·</span>
                  {wordStats.selectedWords > 0 || wordStats.selectedChars > 0 ? (
                    <span className="font-medium text-amber-400">
                      已选 {wordStats.selectedWords} / {wordStats.words} 字
                    </span>
                  ) : (
                    <span>{wordStats.words} 字</span>
                  )}
                </button>

                {statsPopoverOpen && (
                  <div className="absolute right-0 top-full z-50 mt-1.5 w-52 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-elevated)] p-3 text-xs shadow-2xl">
                    <div className="mb-2 text-[11px] font-bold text-[var(--text-secondary)]">
                      页面字数统计
                    </div>
                    {(wordStats.selectedWords > 0 || wordStats.selectedChars > 0) && (
                      <div className="mb-2 flex items-center justify-between rounded-lg bg-amber-500/12 px-2 py-1.5 text-[11px] font-semibold text-amber-400">
                        <span>当前选中</span>
                        <span>
                          {wordStats.selectedWords} 字 · {wordStats.selectedChars} 字符
                        </span>
                      </div>
                    )}
                    <div className="space-y-1.5 text-[11px]">
                      <div className="flex items-center justify-between">
                        <span className="text-[var(--text-muted)]">写作字数（中字+英词）</span>
                        <span className="font-semibold text-[var(--text-primary)]">{wordStats.words}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-[var(--text-muted)]">总字符数（不含空格）</span>
                        <span className="font-semibold text-[var(--text-primary)]">{wordStats.charsNoSpaces}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-[var(--text-muted)]">段落数</span>
                        <span className="font-semibold text-[var(--text-primary)]">{wordStats.paragraphs}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-[var(--text-muted)]">预计阅读时长</span>
                        <span className="font-semibold text-[var(--text-primary)]">
                          {wordStats.readMinutes === 0 ? "0 分钟" : `约 ${wordStats.readMinutes} 分钟`}
                        </span>
                      </div>
                    </div>
                  </div>
                )}
              </div>

              <select
                value={activeNote.parent_id}
                onChange={(e) => void handleMoveParent(e.target.value)}
                title="移动到其他页面下"
                className="glass-input max-w-[118px] rounded-lg px-2 py-1 text-[11px] focus:outline-none"
              >
                <option value="">顶层页面</option>
                {notes
                  .filter((n) => n.id !== activeNote.id)
                  .map((n) => (
                    <option key={n.id} value={n.id}>
                      移至：{getDisplayTitle(n.title)}
                    </option>
                  ))}
              </select>

              <button
                type="button"
                onClick={() => void handleTogglePin()}
                title={activeNote.is_pinned ? "移出快捷方式" : "添加到快捷方式"}
                className={`rounded-lg p-1.5 transition cursor-pointer ${
                  activeNote.is_pinned
                    ? "text-amber-400"
                    : "text-[var(--text-muted)] hover:bg-white/10 hover:text-[var(--text-primary)]"
                }`}
              >
                <Star className="h-4 w-4" fill={activeNote.is_pinned ? "currentColor" : "none"} />
              </button>

              <button
                type="button"
                onClick={(e) => void handleTrashNote(e, activeNote.id)}
                title="删除笔记（移入垃圾桶，可恢复）"
                aria-label="删除笔记"
                className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-red-500/15 hover:text-red-400 transition cursor-pointer"
              >
                <Trash2 className="h-4 w-4" />
              </button>

              <button
                type="button"
                onClick={() => {
                  const next = !ammoOpen;
                  setAmmoOpen(next);
                  if (next && ammoHits.length === 0) {
                    void pullAmmo(activeNote.title);
                  }
                }}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-semibold transition cursor-pointer ${
                  ammoOpen
                    ? "bg-amber-500 text-zinc-950"
                    : "border border-amber-500/35 bg-amber-500/12 text-amber-400 hover:bg-amber-500/20"
                }`}
              >
                <Feather className="h-3.5 w-3.5" />
                伴写弹药
              </button>
            </div>
          )}
        </div>

        {/* Scrollable Centered Notion Document Body */}
        <div className="min-h-0 flex-1 overflow-y-auto">
          {initialLoading || (activeId && !activeNote) ? (
            <div className="mx-auto w-[82%] pt-12 pb-24 space-y-5">
              <div className="h-10 w-56 animate-pulse rounded-xl bg-white/6" />
              <div className="space-y-2.5 pt-2">
                <div className="h-4 w-full animate-pulse rounded bg-white/5" />
                <div className="h-4 w-5/6 animate-pulse rounded bg-white/5" />
                <div className="h-4 w-2/3 animate-pulse rounded bg-white/5" />
              </div>
            </div>
          ) : !activeNote ? (
            <div className="flex min-h-[70vh] flex-col items-center justify-center px-6 text-center">
              <div className="text-5xl">📓</div>
              <p className="mt-4 text-base font-bold text-[var(--text-primary)]">
                本地类 Notion 沉浸式笔记空间
              </p>
              <p className="mt-1.5 max-w-md text-xs leading-relaxed text-[var(--text-secondary)]">
                输入 <span className="kbd-cap">/</span> 呼出块菜单，选中文字浮现格式条，直接{" "}
                <span className="kbd-cap">Ctrl+V</span> 粘贴图片存本地，并支持百度网盘与 Notion 一键同步。
              </p>
              <div className="mt-5 flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={() => void handleCreateNote("")}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500 px-4 py-2 text-xs font-bold text-zinc-950 hover:bg-amber-400 transition cursor-pointer"
                >
                  <FilePlus2 className="h-4 w-4" />
                  新建第一篇笔记
                </button>
                <button
                  type="button"
                  onClick={() => setNotionModalOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-sky-500/40 bg-sky-500/10 px-4 py-2 text-xs font-semibold text-sky-400 hover:bg-sky-500/20 transition cursor-pointer"
                >
                  <CloudDownload className="h-4 w-4" />
                  导入 Notion 笔记
                </button>
              </div>
            </div>
          ) : (
            <div className="mx-auto w-[82%] pt-10 pb-32">
              {/* Clean Minimalist Title (no oversized icon above title) */}
              <div className="mb-6">
                <input
                  ref={titleInputRef}
                  value={isUntitledTitle(activeNote.title) ? "" : activeNote.title}
                  onChange={(e) => {
                    const newTitle = e.target.value;
                    setActiveNote((prev) => (prev ? { ...prev, title: newTitle } : prev));
                    if (latestDraftRef.current) latestDraftRef.current.title = newTitle;
                    scheduleSave(activeNote.id, { title: newTitle });
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      editorRef.current?.focusStart();
                    }
                  }}
                  placeholder="新页面"
                  className="w-full bg-transparent text-[34px] font-extrabold leading-[1.22] tracking-tight text-[var(--text-primary)] placeholder:font-semibold placeholder:text-[var(--text-muted)]/40 focus:placeholder:opacity-0 focus:outline-none"
                />
              </div>

              {/* Clickable Subpages List (authentic Notion subpage navigation!) */}
              {activeChildNotes.length > 0 && (
                <div className="mb-6 space-y-1">
                  {activeChildNotes.map((ch) => (
                    <button
                      key={ch.id}
                      type="button"
                      onClick={() => setActiveId(ch.id)}
                      className="group flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[15px] font-medium text-[var(--text-primary)] hover:bg-white/8 transition cursor-pointer"
                    >
                      <FileText className="h-4 w-4 shrink-0 text-[var(--text-muted)] group-hover:text-amber-400 transition" />
                      <span
                        className={`border-b transition ${
                          isUntitledTitle(ch.title)
                            ? "border-dashed border-[var(--border-subtle)] text-[var(--text-muted)] opacity-60 group-hover:border-amber-400 group-hover:text-amber-400 group-hover:opacity-100"
                            : "border-[var(--border-strong)] group-hover:border-amber-400 group-hover:text-amber-400"
                        }`}
                      >
                        {getDisplayTitle(ch.title)}
                      </span>
                    </button>
                  ))}
                </div>
              )}

              {/* Distraction-free Notion Block Editor */}
              <NoteEditor
                ref={editorRef}
                noteId={activeNote.id}
                initialMarkdown={activeNote.content_md}
                allNotes={notes
                  .filter((n) => n.id !== activeNote.id)
                  .map((n) => ({ id: n.id, title: n.title, external_id: n.external_id }))}
                onOpenNote={(nid) => setActiveId(nid)}
                onStatsChange={setWordStats}
                onChangeMarkdown={(md) => {
                  if (latestDraftRef.current) latestDraftRef.current.content_md = md;
                  scheduleSave(activeNote.id, { content_md: md });
                }}
              />
            </div>
          )}
        </div>
      </section>

      {/* Collapsible Right Companion Drawer: Knowledge Base Writing Ammo (independently scrollable) */}
      {ammoOpen && (
        <aside className="flex h-full w-80 shrink-0 flex-col overflow-hidden border-l border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 backdrop-blur-xl">
          <div className="mb-3 flex items-center justify-between">
            <span className="text-xs font-bold text-amber-400">知识库伴写弹药</span>
            <button
              type="button"
              onClick={() => setAmmoOpen(false)}
              className="rounded p-1 text-[var(--text-muted)] hover:bg-white/10 cursor-pointer"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="mb-3 flex gap-1.5">
            <input
              value={ammoQuery}
              onChange={(e) => setAmmoQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void pullAmmo();
              }}
              placeholder="搜书摘/灵感插入笔记…"
              className="glass-input flex-1 rounded-lg px-2.5 py-1.5 text-xs focus:outline-none"
            />
            <button
              type="button"
              disabled={ammoLoading}
              onClick={() => void pullAmmo()}
              className="rounded-lg bg-amber-500 px-2.5 py-1.5 text-xs font-bold text-zinc-950 hover:bg-amber-400 cursor-pointer"
            >
              搜
            </button>
          </div>
          <div className="min-h-0 flex-1 space-y-2.5 overflow-y-auto pr-0.5">
            {ammoHits.length === 0 ? (
              <p className="py-10 text-center text-xs leading-relaxed text-[var(--text-muted)]">
                搜索你的电子书摘与灵感卡片，点击 + 一键作为引用块插入当前笔记光标处。
              </p>
            ) : (
              ammoHits.map(({ card }) => {
                const body = card.highlight_text || card.cleaned_text || card.raw_text || card.user_note;
                return (
                  <div
                    key={card.id}
                    className="rounded-xl border border-[var(--border-subtle)] bg-white/5 p-3 text-xs hover:border-amber-500/35 transition"
                  >
                    <div className="flex items-start justify-between gap-1.5">
                      <button
                        type="button"
                        onClick={() => onSelectCard(card)}
                        className="text-left font-bold text-[var(--text-primary)] hover:text-amber-400 cursor-pointer"
                      >
                        {card.title}
                      </button>
                      <button
                        type="button"
                        title="作为引用块插入笔记光标处"
                        onClick={() => editorRef.current?.insertCardQuote(body, card.source_book)}
                        className="shrink-0 rounded p-0.5 text-amber-400 hover:bg-amber-500/20 cursor-pointer"
                      >
                        <PlusCircle className="h-4 w-4" />
                      </button>
                    </div>
                    <p className="mt-1.5 line-clamp-3 text-[11px] leading-relaxed text-[var(--text-secondary)]">
                      {body}
                    </p>
                    {card.source_book && (
                      <div className="mt-1.5 text-[10px] text-sky-400">《{card.source_book}》</div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </aside>
      )}

      <NotionSyncModal
        open={notionModalOpen}
        onClose={() => setNotionModalOpen(false)}
        onImported={() => {
          void loadList();
        }}
      />

      {/* Evernote-style Right-Click Context Menu */}
      {contextMenu && (
        <div
          style={{ left: `${contextMenu.x}px`, top: `${contextMenu.y}px` }}
          onClick={(e) => e.stopPropagation()}
          className="fixed z-[80] w-48 overflow-hidden rounded-xl border border-[var(--border-strong)] bg-[var(--bg-elevated)] p-1 text-xs shadow-2xl"
        >
          {selectedIds.length > 1 && selectedIds.includes(contextMenu.note.id) ? (
            <>
              <button
                type="button"
                onClick={() => {
                  setContextMenu(null);
                  void handleBulkShortcut(true);
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left font-medium text-amber-400 hover:bg-amber-500/15 cursor-pointer"
              >
                <Star className="h-3.5 w-3.5" />
                批量添加到快捷方式 ({selectedIds.length})
              </button>
              <button
                type="button"
                onClick={() => {
                  setContextMenu(null);
                  void handleBulkShortcut(false);
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left font-medium text-[var(--text-secondary)] hover:bg-white/10 cursor-pointer"
              >
                <StarOff className="h-3.5 w-3.5" />
                批量移出快捷方式
              </button>
              <div className="my-1 h-px bg-[var(--border-subtle)]" />
              <button
                type="button"
                onClick={() => {
                  setContextMenu(null);
                  void handleBulkTrash();
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left font-medium text-red-400 hover:bg-red-500/15 cursor-pointer"
              >
                <Trash2 className="h-3.5 w-3.5" />
                批量移入垃圾桶 ({selectedIds.length})
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                onClick={() => {
                  const target = contextMenu.note;
                  setContextMenu(null);
                  void handleToggleShortcut(target);
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left font-medium text-amber-400 hover:bg-amber-500/15 cursor-pointer"
              >
                {contextMenu.note.is_pinned ? (
                  <>
                    <StarOff className="h-3.5 w-3.5" /> 移出快捷方式
                  </>
                ) : (
                  <>
                    <Star className="h-3.5 w-3.5" /> 添加到快捷方式
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={() => {
                  const pid = contextMenu.note.id;
                  setContextMenu(null);
                  void handleCreateNote(pid);
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left font-medium text-[var(--text-primary)] hover:bg-white/10 cursor-pointer"
              >
                <Plus className="h-3.5 w-3.5" /> 新建子页面
              </button>
              {contextMenu.note.parent_id && (
                <button
                  type="button"
                  onClick={() => {
                    const nid = contextMenu.note.id;
                    setContextMenu(null);
                    void handleBulkMove("", [nid]);
                  }}
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left font-medium text-[var(--text-secondary)] hover:bg-white/10 cursor-pointer"
                >
                  <FileText className="h-3.5 w-3.5" /> 移回顶层页面
                </button>
              )}
              <div className="my-1 h-px bg-[var(--border-subtle)]" />
              <button
                type="button"
                onClick={(e) => {
                  const nid = contextMenu.note.id;
                  setContextMenu(null);
                  void handleTrashNote(e, nid);
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left font-medium text-red-400 hover:bg-red-500/15 cursor-pointer"
              >
                <Trash2 className="h-3.5 w-3.5" /> 移入垃圾桶
              </button>
            </>
          )}
        </div>
      )}

      {notice && (
        <div className="glass-panel fixed bottom-5 left-1/2 z-[70] -translate-x-1/2 rounded-xl border-amber-500/40 px-4 py-2 text-xs font-semibold text-amber-400 shadow-2xl">
          {notice}
        </div>
      )}
    </div>
  );
};
