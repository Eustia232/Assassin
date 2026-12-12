# 搜索/预设/书签/每书进度 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为浮窗阅读器实现 Ctrl+F 搜索、设置预设、书签、每书进度四项功能。

**Architecture:** 纯逻辑层（搜索、预设、进度/书签存储）与 Qt 层分离，逻辑层全单测；GUI 全部接进 `src/gui.py` 的 MainWindow/对话框，沿用现有 store 模式（JSON 原子写）。书签与每书进度复用扩展后的 `ProgressStore`（`progress.json`），样式预设新建 `presets.json`。

**Tech Stack:** Python 3.12 + PySide6 + pydantic v2 + pytest（无新增依赖）。

**Spec:** `docs/plans/2026-12-12-search-presets-bookmarks-progress-design.md`

## Global Constraints

- 类型注解用 `typing` 模块（`List/Optional/Dict/Tuple/Any`），禁止 3.9+ 原生泛型（`list[str]`）与 `|` 联合（AGENTS.md 强制）。
- 测试：`uv run pytest`；lint：`uv run ruff check .`。每个任务完成前两者必须全绿。
- 不手动编辑 `pyproject.toml` / `uv.lock`；本次零新依赖。
- JSON 存储统一：原子写（tmp → `Path.replace`）、损坏/缺字段容错、`ensure_ascii=False, indent=2`。
- 分支 `dev`，Conventional Commits（`feat:`/`fix:`/`docs:`）。
- 搜索默认范围 = 当前章节；范围常量 `SCOPE_CHAPTER = "chapter"`、`SCOPE_BOOK = "book"`。
- 预设 8 字段固定：`position, size, font_family, font_size, text_color, line_height, bg_color, window_opacity`；不含热键/章节规则/自动隐藏。
- 新增对话框/控件文案用中文；存量英文文案不改。
- Qt 层不写 Qt 单测（仓库现状）；Qt 文件改动用「全量 pytest + ruff + import 冒烟」验证。

## Review Focus

- 书正文含 HTML 特殊字符（`<`、`&`、`<b>` 字面文本）→ 必须原样显示，不得被当标签吞掉。钉住：Task 3 `test_escapes_html_specials`。
- 大小写混排 ASCII（"Hello" 搜 "hello"）与中文子串查询 → 都必须命中。钉住：Task 2 `test_case_insensitive` / `test_chinese_substring`。
- `presets.json` / `progress.json` 损坏或缺字段 → 启动不崩、回退默认值。钉住：Task 1 `test_load_corrupt_file_tolerated`、Task 5 `test_corrupt_file_tolerated`。
- 预设几何在别的分辨率下落在屏幕外 → 应用时钳制回可用屏幕区域。钉住：Task 5 `test_clamp_to_screen`。
- 书签目标章节越界（章节规则切换后）→ 跳转钳制到合法章节不崩。钉住：Task 8 复用 `tests/test_chapter_navigation.py::test_set_chapter_index_out_of_range`（既有）+ Task 8 GUI 钳制。

---

### Task 1: ProgressStore 扩展（scroll_ratio 进度 + 富书签）

**Files:**
- Modify: `src/progress.py`（全文重写类方法，保留 `_load/_atomic_write` 骨架）
- Test: `tests/test_progress_store.py`（重写）

**Interfaces:**
- Consumes: 无（独立数据层）。
- Produces（后续 Task 8 依赖，签名必须一致）:
  - `save_progress(book_path: Path, chapter_index: int, scroll_ratio: float) -> None`（键 = `str(Path(book_path).resolve())`）
  - `add_bookmark(book_path: Path, name: str, chapter_index: int, chapter_title: str, scroll_ratio: float) -> str`（返回 uuid4 hex id）
  - `remove_bookmark(book_path: Path, bookmark_id: str) -> bool`
  - `get_bookmarks(book_path: Path) -> List[Dict[str, Any]]`
  - `list_all_bookmarks() -> List[Tuple[str, Dict[str, Any]]]`（跨书：`(resolved_path_str, bookmark_dict)`）
  - `get_progress(book_path: Path) -> Dict[str, Any]`（返回该书记录，可能含 `chapter_index`/`scroll_ratio`/`bookmarks`）

- [ ] **Step 1: 重写 `tests/test_progress_store.py` 为失败测试**

覆盖以下用例（断言写死期望值）：
- `test_save_and_load_ratio`：`save_progress(p, 1, 0.5)` 后重新实例化，`get_progress(p)` 返回 `chapter_index == 1`、`scroll_ratio == 0.5`，且记录中无 `char_offset` 键。
- `test_add_bookmark_roundtrip`：`add_bookmark(p, "mark1", 2, "第二章", 0.3)` → `get_bookmarks(p)` 恰含一条，字段 `id`（非空 str）、`name == "mark1"`、`chapter_index == 2`、`chapter_title == "第二章"`、`scroll_ratio == 0.3`、`created_at` 非空。
- `test_remove_bookmark`：先 add 取回 id，`remove_bookmark` 返回 `True`，再 remove 返回 `False`，`get_bookmarks` 为空。
- `test_list_all_bookmarks_across_books`：两本书各加一条 → `list_all_bookmarks()` 长度 2，含两个不同路径键。
- `test_load_corrupt_file_tolerated`：写入 `"{ bad json"` 后构造实例不抛异常、`get_progress` 返回 `{}`，save 后可正常读写。
- `test_add_bookmark_to_unseen_book_creates_entry`：从未 save_progress 的书直接 add_bookmark 不抛异常。

- [ ] **Step 2: 运行确认失败**

Run: `uv run pytest tests/test_progress_store.py -v`
Expected: FAIL（`save_progress()` 缺参数 / 断言 `char_offset` 不存在）

- [ ] **Step 3: 实现 `src/progress.py` 改造**

保持 `_load`/`_atomic_write` 原样；`save_progress` 写 `chapter_index`+`scroll_ratio`（`scroll_ratio` 先 `max(0.0, min(1.0, float(scroll_ratio)))` 钳制）；书签记录字段 = `{id, name, chapter_index, chapter_title, scroll_ratio, created_at}`（`id = uuid.uuid4().hex`，`created_at = datetime.now().isoformat(timespec="seconds")`）；`remove_bookmark` 按 `id` 过滤删除，命中返回 True。

- [ ] **Step 4: 运行测试通过**

Run: `uv run pytest tests/test_progress_store.py -v` → 全 PASS。

- [ ] **Step 5: Commit**

```bash
git add src/progress.py tests/test_progress_store.py
git commit -m "feat: extend ProgressStore with scroll-ratio progress and rich bookmarks"
```

### Task 2: 文本搜索引擎 `src/text_search.py`

**Files:**
- Create: `src/text_search.py`
- Test: `tests/test_text_search.py`

**Interfaces:**
- Consumes: `src.models.Chapter`（`.title: str`、`.text: str`）。
- Produces:
  - `class TextMatch(NamedTuple)`：字段 `chapter_index: int`、`char_offset: int`
  - `find_matches(chapters: List[Chapter], query: str, scope: str, current_chapter_index: int) -> List[TextMatch]`
  - 常量 `SCOPE_CHAPTER = "chapter"`、`SCOPE_BOOK = "book"`

- [ ] **Step 1: 写失败测试 `tests/test_text_search.py`**

- `test_case_insensitive_ascii`：chapters=[Chapter(title="t", text="hello World hello")]，query `"HELLO"`，scope book → 2 个匹配，`char_offset == [0, 12]`。
- `test_chinese_substring`：text=`"第一章\n内容是测试"`，query `"内容"` → 命中且 `char_offset` 指向原始文本偏移。
- `test_empty_query_returns_empty`：query `""` → `[]`。
- `test_no_match_returns_empty`。
- `test_chapter_scope_only_current`：3 章都有 query，scope=chapter、current=1 → 只含 `chapter_index == 1` 的匹配。
- `test_book_scope_ordered_across_chapters`：多章命中 → 按 (chapter_index, char_offset) 升序。

- [ ] **Step 2: 运行确认失败**

Run: `uv run pytest tests/test_text_search.py -v` → FAIL (ModuleNotFoundError)

- [ ] **Step 3: 实现 `find_matches`**

大小写不敏感用 `text.lower().find(query.lower(), pos)` 循环，步进 `pos = start + len(query)`（不重叠匹配）；scope=chapter 时只搜 `chapters[current_chapter_index]`。

- [ ] **Step 4: 运行通过**

Run: `uv run pytest tests/test_text_search.py -v` → PASS

- [ ] **Step 5: Commit**

```bash
git add src/text_search.py tests/test_text_search.py
git commit -m "feat: add in-memory text search engine"
```

### Task 3: 章节渲染（HTML 转义 + 高亮锚点）

**Files:**
- Modify: `src/reader.py`
- Test: `tests/test_render_chapter.py`（新建）

**Interfaces:**
- Consumes: `Chapter`（models）。
- Produces（Task 7 搜索条依赖）:
  - `HL_COLOR_NORMAL = "#fff3b0"`、`HL_COLOR_ACTIVE = "#ff9800"`（模块级常量）
  - `escape_html(text: str) -> str`（转义 `&`→`&amp;`、`<`→`&lt;`、`>`→`&gt;`，顺序先 `&`）
  - `render_chapter_html(chapter: Chapter, highlights: Optional[List[Tuple[int, int]]] = None, active: int = -1) -> str`，`highlights` 为 `(start, end)` 半开区间列表，按起点升序且互不重叠；第 i 个高亮渲染为 `<a name="hl_{i}"></a><span style="background-color: {色}">…</span>`，`i == active` 用 ACTIVE 色
  - `ReaderCore.get_current_chapter_html()` 行为等价旧版但经转义，委托 `render_chapter_html(chap, None)`

- [ ] **Step 1: 写失败测试 `tests/test_render_chapter.py`**

- `test_plain_render_unchanged_shape`：无高亮 → 以 `<h2>` 开头，`\n` 已变 `<br/>`。
- `test_escapes_html_specials`：text=`"a<b & c>d"` → 输出不含 `a<b`，含 `&lt;b`；`<h2>`/`<div>` 标签仍在。
- `test_highlight_span_and_anchor`：text=`"abc def"`，highlights=[(4,7)] → 含 `name="hl_0"`、`background-color: #fff3b0`、`>def<`。
- `test_active_highlight_color`：active=0 → 含 `#ff9800`。
- `test_multiple_highlights_multiple_anchors`：highlights=[(0,1),(2,3)] → 同时含 `hl_0` 与 `hl_1`。
- `test_get_current_chapter_html_escaped`：Chapter(text=`"<x>&y"`) 经 `ReaderCore.get_current_chapter_html()` → 含 `&lt;x`，不含裸 `<x`。

- [ ] **Step 2: 运行确认失败**

Run: `uv run pytest tests/test_render_chapter.py -v` → FAIL（函数不存在）

- [ ] **Step 3: 实现**

`escape_html` 用三步 `str.replace`（`&` 必须最先替换）；`render_chapter_html` 按 highlights 切片拼接：段间 `escape_html(seg).replace("\n", "<br/>")`；`get_current_chapter_html()` 一行委托。

- [ ] **Step 4: 运行通过**

Run: `uv run pytest tests/test_render_chapter.py tests/test_integration_load_and_render.py -v` → PASS

- [ ] **Step 5: Commit**

```bash
git add src/reader.py tests/test_render_chapter.py
git commit -m "feat: escape chapter html and support search highlight rendering"
```

### Task 4: line_height 设置管道

**Files:**
- Modify: `src/models.py`（StyleSettings 加字段）、`src/settings_store.py`（DEFAULT_SETTINGS）
- Test: `tests/test_settings_store.py`（追加）、`tests/test_settings_controller.py`（追加）

**Interfaces:**
- Produces: `DEFAULT_SETTINGS["line_height"] == 1.3`；`StyleSettings.line_height: float = 1.3`（Task 6 设置对话框读写此键；`build_css` 已消费，无需改）。

- [ ] **Step 1: 追加失败测试**

- `tests/test_settings_store.py` 加 `test_default_settings_contain_line_height`：`DEFAULT_SETTINGS["line_height"] == 1.3`。
- `tests/test_settings_controller.py` 加 `test_update_line_height_applies_and_persists`：controller `update_setting("line_height", 1.8)` 后 `get_settings()["line_height"] == 1.8`（无 model 字段时 update_setting 会被 ValidationError 静默吞掉——此测试防回归）。

- [ ] **Step 2: 运行确认失败**

Run: `uv run pytest tests/test_settings_store.py tests/test_settings_controller.py -v` → FAIL（KeyError / ValidationError 吞掉）

- [ ] **Step 3: 实现**

`models.py` StyleSettings 加 `line_height: float = 1.3`；`settings_store.py` DEFAULT_SETTINGS 加 `"line_height": 1.3`。

- [ ] **Step 4: 运行通过 + Commit**

Run: `uv run pytest tests/ -q` → 全 PASS；`uv run ruff check src/ tests/`

```bash
git add src/models.py src/settings_store.py tests/test_settings_store.py tests/test_settings_controller.py
git commit -m "feat: expose line_height setting through model and defaults"
```

### Task 5: 预设存储 `src/presets.py`

**Files:**
- Create: `src/presets.py`
- Test: `tests/test_presets.py`

**Interfaces:**
- Consumes: `style.validate_color`（src/style.py，已有）。
- Produces（Task 6 依赖）:
  - `class PresetStore`：`__init__(self, path: Optional[Path] = None)`（默认 `get_app_dir() / "presets.json"`）；`list_presets() -> List[str]`；`get_preset(name: str) -> Optional[Dict[str, Any]]`；`save_preset(name: str, data: Dict[str, Any]) -> None`（重名覆盖）；`delete_preset(name: str) -> bool`
  - 存储结构：`{"presets": {name: {...}}}`，预设字段 = `{"position": [x, y], "size": [w, h], "font_family": str, "font_size": int, "text_color": str, "line_height": float, "bg_color": str, "window_opacity": float}`
  - `clamp_to_screen(x: int, y: int, width: int, height: int, screen: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]`（screen 为可用区域 (left, top, w, h)；保证窗口完整落在屏幕内，窗口大于屏幕时贴左/上）

- [ ] **Step 1: 写失败测试 `tests/test_presets.py`**

- `test_save_and_get_roundtrip`：save 后 get 返回等值 dict，list_presets 含名字。
- `test_save_overwrites_same_name`：同名保存两次 → 只剩一份、值为后者。
- `test_delete_preset`：delete 返回 True，再删返回 False，list 为空。
- `test_corrupt_file_tolerated`：文件写 `"{ bad"` → 实例化不抛、list 为空，save 后可用。
- `test_invalid_color_sanitized`：data 带 `text_color="javascript:x"` → get_preset 中变成 `"#111111"`；`bg_color` 非法 → `"#FFFFFF"`。
- `test_numeric_clamps`：`font_size=999` → 200；`line_height=9.9` → 3.0；`window_opacity=-5` → 0.1。
- `test_clamp_to_screen`：窗口 (5000, 5000, 300, 200)，屏幕 (0, 0, 1920, 1080) → x/y 钳进屏幕（x ≤ 1920-300，y ≤ 1080-100）；窗口宽于屏幕 → x=0 且宽度保留。

- [ ] **Step 2: 运行确认失败** → `ModuleNotFoundError: src.presets`

- [ ] **Step 3: 实现 `src/presets.py`**

骨架复制 `src/library.py` 的存储模式（`_load` 容错、`_atomic_write` tmp→replace）。保存时：颜色走 `style.validate_color`，非法回默认；数值钳制 `font_size 6..200`、`line_height 1.0..3.0`、`window_opacity 0.1..100.0`、`size` 下限 (200, 100)；`position`/`size` 强制 int 列表。屏幕钳制只在 `clamp_to_screen` 做（apply 时调，save 不做）。

- [ ] **Step 4: 运行通过 + Commit**

Run: `uv run pytest tests/test_presets.py -v` → PASS

```bash
git add src/presets.py tests/test_presets.py
git commit -m "feat: add named style preset store with validation"
```

### Task 6: 设置对话框——预设区 + 行距/背景色控件 + Cancel 快照回滚

**Files:**
- Modify: `src/gui.py`（`SettingsDialog.__init__` 及其 handler、`MainWindow.__init__`、新增 `MainWindow.apply_geometry` / `MainWindow.set_bg_color`）

**Interfaces:**
- Consumes: Task 5 `PresetStore`/`clamp_to_screen`/`PRESET_STYLE_KEYS`；`SettingsController.update_setting(key, value, persist: bool)`（已有）。
- Produces:
  - `MainWindow.apply_geometry(x: int, y: int, w: int, h: int) -> None`（内部用 Task 5 的 `clamp_to_screen`，screen 取 `self.screen().availableGeometry()`）
  - `MainWindow.set_bg_color(color: str) -> None`（`QColor(color)` 后调 `self._frame.set_bg_color`）
  - `SettingsDialog.__init__(settings_controller, preset_store, parent=None)`（preset_store 必传；`_preset_store` 属性）
  - 对话框打开时属性 `_snapshot: Dict[str, Any]`（含样式键、`window_opacity`、几何 x/y/w/h）

- [ ] **Step 1: SettingsDialog 改造**

- 打开时快照：`_snapshot = dict(self._current_settings)` + `parent.geometry()` x/y/w/h 存成员。
- 新控件：行距 `QDoubleSpinBox`（范围 1.0–3.0，decimals=2，步长 0.05，初值 `_current_settings.get("line_height", 1.3)`）→ `_on_line_height_changed` 调 `update_setting("line_height", v, persist=False)`；背景色按钮（同文字色按钮模式）→ `update_setting("bg_color", color, persist=False)` + `main_window.set_bg_color(color)` 实时预览。
- Presets 区（form 下方独立 group）：`QComboBox`（`preset_store.list_presets()`）+「应用」「另存为…」「删除」三个 `QPushButton`：
  - 应用：`preset = preset_store.get_preset(name)`；样式键逐个 `update_setting(k, v, persist=False)`；缺键跳过（合并语义：预设缺的字段保持当前值）；几何 → `main_window.apply_geometry(*clamp_to_screen(...))`，屏幕参数用 `self.screen().availableGeometry()`。
  - 另存为：`QInputDialog.getText(self, "另存为预设", "预设名称:", text=f"预设 {n}")`；样式取 `self._current_settings` 的 6 个样式键 + `parent.geometry()` 的 x/y/w/h；`preset_store.save_preset(name, data)`；刷新下拉框并选中。
  - 删除：`preset_store.delete_preset(当前选中名)` + 刷新下拉框。
- `accept()`：现有持久化循环不变（已在 controller 里，含 line_height/bg_color）。
- `reject()`：恢复快照——样式键逐个 `update_setting(k, 快照值, persist=True)`（覆盖内存+磁盘，修掉"取消值被下次 OK 持久化"的存量缺陷）；`main_window.set_window_opacity(快照 opacity)`；`main_window.apply_geometry(快照几何)`。

- [ ] **Step 2: MainWindow 接线**

- `__init__`：`self.preset_store = PresetStore()`；`open_settings` 里构造 `SettingsDialog(self.settings_controller, self.preset_store, self)`。
- `set_bg_color(color: str)` 与 `apply_geometry(x, y, w, h)`（内部 `clamp_to_screen`，screen 用 `QGuiApplication.primaryScreen().availableGeometry()` 转 tuple）。
- `TransparentFrame` 创建后：`self._frame.set_bg_color(QColor(self.settings_store.get().get("bg_color", "#FFFFFF")))`。

- [ ] **Step 3: 验证**

Run: `uv run pytest -q` → 全 PASS；`uv run ruff check .` → 0 error；`uv run python -c "import src.gui"` → 无异常。

- [ ] **Step 4: Commit**

```bash
git add src/gui.py
git commit -m "feat: preset management, line height and bg color in settings dialog"
```

### Task 7: Ctrl+F 搜索条

**Files:**
- Modify: `src/gui.py`

**Interfaces:**
- Consumes: Task 2 `find_matches/TextMatch/SCOPE_CHAPTER/SCOPE_BOOK`；Task 3 `render_chapter_html`；`ReaderCore.set_chapter_index/get_current_chapter_index/get_chapter_count`。
- Produces: `SearchBar`（内嵌 QWidget，含 `_query_edit: QLineEdit`、`_scope_combo: QComboBox`、`_count_label: QLabel`、`_prev_btn`/`_next_btn`/`_close_btn`）；MainWindow 成员 `_matches: List[TextMatch]`、`_match_pos: int`、`_search_bar_active: bool`；方法 `_open_search() -> None`、`_run_search() -> None`、`_go_match(delta: int) -> None`、`_close_search() -> None`。

- [ ] **Step 1: 实现 SearchBar 与 MainWindow 接线**

- 快捷键：`Ctrl+F` → `_open_search`（显示搜索条、聚焦全选）；`F3`/`Shift+F3` → `_go_match(+1/-1)`（搜索条隐藏时忽略）；搜索条内 `Shift+Return`（QShortcut）→ `_go_match(-1)`。
- `_run_search()`：`find_matches(self.reader_core.chapters, query, scope, current_index)`；空 query/无章节 → 清空计数 `0/0`；结果存 `_matches`、`_match_pos = 0`。
- 触发：`query_edit.returnPressed` → 若文本变化则重搜，然后 `_go_match(0)`；scope combo `currentIndexChanged` → 重搜；`_prev_btn`/`_next_btn` → ±1。
- `_go_match(delta)`：`_match_pos = (_match_pos + delta) % len(_matches)`（空列表直接 return）；目标 match：`set_chapter_index`（必要时）→ `set_content(render_chapter_html(chap, ranges, active))` → `scrollToAnchor(f"hl_{chapter 内序号}")` → 更新计数 label。ranges = 该章内所有匹配的 (start, start+len(query))，active = 当前条在该章内的序号。
- Esc（`QShortcut(QKeySequence(Qt.Key_Escape), search_bar)`）：隐藏搜索条、重渲染无高亮内容、恢复滚动到关闭前位置（关闭前记录 scrollbar value）。
- `_check_mouse_position` 增加 `self._search_bar_active` 守卫（与 `_dialog_open` 并列）；搜索条开关时同步该标志。
- 换章（前后章/目录跳转）时若搜索条开着：保持开但重搜当前 query（书 scope 下 match 列表按当前章重算起点）。

- [ ] **Step 2: 验证**

Run: `uv run pytest -q` 全 PASS；`uv run ruff check .` 0 error；`uv run python -c "import src.gui"` 无异常。

- [ ] **Step 3: 手工 QA 清单（写入 commit message 的 body）**

书内含 `<` 字符的段落搜索不高亮崩坏；中文词跨行（匹配在 `<br/>` 换行处）能滚动到位；全书模式跨章跳转计数正确；Esc 后高亮清除且滚动位置不动。

- [ ] **Step 4: Commit**

```bash
git add src/gui.py
git commit -m "feat: add ctrl+f in-book search bar with scope toggle and highlight navigation"
```

### Task 8: 书签 GUI + 每书进度接线

**Files:**
- Modify: `src/gui.py`

**Interfaces:**
- Consumes: Task 1 `ProgressStore` 全部方法；Task 6 `apply_geometry` 不涉及。`ReaderCore.set_chapter_index/get_current_chapter_index`（已有，`tests/test_chapter_navigation.py` 已钉边界）。
- Produces: `AddBookmarkDialog(QDialog)`（`get_name() -> str`）；`BookmarkListDialog(QDialog)`（构造参数 `bookmarks: List[Tuple[str, Dict[str, Any]]]`，`get_selected() -> Optional[Tuple[str, Dict[str, Any]]]`）；MainWindow `MainWindow.jump_to_bookmark(book_path: Path, chapter_index: int, scroll_ratio: float) -> None`；`open_text_file(path: Path, jump: Optional[Tuple[int, float]] = None) -> None`（新参数，默认 None）。

- [ ] **Step 1: 实现**

- `MainWindow.__init__`：`self.progress_store = ProgressStore()`；`open_text_file` 签名加 `jump: Optional[Tuple[int, float]] = None`：
  - 进入时若 `self._current_file` 存在且 ≠ path → `self.progress_store.save_progress(self._current_file, 当前章, 当前 ratio)`（ratio = `scrollbar.value()/max`，max=0 时 0.0）。
  - 加载渲染后：`jump` 非 None → 用它；否则 `progress_store.get_progress(path)` 有 `chapter_index` → set_chapter_index（钳制）+ ratio 滚动（QTimer.singleShot(100)，复用现有 `_set_scroll_position` 模式，改造成 `_set_scroll_ratio(ratio)`）。
- `_save_reading_state`：追加 `self.progress_store.save_progress(...)`（当前书；无书跳过）。
- `open_rule_selector` 规则变更分支：追加 `self.progress_store.save_progress(self._current_file, 0, 0.0)`（进度归零；书签保留，跳转钳制兜底）。
- `AddBookmarkDialog`：QLineEdit（默认当前章节标题）+ OK/Cancel；`get_name()`。
- `BookmarkListDialog`：QListWidget；每条 `f"{name} — {书名(stem)} · {章节标题} · {round(ratio*100)}%"`；`book_path` 文件不存在 → `item.setFlags(enabled & ~ItemIsEnabled)` + tooltip "文件不存在"；「删除」按钮删选中条（按 id）；双击/回车 accept。
- `Ctrl+B` → 无书提示，否则 AddBookmarkDialog → `add_bookmark(book_path, name, 当前章, 章节标题, 当前 ratio)`。
- `Ctrl+Shift+B` 与 TitleBar 📌 按钮（`TitleBar` 加 `bookmark_btn`，样式复制 min_btn）→ BookmarkListDialog → `jump_to_bookmark`：目标书 ≠ 当前 → `jump` 路径调 `open_text_file(path, jump=(chapter_index, scroll_ratio))`；同书 → 直接章内跳。

- [ ] **Step 2: 验证**

Run: `uv run pytest -q` 全 PASS（含 Task 1 新测试）；`uv run ruff check .`；`uv run python -c "import src.gui"`。

- [ ] **Step 3: 手工 QA 清单（commit body）**

打书签→换书→列表跳回；书文件改名后列表置灰；规则切换后旧书签跳转不崩（钳制）。

- [ ] **Step 4: Commit**

```bash
git add src/gui.py
git commit -m "feat: bookmarks with cross-book jump and per-book reading progress"
```

### Task 9: 文档、变更日志与门禁

**Files:**
- Modify: `README.md`（快捷键表）、`docs/product-change-log.md`（顶部追加当日条目）

- [ ] **Step 1: README 快捷键表追加**：`Ctrl+F` 搜索（默认当前章节，可切全书）、`F3 / Shift+F3` 上/下一条、`Ctrl+B` 添加书签、`Ctrl+Shift+B` 书签列表。
- [ ] **Step 2: `docs/product-change-log.md` 顶部追加当日一行摘要**（四功能 + ProgressStore schema 变更 + 设置对话框 Cancel 语义修复）。
- [ ] **Step 3: 门禁**

Run: `uv run pytest -q`（全绿）+ `uv run ruff check .`（0 error）

- [ ] **Step 4: Commit**

```bash
git add README.md docs/product-change-log.md
git commit -m "docs: document search, presets, bookmarks and per-book progress"
```
