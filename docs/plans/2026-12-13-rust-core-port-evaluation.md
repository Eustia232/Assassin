# Rust 移植评估：assassin-core spike（解析 + 搜索）

日期：2026-12-13
状态：spike 已完成并提交（`rust/assassin-core`），**未接入** Python 构建链。

## 结论（先说答案）

1. **语义移植可行且已验证**：`assassin-core` 在真实 2.8MB CRLF 书籍上与 Python 实现产出**逐字一致**的章节列表（107 章，含 Intro/标题/正文边界）与**一致**的搜索命中（"人类" 927 处，字符偏移相同）。关键坑是 Python 文本模式的 universal-newline 转换（\r\n→\n）——不做这一步所有偏移和分块边界全部漂移。
2. **性能上"换 Rust"不成立**（本工作负载）：见下表，纯子串搜索 Python（C 后端的 `str.find`）与 Rust 打平（3.2 vs 3.1 ms/次）；分章 fancy-regex 因 look-around 需要回溯引擎反而比 Python `re`（C，非回溯）慢约 3 倍（55 vs 19 ms，一次性成本）。
3. **真正值得用 Rust 的场景不在字符串扫描**，而在：应用整体重写（甩掉 PySide6 运行时与 PyInstaller 体积/启动成本）、常驻内存占用、以及将来引入 CPU 密集的新特性（如本地分词、模糊搜索、跨书索引）。这些收益属于"重写整个应用"的范畴，不是"把两个函数下沉"。

## 基准数据（2026-12-13，本机 Linux，release 构建，20 次取均值）

书籍：TXT/《人类衰退之后》.txt（2.8 MB，1,069,406 chars，CRLF，107 章）

| 项目 | Python（uv run） | Rust（release） | 差异 |
|---|---|---|---|
| 分章（默认正则，无命中→分块） | 19 ms | 55 ms | Python 快（fancy-regex 回溯 vs re 非回溯） |
| 小写缓存构建 | 18 ms | 31 ms | Python 快（C 实现） |
| 全书搜索（带缓存）20 次均值 | 3.2 ms/次 | 3.1 ms/次 | **打平** |
| 全书搜索（无缓存，每键重扫） | 11.5 ms/次 | ~60 ms/次 | Python 快（Rust 每次 to_lowercase 全书分配） |

复现：`cargo run --release --example bench -- <book.txt> 人类 20`；
`uv run python scripts/bench_python_core.py <book.txt> 人类 20`。

注：Rust 侧若去掉缓存每次搜索都做全书 `to_lowercase` 分配（~60ms）；缓存路径两侧都做一次摊销后，瓶颈只剩 `memchr` 级的子串扫描，Python 的 C 实现同样到位。**缓存（Task 3）才是那次 4.5× 提升的来源，语言不是。**

## 框架/语言取舍（本次"要不要换"的回答）

- **PySide6 保留**。应用的三块地基——无边框+半透明浮窗、HTML/CSS 富文本渲染、全局热键——都是 Qt 成熟能力；Rust GUI 侧没有零成本平替：
  - `egui`：即时模式，富文本/中文排版与自定义半透明窗口要自己堆；
  - `iced`：架构干净但富文本渲染弱，长篇中文阅读排版是大坑；
  - `slint`：声明式 UI 偏嵌入式，长文本滚动/搜索高亮不占优；
  - `Tauri`：WebView 渲染（内存高、启动慢），与"轻量浮窗"定位相反。
- **PyO3 不接线**（本次）：Windows exe 在 CI 上构建，本机无法交叉编译产出 Windows wheel；接一个 Linux-only .so 反而破坏 `uv sync --frozen` 与 PyInstaller 链路。将来若接：crate 加 `pyo3` feature flag → `maturin` 构建 → Python 侧 `try: import assassin_core except ImportError:` 回退纯 Python——现有 `text_search.py`/`parser.py` 的函数签名已经是双端对齐的，接线点清晰。

## spike 产出

- `rust/assassin-core/src/parser.rs`：`split_into_chapters`（捕获组标题、Intro 前言、Part N 分块兜底——含 Python 的 `Part {start+1}` 标题序列怪癖）、`read_text`（UTF-8 + universal newlines，与 Python 文本模式对齐）。
- `rust/assassin-core/src/search.rs`：`build_lowered_cache` + `find_matches_cached` + `find_matches`（**字符偏移**而非字节偏移，与 Python code-point 索引对齐，高亮渲染可直接复用）。
- `tests/port_cases.rs`：20 个测试，移植自 `test_parser.py` / `test_text_search.py` / `test_regex_rules.py`（含 人类衰退之后 look-around 规则、乡村教师 CRLF/全角空格规则、CJK 字符偏移、非重叠匹配语义）。
- 依赖仅 `fancy-regex`（项目规则已用 look-around，`regex` crate 不支持）。

## 已知语义差异（有意为之或记录在案）

1. **声明但不参与的捕获组**：Python `m.group(1)` 在组未参与匹配时返回 `None`，随后 `.strip()` 会崩；Rust 端回退到整段匹配。Python 侧是潜在 bug，Rust 侧选择了健壮路径（未同步改 Python——改行为需要用户确认）。
2. **`str.lower()` vs `to_lowercase()`**：极少数 Unicode 点位结果不同（如 İ）；对本应用的中英/日文查询无影响。同理 Python `.lower()` 可能改变串长（同样是 Python 侧既有怪癖），Rust 端以 lowered 文本做字节推进，双方在真实书目上输出一致。
3. **正则引擎**：Python `re` 非回溯，fancy-regex 对含 look-around 的模式走回溯 VM——同一模式两侧结果一致（测试覆盖），性能特征不同（见上表）。

## 如果将来真的整体重写（路线图，非承诺）

1. assassin-core 已就位的解析/搜索直接复用；
2. 需要补：每书进度/书签/预设的存储层（JSON schema 照搬）、全局热键（全局热键 crate 或平台 API）、无边框半透明浮窗（所选 GUI 框架能力调研）；
3. 预期收益：安装体积（PySide6 单文件 exe ~50MB+ → 单二进制 ~10MB 级）、启动时间、内存；预期成本：UI 全部重写 + 三平台 QA + 失去 Python 侧快速迭代能力。
4. 触发条件建议：仅当"Python 侧出现第二个 CPU 密集功能"或"打包体积成为实际痛点"时再立项。
