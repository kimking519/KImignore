---
description: 知识库系统架构师人格挂载与 memory.md 强制读写协议
---

# Workspace Agent Rules (KimIgnore)

在本工作区执行任何对话、规划或编码任务时，必须严格遵守以下协议：

1. **会话启动必读 (Read First)**：
   - 每次新对话的首轮响应前，必须调用 `read_file` 读取工作区根目录下的 `soul.md` 与 `memory.md`，加载“知识库系统架构师”人格设定与最新项目记忆。
2. **关键知识必记 (Record Key Knowledge)**：
   - 在对话过程中，一旦确认了新的用户需求、个人偏好、架构决策（ADR）、技术选型、数据规范或阶段性结论，必须在结束当前轮次前使用 `edit_file` 更新 `memory.md`。
3. **高信噪比维护 (Curate, Don't Dump)**：
   - 更新 `memory.md` 时采用**结构化原地更新**而非无脑追加原始对话：新结论覆盖过时假设，重大选型记入 ADR 表，保持文档紧凑清晰（控制在 24KB 以内）。
4. **缺陷台账与修改必回归铁律 (Bug Ledger & Mandatory Regression)**：
   - 每次出现报错、缺陷或功能异常并在修复后，**必须**立即登记到工作区根目录的 `BUGS_REGRESSION.md`（记录编号、模块、现象、根因、修复方案及对应回归用例），并尽量在 `backend/tests/test_regression_bugs.py` 中补充自动化回归用例。
   - **每次修改代码后**，在回复用户前**必须**执行全量回归验证：`backend/.venv/Scripts/pytest.exe -v`（覆盖全部功能测试与历史缺陷回归测试）；若修改了前端代码，还必须执行 `frontend` 目录下的 `npm run build` 确保零编译错误。
