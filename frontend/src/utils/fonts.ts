export interface FontPreset {
  id: string;
  label: string;
  sample: string;
  stack: string;
}

export const FONT_PRESETS: FontPreset[] = [
  {
    id: "system",
    label: "系统现代黑体",
    sample: "默认清晰 · 均衡耐看",
    stack:
      '"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif',
  },
  {
    id: "msyh",
    label: "微软雅黑",
    sample: "屏幕锐利 · 办公常用",
    stack: '"Microsoft YaHei", "PingFang SC", sans-serif',
  },
  {
    id: "songti",
    label: "书香宋体",
    sample: "纸书质感 · 沉浸长文",
    stack: '"Noto Serif SC", "Source Han Serif SC", "SimSun", "Songti SC", Georgia, serif',
  },
  {
    id: "kaiti",
    label: "温润楷体",
    sample: "手写书卷 · 随笔摘录",
    stack: '"LXGW WenKai", "KaiTi", "STKaiti", "Kaiti SC", serif',
  },
  {
    id: "fangsong",
    label: "优雅仿宋",
    sample: "端庄古典 · 排版精致",
    stack: '"FangSong", "STFangsong", serif',
  },
  {
    id: "mono",
    label: "极客等宽",
    sample: "代码结构 · 对齐工整",
    stack: '"JetBrains Mono", "Cascadia Code", "Consolas", "Microsoft YaHei", monospace',
  },
];

export const FONT_STORAGE_KEY = "kimignore_global_font_v1";

export function resolveFontStack(presetId: string, customFont?: string): string {
  const custom = (customFont || "").trim();
  if (presetId === "custom" && custom) {
    return `"${custom.replace(/"/g, "")}", "Microsoft YaHei", sans-serif`;
  }
  const hit = FONT_PRESETS.find((p) => p.id === presetId);
  return hit ? hit.stack : FONT_PRESETS[0].stack;
}

export function applyGlobalFont(presetId: string, customFont = "", fontSize = 15): void {
  const stack = resolveFontStack(presetId, customFont);
  const clampedSize = Math.min(22, Math.max(12, Number(fontSize) || 15));
  document.documentElement.style.setProperty("--app-font-family", stack);
  document.documentElement.style.setProperty("--app-editor-font-size", `${clampedSize}px`);
  try {
    localStorage.setItem(
      FONT_STORAGE_KEY,
      JSON.stringify({ presetId, customFont, fontSize: clampedSize })
    );
  } catch {
    // ignore storage quota errors
  }
}

export function initGlobalFontFromCache(): void {
  try {
    const raw = localStorage.getItem(FONT_STORAGE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw);
    applyGlobalFont(parsed.presetId || "system", parsed.customFont || "", parsed.fontSize || 15);
  } catch {
    // ignore corrupt cache
  }
}
