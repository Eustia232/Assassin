2026-09-16

- feat: add per-book chapter regex rules with tests
  - Added `assets/regex/乡村教师.txt`、`黄金时代.txt`、`经济学原理.txt`、`人类简史.txt`、`海边的卡夫卡.txt`, each verified against the real book file (16 / 11 / 21 / 20 / 51 chapters, no false positives)
  - 海边的卡夫卡 rule skips the 49-entry TOC page via negative lookahead (heading followed by another heading / 村上春树年谱 / 叫乌鸦的少年); front matter merges into the 村上春树年谱 chapter
  - All rules tolerate CRLF line endings and full-width spaces around titles
  - Added `tests/test_chapter_rule_assets.py`: rule loading checks, synthetic split samples including false-positive cases (body lines starting with 第X章, TOC pages), and real-book integration tests that skip when the book file is absent (books stay untracked by design)
  - Rule selection remains a global setting switched in the Chapter Rules dialog (no code changes in `src/`)

- chore: remove Zone.Identifier artifacts and ignore local books
  - Deleted Windows `*:Zone.Identifier` download-mark artifacts under `assets/`
  - `.gitignore`: ignore `*:Zone.Identifier` and local book texts (`assets/*.txt`, re-include `!assets/welcome.txt`); files under `assets/regex/` remain tracked
  - Books intentionally stay out of the public repo (copyright); release archives automatically exclude them because CI only checks out tracked files

2026-03-26

- feat: added `Ctrl+I` hotkey and `ChapterListDialog` to navigate the table of contents.
  - Implemented `ChapterListDialog` with a `QListWidget` to display chapters and support double-click/enter selection.
  - Added `Ctrl+I` shortcut in `MainWindow` to trigger the chapter list dialog.
  - Added unit test `test_chapter_list_dialog` in `tests/test_chapter_navigation.py` to verify dialog behavior.

- refactor: remove unused packager.py
  - Deleted `src/packager.py` as it is dead code replaced by `freeze.bat`
  - Verified no existing references in the codebase

- chore: remove slow PyInstaller packaging tests
  - Deleted `tests/test_packaging_smoke.py`, `tests/test_packaging_instructions.py`, and `tests/test_packager.py`
  - These tests were too slow for daily iterative development and provided low value
  - Source file `src/packager.py` is preserved for now

- fix: restore window opacity from saved value on startup instead of resetting to 100%
  - Removed `window_opacity: 100` from startup override in `src/gui.py`
  - Startup now reads saved opacity from `settings.json` and applies it (consistent with font/color behavior)
  - Updated default comment in `src/settings_store.py`
  - Files changed: `src/gui.py`, `src/settings_store.py`

- chore: add root `.gitignore` and remove tracked build artifacts/caches
  - Added `.gitignore` covering Python caches, `.venv/`, tool caches, PyInstaller artifacts (`build/`, `dist/`, `*.spec`), batch scripts, runtime state files, and `.env`
  - Removed 35 previously tracked files from git index (`build/`, `dist/main.exe`, `main.spec`, `__pycache__/` dirs)
  - Files changed: `.gitignore` (new)

-2026-02-04

- feat: persist and restore reading position across chapters
  - Save `chapter_index` and `scroll_position` immediately after chapter navigation
  - Restore saved `chapter_index` when reopening the last file and apply saved scroll position
  - Files changed: `src/gui.py`, `src/reader.py`, `src/reading_state.py`
  - Added tests: `tests/test_chapter_navigation.py` (navigation + set index checks)

- feat: add chapter navigation (next/prev chapter)
  - Added `next_chapter()`, `prev_chapter()`, `get_chapter_count()`, `get_current_chapter_index()` methods to ReaderCore
  - Added Left/Right arrow keyboard shortcuts in GUI for chapter navigation
  - Title bar now shows chapter info: `[current/total]` when file has multiple chapters
  - Added `tests/test_chapter_navigation.py` with 3 tests
- fix: limit minimum window opacity to 50% (prevents scroll issues at low opacity)
- fix: scrolling now works with transparent window
  - Added wheel event forwarding from TransparentFrame to QTextBrowser
  - Mouse wheel scrolling works regardless of opacity setting
- feat: frameless transparent window with opaque text
  - Window background opacity adjustable (0-100%), text always stays opaque
  - Custom title bar with drag support, minimize and close buttons
  - Uses WA_TranslucentBackground + custom paintEvent for transparency
- fix: scroll position now restores correctly on startup (using QTimer delay)
- refactor: simplify window to standard (non-frameless) with opacity support
  - Removed frameless window and custom title bar (caused visibility issues)
  - Window opacity (0-100%) via setWindowOpacity, resets to 100% on startup
  - Auto-hide disabled by default on startup
  - Removed scrollbars from text area
  - Removed unused TransparentContainer and CustomTitleBar classes
- refactor: replace Import/Settings buttons with keyboard shortcuts
  - Removed buttons from main window for cleaner UI
  - Ctrl+O: Open file (Import)
  - Ctrl+P: Open Settings
- fix: text area background now transparent (only text is opaque)
  - Modified `style.py` to set body background to transparent
  - Modified `gui.py` QTextBrowser to have transparent background
  - Window opacity slider now affects entire window uniformly, text remains readable
- feat: frameless transparent window with adjustable opacity (0-100%)
  - Added custom title bar with close/minimize/maximize buttons and drag support
  - Window background opacity adjustable via Settings slider, text always remains opaque
  - Added `TransparentContainer` widget for semi-transparent background rendering
  - Added `window_opacity` setting to settings_store defaults
- fix: auto-hide now detects mouse leaving entire window (including title bar)
  - Changed from `leaveEvent` to polling with `frameGeometry()` which includes window frame
  - Users can now access close/minimize buttons without triggering auto-hide
- feat: add reading state persistence (last file + scroll position)
  - Added: `src/reading_state.py`, `tests/test_reading_state.py`
  - Modified: `src/gui.py` (restore state on startup, save on close)
  - Notes: App now remembers last opened file and scroll position across sessions.
- fix: add pytest pythonpath config to pyproject.toml for test imports
- fix: prevent auto-hide during dialogs with flag, hide immediately on mouse leave (no delay)
- fix: stop auto-hide timer when opening dialogs to prevent crash
- fix: use QTimer for auto-hide instead of threading.Timer (thread-safe for Qt GUI)
- fix: improve encoding detection using charset_normalizer with GBK/GB2312 fallback
- feat: add auto-hide on mouse leave feature with checkbox toggle in Settings
- fix: remove library list splitter, show only single reader view area
- fix: implement SettingsDialog with real controls (font, size, colors, hotkey, auto-hide delay) and live preview
- fix: move QAction import from QtWidgets to QtGui for PySide6 6.x compatibility
- feat: implement library, progress, search index, packaging smoke tests; update docs & TODO
  - Added: `src/library.py`, `src/progress.py`, `src/search_index.py`
  - Added tests: `tests/test_library_store.py`, `tests/test_progress_store.py`, `tests/test_search_index.py`, `tests/test_packaging_smoke.py`
  - Updated: `TODO.md` (marked items 13-20 completed), `README.md`
  - Notes: Implemented minimal LibraryStore, ProgressStore, simple FTS5 search index, packaging smoke test; all tests passing locally (13 passed).

2026-02-03

- feat: scaffold reader application and implement core pieces
  - Added: `src/models.py`, `src/parser.py`, `src/settings_store.py`, `src/reader.py`
  - Added: `main.py`, `tests/test_parser.py`, `TODO.md` (marked first 5 items done), `project.md`
  - Notes: basic chapter parsing, pydantic models, settings atomic write + debounce, simple HTML rendering for chapters.

2026-02-03

- feat: implement GUI backend and integration pieces
  - Added: `src/gui.py`, `src/style.py`, `src/ui_stub.py`, `src/settings_controller.py`, `src/auto_hide.py`, `src/hotkey_manager.py`, `src/packager.py`
  - Added tests for settings controller, hotkey manager, auto-hide, integration load/render, packaging helper
  - Notes: GUI is implemented with minimal features (import, reader view, settings dialog placeholder, system tray). Hotkey integration uses `keyboard` if available; auto-hide uses timer-based controller.
