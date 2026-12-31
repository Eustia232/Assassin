# 书库/书签重命名、书名与章节规则跟随书籍

## 目标

- 书库里的书名默认取 txt 文件名，并可在 `Ctrl+L` 列表里重命名。
- 书签可在 `Ctrl+Shift+T` 列表里重命名。
- 每本书记住自己通过 `Ctrl+U` 选择的章节正则；`Ctrl+L` 换书时自动切换。
- 删除 `Ctrl+Y` 置顶快捷键及 Always-on-top 功能。
- 为 `progress.json` / `library.json` 增加可恢复的落盘方式，避免再次出现全零文件。

## 设计

- `LibraryStore` 的书目记录增加 `title_custom`、`chapter_rule_file`；`add_book` 不再嗅探首个章节标题，未自定义时使用文件名 stem。
- `ProgressStore.rename_bookmark` / `LibraryStore.rename_book` 立即持久化；两个列表对话框增加“重命名”按钮，记录 `renamed` 列表，由主窗口在对话框关闭后统一落盘（与既有删除行为一致）。
- 章节规则解析优先级：书目录记录里的 `chapter_rule_file` → 与书名前缀匹配的 `assets/regex/*.txt` → 全局 `chapter_rule_file` → 默认规则。`Ctrl+U` 有当前书时绑定到当前书，没有当前书时改全局默认。
- `src/json_storage.py` 统一负责 fsync 写入、原子替换和 `.bak` 备份；加载失败时回退到 `.bak`。
- 删除 `window_on_top` 设置、启动置顶逻辑、`toggle_always_on_top` / `_apply_always_on_top`、`Ctrl+Y` 快捷键、帮助页与 README 条目。

## 验证

- `tests/test_json_storage.py`：备份写入、全零主文件恢复、主文件缺失恢复、全部损坏返回空。
- `tests/test_library_store.py`：文件名默认标题、重命名后再次打开不覆盖、旧自动标题迁移、规则绑定、全零主文件恢复。
- `tests/test_progress_store.py`：书签重命名、全零主文件恢复。
- `tests/test_regex_rules.py`：按书名前缀匹配规则。
- `tests/test_rename_dialogs.py`：两个列表对话框的重命名与取消/空名。
- `tests/test_main_window_smoke.py`：按书自动/绑定规则打开、`Ctrl+U` 绑定当前书、两个列表重命名接线、`Ctrl+Y` 不再存在。
