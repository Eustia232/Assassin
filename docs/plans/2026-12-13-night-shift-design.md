# 设计：GUI 拆分重构 + 书库/自动滚动/置顶/阅读统计 + Rust core spike（夜班批次）

日期：2026-12-13
状态：用户已授权自主决策（"我准备去睡觉，你要自己确定需求，技术方案，实现，测试等等"），按 brainstorming 例外条款免逐项审批；本设计文档作为早晨汇报的决策记录。

## 意图（为什么做）

上一批次（2026-12-12）落地了搜索/预设/书签/每书进度后，代码库出现三类债务与机会：

1. **`src/gui.py` 1671 行巨石**：占全部源码 60%，把 5 个对话框 + 3 个自绘控件 + MainWindow 编排塞在一个文件里，继续加功能只会更糟。
2. **全书搜索每键重扫**：`find_matches` 在 SCOPE_BOOK 下每次调用都对全部章节 `str.lower()`，输入即搜（150ms 防抖）模式下对几 MB 的书是每键一次 O(全书) 的重复分配。
3. **闲置资产与阅读器刚需**：`LibraryStore` 建了从未接线（上轮设计明确推迟）；浮窗阅读器缺"自动滚动"（挂机追更）、"窗口置顶"（浮窗场景核心诉求）、"阅读统计"（坚持读书记录）。

关于换框架/换语言：**PySide6 保留**。本应用的三个核心依赖——无边框+半透明浮窗、富文本渲染（HTML/CSS）、全局热键——恰好是 Qt 的强项，任何 Rust GUI（egui/iced/slint）或 Tauri 迁移都要重做全部 UI 且失去 PyInstaller 单文件发布链路。Rust 以 **core 提取 spike** 的方式落地：把解析+搜索移植成独立 crate 并与 Python 实现做基准对比，为将来"性能关键路径下沉 Rust"铺路，不动工作系统。

## 目标 / 非目标

**目标**
- 拆分 `gui.py` 为 `src/ui/` 包（widgets / dialogs / main_window），`src/gui.py` 变兼容导出 shim，对外 API 不变。
- 全书搜索引入预计算小写缓存，功能结果不变。
- 新功能四个：书库列表（Ctrl+L）、自动滚动（S 开关 / +/- 调速）、窗口置顶（Ctrl+Y）、阅读统计（Ctrl+D）。
- `rust/assassin-core` crate：章节解析 + 子串搜索的 Rust 移植，Rust 单测 + 与 Python 的基准对比，附评估文档。
- 全程 TDD（纯逻辑层）；pytest 与 ruff（tracked 口径）全绿；Conventional Commits；变更日志更新。

**非目标 / 反目标**
- 不换 GUI 框架、不做 PyO3 接线（Windows exe 从本机无法交叉构建，不能给 CI 和打包链加负担；spike 只独立存在）。
- 不做跨书全文搜索（`search_index.py` 继续闲置；中文分词方案未定）。
- 不给设置对话框加自动滚动速度行（+/- 实时调速 + settings.json 持久化已够用，对话框越少越稳）。
- 不做阅读时长的"暂停检测"细分（最小诚实口径：窗口可见 + 非最小化 + 鼠标在窗内 才计时）。
- 不动 `uv.lock` 工作区改动（用户本地 pip 镜像切换产生的 URL 重排，不属于代码变更，不提交）。

## 方案取舍（已定）

- **拆分粒度**：按"控件 / 对话框 / 主窗口"三文件，而不是按功能域（搜索/书签各一文件）。理由：dialogs 之间共享 QDialog 模式，功能域拆分会让 MainWindow 的编排仍跨文件散落；三文件边界清晰、`src/gui.py` shim 一次导出即可兼容。
- **搜索缓存**：`MainWindow` 在 `load_txt`/换规则后重建一次 `[chapter.text.lower()]` 缓存，`find_matches` 增加可选 `lowered_texts` 参数；不改默认签名（现有测试零改动）。缓存生命期 = 一本书 + 一套章节规则。
- **书库**：在 `LibraryStore` 上扩展（`last_opened` 字段），不新建存储文件。每行显示 标题/进度%/章号，双击打开；文件缺失的行灰化。`add_book` 的标题嗅探从"整本解析"改为"读前 64KB 解析"（大文件导入不再全量读两遍）。
- **自动滚动方向**：章末自动跳下一章（挂机阅读的期望行为），最后一章末尾停止；不做往上滚（Shift+S 之类留给将来）。
- **置顶实现**：`setWindowFlag(Qt.WindowStaysOnTopHint)` 切换，切换前后保存/恢复 geometry（Qt 重新创建原生窗口会丢几何）；偏好存 `settings.json` 的 `window_on_top`，启动时恢复。
- **统计口径**：1s 节拍器，可见 + 非最小化 + 鼠标在窗口 frameGeometry 内才累计；内存累计、30s 落盘一次、closeEvent 兜底落盘；`stats.json` 与其他 store 同模式（原子写 + 坏文件容忍）。
- **快捷键分配**（已核对不冲突）：Ctrl+L 书库、S 自动滚动开关（编辑框聚焦时不触发，沿用旧 T 绑定的守卫模式）、`+`/`-` 调速、Ctrl+Y 置顶、Ctrl+D 统计。

## 详细设计

### 1. 拆分（无行为变化）

- `src/ui/widgets.py`：`QtReaderView`、`TransparentFrame`、`TitleBar`、`SearchBar`。
- `src/ui/dialogs.py`：`ChapterListDialog`、`RuleListDialog`、`SettingsDialog`、`AddBookmarkDialog`、`BookmarkListDialog`（+ 新增 `BookListDialog`、`StatsDialog`）。
- `src/ui/main_window.py`：`MainWindow`、`run_app`。
- `src/gui.py`：`from .ui.main_window import MainWindow, run_app`（+ 兼容再导出）。
- 顺手消除 7 处重复的"渲染当前章 + apply_style + 刷新标题"四连，提取 `_reload_chapter_view()`。

### 2. 搜索缓存

`find_matches(chapters, query, scope, current, lowered_texts=None)`：传入时跳过逐章 lower。新增纯函数 `build_lowered_cache(chapters)`。MainWindow 在 load_txt / 规则切换成功后重建。

### 3. 书库列表

- `library.py`：`add_book` 增加 `last_opened`（ISO 时间戳，每次打开刷新）；标题嗅探改为读前 64KB；新增纯函数 `build_book_rows(library, progress)` → 按最近打开排序、缺文件行标记 `exists=False`（可脱离 Qt 测试）。
- GUI：`BookListDialog`（列表 + 从书库移除按钮）；`Ctrl+L` 与托盘菜单入口；`open_text_file` 成功后 `add_book` 登记并刷新时间戳。

### 4. 自动滚动

- 纯逻辑 `src/auto_scroll.py`：`AutoScroller(speed_px_per_s, direction)`，`tick(dt_s) -> int`（返回本次应滚动像素，含小数步进累积）；速度钳制 1..500。
- GUI：QTimer(100ms) 驱动；滚动条到底自动 `go_next_chapter()`（最后一章则停）；S 快捷键带编辑控件聚焦守卫；`+`/`-` 调速并持久化 `auto_scroll_speed`；窗口隐藏/搜索条打开/对话框打开时暂停。

### 5. 置顶

`toggle_always_on_top()`：保存 geometry → 翻转 `window_on_top` 设置 → `setWindowFlag` + re-show → 恢复 geometry。启动时读设置应用。

### 6. 阅读统计

- 纯逻辑 `src/stats.py`：`StatsStore(path)`，schema `{"days": {"YYYY-MM-DD": 秒}, "books": {路径: {"seconds": 秒, "last_read": ISO}}}`；`record_seconds(book_path, s)`、`summary(today=None)` 返回 今天/本周/总计 + 书排行（可脱离 Qt 测试）。
- GUI：1s 节拍累计内存值，30s 批量 `record_seconds`；`StatsDialog`（Ctrl+D）用 QTextBrowser 表格展示今天/本周/总计分钟数 + Top 书目（书名优先取 library 登记）。

### 7. Rust spike

- `rustup` 用户级安装（~/.cargo、~/.rustup，minimal profile；失败则降级为纯评估文档）。
- `rust/assassin-core`：`Chapter { title, text }`、`split_into_chapters(text, pattern)`（含捕获组标题、Intro 前言、无命中 10k 分块兜底）、`find_matches(chapters, query, scope, current)`（大小写不敏感）；`regex` crate（case_insensitive + multi_line）。
- 单测移植 `test_parser.py` / `test_text_search.py` 的用例（含 CRLF/全角空格/目录页避让），另加 CJK 大小写用例。
- 基准：对 TXT/ 最大书跑 Rust vs Python（`scripts/bench_python_core.py`）各 3 次取中位，结果写入 `docs/plans/2026-12-13-rust-core-port-evaluation.md`（含 egui/iced/slint/Tauri 取舍与迁移路线图）。
- 已知语义差异记录：Rust `to_lowercase` 与 Python `str.lower` 在极少数 Unicode 点位不同；Rust regex crate 不支持反向引用（现有规则均未用到）。

## 交付顺序（依赖关系）

卫生清理 → 拆分（后续全部功能都在新结构上做）→ 搜索缓存 → 书库 → 自动滚动 → 置顶 → 统计 → Rust spike → 文档/README/变更日志 → 全量门禁。

## 手工 QA 清单（早上留给用户，Windows 上）

- Ctrl+L 双击换书、缺失文件灰化；S/+/− 滚动手感；Ctrl+Y 切换后窗口几何不跳；Ctrl+D 数字随阅读增长；Ctrl+F 全书搜索大书响应明显变快。
