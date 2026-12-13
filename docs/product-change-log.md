# Product Change Log

## 2026-12-13

### feat: Live search-as-you-type; bookmark shortcuts Ctrl+T / Ctrl+Shift+T
- Search now runs as you type (textChanged + 150ms debounce): the counter and current-chapter highlight preview follow the input, so results can no longer lag one Enter behind an IME-committed query (the earlier next-event-loop-pass deferral did not survive real Windows IME timing)
- Enter still re-searches on changed text and walks to the next match on unchanged text; scope switch and chapter turns keep the view in sync via the same preview render
- Add-bookmark shortcut rebound to `Ctrl+T` and bookmark list to `Ctrl+Shift+T` (per user correction; the single-key `T` binding with its typing guard was removed)
- Shortcuts help page and README updated to match

### feat: Rebind bookmarks to T, fix global toggle to Ctrl+B, shortcuts help page
- Add-bookmark shortcut changed from `Ctrl+B` to `T`; suppressed while typing in editable widgets (search box, dialogs), active over the read-only reader view
- Window show/hide toggle is now a fixed global hotkey `Ctrl+B` and can no longer be customized (the Hotkey row and the `hotkey` setting were removed; legacy `settings.json` values are ignored)
- Settings dialog restructured into tabs: 常规 (existing settings) and 快捷键 (full shortcuts help page)
- README shortcuts table updated accordingly

### fix: Clear stale search highlights on zero-match queries
- Searching a word with no hits in the current chapter (default scope) now clears the previous query's highlights instead of leaving them on screen next to a `0/0` counter, which looked like it was still searching the previous input
- The counter shows a hint (`0/0（全书N处）`) when the word exists elsewhere in the book under the whole-book scope
- Scroll position is preserved when the plain view is re-rendered
- Fixed search results lagging one Enter behind the input with a Chinese IME: the Enter that commits the composition fired `returnPressed` before the committed string landed in the edit, so the previous query was searched; the handler now reads the query on the next event-loop pass, after the IME commit event has been processed

## 2026-12-12

### feat: In-book search, style presets, bookmarks and per-book progress
- Added `Ctrl+F` in-book search bar: defaults to the current chapter, switchable to the whole book, with match highlighting and `F3` / `Shift+F3` navigation
- Added named style presets in the settings dialog (position / size / font / font size / text color / line height / background color / opacity) with Apply / Save as / Delete
- Fixed the settings dialog Cancel button to roll back all fields to the state at dialog open, instead of only some controls
- Added bookmarks: cross-book bookmark list via `Ctrl+Shift+B`, add at the current position via `Ctrl+B`, bookmark button in the title bar; entries whose source file is missing are shown greyed out and cannot be opened
- Per-book reading progress is now saved as a scroll ratio and restored automatically when switching books or reopening the app (`progress.json` schema changed from `char_offset` to `scroll_ratio`)

### fix: Final-review hardening for the feature batch
- `Enter` in the search bar now walks to the next match (wraps around); `Shift+Enter` walks backward
- Opening a missing/unreadable book now shows a warning instead of raising; a failed load no longer switches the current book
- Cross-book bookmark jumps persist reading state immediately; startup dual-restore behavior documented in code
- `get_preset` sanitizes hand-edited `presets.json` records at read time, so applying a preset cannot raise on malformed data

## 2026-08-25

### fix: Prioritize reading progress over filename in title bar
- Reordered title bar text to show progress (chapter/percentage) before filename
- Format changed from `Reader - file.txt [3/20] 45%` to `Reader - [3/20] 45% | file.txt`
- Ensures reading progress remains visible when window width is narrow

### fix: Remove content-dependent minimum window width on Windows
- Set explicit `setMinimumSize(200, 100)` on MainWindow to override Qt's content-derived minimum
- Set QTextBrowser size policy to `Ignored` horizontally so book content no longer constrains window width
- Added `setMinimumWidth(0)` on QTextBrowser to fully remove widget-level minimum width hint
- Window can now be resized freely regardless of loaded book content

## 2026-07-20

### feat: Package Linux release as AppImage inside tar.gz
- Replaced raw PyInstaller binary with self-contained AppImage via linuxdeploy
- AppImage bundles Qt libraries for cross-distro portability, no system deps needed
- Added default blue icon for the AppImage .desktop entry
- Linux artifact is now a tar.gz containing the AppImage (mirrors Windows zip layout)

### fix: Replace linuxdeploy-plugin-qt with manual Qt plugin copy
- Removed qt6-base-dev and linuxdeploy-plugin-qt (qmake approach didn't find PySide6 Qt modules)
- linuxdeploy now auto-deploys shared libraries via ELF dependency scanning
- Manually copy Qt platform plugins from PySide6 package into AppDir

### fix: Use uv run for PySide6 import in AppImage build
- python3 couldn't find PySide6 (installed in uv venv), switched to uv run python3

### fix: Add libxcb-cursor0 dependency for xcb platform plugin
- Qt 6.5+ requires libxcb-cursor0 to load xcb platform plugin
- linuxdeploy now detects and bundles it automatically

## 2026-04-29

### feat: Support regex capture group for chapter titles
- Updated `src/parser.py` to use capture group 1 (`m.group(1)`) as the chapter title if present, falling back to full match. This allows stripping unwanted prefixes/suffixes from the displayed chapter list.
- Added `assets/regex/三国志.txt` with a regex rule to extract chapter names across multiple lines.
- Updated `README.md` to document the new regex capture group feature and `Ctrl+U` shortcut.

### feat: Add external regex rules with Ctrl+U selector
- Load chapter split rules from assets/regex text files and allow switching via Ctrl+U
- Reset reading position to the first chapter when a rule changes, with safe fallbacks on invalid rules
- Package Windows release with assets folder alongside the exe

### feat: Allow window opacity down to 0.1%
- Replaced integer slider with a decimal control and lowered minimum opacity

### feat: Show welcome text when no file is selected
- Added a default welcome message loaded from assets for empty reader state

### feat: Package Windows release as zip
- Publish a zip containing Assassin.exe for Windows releases

### fix: Add checkout step for release job
- Ensure release job runs inside a git repo for gh release commands

### feat: Add tag-based release workflow
- Added GitHub Actions workflow to build Windows/Linux packages on tag push
- Publishes a GitHub Release with both binaries attached

### docs: Add tag-based release packaging design
- Documented GitHub Actions workflow for Windows/Linux packaging on tag push

## 2026-04-02

### feat: Display scroll percentage in title bar
- Added real-time scroll percentage display in the title bar for current chapter
- Format: `Reader - filename.txt [1/10] 30%`
- Percentage updates dynamically as user scrolls through the chapter
- Shows `100%` when content fits without scrolling, `0%` at top, `100%` at bottom
