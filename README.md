# KimIgnore

> 个人本地私有（Local-First）的 AI 知识库工作台：把阅读时随手截下的**金句 / 段落 / 书页截图 / 零碎灵感**，通过「1 秒极速投喂 → 本地离线 OCR 与向量化 → 云端大模型自动整编」沉淀为结构化的原子知识卡片与自动生长的专题 Wiki，随时为写作召回弹药。

## ✨ 核心特性

- **⚡ 极速快投**：`Ctrl+V` 粘贴文字或截图，`< 50ms` 本地落盘入队；`Alt+Space` 全局热键呼出桌面悬浮快投窗（`Esc` 隐藏 / `Ctrl+Enter` 投完即隐），支持「当前在读」书名胶囊。
- **🧠 混合 AI 流水线**：
  - 本地离线 OCR：`RapidOCR (ONNX)` + OpenCV 荧光笔高亮区检测（原图不出本地）
  - 本地离线向量：`BAAI/bge-small-zh-v1.5 (ONNX)`，~90MB，零 PyTorch / CUDA / Ollama 负担
  - 云端文本整编：OpenAI 兼容协议，内置 DeepSeek / Kimi / Gemini / 通义千问 / OpenAI / 自定义多平台独立 Key 配置
- **🗂️ 原子卡片流**：AI 提炼观点式标题、受控标签、自动关联双链；支持卡片网格 / 列表视图、原图对照抽屉、人工纠偏锁定。
- **📚 自动专题 Wiki**：同一主题卡片积累后自动合成并增量维护专题知识页。
- **✍️ 写作伴查**：按写作主题或草稿段落返回分组的金句 / 概念 / 案例 / 个人灵感弹药包。
- **📝 类 Notion 笔记工作台**：`Tiptap v2` 富文本编辑器（标题 / 列表 / Todo / 引用 / 代码 / 图片 / 表格 / 斜杠菜单 / 常用格式化快捷键）、无限层级页面树、右侧伴写弹药抽屉、粘贴图片本地 WebP 落盘。
- **🔄 Notion 双通道迁移**：导出 ZIP 批量导入（自动剥离 32 位 ID、重建层级、内嵌图片本地化、SHA256 去重）与 Official API 增量同步。
- **☁️ 多端同步**：百度网盘官方 Open API 直连（OAuth2 `oob` 授权、自动续期、分片上传）或本地同步目录，SQLite 在线热备份快照。
- **📱 移动端**：局域网手机扫码 PWA 快投页（离线队列）＋ 原生 Kotlin Android 工程（系统分享接入 / 离线队列 / 同步回电脑）。
- **🎨 设计系统**：黑曜石极光玻璃拟态（Obsidian Aurora Glass）与高对比度纯黑文字白天模式一键切换，规范见 [`docs/DESIGN_SYSTEM.md`](docs/DESIGN_SYSTEM.md)。
- **🔍 桌面级体验**：`Ctrl+F` 全局查找、`Ctrl+Shift+F` 页内查找、`Ctrl +/-/0` 全局缩放、字体/字号自定义、软删除垃圾桶恢复与清空。

## 🏗️ 技术栈与架构

| 分层 | 技术 |
| :--- | :--- |
| 后端中枢 | Python 3.11+ / FastAPI / SQLite（FTS5 trigram 全文 + 向量 RRF 混合检索） |
| 本地 AI | RapidOCR (ONNX) / OpenCV / fastembed + ONNX Runtime |
| 云端整编 | OpenAI 兼容 Chat Completions API（Structured JSON 输出） |
| 前端 | React 19 / TypeScript / Vite / TailwindCSS v4 / Tiptap v2 / lucide-react |
| 桌面壳 | pywebview (Edge WebView2) / pystray 系统托盘 / Win32 全局热键 |
| 启动器 | C# `csc.exe` 编译的 `KimIgnore.exe`（单实例，启动前自动清理端口占用） |

更详细的设计文档见 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)。

## 📁 目录结构

```text
KimIgnore/
├── backend/            # FastAPI 后端（API / SQLite / AI 流水线 / 异步任务队列）
│   ├── app/
│   │   ├── api/        # REST 路由
│   │   ├── db/         # SQLite 初始化与增量迁移
│   │   ├── models/     # Pydantic Schema
│   │   ├── services/   # OCR / 向量 / LLM / 织网 / 搜索 / 同步 / Notion 导入
│   │   └── workers/    # 任务队列 Worker / inbox_drop 目录监听
│   └── tests/          # 功能与历史缺陷回归测试
├── frontend/           # React + TypeScript 前端工作台
├── desktop/            # 桌面壳 launcher（托盘 + 全局热键悬浮窗）
├── tools/              # 桌面启动器 C# 源码
├── android/            # 原生 Kotlin Android 投喂端
├── docs/               # 架构设计与设计系统文档
├── start.bat           # Windows 桌面端一键启动（单实例）
├── start_web.bat       # 纯浏览器模式启动
└── build_exe.bat       # 重新编译根目录启动图标 exe
```

## 🔐 本地数据与隐私

- 运行时所有私人数据统一存放在 **`vault/`**（已加入 `.gitignore`，**绝不提交到仓库**）：
  - `vault/config.yaml`：API Key、Token、热键与界面偏好设置
  - `vault/kimignore.db`：SQLite 索引库
  - `vault/assets/`、`vault/cards/`、`vault/topics/`、`vault/notes/`：原始截图、卡片、专题与笔记
  - `vault/inbox_drop/`：外部投喂目录
- 首次克隆后无需手动创建配置，启动服务会自动生成默认 `vault/` 结构与配置；请在桌面端「设置」中填入自己的 API Key。
- 原始截图与文本知识 100% 保留在本地，仅将纯文本发送到你自己配置的云端模型接口。

## 🚀 快速开始

环境要求：**Python 3.11+**、**Node.js 18+**（Windows 10/11）。

```powershell
# 1. 安装后端依赖（推荐 uv）
cd backend
uv venv .venv
uv pip install -e ".[desktop,dev]"

# 2. 构建前端
cd ../frontend
npm install
npm run build

# 3. 回到项目根目录
cd ..

# 可选：重新编译带图标的 KimIgnore.exe 启动器（需 .NET Framework 4.x）
build_exe.bat

# 4. 启动桌面端（推荐双击 KimIgnore.exe 或 start.bat）
start.bat
```

启动后访问 `http://127.0.0.1:8765`，在右上角「设置」中配置云端大模型 API Key 即可开始投喂。

> 手机端可直接使用「设置」中生成的局域网 PWA 快投地址扫码使用，或查看 [`android/README.md`](android/README.md) 构建原生 APK。

## 🧪 回归测试

每次修改代码后执行全量回归：

```powershell
# 后端功能 + 历史缺陷回归
cd backend
.\.venv\Scripts\pytest.exe -v

# 前端类型检查与构建（修改前端时）
cd ..\frontend
npm run build
```

缺陷台账与回归清单见 [`BUGS_REGRESSION.md`](BUGS_REGRESSION.md)。

## 📄 许可

本项目为个人私有工具，默认未附带开源许可证；如需公开分发请先补充 License 文件。
