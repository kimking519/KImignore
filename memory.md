# Memory — 知识库系统全局记忆库

> **维护契约**：本文件为知识库系统架构师的持久化长期记忆（Single Source of Truth for Context）。每次会话开始前必读，每次产生关键决策、偏好洞察或架构变更后原地增量更新，保持高信噪比。

---

## 1. 项目概况与定位 (Project Context)
- **工作区路径**：`e:\WorkPlace\7_AI_APP\KimIgnore`
- **当前阶段**：**Milestone 6（Notion 导出 ZIP 批量导入 + Notion Official API 增量同步双通道）已完成并通过 14/14 全量回归验收！**
- **核心产品定位**：**个人本地私有（Local-First）的“高价值碎片（书摘文字/截图/灵感）”AI 自动整编知识库系统**
- **核心输入形态**（高频精选微输入，**非整本电子书原文件投喂**）：
  1. 阅读电子书时截取的**重要单句、核心段落文字**；
  2. 阅读或浏览时截取的**图片/书页截图**（含划线段落、图表等）；
  3. 平时随时冒出的**零碎知识与个人灵感/批注**。
- **终端演进策略**：**先做 PC 电脑版**（看书/工作时零打断快捷粘贴文字与截图 + AI 多模态解析整编 + 专题知识浏览与写作调取），**后续扩展轻量级 Android App**（手机阅读时一键分享选中文字或上传截图，同步回电脑入库）。
- **核心价值闭环**：`1秒极速投喂（文字片段 / 截图 / 灵感）` → `AI 多模态提取 + 原子卡片化 + 自动聚类生长为结构化专题 Wiki` → `后续写作时精准召回亲手积累的金句、论据与个人洞察`

---

## 2. 用户偏好与协作契约 (User Preferences & Rules)
- **角色委派**：Agent 担任**知识库系统架构师**。
- **记忆闭环要求**：每次交互均需**读取**历史记忆，并将关键知识、决策与上下文**记录**到 `memory.md`。
- **关键业务约束**：
  1. **个人本地私有工具**：图片原件与文本知识 100% 本地掌控，不依赖第三方 SaaS 托管，轻量免运维。
  2. **人工前置精选 + AI 后端自动成网**：用户已在阅读时完成了“挑重点”的第一步（截单句/段落/截图），因此系统核心在于**输入端极致顺手（剪贴板文字/截图秒丢）**与**后端把孤立碎片自动结构化、连接并沉淀为可复用的知识体系**。
  3. **多端协同边界清晰**：PC 端为主工作台与本地存储/AI 整编中枢；未来 Android 端专注移动端看书/日常时的文字与截图快捷分享投喂。
  4. **单实例启动偏好**：Windows 下使用 `start.bat` 或根目录 **`KimIgnore.exe`**（轻量 C# 启动器，带「K」图标，由 `build_exe.bat` 调用系统自带 `csc.exe` 编译，源码 `tools/launcher_stub/KimIgnoreLauncher.cs`，须放在项目根目录）双击启动，且启动前必须先自动停掉之前的旧实例（清理 8765 端口占用进程），确保程序唯一性；后续如需换机/分发再做 PyInstaller 完整打包（方案 B）。
  5. **移动端首选方案**：用户明确选定 **方案 A（零安装局域网手机 PWA 快投页）** 作为主力手机端方案，默认开启 `enable_lan: true`，PC 设置页内置本地生成扫码二维码 + Service Worker 离线支持。
  6. **桌面交互偏好**：支持 `Ctrl + +` / `Ctrl + -` / `Ctrl + 0` 全局缩放、**`Ctrl + F` 全局查找面板**（跨所有笔记与知识卡片毫秒检索）与 **`Ctrl + Shift + F` 当前页面内查找**（CSS Highlight API 零破坏 DOM 高亮与上下跳转）、**全局字体/正文字号设置**（6 套中文预设 + 自定义本机字体实时预览，持久化至 `vault/config.yaml`）；知识卡片区支持**卡片网格 / 一行一条紧凑列表**一键切换（位于搜索栏左侧，双重持久化）；卡片/笔记均采用**软删除进入垃圾桶**机制，垃圾桶支持恢复与一键清空；笔记写字区采用**自适应 `82%` 比例居中宽度**，新建页面/子页面默认显示虚态「新页面」占位（点击即消失），顶栏融合极简字数统计（`已保存 · N 字` / 选区动态切换），左侧目录树支持印象笔记风格**「⭐ 快捷方式」区 + 右键菜单**、**双击手风琴展开**、**`Shift/Ctrl` 多选**以及**三区拖拽上下排序与嵌套**；设置页支持**云端 AI 启用/停用总开关**、多平台独立 Key 存储与动态拉取 `/models` 模型列表。

---

## 3. 架构决策记录 (Architecture Decision Records)
| ID | 日期 | 决策主题 | 状态 | 核心结论与理由 |
| :--- | :--- | :--- | :--- | :--- |
| **ADR-001** | 2026-12-21 | Agent 自身记忆与人格分层架构 | 已采纳 | 将静态角色内核（`soul.md`）与动态项目记忆（`memory.md`）解耦，并通过工作区级 `AGENTS.md` 规则挂载自动读写契约。 |
| **ADR-002** | 2026-12-21 | “多模态微输入（文字/截图）+ AI 自动卡片化与专题 Wiki 织网”架构 | 已采纳 | 用户投喂粒度为看电子书时截取的**关键句、段落、截图**及日常零碎想法。系统聚焦：① 极速剪贴板/悬浮窗投喂与截图解析（保留原图）；② 原子卡片结构化（观点标题、受控标签、书籍来源挂靠、原文与个人批注分离）；③ 自动语义关联与动态【专题知识页（Auto-Wiki）】合成，服务后续写作召回。 |
| **ADR-003** | 2026-12-21 | Local-First 存储底座与 PC+Android 解耦架构 | 已采纳 | 事实源采用本地开放文件库（`vault/assets/` 存原始截图 + `vault/cards/` & `vault/topics/` 存 `Markdown + YAML`），派生索引采用单文件 `SQLite (FTS5 + sqlite-vec)`；PC 端本地 API 服务天然兼容未来轻量 Android App 局域网/Tailscale 直连或同步目录投喂。 |
| **ADR-004** | 2026-12-21 | “本地离线 OCR + 本地轻量 ONNX 向量 + 云端大模型文本 API”混合 AI 流水线 | 已采纳 | **明确不使用 Ollama 本地 LLM**。采用最优性价比与低资源占用的分工架构：① **本地离线 OCR**：`RapidOCR (ONNX)` 毫秒级提取截图文字（原图不出本地、免视觉 Token）；② **本地离线向量**：轻量 ONNX 中文向量模型（如 `bge-small-zh-v1.5`，~90MB 免 PyTorch），实现断网可用的毫秒级本地语义检索与初步相似度召回；③ **云端高智商整编**：通过标准 OpenAI 兼容接口接入 DeepSeek / 通义千问等云端文本 API，负责 OCR 纠错、观点标题提炼、受控标签映射与【专题知识页（Auto-Wiki）】合成（断网时先本地入库可搜，联网后异步自动补全整编）。 |
| **ADR-005** | 2026-12-21 | PC 端技术栈：Python 后端 + Web/桌面壳 | 已采纳 | 后端采用 `Python + FastAPI + SQLite`（承载本地 API、文件落盘、异步 AI 队列与知识织网引擎）；前端采用现代化 Web UI + 轻量桌面壳（支持系统托盘常驻与全局快捷键秒呼悬浮快投窗）。 |
| **ADR-006** | 2026-12-21 | 百度网盘双模式云备份与多电脑双向同步架构（Open API + 本地目录） | 已采纳 | 运行时 `kimignore.db` 永不放进网盘实时同步目录（彻底避免 WAL 锁死损坏）。同时支持：① **百度网盘官方 Open API 直连**（`baidu_pan.py`：`AppKey/SecretKey` + OAuth2 授权回调 + `refresh_token` 自动续期 + 4MB 分片上传 + `listall` 增量拉取，免装网盘客户端）；② **本地同步文件夹模式**（`vault_sync.py`）。两者均同步 `cards/topics/assets/inbox_drop` 并上传 SQLite `backup()` 在线热备份快照。 |
| **ADR-007** | 2026-12-21 | 缺陷台账与每次修改强制全量回归协议 | 已采纳 | 建立 `BUGS_REGRESSION.md` 记录所有历史缺陷、根因与对应自动化回归用例（`backend/tests/test_regression_bugs.py`），并写入 `AGENTS.md` 第 4 条规则强制执行：每次修改代码后必须运行全量 `pytest -v`（改前端时加跑 `npm run build`）完成回归。 |
| **ADR-008** | 2026-12-21 | 轻量类 Notion 本地树状笔记与百度网盘同步架构 | 已采纳 | 新增独立「📝 笔记」标签页：底层采用**扁平 ULID Markdown 文件（`vault/notes/note_<ULID>.md`）+ YAML `parent_id` 构建无限层级页面树**（改名/移动层级零网盘冲突）；前端基于 `Tiptap v2 + tiptap-markdown` 实现 8 类常用块（H1-H3、列表、可勾选 Todo、引用、代码、分割线、图片直粘存 `vault/assets/`、表格）及 `/` 斜杠菜单、0.7s 自动保存与右侧「伴写弹药」抽屉；无缝接入百度网盘 Open API / 目录双向同步与软删除垃圾桶。 |
| **ADR-009** | 2026-12-21 | 基于 ui-ux-pro-max-skill 的黑曜石极光玻璃拟态设计系统 | 已采纳 | 先建 `docs/DESIGN_SYSTEM.md` 规范语义 CSS Tokens 与无障碍/反模式约束（全站用 `lucide-react` 矢量图标替代裸 Emoji 导航、保留 `focus-visible` 焦点环、遵循 `prefers-reduced-motion`），实现默认酷炫暗夜 **Obsidian Aurora Glass（黑曜石极光玻璃拟态）** + 右上角一键切换 **高对比度纯黑文字白天模式**（白天模式下文字统一强化为纯黑 `#000000` / 极深黑，确保极高可读性）。 |
| **ADR-010** | 2026-12-21 | Notion 笔记批量导入与 API 增量同步双通道架构 | 已采纳 | 实现双通道迁移与同步机制（`notion_import.py`）：① **通道 A（Notion 导出 ZIP 批量导入）**：递归解包多层导出 ZIP，自动剥离 Notion 32 位 hex ID 后缀还原干净标题并用作幂等 `external_id`，精准重建无限层级 `parent_id` 树，按内容 SHA256 去重保存内嵌图片至 `vault/assets/` 并重写链接；② **通道 B（Notion Official API 增量同步）**：通过 Integration Token 递归拉取已授权页面与块转标准 Markdown，自动将 1 小时过期的 Notion S3 图片永久转存本地，基于 `external_id + external_updated_at` 增量跳过未改页面，支持安全默认不覆盖本地修改或强制覆盖开关。 |

---

## 4. 系统架构与规范快照 (System Architecture Snapshot)
- **治理与设计文档**：`soul.md`（角色内核）、`memory.md`（全局记忆）、`AGENTS.md`（强制读写与回归规则）、`BUGS_REGRESSION.md`（历史缺陷与回归台账）、`docs/ARCHITECTURE.md`（v1.0 详细工程架构设计文档）
- **核心技术栈**：
  - **后端中枢**：`Python 3.11+`、`FastAPI`、SQLite 持久化异步任务队列（断点可恢复、断网挂起重试）
  - **混合 AI 引擎（零显存负担）**：
    - **本地离线 OCR**：`RapidOCR (onnxruntime)` + 轻量 OpenCV HSV 荧光笔高亮区检测（截图原件不出本地，0.3s 提字）
    - **本地离线向量**：ONNX 轻量中文 Embedding（`BAAI/bge-small-zh-v1.5`，~90MB，512 维 float32 BLOB + NumPy 内存余弦检索 < 8ms，免 PyTorch 与 Windows C 扩展编译坑）
    - **云端认知大脑**：OpenAI 兼容接口（多平台独立 Profile 存储：`DeepSeek / Kimi / Gemini / 通义千问 / OpenAI / 自定义` 各自独立保存 `base_url / api_key / model`，切换平台时自动切换对应 Key 并动态拉取 `/models` 模型列表；明确不使用 Ollama 本地 LLM）
  - **存储与检索层**：本地开放 Vault（`vault/assets/`、`vault/cards/`、`vault/topics/`、`vault/inbox_drop/`） + 单文件 `SQLite`（`FTS5 trigram` 全文 + 向量 RRF 混合检索）
  - **前端与桌面交互层**：`React + TypeScript + Vite + TailwindCSS` + 轻量 Python 桌面壳（`pywebview + pystray` 系统托盘 + Windows 全局热键 `Alt+Space` 悬浮快投窗）
  - **移动端预留接口**：`POST /api/v1/inbox`（Bearer Token 局域网/Tailscale 直连）+ `vault/inbox_drop/` 目录监听

---

## 5. 待对齐问题与下一步 (Open Questions & Next Steps)
- [x] 明确核心愿景与精确输入粒度：单句、段落文字、书页/图表截图 + 个人零碎灵感 → AI 自动织网成知识库 → 辅助后续写作。
- [x] 明确运行形态与终端路线：个人本地私有工具；PC 先行 + 后续轻量 Android App。
- [x] 明确排除项与最终 AI 方案：不使用 Ollama 本地 LLM；确定采用 **`本地离线 OCR + 本地轻量 ONNX 向量 + 云端大模型 API（DeepSeek/千问等）`** 黄金组合。
- [x] 明确 PC 端技术栈：**Python 后端 (`FastAPI + SQLite`) + Web/桌面壳**。
- [x] 输出《[ARCHITECTURE.md](file:///e:/WorkPlace/7_AI_APP/KimIgnore/docs/ARCHITECTURE.md)》v1.0 详细工程设计文档。
- [x] **Milestone 1 已完成**：搭建 `backend/` 完整后端（`FastAPI + SQLite + RapidOCR + OpenCV 高亮检测 + ONNX bge-small-zh + OpenAI 兼容整编织网 + RRF 混合检索 + 写作弹药接口`），`pytest` 3 项端到端测试（含真实离线 RapidOCR 与高亮提取）全通过（2.23s）。
- [x] **Milestone 2 已完成**：搭建 `frontend/`（React 19 + TypeScript + Vite + TailwindCSS v4），完成 1 秒快投栏（`Ctrl+V` 粘图/粘字 + 在读书名胶囊 + `?mode=quick` 独立悬浮模式）、卡片流与原图对照抽屉（支持人工锁定纠偏）、自动专题 Wiki 百科页、写作弹药伴查台、设置弹窗（DeepSeek/千问/OpenAI 一键预设 + 局域网同步 Token），并由 FastAPI 自动托管 `frontend/dist`，配套 [start.bat](file:///e:/WorkPlace/7_AI_APP/KimIgnore/start.bat) 双击一键启动。
- [x] **Milestone 3 已完成**：落地 `desktop/launcher.py`（基于 `pywebview (Edge WebView2) + pystray + Windows 原生 RegisterHotKey`），实现无黑框桌面端、系统托盘常驻、`Alt+Space`（冲突自动回退 `Ctrl+Shift+K`）秒呼置顶悬浮快投窗（自动聚焦 + `Esc` 隐藏 + `Ctrl+Enter` 投完即隐）及 `backend/app/workers/drop_watcher.py` 目录同步监听；更新纯 ASCII+CRLF 单实例启动脚本 `start.bat`（桌面版）与 `start_web.bat`（浏览器备用版）。
- [x] **Milestone 4 已完成**：局域网手机扫码离线 PWA 快投页 + 原生 Kotlin Android 工程。
- [x] **Milestone 5 已完成**：落地独立「📝 笔记」工作台（无限层级页面树 + Emoji 图标 + 置顶收藏 + Tiptap 8 类块编辑器与 `/` 斜杠菜单 + 粘贴图片存本地 WebP + 右侧知识伴写弹药抽屉 + 百度网盘双模式双向同步 + 软删除垃圾桶联动），全量回归 13/13 通过。
- [x] **Milestone 6 已完成**：一次性实现 **Notion 导出 ZIP 批量导入 + Notion Official API 增量同步双通道**（`notion_import.py`、`NotionSyncModal.tsx`），全量回归 14/14 通过。
- [x] **GitHub 仓库托管已建立**：已初始化 Git 并推送至 `https://github.com/kimking519/KImignore.git`（`main` 分支）；隐私边界：`vault/`（含 `config.yaml` 真实 API Key、`kimignore.db`、卡片/笔记/截图/模型缓存）以及 `.venv/`、`node_modules/`、`frontend/dist/`、`*.tsbuildinfo`、`KimIgnore.exe`、Android 构建产物全部纳入 `.gitignore` 彻底排除；新增公开 `README.md`（无本机隐私路径与密钥）。

---

## 6. 关键演进日志 (Evolution Log)
- **2026-12-22**：**代码仓库托管至 GitHub** — 完善 `.gitignore` 隐私边界（`vault/`、密钥、数据库、构建缓存、Android 产物等全排除）并新增 `README.md`，初始化 `main` 分支并推送至 `https://github.com/kimking519/KImignore.git`；提交前全量扫描确认无真实 API Key/Token 进入仓库（仅 `vault/config.yaml` 本地留存）。
- **2026-12-21**：**Milestone 6 落地验收通过（`ADR-010`）** — 完成 Notion 导出 ZIP 批量搬家（自动剥离 32 位 hex ID、重建无限层级树、按 SHA256 内容哈希去重本地化内嵌图片、幂等防重复）与 Notion Official API 增量同步（块级转 Markdown、S3 过期图片永久抢救、按 `last_edited_time` 增量跳过），前端 0 错误构建（2.59s），全量功能与缺陷回归测试 **14/14 全通过**（2.96s）。
- **2026-12-21**：**全站 UI/UX 酷炫焕新（`ui-ux-pro-max-skill`，`ADR-009`）** — 建立 `docs/DESIGN_SYSTEM.md` 设计系统，全站升级为黑曜石极光玻璃拟态（Obsidian Aurora Glass）+ 一键切换护眼浅色模式、Raycast 风格发光快投栏、矢量图标徽章与悬停微光卡片；前端零错误构建，全量回归 13/13 通过。
- **2026-12-21**：**Milestone 5 落地验收通过（`ADR-008`）** — 完成轻量类 Notion 树状笔记全栈功能（`vault/notes/note_<ULID>.md` 扁平存储防同步冲突、`POST /api/v1/notes/assets` 粘贴图片本地落盘、`Tiptap + tiptap-markdown` 8 类块所见即所得编辑器、右侧伴写弹药联动、百度网盘 Open API 与目录双向同步扩展、垃圾桶软删除联动），前端打包 0 错误（2.41s），全量功能与缺陷回归测试 **13/13 全通过**（2.64s）。
- **2026-12-21**：**百度网盘官方 Open API 直连接入完成** — 新增 `baidu_pan.py`（OAuth2 授权回调 `/api/v1/sync/baidu/callback`、自动续期 `refresh_token`、4MB 分片上传 `precreate/superfile2/create`、`listall/filemetas` 增量拉取与 SQLite 热备上传），设置页支持「Open API 直连 / 本地同步目录」双模式切换，全量测试 8/8 通过。
- **2026-12-21**：**百度网盘云备份与多端双向同步落地（`ADR-006`）** — 实现 `vault_sync.py` 双向 Markdown/原图同步、网盘 `inbox_drop/` 手机中转吞入、SQLite `backup()` 无损热备份快照与启动自动同步；前端设置页与顶部栏接入配置与「☁️ 云同步」按钮；全量测试 7/7 通过。
- **2026-12-21**：**交互体验升级** — 实现全局 `Ctrl + +` / `Ctrl + -` / `Ctrl + 0` 持久化窗口缩放；后端 SQLite 增量迁移 `deleted_at` 实现软删除与垃圾桶全套接口（`GET /trash`、`POST /trash/{id}/restore`、`DELETE /trash/{id}`、`POST /trash/empty`）；前端卡片外置删除图标并新增「垃圾桶」管理视图，全量测试 5/5 通过。
- **2026-12-21**：**Milestone 4 落地完成（V0.1 全里程碑闭环）** — 后端新增 `GET /api/v1/network/info` 智能识别局域网真实 IP（自动过滤代理 TUN 网段 `198.18.x.x`）与远程 `X-Kim-Token` 鉴权；前端新增手机 PWA 快投页（`MobileCaptureView.tsx`）并重新构建通过（1.58s）；交付原生 Kotlin Android 工程 `android/`（支持微信读书/截屏系统分享与离线队列同步）；全量后端测试 4/4 通过。
- **2026-12-21**：**Milestone 3 落地验收通过** — PC 端全阶段功能闭环完成！完成 `pywebview + pystray` 双窗口桌面壳与 Windows 原生 `RegisterHotKey` 全局热键，完成 `vault/inbox_drop/` 监听服务（`pytest` 4/4 全通过，2.03s），解决 Windows `.bat` UTF-8 乱码与 `parents[2]` 路径问题，提供无黑框单实例 `start.bat`。
- **2026-12-21**：**Milestone 2 落地验收通过** — 前端 `tsc -b && vite build` 零错误构建通过（1.57s，121.8 kB gzip），FastAPI 集成托管静态包，后端全量测试 3/3 通过（2.05s）；提供 `start.bat` 双击一键启动本地工作台（`http://127.0.0.1:8765`）。
- **2026-12-21**：**Milestone 1 落地验收通过** — 探测本机环境（`Python 3.12.9`、`uv`、`Node 25.2.1`），用 `uv` 完成 60 个轻量依赖安装（零编译错误）；实现离线 RapidOCR + HSV 荧光笔高亮区精准提取、本地 ONNX 向量（且在云端整编完成后自动用精炼标题与标签刷新本地向量）、SQLite FTS5+向量 RRF 混合检索、Auto-Wiki 专题合成与写作弹药接口，端到端测试 3/3 全部通过。
- **2026-12-21**：完成详细工程设计文档 `docs/ARCHITECTURE.md`（v1.0）。
- **2026-12-21**：精确校准输入粒度——用户截取电子书中的**重要单句、段落或截图**及日常灵感丢入，原地更新 `ADR-002`。
- **2026-12-21**：明确运行形态为个人本地私有工具，先 PC 后轻量安卓 App（`ADR-003`）；完成架构师初始化（`ADR-001`）。
