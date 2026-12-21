# KimIgnore 系统工程架构设计文档 (v1.0)

> **文档状态**：初稿待评审  
> **适用范围**：`KimIgnore` 个人本地私有（Local-First）AI 知识库系统（PC 端 V0.1～V1.0，含未来轻量 Android 端接入规范）  
> **核心定位**：面向电子书精选片段（单句/段落/书页截图）与日常零碎灵感的“1 秒极速投喂 → 本地离线感知与向量化 → 云端高智商自动织网 → 写作弹药精准召回”知识库工作台。

---

## 1. 核心架构原则与系统总览

### 1.1 四大工程铁律
1. **毫秒入箱，异步整编（Instant Drop, Async Enrich）**：前台投喂（粘贴文字或截图）必须在 `< 50ms` 内完成本地落盘与入队并关闭悬浮窗，绝不让 OCR 或大模型推理阻塞阅读心流。
2. **原件不可变，AI 派生可重建（Immutable Raw, Rebuildable Index）**：原始截图、原始书摘文字与用户批注永久原样保留；AI 提炼的标题、标签、专题综述与 SQLite 向量/全文索引均属于可随时重算、可纠偏的派生层。
3. **隐私分层与极致轻量化（Zero-GPU, ONNX-First）**：原始截图永不出本机；本地仅依赖轻量 `ONNX Runtime`（同时承载离线 OCR 与 ~90MB 中文向量模型），零 PyTorch/CUDA/Ollama 负担；仅将几百字纯文本发往可自由配置的云端 OpenAI 兼容 API 完成高智商归类与专题合成。
4. **断网优雅降级（Offline-Resilient）**：断网或未配置 API Key 时，本地依然完整跑通“截图存盘 → 离线 OCR 提字 → 本地向量化 → 全文与语义毫秒搜索”；联网后自动静默追平云端整编。

### 1.2 系统架构总览

```mermaid
flowchart TB
    subgraph ClientLayer["交互入口层（PC 优先 + 未来轻量安卓）"]
        Hotkey["Windows 全局热键悬浮快投窗\n(Alt+Space 秒贴文字/截图)"]
        WebUI["PC 主工作台 (React + Tailwind)\n卡片流 / 专题 Wiki / 写作伴查台"]
        Android["未来轻量 Android App\n系统分享文字/截图 → 局域网或目录同步"]
    end

    subgraph BackendLayer["Python 本地后端中枢 (FastAPI)"]
        API["REST API & WebSocket\n(/api/v1/inbox, /search, /topics, /writing)"]
        Watcher["Inbox 目录监听服务\n(vault/inbox_drop/)"]
        Queue["SQLite 持久化异步任务队列\n(支持断点续跑与断网挂起重试)"]
        Search["混合检索引擎 (Hybrid Search)\nFTS5 全文 + ONNX 向量 + RRF 融合"]
    end

    subgraph PipelineLayer["混合 AI 消化与织网流水线"]
        OCR["Stage 1: 本地离线 OCR\nRapidOCR (ONNX) + 高亮区检测"]
        Embed["Stage 2: 本地轻量向量\nbge-small-zh-v1.5 (ONNX, ~90MB)"]
        LLM["Stage 3: 云端纯文本整编\nOpenAI 兼容 API (DeepSeek/千问等)\n标题 / 受控标签 / 专题 Wiki 织网"]
    end

    subgraph StorageLayer["Local-First 本地数据底座 (vault/)"]
        Files["开放文件系统\nassets/ 原图 | cards/*.md | topics/*.md"]
        DB["单文件 SQLite (kimignore.db)\n元数据 / FTS5 / 向量 / 关系图谱 / 任务队列"]
    end

    Hotkey --> API
    WebUI --> API
    Android -.->|LAN / Tailscale| API
    Android -.->|Syncthing / WebDAV| Watcher

    API --> Queue
    Watcher --> Queue
    API --> Search

    Queue --> OCR --> Embed --> LLM
    OCR --> Files
    Embed --> DB
    LLM --> Files
    LLM --> DB
    Search --> DB
```

---

## 2. 仓库代码结构与本地数据目录拓扑

### 2.1 项目源码目录规划
```text
KimIgnore/
├── soul.md                     # 架构师人格内核
├── memory.md                   # 长期架构记忆
├── AGENTS.md                   # 工作区自动化规则
├── docs/
│   └── ARCHITECTURE.md         # 本文档
├── backend/                    # Python 3.11+ FastAPI 后端中枢
│   ├── pyproject.toml          # 依赖管理（推荐使用 uv / pip）
│   ├── app/
│   │   ├── main.py             # FastAPI 入口、生命周期与静态资源托管
│   │   ├── config.py           # 读取 vault/config.yaml 与环境变量
│   │   ├── db/
│   │   │   ├── database.py     # SQLite 连接管理与 DDL 初始化
│   │   │   └── migrations.py   # 轻量版本迁移
│   │   ├── models/             # Pydantic 请求/响应与领域模型
│   │   ├── api/                # 路由层：inbox / cards / topics / search / writing / settings
│   │   ├── services/
│   │   │   ├── vault_fs.py     # Markdown + YAML 读写与资产文件存储
│   │   │   ├── ocr_engine.py   # RapidOCR (ONNX) + 荧光笔高亮区域检测
│   │   │   ├── embed_engine.py # ONNX 中文轻量向量推理与余弦召回
│   │   │   ├── llm_client.py   # OpenAI 兼容异步客户端与 Structured JSON 校验
│   │   │   ├── weaver.py       # 受控标签治理、相似卡关联与 Auto-Wiki 专题合成
│   │   │   └── search.py       # FTS5 + 向量 RRF 混合检索与写作弹药包组装
│   │   └── workers/
│   │       ├── queue_worker.py # SQLite 异步任务消费主循环
│   │       └── drop_watcher.py # 监听 vault/inbox_drop/ 文件夹同步投喂
├── frontend/                   # React + TypeScript + Vite + TailwindCSS
│   ├── src/
│   │   ├── pages/
│   │   │   ├── QuickCapture.tsx  # 极简悬浮快投窗（支持粘图、粘字、当前在读书名胶囊）
│   │   │   ├── CardStream.tsx    # 知识卡片流（原图对照、高亮预览、标签筛选）
│   │   │   ├── TopicWiki.tsx     # AI 自动生长的专题知识百科页
│   │   │   ├── WritingStudio.tsx # 写作弹药伴查台（按主题/草稿召回灵感、案例与金句）
│   │   │   └── Settings.tsx      # API Key、模型、热键与同步配置
└── desktop/                    # 桌面壳与系统托盘（M3 阶段封装）
    └── launcher.py             # pywebview + pystray 托盘 + Windows 全局热键 (Alt+Space)
```

### 2.2 用户本地知识库目录 (`vault/`)
所有用户资产集中在一个可自由指定路径的 `vault/` 目录下，备份迁移只需复制该文件夹：
```text
vault/
├── config.yaml                 # API Key、模型名、当前在读书名、热键等本地配置
├── kimignore.db                # 单文件 SQLite（可随时基于 cards/ 重建索引）
├── assets/
│   └── 2026/12/
│       └── card_01JXYZ.webp    # 压缩保存的高清原始截图（保留原图，绝不丢失）
├── inbox_drop/                 # 外部文件投喂监听目录（未来安卓同步目录）
├── cards/
│   └── 2026/12/
│       └── card_01JXYZ.md      # 单张原子知识卡（标准 Markdown + YAML）
└── topics/
    └── cognitive-bias.md       # AI 自动聚合并持续进化的专题知识页 (Auto-Wiki)
```

---

## 3. 核心数据契约：Markdown + YAML 规范

### 3.1 原子知识卡 (`vault/cards/YYYY/MM/<card_id>.md`)
采用 **“人类可直接阅读 + 机器可无损解析”** 的结构，严格区分**用户批注**、**原始摘录**与**AI 派生元数据**：

```markdown
---
id: "card_01JXYZ9A8B7C"
title: "用户留存的本质不是堆砌功能，而是缩短首次 Aha 时刻"
type: "concept"                 # quote(金句) | concept(概念/规律) | case(案例/数据) | spark(个人灵感)
input_kind: "screenshot"        # text | screenshot | mixed
ai_status: "enriched"           # raw | ocr_done | embedded | enriched | failed
source_book: "增长黑客"          # 可选：来自“当前在读”胶囊或 AI 识别页眉
tags: ["产品增长", "用户留存"]    # 受控标签（最多 3~5 个）
topics: ["product-growth"]      # 归属的专题 Wiki slug
image_asset: "assets/2026/12/card_01JXYZ9A8B7C.webp"
created_at: "2026-12-21T17:30:00+08:00"
updated_at: "2026-12-21T17:30:06+08:00"
user_pinned_meta: false         # 若用户手动修改了标题/标签/专题，置为 true 防止 AI 覆盖
---

## 💡 我的批注 / 灵感
做个人工具也一样，如果启动要配半小时 Ollama，第一天就会放弃。

## 🔍 截图高亮重点
> 真正决定留存的不是功能列表的长度，而是新用户在 3 分钟内感受到核心价值的概率。

## 📖 原始摘录 / OCR 全文
真正决定留存的不是功能列表的长度，而是新用户在 3 分钟内感受到核心价值的概率。很多团队不断做加法，却忽略了首次体验的摩擦力……

![原始书页截图](../../assets/2026/12/card_01JXYZ9A8B7C.webp)
```

### 3.2 动态专题知识页 (`vault/topics/<topic_slug>.md`)
当某主题下积累达到阈值（默认 `>= 3` 张卡片）时，由 `weaver.py` 调度大模型基于**该专题下所有卡片**合成并增量维护：

```markdown
---
slug: "product-growth"
title: "产品设计与用户留存"
card_count: 7
last_synthesized_at: "2026-12-21T18:00:00+08:00"
---

## 🧭 专题核心脉络（AI 综合梳理）
（仅基于你已存入的 7 张卡片提炼共识、分歧与逻辑主线，不凭空编造外部知识）

## 💡 我的零碎洞察汇总
- 做个人工具也一样，如果启动要配半小时 Ollama，第一天就会放弃。 *(来源: [[card_01JXYZ9A8B7C]])*

## 🧠 核心概念与规律
- **首次 Aha 时刻优先于功能堆砌** — 《增长黑客》 *(来源: [[card_01JXYZ9A8B7C]])*

## 📊 可用案例与金句弹药
- > “真正决定留存的不是功能列表的长度……” — 《增长黑客》 *(来源: [[card_01JXYZ9A8B7C]])*
```

---

## 4. SQLite 单文件存储与混合检索设计 (`kimignore.db`)

### 4.1 核心数据表 DDL

```sql
-- 1. 原子知识卡主表
CREATE TABLE IF NOT EXISTS cards (
    id TEXT PRIMARY KEY,                      -- ULID，天然按时间有序
    content_hash TEXT NOT NULL,               -- SHA256(原文+图片)，防重复粘贴
    input_kind TEXT NOT NULL,                 -- text | screenshot | mixed
    card_type TEXT DEFAULT 'spark',           -- quote | concept | case | spark
    ai_status TEXT NOT NULL DEFAULT 'raw',    -- raw | ocr_done | embedded | enriched | deferred | failed
    title TEXT DEFAULT '',                    -- AI 提炼的一句话观点标题
    raw_text TEXT DEFAULT '',                 -- 用户直接粘贴的原始文本
    user_note TEXT DEFAULT '',                -- 用户随手补的一句批注/想法
    ocr_text TEXT DEFAULT '',                 -- RapidOCR 提取的完整文本
    highlight_text TEXT DEFAULT '',           -- OpenCV 检测出的截图高亮/划线重点文本
    cleaned_text TEXT DEFAULT '',             -- 修复 OCR 断行后的检索文本
    source_book TEXT DEFAULT '',              -- 来源书名（可选）
    image_path TEXT DEFAULT '',               -- 相对 vault/ 的原图路径
    md_path TEXT DEFAULT '',                  -- 相对 vault/ 的 Markdown 文件路径
    user_pinned_meta INTEGER DEFAULT 0,       -- 人工纠偏锁（1 则 AI 不覆盖标题/分类）
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cards_status ON cards(ai_status);
CREATE INDEX IF NOT EXISTS idx_cards_hash ON cards(content_hash);
CREATE INDEX IF NOT EXISTS idx_cards_book ON cards(source_book);

-- 2. 全文检索引擎 (SQLite FTS5，采用 trigram 支持中文零依赖子串/词组极速搜索)
CREATE VIRTUAL TABLE IF NOT EXISTS cards_fts USING fts5(
    card_id UNINDEXED,
    title,
    user_note,
    highlight_text,
    cleaned_text,
    source_book,
    tokenize='trigram'
);

-- 3. 本地轻量向量表 (float32 二进制 BLOB，512 维仅 2KB/条；1万条仅 20MB，NumPy 内存余弦计算 < 5ms)
CREATE TABLE IF NOT EXISTS card_embeddings (
    card_id TEXT PRIMARY KEY REFERENCES cards(id) ON DELETE CASCADE,
    model_name TEXT NOT NULL,                 -- 如 BAAI/bge-small-zh-v1.5
    dim INTEGER NOT NULL,                     -- 512
    vector BLOB NOT NULL,                     -- float32 normalized bytes
    updated_at TEXT NOT NULL
);

-- 4. 受控标签表与关联表（防止 AI 标签爆炸）
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    aliases_json TEXT DEFAULT '[]',           -- 同义词映射，如 ["留存率", "Retention"]
    usage_count INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS card_tags (
    card_id TEXT REFERENCES cards(id) ON DELETE CASCADE,
    tag_id INTEGER REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (card_id, tag_id)
);

-- 5. 动态专题 Wiki 表与关联表
CREATE TABLE IF NOT EXISTS topics (
    slug TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    summary TEXT DEFAULT '',
    md_path TEXT NOT NULL,
    dirty INTEGER DEFAULT 0,                  -- 1 表示有新卡加入，待增量重写专题综述
    card_count INTEGER DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topic_cards (
    topic_slug TEXT REFERENCES topics(slug) ON DELETE CASCADE,
    card_id TEXT REFERENCES cards(id) ON DELETE CASCADE,
    relevance REAL DEFAULT 0.0,
    is_pinned INTEGER DEFAULT 0,              -- 用户手动移入/锁定
    PRIMARY KEY (topic_slug, card_id)
);

-- 6. 卡片间语义双链表
CREATE TABLE IF NOT EXISTS card_links (
    src_card_id TEXT REFERENCES cards(id) ON DELETE CASCADE,
    dst_card_id TEXT REFERENCES cards(id) ON DELETE CASCADE,
    relation TEXT NOT NULL,                   -- similar | supports | contrasts
    reason TEXT DEFAULT '',
    score REAL DEFAULT 0.0,
    PRIMARY KEY (src_card_id, dst_card_id)
);

-- 7. 持久化异步任务队列（支持崩溃恢复与断网重试）
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_type TEXT NOT NULL,                   -- ocr | embed | enrich | synthesize_topic
    target_id TEXT NOT NULL,                  -- card_id 或 topic_slug
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | running | done | deferred | failed
    attempts INTEGER DEFAULT 0,
    next_run_at TEXT NOT NULL,
    last_error TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_poll ON jobs(status, next_run_at);
```

> **架构取舍说明（为何选用 `BLOB + NumPy` 而非强依赖 `sqlite-vec` C 扩展）**：  
> 个人知识库通常在 **1,000～50,000 张卡片**量级。512 维归一化的 `float32` 向量，即使存满 **50,000 张卡**也仅占 **~100MB 内存**，用 `NumPy` 单次矩阵点积计算全库余弦相似度耗时 **< 8 毫秒**，且彻底规避了 Windows 环境下 C 扩展编译/加载失败的兼容性风险（后续若超 10 万条再无缝切换 `sqlite-vec`）。

### 4.2 混合检索策略（Hybrid Search + RRF）
当用户在搜索框或写作伴查台输入查询词/草稿段落时：
1. **路 1（关键词精确召回）**：查询 `cards_fts`（对 `title`、`user_note`、`highlight_text`、`cleaned_text` 加权匹配），取 Top-30。
2. **路 2（本地语义模糊召回）**：用本地 `bge-small-zh-v1.5` 将 Query 向量化（~15ms），与内存向量矩阵做余弦相似度计算，取 Top-30。
3. **倒数排名融合（RRF）**：
   $$\text{Score}(d) = \frac{1}{60 + \text{rank}_{\text{fts}}(d)} + \frac{1.2}{60 + \text{rank}_{\text{vec}}(d)}$$
4. **结构化过滤**：支持叠加过滤条件（`card_type`、`source_book`、`tag`、`has_image`），返回带高亮片段与原图缩略图的卡片列表。

---

## 5. 混合 AI 离线感知与云端整编流水线

### 5.1 卡片状态机与四阶段流水线

```mermaid
stateDiagram-v2
    [*] --> raw: 毫秒落盘 (<50ms)
    raw --> ocr_done: 本地 RapidOCR + 高亮区检测 (若含截图)
    raw --> embedded: 纯文本直接进入向量化
    ocr_done --> embedded: 本地 ONNX bge-small-zh 向量化 (断网即刻可搜!)
    embedded --> deferred: 断网或未配 API Key (暂挂等待)
    deferred --> enriched: 联网后后台自动追平
    embedded --> enriched: 云端 LLM 纯文本整编 + 织网入专题
    enriched --> [*]
```

### 5.2 本地离线 OCR 与荧光笔高亮检测（`ocr_engine.py`）
* **OCR 核心**：`rapidocr-onnxruntime`（内置轻量 PP-OCRv4 中文检测+识别模型，纯 CPU 单图 0.2～0.4 秒）。
* **高亮重点区检测（纯本地 OpenCV 轻量算法）**：
  1. 将截图转为 HSV 色彩空间，提取典型电子书荧光笔高亮色块（浅黄、浅绿、浅蓝、浅粉等高饱和/高明度非白底色块）的外接矩形；
  2. 将 `RapidOCR` 返回的每个文本框坐标与高亮区域做 `IoU` 重叠判断（重叠率 > 50% 即判定为**用户划线高亮重点句**）；
  3. 分别输出 `ocr_text`（完整上下文）与 `highlight_text`（重点突出句），显著提升后续标题提炼的精准度。

### 5.3 云端高智商整编 Prompt 与受控治理（`weaver.py`）
调用标准 OpenAI 兼容接口（默认支持 DeepSeek `deepseek-chat` / 通义千问 `qwen-plus` / 任意自定义 BaseURL），强制 `response_format: json_object`。

**单次调用输入上下文（仅几百 Token，极低成本）**：
1. 卡片纯文本：`user_note` + `highlight_text` + `raw_text / ocr_text` + `source_book`；
2. **受控标签白名单**：库中当前使用频次最高的 Top-40 已有标签；
3. **现有专题清单**：库中已有专题的 `slug + title` 列表；
4. **本地向量预召回的 Top-5 历史相似卡**：`id + title + 简短摘要`。

**单次调用输出 JSON Schema**：
```json
{
  "title": "一句话观点式标题（不超过28字，直击核心规律或金句主旨）",
  "card_type": "concept",
  "cleaned_text": "修复OCR明显断行/错字后的干净正文（严禁改写原意或删减原文）",
  "inferred_book": "若原文页眉含书名且未指定则补全，否则为空",
  "tags": ["优先从白名单挑选的已有标签", "确有必要时最多新增1个短标签"],
  "topic": {
    "action": "attach_existing",
    "slug": "product-growth",
    "new_topic_title": ""
  },
  "links": [
    {
      "target_card_id": "card_01JXXX...",
      "relation": "supports",
      "reason": "两张卡从不同角度印证了降低首次使用摩擦的重要性"
    }
  ]
}
```

**专题 Wiki 增量触发机制（防频繁消耗 Token）**：
* 当卡片归入某专题时，仅标记该专题 `dirty = 1` 并立即将卡片追加进索引；
* 当该专题满足 **`card_count >= 3` 且累计新增待整合卡片 `>= 2`（或距上次合成超过 24 小时 / 用户手动点击“刷新专题综述”）** 时，触发 `synthesize_topic` 后台任务，重写 `vault/topics/<slug>.md`。

---

## 6. API 契约与多端协同设计（PC + 未来轻量 Android）

### 6.1 核心 REST API（FastAPI）

| 模块 | 方法与路径 | 说明 |
| :--- | :--- | :--- |
| **极速投喂** | `POST /api/v1/inbox` | `multipart/form-data`：接收 `raw_text`、`user_note`、`source_book`、`image`（可选文件）。**`<50ms` 落盘入队**，返回 `card_id` 与初始状态。 |
| **卡片管理** | `GET /api/v1/cards` | 分页列表，支持按 `card_type`、`tag`、`source_book`、`topic`、`ai_status` 过滤。 |
| | `GET /api/v1/cards/{id}` | 获取卡片完整信息、原图 URL、关联双链卡片。 |
| | `PATCH /api/v1/cards/{id}` | 人工纠偏标题、批注、标签、归属专题（自动置 `user_pinned_meta=1` 并同步写回 `.md`）。 |
| | `DELETE /api/v1/cards/{id}` | 删除卡片及对应索引（原图可移入回收站）。 |
| **混合搜索** | `POST /api/v1/search` | 输入 `query` + 过滤条件，返回 RRF 融合排序的卡片与命中片段。 |
| **专题 Wiki** | `GET /api/v1/topics` | 获取所有自动生成的专题卡片数、最后更新时间。 |
| | `GET /api/v1/topics/{slug}` | 获取专题 Markdown 综述 + 下属所有原子卡片列表。 |
| | `POST /api/v1/topics/{slug}/refresh` | 手动触发该专题 AI 综述重整。 |
| **写作伴查** | `POST /api/v1/writing/ammo` | 输入写作主题或当前草稿段落，返回结构化**弹药包**：按 `[我的灵感/批注]`、`[核心概念]`、`[案例/数据]`、`[金句]` 分组的高相关卡片。 |
| **状态推送** | `WS /ws/events` | 实时推送 `card_ocr_done`、`card_enriched`、`topic_updated` 等事件，前端自动无感刷新。 |
| **系统设置** | `GET/PUT /api/v1/settings` | 配置云端 API `base_url`、`api_key`、`model`、当前在读书名胶囊、局域网同步 Token。 |

### 6.2 PC 桌面交互与未来轻量 Android App 对接
1. **PC 桌面壳与全局热键（M3）**：
   * 后端 `FastAPI` 绑定本地端口（如 `127.0.0.1:8765`，开启局域网同步时绑定 `0.0.0.0:8765` 并强制校验 `X-Kim-Token`）；
   * 桌面壳采用轻量 **`pywebview` + `pystray`（系统托盘）+ Windows 全局热键监听**（避免打包几百 MB 的 Electron，且与 Python 后端天然同源）；
   * 按下 `Alt + Space` 瞬间呼出 `480×220` 无边框半透明 `/quick-capture` 悬浮窗：支持直接 `Ctrl + V` 粘贴系统剪贴板中的**图片或文字**，底部带“当前在读：《书名》”快捷胶囊，按 `Ctrl + Enter` 秒投秒关。
2. **未来轻量 Android App 接入协议（零云服务器成本）**：
   * **模式 A（推荐：局域网 / Tailscale 直连）**：安卓端注册为系统 `ACTION_SEND`（接收任意阅读器 App 分享的文字或截图），本地存离线队列，检测到 PC 端在线时自动 `POST /api/v1/inbox`（携带 `X-Kim-Token`）。
   * **模式 B（文件夹同步兜底）**：安卓端将 `{text, note, book, image_file}` 打包为 JSON + 图片写入同步目录（Syncthing / WebDAV），同步到 PC 的 `vault/inbox_drop/` 后由 `drop_watcher.py` 自动吞入处理。

---

## 7. 分阶段实施路线图 (Implementation Milestones)

| 阶段 | 目标与交付物 | 验收标准 |
| :--- | :--- | :--- |
| **Milestone 1**<br>核心后端与混合 AI 流水线 | 搭建 `backend/`：`FastAPI`、`SQLite`（DDL + FTS5 + 向量）、`RapidOCR` + 高亮检测、`bge-small-zh` ONNX 向量、OpenAI 兼容整编 Worker、Markdown 卡片落盘。 | 通过接口丢入一段文字与一张书页截图，`<50ms` 返回成功；后台自动产出本地 `.md` 卡片，断网可搜，联网后自动生成标题/标签/双链。 |
| **Milestone 2**<br>自动织网与 Web 主工作台 | 实现 `weaver.py` 专题 Wiki 自动聚类合成 + 写作弹药包接口；搭建 `frontend/`（快投页、卡片流与原图对照、专题百科、写作伴查台、设置页）。 | 浏览器打开即可完整体验“投喂 → 自动生成专题知识页 → 写作主题一键拉取弹药”全闭环。 |
| **Milestone 3**<br>PC 桌面壳与全局热键快投 | 封装 `desktop/launcher.py`：Windows 系统托盘、开机自启选项、`Alt + Space` 全局热键秒呼半透明悬浮窗、剪贴板截图直粘、“当前在读”胶囊。 | 看电子书时无需切屏，1 秒完成文字/截图投喂并自动隐藏。 |
| **Milestone 4**<br>轻量 Android 投喂端 | 开发极简 Android App（Kotlin / Flutter），接入系统“分享”菜单，支持离线缓存队列并同步回 PC 端。 | 手机阅读划线/截屏一键分享至 `KimIgnore`，回到电脑自动出现在知识库与对应专题中。 |
