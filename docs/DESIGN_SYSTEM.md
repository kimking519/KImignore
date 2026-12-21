# KimIgnore UI/UX Design System (ui-ux-pro-max-skill Blueprint)

> 基于 `nextlevelbuilder/ui-ux-pro-max-skill` 设计系统工程规范制定，先定 Design Tokens 与反模式约束，再统一落地全站组件。

## 1. Style Archetype（视觉流派）
- **Obsidian Aurora Glass（黑曜石极光玻璃拟态）** — 融合 Linear / Raycast 的克制暗夜质感与 Bento Grid 层次感，默认深色模式（酷炫沉浸），并内置一键切换 **Warm Paper 护眼浅色模式**。
- **Anti-Patterns Avoided（严格规避）**：
  - 拒绝廉价的高饱和紫粉渐变 AI 套壳感；
  - 拒绝用裸 Emoji 充当导航与功能图标（全部统一为 `lucide-react` 矢量图标，仅保留用户自定义笔记封面 Emoji）；
  - 拒绝低对比度灰字（正文对比度严格 > 10:1，次级文案 > 5.5:1）；
  - 拒绝移除焦点环（保留 `focus-visible` 琥珀金焦点轮廓）并遵循 `prefers-reduced-motion`。

## 2. Semantic Color Tokens
| Token | Dark Obsidian（默认酷炫） | Light Paper（护眼切换） | 用途 |
| :--- | :--- | :--- | :--- |
| `--bg-canvas` | `#090B10` | `#F7F6F2` | 全局画布底色 + 顶部微光极光网格 |
| `--bg-surface` | `rgba(17, 21, 30, 0.78)` | `rgba(255, 255, 255, 0.90)` | 玻璃拟态卡片/面板底色 |
| `--bg-elevated` | `#161B26` | `#FFFFFF` | 弹窗、抽屉与浮层 |
| `--border-subtle` | `rgba(255, 255, 255, 0.08)` | `rgba(24, 24, 27, 0.09)` | 1px 精致发丝描边 |
| `--border-glow` | `rgba(245, 158, 11, 0.48)` | `rgba(217, 119, 6, 0.45)` | 悬停/聚焦微光边框 |
| `--text-primary` | `#F4F4F5` | `#18181B` | 主标题与正文 |
| `--text-secondary` | `#A1A1AA` | `#52525B` | 摘要与辅助说明 |
| `--accent-amber` | `#F59E0B` | `#D97706` | 主强调色（灵感/核心动作） |
| `--accent-cyan` | `#38BDF8` | `#0284C7` | 科技/云同步/AI 状态强调色 |

## 3. Interaction & Motion
- **微交互曲线**：`200ms cubic-bezier(0.22, 1, 0.36, 1)`，卡片悬停轻微上浮 `-2px` + 顶部极光高光线显现。
- **键盘美学**：投喂栏、快捷键提示采用实体 `<kbd>` 键帽样式（`Ctrl+V`、`Ctrl+Enter`、`Alt+Space`、`Ctrl +/-`）。
- **无障碍**：全部可点击元素显式 `cursor-pointer`，图标按钮配 `title` / `aria-label`。
