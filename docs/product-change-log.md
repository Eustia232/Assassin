# Product Change Log

## 2026-12-31

### chore: 发布 v0.4.9
- 版本 0.4.8 → 0.4.9（`pyproject.toml` 与 `src/app_version.py` 同步）。
- 包含本日改动：书库/书签重命名、书名默认取 txt 文件名、章节规则跟随书籍、移除 Ctrl+Y、进度/书库数据落盘加固。
- 由 `v0.4.9` tag 触发 GitHub Actions 构建 Windows zip / Linux AppImage 并发布 Release。

### feat: 书库与书签可重命名、书名取 txt 文件名、章节规则跟随书籍
- 书库：书名默认改为 txt 文件名（去掉扩展名），不再取“第一个章节标题”；`Ctrl+L` 书库列表新增“重命名”，自定义书名写入 `library.json` 的 `title_custom`，之后重新打开同一本书不会被覆盖；旧版自动标题在下次打开时改为文件名。
- 书签：`Ctrl+Shift+T` 书签列表新增“重命名”，改动写入 `progress.json`（`ProgressStore.rename_bookmark`）；添加书签时的自定义名称保持不变。
- 章节规则：`Ctrl+U` 选择规则后绑定到当前书（写入 `library.json` 的 `chapter_rule_file`），`Ctrl+L` 换书时自动使用目标书的规则；未手动绑定的书按文件名前缀自动匹配 `assets/regex/` 下同名规则（如 `雪国.txt`、`海边的卡夫卡.txt`），再回退到全局默认。没有打开书时 `Ctrl+U` 仍修改全局默认。
- 书名显示：标题栏和历史书签列表改用书库里的自定义书名（无自定义时回退文件名）；绑定规则失效时自动继续尝试文件名匹配和全局规则。
- 移除 `Ctrl+Y` 置顶快捷键及 Always-on-top 功能（设置项、启动应用、帮助页和 README 一并删除）。
- 数据安全：`progress.json` / `library.json` 改为 fsync 后原子替换，并同步写一份 `.bak`；加载时若主文件损坏（如旧版出现过的全 NUL 文件）自动读取 `.bak`；无法读取（临时占用/权限错误）时不覆盖原文件，本次会话数据写入 `.recovery`；确认损坏的主文件先改名成 `.corrupt` 再重写。
- 测试：新增 JSON 备份恢复、书库重命名/书名/规则绑定、书签重命名、对话框重命名和主窗口规则切换/重命名接线测试；移除置顶相关旧测试。

## 2026-12-29

### chore: 发布 v0.4.8（单实例卡死恢复修复正式发版）
- 版本 0.4.7 → 0.4.8（`pyproject.toml` 与 `src/app_version.py` 同步）。
- 用户 Windows 真机再次复现 v0.4.7“打不开”：旧进程仍存活并持有 `.assassin.instance.lock`，主窗口隐藏且 GUI 线程无响应（`IsHungAppWindow=True`）；旧版单实例逻辑仅凭 socket 可连接就判定已唤醒并退出新进程，锁又阻止新进程创建窗口。
- 正式打包 6569521 的修复：激活改为 `show` → `shown` ACK；旧实例无响应时可确认结束旧进程并接管；Ctrl+B 热键回调经 `QueuedConnection` 回到 GUI 线程。

## 2026-12-25

### fix: 单实例激活握手/无响应恢复；全局热键回调回到 GUI 线程（v0.4.8）
- 现象：v0.4.7 偶尔“exe 打不开”，任务管理器里有残留 Assassin，结束旧进程后恢复。复现（跨进程模拟旧实例主线程卡死）：旧实例已占用单例锁并处于监听状态但主线程不处理事件时，`QLocalSocket` 连接仍会被系统接受；旧实现只以连接成功判定“已唤醒”，新进程随即退出，而旧窗口永远不会出现，单例锁又阻止新实例创建窗口。
- 修复：激活协议改为请求 → 旧实例在 GUI 线程处理并回 `shown` ACK；新进程等待 ACK（默认 3s，期间处理 Qt 事件），超时后先重试一次抢锁（覆盖旧进程恰好已退出）。仍被占用时弹窗提供“结束旧进程并启动 / 取消”；确认后通过 `QLockFile.getLockInfo()` 核对主机/PID，向旧进程发送 `SIGTERM` 并等待接管，成功后正常创建新窗口；无法结束时提示手动在任务管理器结束。v0.4.7 旧实例未实现 ACK；升级后若旧实例已先行显示窗口，新启动可能提示确认，点“取消”保留旧窗口即可。
- 根因加固：`Ctrl+B` 全局热键原先由 `keyboard` 库的监听线程直接调用 `_toggle_visibility`（hide/show、保存阅读状态等 Qt 窗口操作）；该库明确在独立线程执行回调，跨线程操作 Qt GUI 存在偶发卡死/崩溃风险，也是“旧进程卡住”的可能来源。新增 `_HotkeyBridge` 信号并通过 `Qt.QueuedConnection` 在 GUI 线程执行切换，`HotkeyManager` 补充回调线程约定说明。
- 测试：新增 `tests/test_hotkey_bridge.py`，扩充 `tests/test_single_instance.py`（跨进程旧实例卡死：`notify_existing` 必须超时失败、`owner_pid` 核对、终止并接管；`run_app` 确认/取消路径）；全量 246 passed / 5 skipped，`ruff check .` 通过。

### feat: 滚轮固定行数、12px 窗口缩放热区与单实例（v0.4.7）
- 基线：从 `v0.4.6` 切出独立发布分支，不包含 `galgame` 分支的演出模式/标注提交。
- 滚轮固定行数：新增 `wheel_scroll_lines` 设置（默认 3，设置页「每次滚轮行数」1–20，`StyleSettings` / `settings.json` 持久化）；`ReaderTextBrowser` 用 `QTextDocument` 探针按当前字体/字号/行距实测单行像素，换算每格固定 x 行。触控板像素滚动与带修饰键的滚轮保留原行为；边缘热区上的滚轮继续转发给正文；取消设置对话框不会改动已生效的滚轮行数。
- 窗口缩放热区：`TransparentFrame.EDGE_SIZE` 8 → 12，并新增 8 个透明边缘/角落 handle 覆盖整窗边框（随子控件加入与窗口 resize 重新置顶）。此前布局只外露 1px 边，8px 判定区实际被标题栏/正文盖住，难以抓住拖大小；现在鼠标在整窗四周 12px 内都能拖拽，正文/标题栏拖动与滚轮滚动不被破坏。
- 单实例：新增 `src/single_instance.py`（`QLockFile` 按数据目录加锁 + `QLocalServer` 唤醒已有实例；死进程残留锁由 `QLockFile` 自动接管）。`run_app` 二次启动时通知已有实例显示/置前（含最小化/隐藏状态）后退出并返回 0；旧进程无法唤醒时弹提示。更新重启先保存状态 → 释放锁/服务 → 拉起新 exe → 跳过退出时的重复保存；拉起失败会重新占锁并保持可保存状态。`aboutToQuit` 与 `finally` 都做幂等释放。
- 兼容边界：只有升级后的版本参与单实例；机器上已残留的旧版 Assassin 进程不持锁，首次升级后需手动结束一次。
- 测试：全量 242 passed / 5 skipped（offscreen，本机临时库 `.tmp/qtlibs/` 不入库），`ruff check .` 全过
- 版本 0.4.6 → 0.4.7

## 2026-12-23

### fix: 重开恢复上次章节与章内位置；更新换装收尾不再静默失败（v0.4.6）
- 阅读位置（用户真机反馈“读到 13 章关闭，下次打开还是 12 章和 12 章关闭位置”）：
  - 根因：启动恢复同时读取 `reading_state.json`（章节 + 像素）与 `progress.json`（每书章节 + 比例），`reading_state` 的旧值无条件覆盖较新的 per-book 进度；任一文件写入滞后就会整体回退到上一次会话的位置（offscreen 已复现：progress=13 章、旧 reading_state=12 章时界面回到 12 章和 12 章相位）
  - 修复：两份记录写入 `saved_at` / `updated_at` 时间戳，启动用 `pick_restore_position` 选较新者（旧格式无时间戳时优先 per-book 进度）；统一按比例恢复，兼容旧 `reading_state` 的像素回退；章内滚动改为“布局就绪后轮询应用”（最多约 3 秒，不再用单次 100ms `singleShot` 撞上 `maximum()==0` 被钳制）；滚动时 800ms 防抖落盘 + 60s 自动保存 + `closeEvent` + `QApplication.aboutToQuit` 多路保存；换章、换书、搜索跳转、切换规则时取消挂起的滚动恢复
  - 测试：`pick_restore_position` 新旧/旧格式/回退 4 个，进度时间戳 1 个；smoke 两轮重启往返恢复章节与位置、旧 `reading_state` 不再覆盖新进度、滚动中防抖保存 3 个
- 更新换装加固（用户真机反馈 0.4.4 下载到 100% 后卡住，目录残留 `.bak` + `update_staging/`，重开不是新版）：
  - `stage_and_swap` 全链路不抛异常（建目录、解压、清理旧 `.bak`、自愈改名等均收敛为 `SwapResult(False, 原因)`）；`UpdateService` worker 顶层 try/except 兜底，check/apply 异常一律落到 `failed`（后台检查静默回到 `idle`），线程不再静默死亡导致状态永远停在“正在下载更新…”
  - 下载完成 → 新增 `applying` 中间态“正在校验并换装…”，进度条隐藏、文案可见；`applying` 期间阻止重复触发
  - 换装就绪后：`auto`（静默自动）模式自动重启拉起新 exe；`notify`（提示一键更新）模式设置页新增“立即重启生效”按钮（仅 `ready` 可点，`UpdateService.request_restart` 触发重启信号）
  - 测试：updater 解压异常收敛 1 个；service applying 中间态 / apply 与 check 异常收敛 / 线程不卡死 / auto 自动重启 / notify 不自动重启 / request_restart 仅 frozen 生效等 8 个；smoke 重启按钮状态门控 + 点击触发 1 个
- 修正两处既有异步测试竞态（`manual_check` / `auto` 分发改 `pump` 等线程落地）保证门禁稳定
- 全量 226 passed / 5 skipped，ruff 干净
- 版本 0.4.5 → 0.4.6

## 2026-12-22

### fix: 标题栏书名处无法拖动；窗口位置偶尔不记住
- 拖动：标题栏书名 `QLabel` 用富文本（`<b>…</b>`）时，Qt 会把鼠标移动事件交给标签消费，结果标题文字处拖不动、只有空白/状态区能拖；给标题/状态标签设置 `WA_TransparentForMouseEvents`，鼠标命中统一交给 `TitleBar`（按钮仍可点击），整条标题栏除按钮外都能拖动
- 位置：启动时先应用置顶标志再恢复保存的几何（`setWindowFlag` 重建原生窗口会重置几何）；最小化/最大化时用 `normalGeometry()` 落盘；移动/缩放后 400ms 防抖写入几何，隐藏与关闭时同步保存，避免关闭/隐藏路径丢失位置
- 测试：新增标题栏真实命中拖动回归、启动标志顺序、最大化保存正常几何、移动后未关闭即持久化 4 个回归；全量 207 passed / 5 skipped，ruff 干净
- 版本 0.4.4 → 0.4.5

## 2026-12-17

### feat: 更新下载进度条（设置页内，v0.4.4）
- 设置 → 更新分组内嵌进度条：下载期间实时显示百分比（分块流式读取，256KiB 粒度回调）；total 未知（无 Content-Length 且资产元数据缺失）转忙碌指示；ready/failed/idle 隐藏
- 进度来源：HTTP Content-Length 优先，回退 GitHub 资产元数据 size 再回退 0；worker 线程经新增 `download_progress` 信号队列投递 GUI 线程（与 state_changed 同模式），`last_progress` 缓存供回放
- 顺带修复"关页后看不到进度"缺口：重开设置页即回放服务当前状态文案与进度（此前状态行永远显示默认"当前版本"文案）
- 下载实现从 `shutil.copyfileobj` 改为分块循环，完成时补报真实字节数；失败路径 .part 清理行为不变（测试守卫）；注入式 `apply_fn` 签名不变，进度只在默认 `_default_apply` 路径产生
- 隐身契约不变（用户决策）：不开设置页看不到任何东西，不碰阅读界面
- 测试：updater 进度回调 2 个（单调递增 / 末次真实字节数 / 中途失败不报完成）、service 2 个（_default_apply 发信号+缓存 / start_update 归零，门控线程保证确定性）、smoke 2 个（downloading 显示 → ready 隐藏 / 打开即回放）；全量 203 passed / 5 skipped（原有缺书跳过）/ ruff 干净
- 版本 0.4.3 → 0.4.4

### feat: 回车键向下翻页 80%（v0.4.3）
- 新增翻页键：主回车（Key_Return）向下翻 80% 视口（pageStep 的 80%，保留 20% 上下文重叠），只向下、无向上对应键；章末停在原地不滚章、无书/内容不足一屏时 no-op（章末行为为用户决策）
- 冲突规避：窗口级回车快捷键会先于 returnPressed 吃掉按键——`_on_return_key` 检测焦点在搜索输入框时转调既有 `_on_search_return()`，搜索框内"搜索/下一条"语义与 IME 提交时序兼容逻辑零改动
- 快捷键帮助页（设置 → 快捷键）与 README 同步新增回车条目，搜索框内回车语义单独成行
- 测试：smoke 追加 5 个回车翻页测试（80% 步进与累积、章末钳制不滚章、搜索框焦点分流、无内容 no-op、快捷键接线 + 帮助页文案守卫）；全量 197 passed / 5 skipped（原有缺书跳过）/ ruff 干净
- 版本 0.4.2 → 0.4.3

## 2026-12-15

### fix: 移除托盘图标（用户决定），更新入口只留设置对话框
- 用户真机反馈"没有托盘，而且本来也没设计托盘"：代码里的 QSystemTrayIcon 用的是空 `QIcon`，Windows 下渲染为全透明——等于不可见；且托盘本就不在用户的产品设计里
- 整体移除托盘（图标/菜单/`_on_update_state` 槽/service 的 `on_tray_triggered` 死代码），顺带消除"右下角可疑图标"这一摸鱼破绽；库列表仍走 `Ctrl+L`，显隐仍走 `Ctrl+B`
- 自动更新的唯一 UI 面收敛为设置对话框"更新"分组：立即检查更新 + 立即更新按钮 + 状态行（上一条修复）
- 回归测试改为断言 MainWindow 无托盘属性且 service 状态机无头运行正常

## 2026-12-14

### fix: 设置页"发现新版本（点击更新）"不可点
- 用户 v0.4.1 真机报告：状态文本出现在设置对话框里却无处可点——真正的点击入口在托盘菜单，对话框不自足
- 修复：更新分组新增"立即更新"按钮，仅当 state==available 时可点（idle/checking/downloading/ready 禁用），点击直达 service.start_update（下载→校验→换装）；托盘菜单行为不变
- 回归测试：按钮初始禁用 → fake check 进入 available → 启用 → 点击触发换装并携带正确 release

### fix: Ctrl+Y 置顶切换后窗口消失
- 用户真机报告 + Qt 探针实证：`setWindowFlag` 有隐藏 widget 的副作用（调用后 `isVisible()` 立即变 `False`），而 `_apply_always_on_top` 的可见性判断写在标志变更**之后**——`show()` 分支永远执行不到，窗口停留在隐藏态，需按 Ctrl+B 才能叫回（offscreen 上同样复现，非 Windows 特有）
- 修复：标志变更**前**抓可见性快照，变更后无条件 `show()` + 原位恢复几何 + `raise_()`（`raise_` 顺带修正重建原生窗口后的 z-order——半透明无边框浮窗被最大化的工作窗口压住时，用户看起来同样是"消失"）
- 回归测试补强：`test_always_on_top_toggle_preserves_geometry_and_persists` 现在断言 toggle 开/关两路后窗口仍可见（此前只盯 flags/geometry，漏了可见性）
- 191 passed / ruff 干净

### feat: 自动更新功能（v0.4.0）
- **评估结论**：仓库公开（无 token 可查 `releases/latest` API + 下载资产）、发布链路确定性命名、onefile exe 走"备份换装"（运行中 exe 可改名不可删）→ 可行，零新依赖（stdlib `urllib` + `threading` + Qt 信号）
- **模式（默认 提示一键更新）**：启动后台静默检查（仅冻结 exe、6h 频控、5s 超时、失败完全静默）；发现新版本只在托盘菜单标"发现新版本 vX.Y.Z（点击更新）"，点击后下载 → 校验 → 备份换装 → 下次启动生效；**全程零弹窗零气泡**；设置里可切 关闭 / 提示一键更新 / 静默自动
- **换装协议**（`src/updater.py` 纯逻辑）：解压 staging（zip-slip 防护）→ exe 体积下限校验 → 旧 exe 改名 `.bak` → 新 exe 移入（失败自动改回）→ assets **增量合并**（用户自定义正则规则永不被删）→ `.bak` 留待下次启动清理；启动自愈：exe 缺失且 `.bak` 在场则恢复
- **校验**：CI 新增 `checksums.txt`（SHA256）随 Release 上传，updater 下载后存在即校验、缺失跳过（向后兼容）；zip 完整性（试开 + 必含 `Assassin.exe`）+ 大小下限双门槛
- **数据安全**：settings/progress/library/stats/presets/reading_state/TXT 全在 exe 旁但换装永不触碰（有测试逐字节断言）
- **版本源**：新增 `src/app_version.py`（pyproject 打不进 onefile 包），一致性测试防漂移
- 评审修复（fresh-context review，3 个 Important）：① zip 条目名含反斜杠一律拒绝——Windows 路径层会把 `assets/..\..\x.exe` 归一化逃出 staging（POSIX 测试看不见此绕过，评审实证）；② release 缺 windows 资产时收敛为错误而非伪成功——避免"发现新版本（点击更新）"死按钮与白耗 6h 频控；③ `_default_apply` 下载→校验→换装胶水路径补 3 个回归测试（校验失败弃装、无校验资产跳过、资产名核对）。全量 191 passed
- 诚实声明：v0.4.0 首发只能验证"检查→已是最新"路径；完整链路（发现→下载→换装→下次生效）需 v0.4.1 发布后在 Windows 真机端到端验证
- 测试：`test_updater.py` 32 个（tag 解析/资产选择/错误收敛/下载门槛/校验/换装回滚/自愈）+ `test_update_service.py` 16 个（状态机/频控/模式分发/线程落地）+ 接线 smoke 3 个；全量 186 passed / 5 skipped，ruff 干净

### feat: 移除标题栏冗余的"顶"和 📌 按钮（v0.3.1）
- 右上角原来挤着 4 个按钮："顶"（置顶开关）、📌（书签列表）、"─"（最小化）、"×"（关闭）——前两个与既有快捷键完全重复（`Ctrl+Y` / `Ctrl+Shift+T`），且浮窗场景下按钮越少越不显眼，全部去掉
- 功能本体不变：置顶开关（`Ctrl+Y`，偏好持久化）与书签列表（`Ctrl+Shift+T`）仍由独立 `QShortcut` 承载，仅删 `TitleBar` 的两个按钮与其 connect 接线
- 新增 `tests/test_title_bar.py` 回归守卫：标题栏不得再出现"顶"/📌 按钮（TDD：先红后绿）
- 顺手修掉 perf 提交遗留的 `tests/test_parser.py` 未用导入（ruff F401）
- 全量 133 passed / 5 skipped，`ruff check .` 干净；版本 0.3.0 → 0.3.1

## 2026-12-13（晚）

### feat: themed app chrome（界面美化）
- 新增全局 chrome 主题（`src/ui/theme.py`，零新依赖）：按钮圆角 hover 芯片、输入框 focus 描边、列表/分组框/滚动条统一风格；**明暗自动跟随背景色**——深色背景预设自动得到深色标题栏与深色对话框（亮度派生，无需新设置项）
- 标题栏改为两级显示：书名（加粗）+ 章节进度（弱化灰），替代原来"Reader - [1/107] 0% | 文件名"的拥挤单行
- 搜索条紧凑化：上一个/下一个/关闭 → 圆形 ‹ › ×（带 tooltip），输入框圆角 focus 高亮
- 对话框全面中文化：Font/Size/Line Height 等表单标签、章节列表/规则对话框标题、确定/取消按钮文案；消息框文案中文化
- 阅读区排版：正文四周留白（`QTextDocument.setDocumentMargin(14)`——Qt 富文本引擎忽略 `body { padding }`，走引擎级边距），章节标题与正文拉开间距
- 全部 19 个主题纯逻辑测试（亮度派生/QSS 构建）+ 既有 108 测试全绿；offscreen 截图自查通过

### fix: settings 对话框预览崩溃（拆分遗留 bug）
- `SettingsDialog._update_preview` 里 `from .style import ...` 是拆分 gui.py 前的相对导入，在 `src/ui/` 包内指向不存在的 `src.ui.style`，打开设置即崩——offscreen 截图验证时发现，已改 `from ..style import`，补回归测试（构造 SettingsDialog 并断言预览渲染）

## 2026-12-13（夜班批次）

### feat: Rust assassin-core spike（解析+搜索移植）与评估
- 新增独立 crate `rust/assassin-core`：把 `src/parser.py`（分章）与 `src/text_search.py`（全书搜索）移植成 Rust，含 20 个移植测试；**未接入** Python 构建链（原因见评估文档：Windows exe 无法本机交叉构建）
- 真书等价性验证：2.8MB CRLF 书上与 Python 产出**逐字一致**的章节列表（107 章）与一致的搜索命中（"人类" 927 处）；最大的坑是 Python 文本模式的 universal-newline 转换，不补齐则所有偏移漂移
- 性能实测给出诚实结论：带缓存的子串搜索两侧打平（3.2 vs 3.1 ms/次）——**之前 4.5× 的提速来自缓存，不是语言**；分章 fancy-regex 反而慢于 Python `re`（look-around 需回溯引擎）。Rust 的真正收益在整体重写（体积/启动/内存），不在字符串扫描
- 完整分析（GUI 框架对比、PyO3 路线图、语义差异清单）：`docs/plans/2026-12-13-rust-core-port-evaluation.md`

### feat: Book library dialog (Ctrl+L) with progress display
- 新增 `Ctrl+L` 书库列表（托盘菜单同步入口）：双击/回车打开书目，每行显示书名与已读百分比（`library.json` 登记的书按最近打开时间排序，文件已删除的行灰化不可点）
- 每次成功打开一本书都会登记/刷新 `library.json` 的 `last_opened` 时间戳，书库顺序即最近阅读顺序；"从书库移除"按钮可把书从列表里去掉（不动文件）
- 打开大书更快：书名嗅探从"整本解析"改为只读文件头 64KB，且嗅探不到标题时用文件名兜底（此前会显示无意义的 "Part 1"）
- 设计与取舍见 `docs/plans/2026-12-13-night-shift-design.md`（上批次明确推迟的书库 UI，本批次接线）

### feat: Auto-scroll mode with S toggle and +/- speed control
- `S` 开关自动滚动（编辑框聚焦时按 S 不触发，不会劫持输入）；速度默认 40 px/s，`+`/`-`（含 `=`）每次 ±10 并持久化到 `settings.json`
- 滚到章末自动跳下一章继续滚（挂机连读）；最后一章末尾自动停；窗口隐藏/最小化/对话框或搜索条打开时暂停计时，不丢状态
- 步进采用亚像素累积（`src/auto_scroll.py` 纯逻辑，带单测）：慢速下每 100ms 一个 tick 也能匀速前进

### feat: Always-on-top toggle (Ctrl+Y) persisted in settings
- `Ctrl+Y` 或标题栏"顶"按钮切换窗口置顶；Qt 重建原生窗口会丢几何，切换前后保存/恢复窗口位置大小，浮窗不会跳位
- 偏好写入 `settings.json` 的 `window_on_top`，重启自动恢复

### feat: Reading time statistics (Ctrl+D)
- 新增阅读时长统计：`Ctrl+D` 打开对话框，显示今天 / 最近 7 天 / 总计分钟数 + 按书累计排行（书名优先取书库登记）
- 计时口径（有意保守）：窗口可见 + 非最小化 + 鼠标在窗口内才计时；全局热键隐藏后不涨数字
- 内存累计、每 30 秒批量落盘 `stats.json`（原子写），关窗时兜底落盘；坏文件容忍

### refactor: Split gui.py monolith into src/ui package (no behavior change)
- `src/gui.py` 1671 行巨石拆为 `src/ui/` 包：`widgets.py`（阅读视图/透明框/标题栏/搜索条）、`dialogs.py`（5 个对话框）、`main_window.py`（MainWindow + 入口）；`src/gui.py` 变纯兼容 shim，`main.py` 与既有测试零改动
- 提取重复 7 处的"渲染当前章 + 应用样式 + 刷新标题"四连为 `MainWindow._reload_chapter_view()`
- 全部 75+ 单测保持绿；离屏实例化 MainWindow 冒烟通过

### perf: Whole-book search ~3.6x faster per keystroke
- 全书搜索引入逐章小写缓存（`build_lowered_cache`，开书/换章节规则时重建），不再每次按键对全书 `str.lower()`
- 实测 2.8MB / 107 章真书（20 次均值）：全书搜索 11.5 ms/键 → 3.2 ms/键；输入即搜模式下大书跟手
- 结果与无缓存路径逐位一致（单测覆盖中英混合、跨章命中、陈旧缓存回退）；提速完全来自缓存，语言无关（Rust 对比见 Rust spike 条目）

### chore: Repo hygiene
- `.gitignore` 补运行时文件（`progress.json` / `presets.json` / `library.json` / `stats.json` / `TXT/` / `rust/target/`）
- 修复 6 个 ruff 存量告警（未用导入/变量）；提交用户新增的章节规则 `assets/regex/人类衰退之后（全集）.txt`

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
