import React, { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { BubbleMenu, EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import Strike from "@tiptap/extension-strike";
import TaskList from "@tiptap/extension-task-list";
import TaskItem from "@tiptap/extension-task-item";
import Image from "@tiptap/extension-image";
import Link from "@tiptap/extension-link";
import Table from "@tiptap/extension-table";
import TableRow from "@tiptap/extension-table-row";
import TableHeader from "@tiptap/extension-table-header";
import TableCell from "@tiptap/extension-table-cell";
import Placeholder from "@tiptap/extension-placeholder";
import { Markdown } from "tiptap-markdown";
import {
  Bold,
  CheckSquare,
  Code,
  Code2,
  Heading1,
  Heading2,
  Heading3,
  Image as ImageIcon,
  Italic,
  List,
  ListOrdered,
  Minus,
  Plus,
  Quote,
  Strikethrough,
  Table as TableIcon,
} from "lucide-react";
import { api } from "../api/client";

export interface NoteWordStats {
  words: number;
  charsNoSpaces: number;
  paragraphs: number;
  readMinutes: number;
  selectedWords: number;
  selectedChars: number;
}

function countWritingWords(text: string): number {
  const cjk = (text.match(/[\u4e00-\u9fa5\u3400-\u4dbf\uf900-\ufaff]/g) || []).length;
  const latin = (text.match(/[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*/g) || []).length;
  return cjk + latin;
}

function countCharsNoSpaces(text: string): number {
  return text.replace(/\s+/g, "").length;
}

export interface NoteEditorHandle {
  insertCardQuote: (text: string, book?: string) => void;
  focusStart: () => void;
}

interface NoteRef {
  id: string;
  title: string;
  external_id?: string;
}

interface Props {
  noteId: string;
  initialMarkdown: string;
  allNotes?: NoteRef[];
  onOpenNote?: (noteId: string) => void;
  onChangeMarkdown: (md: string) => void;
  onStatsChange?: (stats: NoteWordStats) => void;
}

interface SlashCmd {
  id: string;
  label: string;
  keywords: string;
  desc: string;
  icon: React.ComponentType<{ className?: string }>;
  run: () => void;
}

// Bypass tiptap-markdown's buggy `trimInline`/`shiftDelim` on `~~` (which shifts opening `~~` to the end as `~~~~` on CJK/numbered lists and drops strikethrough on reload).
// Standard inline `<s>...</s>` is natively supported by markdown-it (html: true) and round-trips 100% losslessly.
const SafeStrike = Strike.extend({
  addStorage() {
    return {
      markdown: {
        serialize: {
          open: "<s>",
          close: "</s>",
          expelEnclosingWhitespace: false,
        },
        parse: {},
      },
    };
  },
});

export const NoteEditor = forwardRef<NoteEditorHandle, Props>(
  ({ noteId, initialMarkdown, allNotes = [], onOpenNote, onChangeMarkdown, onStatsChange }, ref) => {
    const fileInputRef = useRef<HTMLInputElement>(null);
    const allNotesRef = useRef<NoteRef[]>(allNotes);
    const onOpenNoteRef = useRef(onOpenNote);
    const onStatsChangeRef = useRef(onStatsChange);
    allNotesRef.current = allNotes;
    onOpenNoteRef.current = onOpenNote;
    onStatsChangeRef.current = onStatsChange;

    const emitStats = (ed: ReturnType<typeof useEditor>) => {
      if (!ed || !onStatsChangeRef.current) return;
      const fullText = ed.getText({ blockSeparator: "\n" }) || "";
      const words = countWritingWords(fullText);
      const charsNoSpaces = countCharsNoSpaces(fullText);
      const paragraphs = fullText
        .split(/\n+/)
        .map((s) => s.trim())
        .filter(Boolean).length;
      const readMinutes = words === 0 ? 0 : Math.max(1, Math.ceil(words / 350));

      const { from, to, empty } = ed.state.selection;
      let selectedWords = 0;
      let selectedChars = 0;
      if (!empty && to > from) {
        const selText = ed.state.doc.textBetween(from, to, "\n");
        selectedWords = countWritingWords(selText);
        selectedChars = countCharsNoSpaces(selText);
      }

      onStatsChangeRef.current({
        words,
        charsNoSpaces,
        paragraphs,
        readMinutes,
        selectedWords,
        selectedChars,
      });
    };
    const [slashQuery, setSlashQuery] = useState<string | null>(null);
    const [slashRangeLen, setSlashRangeLen] = useState(0);
    const [slashIdx, setSlashIdx] = useState(0);
    const [slashCoords, setSlashCoords] = useState<{ top: number; left: number }>({ top: 44, left: 0 });
    const [uploadingImg, setUploadingImg] = useState(false);
    const wrapperRef = useRef<HTMLDivElement>(null);
    const editorInstRef = useRef<ReturnType<typeof useEditor>>(null);
    const suppressChangeRef = useRef(false);
    const lastShortcutTsRef = useRef<number>(0);

    const uploadAndInsert = async (file: File | Blob, editorInst: ReturnType<typeof useEditor>) => {
      if (!editorInst) return;
      setUploadingImg(true);
      try {
        const res = await api.uploadNoteImage(file);
        editorInst.chain().focus().setImage({ src: res.url }).run();
      } finally {
        setUploadingImg(false);
      }
    };

    const editor = useEditor({
      extensions: [
        StarterKit.configure({
          heading: { levels: [1, 2, 3] },
          strike: false,
        }),
        SafeStrike,
        TaskList,
        TaskItem.configure({ nested: true }),
        Image.configure({ inline: false, allowBase64: false }),
        Link.configure({
          openOnClick: false,
          autolink: true,
          HTMLAttributes: {
            class:
              "text-amber-400 underline decoration-amber-500/50 underline-offset-4 hover:text-amber-300 cursor-pointer",
          },
        }),
        Table.configure({ resizable: false }),
        TableRow,
        TableHeader,
        TableCell,
        Placeholder.configure({
          placeholder: "输入 / 插入块，选中文字唤出格式条，或直接 Ctrl+V 粘贴图片…",
        }),
        Markdown.configure({
          html: true,
          tightLists: true,
          transformPastedText: true,
          transformCopiedText: true,
        }),
      ],
      content: initialMarkdown,
      editorProps: {
        handleTextInput: () => {
          // Swallow any stray punctuation/character emitted by IME or AltGr right after a formatting shortcut
          if (performance.now() - lastShortcutTsRef.current < 150) {
            return true;
          }
          return false;
        },
        handleClick: (view, pos, event) => {
          const targetEl = event.target as HTMLElement | null;
          // 1) Clicking an <a> link (kimnote://, Notion URL with 32-hex ID, or external https://)
          const anchor = targetEl?.closest("a");
          if (anchor) {
            const href = (anchor.getAttribute("href") || "").trim();
            const linkText = (anchor.textContent || "").trim();
            event.preventDefault();

            if (href.startsWith("kimnote://")) {
              onOpenNoteRef.current?.(href.slice("kimnote://".length));
              return true;
            }

            // Try matching a local imported Notion note by 32-hex ID in URL or by exact title
            const hexMatch = href.match(/([0-9a-fA-F]{32})/);
            const targetHex = hexMatch ? hexMatch[1].toLowerCase() : "";
            const localMatch = allNotesRef.current.find(
              (n) =>
                (targetHex && n.external_id?.toLowerCase() === targetHex) ||
                (linkText && n.title.trim().toLowerCase() === linkText.toLowerCase())
            );
            if (localMatch && onOpenNoteRef.current) {
              onOpenNoteRef.current(localMatch.id);
              return true;
            }

            // External URL (e.g. unexported Notion page or web link) -> open in system browser
            if (href.startsWith("http://") || href.startsWith("https://")) {
              const pyw = (
                window as unknown as {
                  pywebview?: { api?: { open_external?: (u: string) => void } };
                }
              ).pywebview;
              if (pyw?.api?.open_external) {
                pyw.api.open_external(href);
              } else {
                window.open(href, "_blank", "noopener,noreferrer");
              }
              return true;
            }
            return true;
          }

          // 2) Fallback: clicking a plain line matching any other local note title
          if (allNotesRef.current.length > 0 && onOpenNoteRef.current) {
            try {
              const $pos = view.state.doc.resolve(pos);
              const lineText = $pos.parent.textContent.trim();
              if (lineText) {
                const matched = allNotesRef.current.find(
                  (c) => c.title.trim().toLowerCase() === lineText.toLowerCase()
                );
                if (matched) {
                  event.preventDefault();
                  onOpenNoteRef.current(matched.id);
                  return true;
                }
              }
            } catch {
              // ignore resolve errors
            }
          }
          return false;
        },
        handlePaste: (_view, event) => {
          const items = event.clipboardData?.items;
          if (!items) return false;
          for (const item of items) {
            if (item.type.startsWith("image/")) {
              const file = item.getAsFile();
              if (file) {
                event.preventDefault();
                void uploadAndInsert(file, editorInstRef.current);
                return true;
              }
            }
          }
          return false;
        },
        handleDrop: (_view, event) => {
          const file = event.dataTransfer?.files?.[0];
          if (file && file.type.startsWith("image/")) {
            event.preventDefault();
            void uploadAndInsert(file, editorInstRef.current);
            return true;
          }
          return false;
        },
      },
      onSelectionUpdate: ({ editor: ed }) => {
        emitStats(ed);
      },
      onUpdate: ({ editor: ed }) => {
        emitStats(ed);
        if (suppressChangeRef.current) return;
        const storage = ed.storage as unknown as { markdown?: { getMarkdown: () => string } };
        const md = storage.markdown ? storage.markdown.getMarkdown() : ed.getText();
        onChangeMarkdown(md);

        // Authentic Notion `/` command detection with live keyword filtering
        const { $from } = ed.state.selection;
        const textBefore = $from.parent.textBetween(0, $from.parentOffset, "\n", "\0");
        const match = textBefore.match(/(?:^|\s)\/([a-zA-Z0-9\u4e00-\u9fa5_-]{0,16})$/);
        if (match) {
          const q = match[1] || "";
          setSlashQuery(q);
          setSlashRangeLen(q.length + 1);
          setSlashIdx(0);
          // Anchor menu right under the cursor
          try {
            const coords = ed.view.coordsAtPos($from.pos);
            const box = wrapperRef.current?.getBoundingClientRect();
            if (box) {
              setSlashCoords({
                top: Math.max(24, coords.bottom - box.top + 8),
                left: Math.min(Math.max(0, coords.left - box.left), Math.max(0, box.width - 280)),
              });
            }
          } catch {
            // fallback position
          }
        } else {
          setSlashQuery(null);
        }
      },
    });

    editorInstRef.current = editor;

    useEffect(() => {
      if (!editor) return;
      suppressChangeRef.current = true;
      editor.commands.setContent(initialMarkdown || "");
      suppressChangeRef.current = false;
      setSlashQuery(null);
      emitStats(editor);
    }, [noteId, editor]);

    useImperativeHandle(ref, () => ({
      insertCardQuote: (text: string, book?: string) => {
        if (!editor) return;
        const cite = book ? ` ——《${book}》` : "";
        editor
          .chain()
          .focus()
          .insertContent({
            type: "blockquote",
            content: [{ type: "paragraph", content: [{ type: "text", text: `${text}${cite}` }] }],
          })
          .run();
      },
      focusStart: () => {
        editor?.commands.focus("start");
      },
    }));

    const allSlashCommands: SlashCmd[] = useMemo(() => {
      if (!editor) return [];
      return [
        {
          id: "h1",
          label: "一级标题",
          keywords: "h1 heading1 title 标题",
          desc: "大章节标题 (# )",
          icon: Heading1,
          run: () => editor.chain().focus().toggleHeading({ level: 1 }).run(),
        },
        {
          id: "h2",
          label: "二级标题",
          keywords: "h2 heading2 标题",
          desc: "中号小节标题 (## )",
          icon: Heading2,
          run: () => editor.chain().focus().toggleHeading({ level: 2 }).run(),
        },
        {
          id: "h3",
          label: "三级标题",
          keywords: "h3 heading3 标题",
          desc: "小号子标题 (### )",
          icon: Heading3,
          run: () => editor.chain().focus().toggleHeading({ level: 3 }).run(),
        },
        {
          id: "todo",
          label: "待办清单",
          keywords: "todo task check checkbox 待办 清单",
          desc: "可勾选任务项 ([] )",
          icon: CheckSquare,
          run: () => editor.chain().focus().toggleTaskList().run(),
        },
        {
          id: "ul",
          label: "无序列表",
          keywords: "ul bullet list 列表",
          desc: "项目符号列表 (- )",
          icon: List,
          run: () => editor.chain().focus().toggleBulletList().run(),
        },
        {
          id: "ol",
          label: "有序列表",
          keywords: "ol number ordered list 列表 编号",
          desc: "数字编号列表 (1. )",
          icon: ListOrdered,
          run: () => editor.chain().focus().toggleOrderedList().run(),
        },
        {
          id: "quote",
          label: "引用块",
          keywords: "quote blockquote 引用 金句",
          desc: "高亮引用或书摘 (> )",
          icon: Quote,
          run: () => editor.chain().focus().toggleBlockquote().run(),
        },
        {
          id: "code",
          label: "代码块",
          keywords: "code pre 代码",
          desc: "等宽代码区域 (```)",
          icon: Code2,
          run: () => editor.chain().focus().toggleCodeBlock().run(),
        },
        {
          id: "table",
          label: "表格 (3×3)",
          keywords: "table grid 表格",
          desc: "插入标准 Markdown 表格",
          icon: TableIcon,
          run: () => editor.chain().focus().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run(),
        },
        {
          id: "image",
          label: "插入图片",
          keywords: "image img pic photo 图片 截图",
          desc: "上传本地图片存进 vault/assets",
          icon: ImageIcon,
          run: () => fileInputRef.current?.click(),
        },
        {
          id: "hr",
          label: "分割线",
          keywords: "hr divider line 分割线",
          desc: "优雅分隔段落 (---)",
          icon: Minus,
          run: () => editor.chain().focus().setHorizontalRule().run(),
        },
      ];
    }, [editor]);

    const filteredCommands = useMemo(() => {
      if (slashQuery === null) return [];
      const q = slashQuery.trim().toLowerCase();
      if (!q) return allSlashCommands;
      return allSlashCommands.filter(
        (c) =>
          c.label.toLowerCase().includes(q) ||
          c.keywords.toLowerCase().includes(q) ||
          c.desc.toLowerCase().includes(q)
      );
    }, [slashQuery, allSlashCommands]);

    const executeSlash = (cmd: SlashCmd) => {
      if (!editor) return;
      if (slashRangeLen > 0) {
        const { from } = editor.state.selection;
        editor
          .chain()
          .focus()
          .deleteRange({ from: Math.max(0, from - slashRangeLen), to: from })
          .run();
      }
      cmd.run();
      setSlashQuery(null);
      setSlashRangeLen(0);
    };

    const handleShortcutCapture = (e: React.KeyboardEvent) => {
      const ed = editorInstRef.current;
      const mod = e.ctrlKey || e.metaKey;
      if (!mod || !ed) return;

      const code = e.code;
      const key = e.key.toLowerCase();
      let action: (() => void) | null = null;

      if (!e.altKey && !e.shiftKey && (code === "KeyB" || key === "b")) {
        action = () => ed.chain().focus().toggleBold().run();
      } else if (!e.altKey && !e.shiftKey && (code === "KeyI" || key === "i")) {
        action = () => ed.chain().focus().toggleItalic().run();
      } else if (!e.altKey && e.shiftKey && (code === "KeyX" || key === "x")) {
        action = () => ed.chain().focus().toggleStrike().run();
      } else if (!e.altKey && !e.shiftKey && (code === "KeyE" || key === "e")) {
        action = () => ed.chain().focus().toggleCode().run();
      } else if (
        !e.altKey &&
        e.shiftKey &&
        (code === "KeyB" || code === "Digit9" || code === "Period" || key === "b" || key === ".")
      ) {
        action = () => ed.chain().focus().toggleBlockquote().run();
      } else if (e.altKey && !e.shiftKey) {
        if (code === "Digit0" || key === "0") {
          action = () => ed.chain().focus().setParagraph().run();
        } else if (code === "Digit1" || key === "1") {
          action = () => ed.chain().focus().toggleHeading({ level: 1 }).run();
        } else if (code === "Digit2" || key === "2") {
          action = () => ed.chain().focus().toggleHeading({ level: 2 }).run();
        } else if (code === "Digit3" || key === "3") {
          action = () => ed.chain().focus().toggleHeading({ level: 3 }).run();
        } else if (code === "Digit4" || key === "4") {
          action = () => ed.chain().focus().toggleTaskList().run();
        } else if (code === "Digit5" || key === "5") {
          action = () => ed.chain().focus().toggleBulletList().run();
        } else if (code === "Digit6" || key === "6") {
          action = () => ed.chain().focus().toggleOrderedList().run();
        } else if (code === "Digit8" || key === "8") {
          action = () => ed.chain().focus().toggleCodeBlock().run();
        }
      }

      if (action) {
        lastShortcutTsRef.current = performance.now();
        e.preventDefault();
        e.stopPropagation();
        e.nativeEvent.stopImmediatePropagation();
        action();
      }
    };

    const handleBeforeInputCapture = (e: React.FormEvent) => {
      if (performance.now() - lastShortcutTsRef.current < 150) {
        e.preventDefault();
        e.stopPropagation();
      }
    };

    const handleContainerKeyDown = (e: React.KeyboardEvent) => {
      if (slashQuery === null || filteredCommands.length === 0) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setSlashIdx((i) => (i + 1) % filteredCommands.length);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setSlashIdx((i) => (i - 1 + filteredCommands.length) % filteredCommands.length);
      } else if (e.key === "Enter") {
        e.preventDefault();
        executeSlash(filteredCommands[slashIdx] || filteredCommands[0]);
      } else if (e.key === "Escape") {
        e.preventDefault();
        setSlashQuery(null);
      }
    };

    if (!editor) return null;

    const bubbleBtn = (active?: boolean) =>
      `rounded-md p-1.5 transition cursor-pointer ${
        active
          ? "bg-amber-500 text-zinc-950 font-bold"
          : "text-[var(--text-secondary)] hover:bg-white/10 hover:text-[var(--text-primary)]"
      }`;

    return (
      <div
        ref={wrapperRef}
        className="relative"
        onKeyDownCapture={handleShortcutCapture}
        onBeforeInputCapture={handleBeforeInputCapture}
        onKeyDown={handleContainerKeyDown}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void uploadAndInsert(f, editor);
            e.target.value = "";
          }}
        />

        {/* Notion-style Floating BubbleMenu (appears ONLY when text is selected!) */}
        <BubbleMenu
          editor={editor}
          tippyOptions={{ duration: 130, placement: "top" }}
          className="flex items-center gap-0.5 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-elevated)] p-1 shadow-2xl"
        >
          <button
            type="button"
            title="粗体 (Ctrl+B)"
            onClick={() => editor.chain().focus().toggleBold().run()}
            className={bubbleBtn(editor.isActive("bold"))}
          >
            <Bold className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            title="斜体 (Ctrl+I)"
            onClick={() => editor.chain().focus().toggleItalic().run()}
            className={bubbleBtn(editor.isActive("italic"))}
          >
            <Italic className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            title="删除线 (Ctrl+Shift+X)"
            onClick={() => editor.chain().focus().toggleStrike().run()}
            className={bubbleBtn(editor.isActive("strike"))}
          >
            <Strikethrough className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            title="行内代码 (Ctrl+E)"
            onClick={() => editor.chain().focus().toggleCode().run()}
            className={bubbleBtn(editor.isActive("code"))}
          >
            <Code className="h-3.5 w-3.5" />
          </button>
          <span className="mx-0.5 h-4 w-px bg-[var(--border-subtle)]" />
          <button
            type="button"
            title="一级标题 (Ctrl+Alt+1)"
            onClick={() => editor.chain().focus().toggleHeading({ level: 1 }).run()}
            className={bubbleBtn(editor.isActive("heading", { level: 1 }))}
          >
            <Heading1 className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            title="二级标题 (Ctrl+Alt+2)"
            onClick={() => editor.chain().focus().toggleHeading({ level: 2 }).run()}
            className={bubbleBtn(editor.isActive("heading", { level: 2 }))}
          >
            <Heading2 className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            title="引用块 (Ctrl+Shift+B / Ctrl+Shift+9)"
            onClick={() => editor.chain().focus().toggleBlockquote().run()}
            className={bubbleBtn(editor.isActive("blockquote"))}
          >
            <Quote className="h-3.5 w-3.5" />
          </button>
        </BubbleMenu>

        {/* Contextual Table Row/Column bar (only appears when cursor is inside a table!) */}
        {editor.isActive("table") && (
          <div className="mb-3 inline-flex items-center gap-1 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-elevated)] px-2.5 py-1.5 text-[11px] shadow-md">
            <span className="mr-1 font-semibold text-amber-400">表格操作</span>
            <button
              type="button"
              onClick={() => editor.chain().focus().addRowAfter().run()}
              className="rounded-md px-2 py-0.5 text-[var(--text-secondary)] hover:bg-white/10 hover:text-[var(--text-primary)] cursor-pointer"
            >
              +行
            </button>
            <button
              type="button"
              onClick={() => editor.chain().focus().deleteRow().run()}
              className="rounded-md px-2 py-0.5 text-[var(--text-secondary)] hover:bg-white/10 hover:text-[var(--text-primary)] cursor-pointer"
            >
              -行
            </button>
            <button
              type="button"
              onClick={() => editor.chain().focus().addColumnAfter().run()}
              className="rounded-md px-2 py-0.5 text-[var(--text-secondary)] hover:bg-white/10 hover:text-[var(--text-primary)] cursor-pointer"
            >
              +列
            </button>
            <button
              type="button"
              onClick={() => editor.chain().focus().deleteColumn().run()}
              className="rounded-md px-2 py-0.5 text-[var(--text-secondary)] hover:bg-white/10 hover:text-[var(--text-primary)] cursor-pointer"
            >
              -列
            </button>
            <button
              type="button"
              onClick={() => editor.chain().focus().deleteTable().run()}
              className="rounded-md bg-red-500/15 px-2 py-0.5 text-red-400 hover:bg-red-500/25 cursor-pointer"
            >
              删表
            </button>
          </div>
        )}

        {/* Cursor-anchored Notion `/` Slash Command Menu */}
        {slashQuery !== null && filteredCommands.length > 0 && (
          <div
            style={{ top: `${slashCoords.top}px`, left: `${slashCoords.left}px` }}
            className="absolute z-30 w-68 overflow-hidden rounded-xl border border-[var(--border-strong)] bg-[var(--bg-elevated)] shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-3 py-1.5 text-[10px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
              <span>基础块 {slashQuery ? `· "${slashQuery}"` : ""}</span>
              <span>↑↓ Enter</span>
            </div>
            <div className="max-h-72 overflow-y-auto p-1">
              {filteredCommands.map((cmd, idx) => {
                const Icon = cmd.icon;
                return (
                  <button
                    key={cmd.id}
                    type="button"
                    onMouseDown={(e) => {
                      e.preventDefault();
                      executeSlash(cmd);
                    }}
                    className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition cursor-pointer ${
                      idx === slashIdx
                        ? "bg-amber-500/20 text-amber-400"
                        : "hover:bg-white/5 text-[var(--text-primary)]"
                    }`}
                  >
                    <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-[var(--border-subtle)] bg-white/5">
                      <Icon className="h-3.5 w-3.5" />
                    </div>
                    <div className="min-w-0">
                      <div className="text-xs font-semibold">{cmd.label}</div>
                      <div className="truncate text-[10px] text-[var(--text-muted)]">{cmd.desc}</div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Pure Distraction-Free Notion Canvas */}
        <div className="notion-editor">
          <EditorContent editor={editor} />
        </div>

        {/* Subtle Bottom Quick-Insert Trigger (for mouse users) */}
        <div className="mt-6 flex items-center gap-2 opacity-60 hover:opacity-100 transition">
          <button
            type="button"
            onClick={() => {
              setSlashRangeLen(0);
              setSlashCoords({ top: 10, left: 0 });
              setSlashQuery((q) => (q === null ? "" : null));
            }}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-muted)] hover:border-amber-500/40 hover:text-amber-400 cursor-pointer"
          >
            <Plus className="h-3 w-3" /> 插入块（或直接输入 <span className="kbd-cap">/</span>）
          </button>
          {uploadingImg && (
            <span className="text-xs font-medium text-amber-400">正在压缩保存图片至本地…</span>
          )}
        </div>
      </div>
    );
  }
);
