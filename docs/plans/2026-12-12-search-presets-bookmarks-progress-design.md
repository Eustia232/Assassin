# 设计：全书搜索 / 设置预设 / 书签 / 每书进度

日期：2026-12-12
状态：待用户批准

## 意图（为什么做）

Assassin 是一个 Windows 浮窗 .txt 阅读器。用户在多本书之间来回切换，需要：

1. **Ctrl+F 搜索**：在书里找关键字并跳转。
2. **设置预设**：把"位置+大小+字体+颜色+透明度"等窗口/排版形态存成命名预设，一键切换。
3. **书签**：在某个位置打书签（可命名），读了别的书之后点书签直接跳回来。
4. **每书进度**（补充项）：切书后每本书各自的阅读位置都不丢，"接着读"而不是"从头来"。

## 目标 / 非目标

**目标**
- 搜索、书签、预设、每书进度全部落地 GUI + 持久化，逻辑层可脱离 Qt 单元测试。
- 兼容现有 `settings.json` / `reading_state.json` 旧数据（缺字段自动用默认值）。

**非目标 / 反目标**
- 不做书库管理 UI（`library.json` 继续闲置，书签跳书按文件路径直开）。
- 不做 SQLite/FTS5 全书库搜索（现有 `src/search_index.py` 的 unicode61 分词器对中文无效，保留文件但本次不接线；将来做跨书搜索再启用中文分词方案）。
- 预设不含热键、章节规则、自动隐藏（用户明确排除自动隐藏；热键全局唯一、章节规则跟书走，都不该随预设切换）。
- 不追求"搜索结果面板"（浮窗空间小，用计数+上下跳转代替列表）。

## 方案取舍（已定）

- **搜索**：在 `ReaderCore.chapters` 已加载的内存文本上做子串搜索（大小写不敏感），而不是 FTS5 建索引。单本书 ≤ 数 MB，内存遍历毫秒级，且中文子串匹配天然正确。
- **搜索 UI**：窗口底部内嵌搜索条（QLineEdit + 范围切换 + 计数 + 上/下 + 关闭），不做独立结果列表。范围切换：`当前章节`（默认）/ `全书`，全书模式跳转时自动跨章节。
- **书签定位**：存"章节索引 + 章内滚动比例"，不存像素值——改字号后像素会漂，比例稳。接受已知局限：切换章节拆分规则会导致章节数变化，跳转时钳制索引（不做文本锚点校验，列为将来增强）。
- **存储复用（builder 检查后的修正）**：`src/progress.py` 的 `ProgressStore`（`progress.json`，按书绝对路径键控，有测试）已实现每书进度+每书书签的存储层，但从未接入 GUI。本次**直接在它上面建**，不再新建 book_progress/bookmarks.json 两套平行存储：schema 从 `char_offset` 换成 `scroll_ratio`（旧字段无任何调用方与真实数据，无迁移负担）。每书进度与书签共用 `progress.json` 这一个真相源；`reading_state.json` 保持原样。

## 详细设计

### 1. 搜索 `src/text_search.py`（新）+ `src/reader.py`（改）+ `src/gui.py`（改）

纯逻辑层（无 Qt，可测）：

```python
class TextMatch(NamedTuple):
    chapter_index: int
    char_offset: int   # 匹配起点在章节文本中的偏移

def find_matches(chapters: List[Chapter], query: str,
                 scope: str, current_chapter_index: int) -> List[TextMatch]
# scope: "chapter"（仅当前章）| "book"（全部章节，按章节顺序）
# 大小写不敏感（str.lower）；空 query 返回 []
```

渲染：`render_chapter_html(chapter, highlights: Optional[List[Tuple[int, int]]]) -> str`
- 对章节文本做 HTML 转义（`&` `<` `>`）后换 `\n` → `<br/>`（现有 `get_current_chapter_html` 不转义，这是存量缺陷，顺手统一）。
- 命中片段包 `<a name="hl_{i}"></a><span style="background-color: {hl_color}">…</span>`；当前命中用醒目色（如橙红），其余命中用淡黄。
- `ReaderCore.get_current_chapter_html()` 改为委托 `render_chapter_html(chapter, None)`。

GUI（MainWindow）：
- `Ctrl+F` 打开底部搜索条；Esc 关闭并恢复无高亮渲染；回车=搜索/下一条，Shift+回车=上一条，F3/Shift+F3 同义。
- 计数 `n/total`，n=0 显示 `0/0`；搜索条打开时暂停自动隐藏（`_search_bar_active` 标志，与 `_dialog_open` 同模式）。
- 跳转：set_chapter_index（如需换章）→ 渲染带高亮的 HTML → `scrollToAnchor("hl_{当前条}")`。

### 2. 设置预设 `src/presets.py`（新）+ `src/models.py`、`src/gui.py`（改）

存储 `presets.json`，`PresetStore`（与现有 store 同款：原子写 tmp→replace、损坏容错）：

```json
{ "presets": {
    "夜间小窗": {
      "position": [x, y], "size": [w, h],
      "font_family": "…", "font_size": 18, "text_color": "#…",
      "line_height": 1.3, "bg_color": "#FFFFFF", "window_opacity": 80.0
    }
} }
```

字段 = 8 项：位置、大小、字体族、字号、文字颜色、行距、窗口背景色、透明度。
保存时对颜色做 `style.validate_color` 校验、数值做范围钳制。

前置接线（预设的必要依赖）：
- `line_height` 加入 `DEFAULT_SETTINGS`、`StyleSettings`、设置对话框（QDoubleSpinBox 1.0–3.0，步长 0.05）。`build_css` 已支持。
- `bg_color` 真正接线：`TransparentFrame` 初始色从设置读，设置对话框加背景色选择按钮，应用时调 `frame.set_bg_color`。

GUI（SettingsDialog 新增 Presets 区）：预设下拉框 + 「应用」「另存为…」「删除」。
- 另存为：QInputDialog 输入名字（默认 `预设 N`），几何取当前 `self.geometry()`；重名时直接覆盖（简化）。
- 应用：样式字段走 `SettingsController.update_setting`（实时预览），几何由 MainWindow `apply_geometry(x, y, w, h)` 设置，并钳制到屏幕可用区域。
- **Cancel 全量回滚（builder 检查后新增，顺带修存量缺陷）**：对话框打开时对全部样式字段+透明度+几何做快照，reject 时整体恢复。现状是只有透明度回滚：字体/颜色改动会永久留在 controller 内存里，下次任意设置对话框点 OK 会把"已取消"的值持久化。快照机制同时修掉这个问题。

### 3. 书签 `src/progress.py`（扩展）+ `src/gui.py`（改）

复用 `ProgressStore`（`progress.json`），书签按书归档存储；书签记录升级为：

```json
{ "<abs_path>": {
    "chapter_index": 12,
    "scroll_ratio": 0.55,
    "bookmarks": [{ "id": "uuid4hex", "name": "名字", "chapter_index": 12,
                    "chapter_title": "第十二章", "scroll_ratio": 0.42,
                    "created_at": "2026-12-12T15:00:00" }]
} }
```

`ProgressStore` 扩展/改造（schema 变更，旧字段无调用方、无真实数据，直接替换）：
- `save_progress(book_path, chapter_index, scroll_ratio)`：`char_offset` → `scroll_ratio`。
- `add_bookmark(book_path, name, chapter_index, chapter_title, scroll_ratio) -> str(id)`（生成 uuid4hex）。
- 新增 `remove_bookmark(book_path, bookmark_id)`、`list_all_bookmarks() -> List[Tuple[book_path, dict]]`（供跨书列表）、`get_bookmarks(book_path)`。
- `_load` 对缺字段容错（沿用现状）。

GUI：
- `Ctrl+B` → 加书签小对话框：名字输入框（默认当前章节标题），回车确认；无书打开则提示。
- `Ctrl+Shift+B` 或标题栏新增 📌 按钮（builder 确认纳入范围，提升可发现性）→ 书签列表对话框：跨书显示 `名字 — 书名 · 章节标题 · xx%`，支持双击/回车跳转、删除按钮。
- 跳转流程：书路径 ≠ 当前书 → 先 `save_progress` 当前书 → 打开目标文件（用当前章节规则）→ `set_chapter_index`（钳制）→ 渲染 → 按比例滚动 → `_save_reading_state`。文件不存在：该条置灰，点击弹提示。

### 4. 每书进度 `src/progress.py`（扩展）+ `src/gui.py`（改）

`ProgressStore.save_progress` 改为 `(book_path, chapter_index, scroll_ratio)`（`char_offset` 移除；该存储从未被 GUI 调用，直接改 schema，同步更新 `tests/test_progress_store.py`）：

```json
{ "<abs_path>": { "chapter_index": 3, "scroll_ratio": 0.55, "bookmarks": [ … ] } }
```

- 触发点：`open_text_file` 换书前先 `save_progress` 当前书；60s 自动保存与 `closeEvent` 的 `_save_reading_state` 同时写 `reading_state.json`（旧职责不变）+ `ProgressStore.save_progress` 当前书。
- 恢复：`open_text_file` 打开一本书时，若调用方没有给显式跳转目标（书签跳转），读该书 `get_progress`，恢复 `chapter_index` + 按比例滚动。效果：Ctrl+O 重开一本书 = 接着读，而不是从头来。
- 启动时恢复 last_book 仍走现有 `reading_state.json` px 路径（行为不变）。
- 切换章节规则后该书的进度归零（章节数变了，旧位置无意义）；书签保留但跳转时钳制。

### 快捷键汇总（README 同步更新）

| 快捷键 | 功能 |
|---|---|
| `Ctrl+F` | 搜索（默认当前章节，可切全书） |
| `F3 / Shift+F3` | 下一条 / 上一条 |
| `Ctrl+B` | 添加书签 |
| `Ctrl+Shift+B` | 书签列表 |

与现有 Ctrl+O / Ctrl+P / Ctrl+I / Ctrl+U / Ctrl+Shift+H 无冲突。

## 交给实现者的部分

- 搜索条、对话框的具体控件布局与样式（遵循现有 dialog 风格）。
- 高亮颜色具体色值（正文深色时淡黄 #fff3b0、当前命中橙红 #ff9800 之类，做成常量便于调）。
- UI 文案用中文（现有 dialog 是英文标签，新 dialog 统一中文，如"查找""书签"；不改存量英文文案）。

## 实现与验收约束

- TDD：先测后写；纯逻辑层（text_search / presets / progress 扩展）单测全覆盖，Qt 层不写 Qt 单测（与仓库现状一致）。
- 类型注解用 `typing` 模块（List/Optional/Dict/Tuple），不用 3.9+ 原生泛型与 `|` 联合。
- 新依赖：无（uuid/json/pydantic 均已有）。
- 完成后：`uv run pytest`、`uv run ruff check .`、更新 `docs/product-change-log.md`、README 快捷键表，dev 分支 Conventional Commit。
