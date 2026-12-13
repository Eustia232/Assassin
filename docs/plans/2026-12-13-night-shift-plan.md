# 夜班批次实施计划（GUI 拆分 + 书库/自动滚动/置顶/统计 + Rust spike）

> **For agentic workers:** REQUIRED SUB-SKILL: Use executing-plans (Native) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不换框架的前提下完成 Assassin Reader 的一夜重构与功能批次：拆分 `gui.py`、搜索缓存、书库/自动滚动/置顶/统计四个功能、Rust core spike，TDD + 全绿门禁。

**Architecture:** `src/gui.py` 拆为 `src/ui/{widgets,dialogs,main_window}.py` 并留兼容 shim；纯逻辑（搜索缓存、书库行构造、自动滚动步进、统计存储）全部放无 Qt 模块先测后接 GUI；Rust spike 为独立 crate，不接入 Python。

**Tech Stack:** Python 3.12 + PySide6 + pytest + ruff（现有）；Rust stable + regex crate（新增，仅 spike）。

**Spec:** `docs/plans/2026-12-13-night-shift-design.md`

## Global Constraints

- Python 类型标注一律用 `typing` 模块（`List/Dict/Optional/...`），禁 `list[str]`/管道联合。
- 禁手动编辑 `pyproject.toml`/`uv.lock` 加依赖（本次零新 Python 依赖）。**不提交 uv.lock 的镜像 URL 重排**。
- Conventional Commits；提交到 `feat/night-shift` 分支（用户指定新建分支，覆盖"提交 dev"惯例）。
- 本 Linux 主机跑测试需 `LD_LIBRARY_PATH=~/.local/qt-sysdeps/usr/lib/x86_64-linux-gnu QT_QPA_PLATFORM=offscreen`；Windows 用户机上裸 `uv run pytest` 即可。lint 口径：`uv run ruff check $(git ls-files '*.py')`（tracked 对齐干净 checkout）。
- 测试禁止实例化 `MainWindow` 时落在仓库根（会覆写真实 `progress.json`/`reading_state.json`）；如需实例化，monkeypatch 各 store 模块的 `get_app_dir` 到 tmp_path。
- 运行时数据永不入库：`TXT/`、`progress.json`、`settings.json`、`reading_state.json`、`presets.json`、`library.json`、`stats.json`。

## Review Focus

1. **统计虚高**：窗口被全局热键隐藏后 1s 节拍器仍会跑——期望隐藏/最小化/鼠标离窗时不计时（Task 7 测试钉住 `StatsStore.record_seconds` 负秒数拒绝 + GUI 侧条件）。
2. **书库行顺序漂移**：同秒打开多本书时时间戳相同——期望按 `last_opened` 稳定排序且缺失文件沉底（Task 4 测试钉住）。
3. **拆分行为回归**：`src/gui.py` shim 必须再导出全部旧公开名，`main.py`/tests 不改一行仍可 import（Task 2 import 冒烟钉住）。
4. **置顶切换丢几何**：Qt 重建原生窗口会重置大小位置——期望保存/恢复 geometry（Task 6 手工 QA 项 + 代码路径固定）。
5. **搜索缓存失效**：换书或换章节规则后用旧小写缓存会错位——期望两处都重建缓存（Task 3 测试钉住缓存重建函数，GUI 调用点在代码评审核对）。

---

### Task 1: 仓库卫生（gitignore / 正则规则 / ruff 存量）

**Files:**
- Modify: `.gitignore`
- Modify: `main.py`（删未用 import 与未用变量赋值）、`src/auto_hide.py`、`src/ui_stub.py`、`tests/test_chapter_navigation.py`、`tests/test_reading_state.py`
- Add: `assets/regex/人类衰退之后（全集）.txt`（已存在，untracked → 提交）

- [ ] **Step 1:** `.gitignore` 追加运行时文件：`progress.json`、`presets.json`、`library.json`、`stats.json`、`TXT/`、`rust/target/`
- [ ] **Step 2:** 修 6 个 ruff 存量错误（F401×4、F841×2；`tests/test_chapter_navigation.py` 的 `app = QApplication(...)` 改为不赋值的表达式语句以免 GC 影响）
- [ ] **Step 3:** 验证：`uv run ruff check $(git ls-files '*.py')` → 0 errors；全量 pytest → 全绿
- [ ] **Step 4:** Commit `chore: ignore runtime state files, fix ruff findings, add 人类衰退之后 chapter rule`

### Task 2: 拆分 `src/gui.py` → `src/ui/` 包（无行为变化）

**Files:**
- Create: `src/ui/__init__.py`、`src/ui/widgets.py`、`src/ui/dialogs.py`、`src/ui/main_window.py`
- Modify: `src/gui.py`（1671 行 → shim）

**Interfaces:**
- Produces: `src.ui.widgets.{QtReaderView, TransparentFrame, TitleBar, SearchBar}`；`src.ui.dialogs.{ChapterListDialog, RuleListDialog, SettingsDialog, AddBookmarkDialog, BookmarkListDialog}`；`src.ui.main_window.{MainWindow, run_app}`；`src/gui.py` 再导出以上全部旧名
- Produces: `MainWindow._reload_chapter_view()`（渲染当前章 + apply_style + 刷新标题四连的提取，替换 8 处重复）

- [ ] **Step 1:** 写失败测试 `tests/test_gui_imports.py`：`pytest.importorskip("PySide6.QtWidgets")`；断言 `src.gui` 与 `src.ui.*` 暴露全部公开名、`run_app`/`MainWindow` 可引用
- [ ] **Step 2:** 运行确认失败（`src.ui` 不存在）
- [ ] **Step 3:** 移动代码建包；`src/gui.py` 改 shim；提取 `_reload_chapter_view()` 并替换重复调用点（`go_next/prev_chapter`、`open_chapter_list`、`_restore_reading_state`、规则切换、书签跳转等）
- [ ] **Step 4:** 全量 pytest + `uv run python -c "import src.gui"` 冒烟 → 全绿
- [ ] **Step 5:** Commit `refactor: split gui.py monolith into src/ui package (no behavior change)`

### Task 3: 全书搜索小写缓存

**Files:**
- Modify: `src/text_search.py`、`src/ui/main_window.py`
- Test: `tests/test_text_search.py`（追加）

**Interfaces:**
- Produces: `build_lowered_cache(chapters: List[Chapter]) -> List[str]`；`find_matches(chapters, query, scope, current_chapter_index, lowered_texts: Optional[List[str]] = None) -> List[TextMatch]`
- MainWindow 在 `load_txt` 成功后、规则切换重解析后重建 `self._lowered_cache`，传给 `_run_search`/`_run_search` 内 book 计数两次调用

- [ ] **Step 1:** 失败测试：`build_lowered_cache` 返回逐章 `str.lower()`；带 `lowered_texts` 的 `find_matches` 与不带的结果完全一致（构造中英混合、跨章命中、空 query 用例）
- [ ] **Step 2:** 确认失败 → 实现 → 通过
- [ ] **Step 3:** GUI 接线（两处重建缓存 + 调用传参）
- [ ] **Step 4:** 全量 pytest → 绿；Commit `perf: reuse precomputed lowercase text for whole-book search`

### Task 4: 书库列表（Ctrl+L）

**Files:**
- Modify: `src/library.py`
- Create/Modify: `src/ui/dialogs.py`（`BookListDialog`）、`src/ui/main_window.py`
- Test: `tests/test_library_store.py`（追加）

**Interfaces:**
- Produces: `LibraryStore.add_book(path, last_opened: Optional[str] = None, ...)`（嗅探标题只读前 64KB，写入 `last_opened` ISO 时间戳）；`build_book_rows(library, progress_store) -> List[Dict]`（键：`path/title/chapter_index/scroll_ratio/exists/last_opened`；按 `last_opened` 降序、缺失文件沉底、同时间戳按 path 稳定排序）
- GUI: `BookListDialog(rows, parent)`；双击/回车返回选中行（缺失行禁用）；MainWindow 新增 `open_book_list()` + `Ctrl+L` + 托盘"打开书籍…"；`open_text_file` 成功路径调用 `add_book`

- [ ] **Step 1:** 失败测试：`last_opened` 写入与刷新；`build_book_rows` 排序（新→旧、缺失沉底、进度取自 ProgressStore）；64KB 嗅探（tmp_path 大文件：写入 >1MB 正文 + 开头一章标题，断言行为与耗时无关，仅断言标题来自开头）
- [ ] **Step 2:** 确认失败 → 实现 → 通过
- [ ] **Step 3:** GUI 接线 + README/快捷键页补 Ctrl+L
- [ ] **Step 4:** 全量 pytest → 绿；Commit `feat: book library dialog (Ctrl+L) with progress display`

### Task 5: 自动滚动（S 开关 / +/- 调速 / 章末跳章）

**Files:**
- Create: `src/auto_scroll.py`
- Modify: `src/settings_store.py`（DEFAULT_SETTINGS 增 `auto_scroll_speed: 40`）、`src/ui/main_window.py`
- Test: `tests/test_auto_scroll.py`（新）

**Interfaces:**
- Produces: `AutoScroller(speed_px_per_s: float = 40.0)`；`speed` 属性 setter 钳制 1.0..500.0；`tick(dt_s: float) -> int`（像素步进含小数累积，返回本次滚动量）；`advance_step` 概念不引入——GUI 直接用返回值
- GUI: QTimer(100ms) → `_auto_scroll_tick()`：可见+非最小化+搜索条关+对话框关才滚；到底→`go_next_chapter()`，最后一章则 `stop()`；`S` 快捷键（编辑控件聚焦守卫，模式同旧 T 绑定）；`+`/`-`（含 `=`）调速度 ±10 并经 `settings_controller` 持久化

- [ ] **Step 1:** 失败测试：默认速度 40；tick(0.5)@40px/s=20；小数累积（两次 tick(0.05) 各 2px）；speed 钳制（0→1，999→500）；负 dt 返回 0
- [ ] **Step 2:** 确认失败 → 实现 → 通过
- [ ] **Step 3:** GUI 接线 + README/快捷键页补 S、+/-
- [ ] **Step 4:** 全量 pytest → 绿；Commit `feat: auto-scroll mode with S toggle and +/- speed control`

### Task 6: 窗口置顶（Ctrl+Y）

**Files:**
- Modify: `src/settings_store.py`（DEFAULT_SETTINGS 增 `window_on_top: False`）、`src/ui/main_window.py`、`src/ui/widgets.py`（TitleBar 加置顶按钮）

**Interfaces:**
- Produces: `MainWindow.toggle_always_on_top()`（保存 geometry → `settings_controller.update_setting("window_on_top", ...)` → `setWindowFlag(Qt.WindowStaysOnTopHint)` + show() → 恢复 geometry）；启动 `_restore_reading_state` 后按设置应用置顶
- GUI: `Ctrl+Y` 快捷键；TitleBar 新增 📎 置顶按钮（与 📌 书签按钮同款样式）

- [ ] **Step 1:** 无独立纯逻辑可测；验证走既有测试不回归 + offscreen 实例化冒烟（tmp_path 隔离 store 路径后 `MainWindow` 可构造、`toggle_always_on_top` 可调用两次恢复原 flag）
- [ ] **Step 2:** 实现 + 接线 + README/快捷键页补 Ctrl+Y
- [ ] **Step 3:** 全量 pytest → 绿；Commit `feat: always-on-top toggle (Ctrl+Y) persisted in settings`

### Task 7: 阅读统计（Ctrl+D）

**Files:**
- Create: `src/stats.py`
- Create: `src/ui/dialogs.py` 增 `StatsDialog`；Modify: `src/ui/main_window.py`
- Test: `tests/test_stats_store.py`（新）

**Interfaces:**
- Produces: `StatsStore(path: Optional[Path] = None)`（默认 app_dir/stats.json）；`record_seconds(book_path: Optional[Path], seconds: float)`（负值拒绝；按本地日期入 `days`，按书入 `books.{path}.{seconds,last_read}`，原子写）；`summary(today: Optional[str] = None) -> Dict`（键 `today_seconds/week_seconds/total_seconds/books`；books 为 `[{path, seconds}]` 按时长降序）
- GUI: `_stats_timer`(1000ms) 累计内存秒（可见+非最小化+鼠标在 frameGeometry 内），每 30s `record_seconds` 落盘，`closeEvent` 兜底；`StatsDialog(store, library, parent)` QTextBrowser 表格：今天/本周/总计分钟 + Top 书目（书名取 library 标题，无登记显示文件名）；`Ctrl+D` 打开

- [ ] **Step 1:** 失败测试：累计两本书两日；负秒数 ValueError；`summary` 今天/本周/总计数值正确（注入固定 `today`）；坏 JSON 容忍；原子写生成 .tmp 后替换
- [ ] **Step 2:** 确认失败 → 实现 → 通过
- [ ] **Step 3:** GUI 接线 + README/快捷键页补 Ctrl+D
- [ ] **Step 4:** 全量 pytest → 绿；Commit `feat: reading time statistics with daily/book breakdown (Ctrl+D)`

### Task 8: Rust spike（assassin-core crate）

**Files:**
- Create: `rust/assassin-core/{Cargo.toml,src/lib.rs,src/parser.rs,src/search.rs}`、`rust/assassin-core/tests/port_cases.rs`、`scripts/bench_python_core.py`、`docs/plans/2026-12-13-rust-core-port-evaluation.md`
- 前置：rustup 用户级安装（`curl https://sh.rustup.rs -sSf | sh -s -- -y --profile minimal`；失败则本任务降级为仅评估文档并如实记录）

**Interfaces:**
- Produces: `assassin_core::{Chapter, split_into_chapters(text:&str, pattern:&str) -> Vec<Chapter>, find_matches(chapters:&[Chapter], query:&str, scope:Scope, current:usize) -> Vec<(usize, usize)>}`（语义对齐 Python 版：捕获组 1 作标题、Intro 前言、无命中 10k 分块、大小写不敏感子串）
- 评估文档含：egui/iced/slint/Tauri vs PySide6 取舍表、基准数字（Python vs Rust，3 次取中位）、PyO3 接线路线图（明确本次不接线的原因：Windows exe 无法本机交叉构建）

- [ ] **Step 1:** rustup 安装 + `cargo --version` 验证
- [ ] **Step 2:** 移植 `test_parser.py`/`test_text_search.py` 既有用例为 Rust 测试（含 CRLF/全角空格/CJK），`cargo test` 全绿
- [ ] **Step 3:** 基准脚本跑 TXT/ 最大书（若 TXT/ 为空用生成的 5MB 合成文本），记录中位耗时进评估文档
- [ ] **Step 4:** `.gitignore` 已含 `rust/target/`；Commit `feat: rust assassin-core spike with parser/search port and benchmarks`

### Task 9: 文档收尾与最终门禁

**Files:**
- Modify: `README.md`（新快捷键表行 + 功能简介）、`docs/product-change-log.md`（顶部追加 2026-12-13 批次）、`TODO.md`（勾选已完成项）

- [ ] **Step 1:** README 快捷键补 Ctrl+L / S / +/- / Ctrl+Y / Ctrl+D；功能段落补书库与统计
- [ ] **Step 2:** 变更日志按既有格式逐条追加（用户可读、行为优先）
- [ ] **Step 3:** 最终门禁：全量 pytest 绿 + `uv run ruff check $(git ls-files '*.py')` 0 errors + offscreen GUI 冒烟（Task 6 的隔离实例化路径）
- [ ] **Step 4:** 晨报（分支名、提交列表、新功能清单、QA 清单、Rust 结论）
