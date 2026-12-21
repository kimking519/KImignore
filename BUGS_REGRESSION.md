# KimIgnore 缺陷台账与回归测试清单 (Bug & Regression Ledger)

> **铁律**：每次发现 Bug 或功能异常并修复后，必须在本文件登记编号、现象、根因与回归用例；**此后每次修改代码后，必须运行全量回归测试（`pytest -v` + 前端变更时 `npm run build`）**，确保所有历史问题零复发。

---

## 回归执行命令（每次修改代码后必跑）
```powershell
# 1. 后端全量功能 + 历史缺陷回归测试
cd e:\WorkPlace\7_AI_APP\KimIgnore\backend
.\.venv\Scripts\pytest.exe -v

# 2. 若修改了前端代码，同步执行前端类型检查与打包回归
cd e:\WorkPlace\7_AI_APP\KimIgnore\frontend
npm run build
```

---

## 历史缺陷与回归台账

| 编号 | 发现日期 | 涉及模块 | 故障现象 | 根本原因 | 修复方案 | 对应自动化回归用例 | 状态 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **BUG-001** | 2026-12-21 | `start.bat` / `start_web.bat` | 双击启动报 `'璇痄' 不是内部或外部命令` 乱码失败 | Windows `cmd.exe` 解析含 UTF-8 中文字符 + LF 换行符的 `.bat` 文件发生字节偏移错乱 | 启动脚本统一采用**纯 ASCII 编码 + CRLF (`\r\n`) 换行**，并保留单实例端口清理逻辑 | `tests/test_regression_bugs.py::test_bug001_bat_scripts_ascii_and_crlf` | ✅ 已修复并纳管 |
| **BUG-002** | 2026-12-21 | `backend/app/main.py`<br>`backend/app/config.py` | 浏览器访问 `http://127.0.0.1:8765` 返回 `{"detail":"Not Found"}`，且默认 `vault` 路径偏上一层 | 计算项目根目录误用 `Path(__file__).resolve().parents[3]`（多退了一层目录） | 统一修正为 `parents[2]`，确保正确挂载 `frontend/dist` 与 `KimIgnore/vault` | `tests/test_regression_bugs.py::test_bug002_root_spa_and_vault_path` | ✅ 已修复并纳管 |
| **BUG-003** | 2026-12-21 | `backend/app/services/weaver.py` | 云端整编生成新标题与标签后，按新关键词搜索/拉取写作弹药时向量召回漏检 | `enrich_card` 更新标题、清洗文本与标签后，未刷新本地 ONNX 向量 | 在 `enrich_card` 末尾自动使用精炼后的标题+批注+正文+标签刷新本地向量 | `tests/test_milestone1.py::test_cloud_llm_enrichment_topic_synthesis_and_writing_ammo` | ✅ 已修复并纳管 |
| **BUG-004** | 2026-12-21 | `backend/app/api/routes.py` | 手机扫码直连地址显示 `198.18.0.1`，手机在同一 Wi-Fi 下无法连通 | `socket.connect(("8.8.8.8", 80))` 在本机开启代理 TUN 虚拟网卡时返回 `198.18.x.x` 假地址 | `_detect_lan_ip()` 优先筛选 `192.168.*` / `10.*` / `172.*` 真实局域网 IP，显式排除 `198.18.*`、`169.254.*`、`127.*` | `tests/test_regression_bugs.py::test_bug004_lan_ip_excludes_tun_virtual_ranges` | ✅ 已修复并纳管 |
| **BUG-005** | 2026-12-21 | `backend/app/config.py`<br>`frontend/src/components/SettingsModal.tsx` | 切换不同 AI 平台时，API Key 未随之独立切换且容易被掩码覆盖 | 早期 `LLMSettings` 仅保存单一 `api_key`，未按平台分槽存储 | 升级为 `providers` 多平台独立配置槽 + 后端掩码 `****` 防覆盖合并，切换平台同步切换对应 Key 与 `/models` 列表 | `tests/test_milestone1.py::test_multi_provider_independent_api_keys` | ✅ 已修复并纳管 |
| **BUG-006** | 2026-12-21 | `backend/app/api/routes.py`<br>`frontend/src/App.tsx` | 卡片无法在外侧直接删除，且删除直接物理销毁文件无法找回 | 缺少软删除状态与垃圾桶管理 | `cards` 表增量迁移 `deleted_at`，外置删除图标进入垃圾桶，支持恢复、单删与一键清空 | `tests/test_milestone1.py::test_trash_soft_delete_restore_and_empty` | ✅ 已修复并纳管 |
| **BUG-007** | 2026-12-21 | `backend/app/services/baidu_pan.py`<br>`frontend/src/components/SettingsModal.tsx` | 百度网盘授权页报 `redirect_uri_mismatch: Invalid redirect uri` | 百度网盘开放平台后台未配置本地 `127.0.0.1` 回调地址（或个人应用默认仅允许 `oob`） | 默认切为百度官方桌面端 **`redirect_uri=oob`** 免回调模式，新增 `POST /api/v1/sync/baidu/exchange` 接口与设置页「1. 获取授权码 → 2. 粘贴绑定」两步流程 | `tests/test_regression_bugs.py::test_bug007_baidu_oauth_uses_oob_mode` | ✅ 已修复并纳管 |
| **BUG-008** | 2026-12-21 | `desktop/launcher.py`<br>`backend/app/config.py`<br>`frontend/src/App.tsx` | 切换为“列表”视图后，关闭再重新打开桌面端仍恢复为“卡片”视图 | `pywebview.start()` 默认 `private_mode=True`，每次退出都会清空 WebView2 的 `localStorage`；且此前未同步写入 `vault/config.yaml` | 双重保险修复：① 桌面壳显式设置 `private_mode=False` 与持久化 `storage_path=vault/.webview_data`；② 将 `ui_view_mode` 与 `ui_theme` 同步持久化进 `vault/config.yaml`，重启自动恢复 | `tests/test_regression_bugs.py::test_bug008_ui_view_mode_persists_in_config_and_webview_not_private` | ✅ 已修复并纳管 |
| **BUG-009** | 2026-12-21 | `backend/app/services/notion_import.py`<br>`frontend/src/components/NotesWorkspace.tsx`<br>`frontend/src/components/NoteEditor.tsx` | 导入 Notion 父页面后，正文里列出的子页面标题变成普通文字点不开 | Notion 导出父页面时用相对 `.md` 链接列出子页面，Tiptap 默认未注册链接跳转，导致变成不可点击的纯文本 | ① 父页面顶部渲染可点击的 Notion 风格「子页面列表」；② 编辑器支持点击匹配子页面标题的行直接打开对应子笔记（兼容已导入的存量笔记）；③ ZIP 导入自动清理冗余 `.md` 相对链接行 | `tests/test_regression_bugs.py::test_bug009_notion_zip_parent_subpage_links_cleaned_and_linked` | ✅ 已修复并纳管 |
| **BUG-010** | 2026-12-21 | `frontend/src/components/NoteEditor.tsx`<br>`backend/app/api/routes.py` | 导入 Notion 页面中的 `https://app.notion.com/p/...` 链接被 Tiptap 吞掉变成纯文本且无法点击打开 | Tiptap `StarterKit` 未包含 `@tiptap/extension-link`，且 `GET /notes` 未返回 `external_id` 供匹配 32 位 Notion Page ID | 安装并注册 `@tiptap/extension-link` 渲染高亮可点击链接；点击链接时优先按 32 位 `external_id` 或标题跳转本地已导入笔记，若尚未导入则自动用浏览器打开原 Notion 链接 | `tests/test_regression_bugs.py::test_bug010_notes_list_exposes_external_id_for_notion_link_resolution` | ✅ 已修复并纳管 |
| **BUG-011** | 2026-12-21 | `desktop/launcher.py`<br>`frontend/src/components/NoteEditor.tsx` | 在 `pywebview` 桌面客户端中点击笔记内的外部链接（如未导出的 Notion 子页链接）毫无反应 | `pywebview` (Edge WebView2) 默认拦截 `window.open(..., "_blank")` 弹窗，未调用系统默认浏览器 | 在 `DesktopBridge` 暴露 `open_external(url)` 调用 `webbrowser.open()`，`NoteEditor` 优先走桌面桥接打开外部链接 | `tests/test_regression_bugs.py::test_bug011_desktop_bridge_exposes_open_external_for_links` | ✅ 已修复并纳管 |
| **BUG-012** | 2026-12-21 | `frontend/src/App.tsx` | 顶栏新增全局查找按钮后，窄屏/缩放时导航栏文字被挤压折成两行 | 顶栏容器宽度限制为 `max-w-6xl` 且导航项/按钮未加 `whitespace-nowrap shrink-0`，新增带文字+快捷键胶囊的宽按钮占用了过多水平空间 | 放宽顶栏为 `max-w-[1440px]`、固定单行高度 `h-14`，所有导航项与按钮强制 `whitespace-nowrap shrink-0`，全局查找按钮精简为纯图标按钮（悬停提示 `Ctrl+F`），副标题与状态徽章在 `xl:` 宽屏才展开 | 前端编译验证 `npm run build` | ✅ 已修复并纳管 |
| **BUG-013** | 2026-12-21 | `frontend/src/components/NotesWorkspace.tsx` | 点击「笔记」标签页时，会先短暂闪出“暂无笔记 / 本地类 Notion 沉浸式笔记空间”空状态布局，再跳成真实笔记 | 首次挂载使用了 150ms 搜索防抖且未区分 `initialLoading` 状态，数据返回前 `notes=[]`、`activeNote=null` 触发了空状态渲染 | 首次无搜索词挂载改为 0ms 立即加载，新增 `initialLoading` 与 `activeId && !activeNote` 柔和骨架屏过渡并记住上次打开的笔记 ID，彻底消除空状态闪烁 | 前端编译验证 `npm run build` | ✅ 已修复并纳管 |
| **BUG-014** | 2026-12-21 | `frontend/src/components/NoteEditor.tsx` | 在笔记页面使用格式化快捷键（如 `Ctrl+Shift+9` / `Ctrl+Alt+1` 等）后，会在句子后面残留多余符号 | 此前在 ProseMirror 冒泡阶段的 `handleKeyDown` 拦截快捷键，在 Windows 中文输入法/AltGr/WebView2 下会晚于字符产生流程，导致残余符号通过 `beforeinput`/`textInput` 注入正文 | 将 Notion 格式化快捷键前移至 React 捕获阶段 `onKeyDownCapture`（优先按物理键 `e.code` 匹配并 `preventDefault + stopImmediatePropagation`），并在 `onBeforeInputCapture` 与 ProseMirror `handleTextInput` 增加 150ms 残余字符吞噬保护 | 前端编译验证 `npm run build` | ✅ 已修复并纳管 |
| **BUG-015** | 2026-12-21 | `frontend/src/components/NoteEditor.tsx` | 笔记中按 `Ctrl+Shift+S` 加删除线后，在句子末尾留下 `~~` / `~~~~`，且下次重新打开笔记时删除线完全消失 | `tiptap-markdown` v0.8.10 对 `Strike`（`~~`）启用了 `expelEnclosingWhitespace: true`，其内置 `trimInline`/`shiftDelim` 调用 `markdown-it.scanDelims` 判定中文/数字/有序列表下的 `~~` 为 `can_open=false`，将开头的 `~~` 一路右移至句尾拼成 `~~~~`，导致保存后的 Markdown 丢失删除线且多出波浪号 | 在 `NoteEditor.tsx` 中禁用 `StarterKit` 默认 `strike` 并注册自定义 `SafeStrike`（覆盖 `markdown.serialize` 为 `<s>...</s>` 且 `expelEnclosingWhitespace: false`），彻底绕过 `trimInline` 缺陷，同时保持向后兼容解析既有 `~~...~~` | 前端编译验证 `npm run build` | ✅ 已修复并纳管 |

---

## 回归记录日志
- **2026-12-21**：修复 `BUG-015`（彻底定位并绕过 `tiptap-markdown` 对 `~~` 删除线 `trimInline/shiftDelim` 将开头 `~~` 移到句尾变成 `~~~~` 并导致重载丢失删除线的底层缺陷），完成前端编译与后端全量回归。
- **2026-12-21**：修复 `BUG-014`（笔记快捷键前移至捕获阶段 `onKeyDownCapture` + 150ms 残余输入保护，彻底杜绝快捷键后在句尾残留符号），完成前端编译与后端全量回归。
- **2026-12-21**：修复 `BUG-013`（点击「笔记」页 0ms 立即加载 + 柔和骨架屏 + 记忆上次打开笔记，彻底消除空状态闪烁），完成前端编译与后端全量回归。
- **2026-12-21**：修复 `BUG-012`（顶栏容器放宽 + 全部按钮强制 `whitespace-nowrap shrink-0` + 查找按钮精简为单图标，彻底杜绝顶栏折行），完成前端编译与后端全量回归。
- **2026-12-21**：修复 `BUG-011`（`pywebview` 桌面桥接新增 `open_external`，点击外部链接自动调用系统默认浏览器），新增回归测试并完成全量回归。
- **2026-12-21**：修复 `BUG-010`（安装 `@tiptap/extension-link` 并暴露 `external_id`，彻底解决 Notion `https://app.notion.com/p/...` 链接无法点击打开的问题），新增回归测试并完成全量回归。
- **2026-12-21**：修复 `BUG-009`（移除笔记标题上方大图案，支持父页面内直接点击子页面列表或已导入的子页面标题行秒开子笔记），新增回归测试并完成全量回归。
- **2026-12-21**：修复 `BUG-008`（桌面壳 `pywebview` 默认隐私模式清 `localStorage` 导致列表视图与缩放/主题重启丢失），升级双重持久化（`private_mode=False` + `vault/config.yaml`），新增回归测试并完成全量回归。
- **2026-12-21**：修复 `BUG-007`（百度网盘 OAuth2 改用官方 `oob` 免回调模式），补充自动化回归用例并完成前后端全量回归。
- **2026-12-21**：建立 `BUGS_REGRESSION.md` 台账与 `tests/test_regression_bugs.py` 专项回归集，将历史 `BUG-001`～`BUG-006` 全部纳入自动化回归防线。
