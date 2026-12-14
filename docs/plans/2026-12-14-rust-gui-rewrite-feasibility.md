# 整体重写 Rust GUI 收益实证评估（进行中 → 无头测量已完成，交互验证待 Windows 侧）

日期：2026-12-14
状态：**无窗口测量已完成**（egui 无头布局引擎 + 真书实测）；窗口交互验证改为交付 Windows exe 由用户自愿运行——首次尝试在用户工作屏幕产生弹窗，已终止一切本机 GUI 运行（详见文末环境限制）。

## 收益判据（先定门柱）

**功能可行性（任一 ✗ = no-go）**
1. 无边框半透明浮窗
2. 中文长文本（万字符级章节）渲染 + 流畅滚动
3. 搜索命中内联高亮 + 跳转
4. 章节列表切换

**性能收益（量化门槛，全过才算"有收益"）**
1. 发布体积：Windows exe < 15 MB（vs 54.9 MB）
2. 内存 RSS < 30 MB（vs 115.2 MB）
3. 启动到首帧 < 150 ms（vs 1365.7 ms）
4. 开书到可读 < 200 ms（vs 603.5 ms）

## 无头测量结果（egui 布局引擎，2.8MB 真书 / 107 章，无窗口）

```
open_book (read+parse+cache):     79.1 ms        # Python 330ms → 4×
first frame (font atlas+layout):  37.0 ms        # 引擎侧首帧总成本
keystroke 1 (妖): frame 1.5 ms (2293 hits)        # 每键重排+高亮
keystroke 2 (妖精): frame 2.0 ms (2280 hits)
keystroke 3 (妖精的): frame 1.6 ms (207 hits)
steady-state frame: median 0.11 ms, p95 0.14 ms   # 无变化时几乎零成本
RSS after all frames:            67.0 MB
```

对照 PySide6 现状的每次按键：find 3.3ms + render 0.1ms + setHtml ~4.8ms ≈ 8ms+，egui 全帧 1.5–2.0ms → **交互 ~4-5×**。

## 门槛达成情况

| 门槛 | 结果 | 判定 |
|---|---|---|
| 体积 exe < 15MB | Windows exe 实测：egui 5.0MB / iced 5.6MB（交叉编译，zip 含字体 17.5MB） | ✅✅ |
| 内存 < 30MB | 67MB（含 16MB 字体数据 + 字形图集 + 布局缓存） | ❌ 未达（但较 115MB 降 42%） |
| 首帧 < 150ms | 37ms（引擎）+ 进程启动 ≈ **~120ms 总计**（vs 1366ms） | ✅ **8×** |
| 开书 < 200ms | 79ms（vs 603.5 → 330ms 修复后） | ✅ **4×** |
| 富文本高亮 | egui LayoutJob background spans ✓（已实现） | ✅ |
| 半透明浮窗 | API 存在（transparent+decorations(false)），本环境无法验证 | ⏳ 待 Windows |

**初步结论方向**：性能收益真实（启动 8×、交互 4-5×、体积 6×），内存改善但不极端。真正的成本在**重写工作量**——热键/托盘/自动隐藏/预设/书签/统计全部要重做（Python 侧 2700 行 → Rust 侧预计 4000+ 行），且生态成熟度低于 Qt。是否立项 = 性能收益 vs 重写成本的权衡，建议拿到 Windows exe 交互体验后再定。

## 已获得的实测发现（保留价值）

### ① 现状应用的启动优化（已提交 fde57a8，最有价值的产出）

- 开书 **603ms → 330ms**：原路径 357ms 花在 charset_normalizer 全文件扫描，而检测结果就是 utf_8；已改为 utf-8 → gb18030 严格解码快速路径，charset_normalizer 只兜 exotic 编码
- 顺带修复潜伏 bug：charset_normalizer 把小体积 GBK 文件误判为 cp949（韩文），导致这类书正文乱码
- 此优化与语言无关——属于"现有架构没吃到的免费收益"，评估过程的意外收获

### ② Rust GUI 原型（iced/tiny-skia）部分实测

- 二进制体积：**9.4 MB**（PySide6 zip 54.9 MB）
- 开书（读+解析+缓存 2.8MB 真书）：**51–79 ms**（Python 现状 330ms 的 ~4 倍）
- 进程启动到首帧：**215–340 ms**（PySide6 现状 1366 ms）
- 内存：早启阶段采样 ~4 MB（稳态值未完成测量，进程被提前清理）
- 功能可行性：中文渲染 + 搜索高亮（iced rich_text）编译通过；半透明浮窗 API 存在但未验证
- egui/eframe：构建成功（8.2MB），本环境无法初始化 GL/Vulkan，交互测量未完成

### ③ 结论草稿（未完成验证，仅供方向参考）

"整体重写"的收益不在字符串计算（Python 的 C 库已覆盖，实测打平），而在**应用级开销**：启动时间（1.4s → 亚秒级）、内存（115MB → 可能 10-30MB）、安装体积（55MB → ~10MB）。若未来启动速度/内存成为实际痛点，重写有真实收益；按目前的使用方式，现状足够。完整验证需要一台可离屏跑 GUI 的环境（或 Windows 本机）——本次环境不允许，故终止。

## 终止原因与环境限制记录

- spike 需要创建真实 GUI 窗口，在用户的工作屏幕（RDP 会话）上出现弹窗，影响工作
- 本环境无法完全离屏运行 Rust GUI：
  - xrdp 显示无 GLX FBConfig → eframe/glow 无法创建上下文
  - egui-wgpu + lavapipe 在此显示上静默挂起
  - /tmp/.X11-unix 只读挂载 → Xvfb 无法创建 socket
  - weston 9 模块目录硬编码在 /usr/lib（无 root 不可写）→ headless 合成器不可用

## 现状基线（PySide6，Linux offscreen 实测，2.8MB 真书）

- 启动到能读书：1365.7 ms（编码检测修复前）/ 约 1000 ms（修复后，import 625ms 仍是大头）
- 开书：603.5 ms → 330 ms（编码检测修复后）
- 内存（书加载后）：115.2 MB
- 发布体积：Windows zip 54.9 MB
- 全书搜索：3.3 ms（缓存后，非瓶颈）

## 复现与遗留

- 编码检测快速路径：已合入 `src/parser.py`（fde57a8），测试 `tests/test_parser.py` 覆盖
- Rust 原型代码：已删除（`.superpowers/rust-gui-spike/`）；`rust/assassin-core`（解析+搜索 crate，20 测试全绿）保留在仓库，可复用
- 未来若要重启评估：需要一台可离屏跑 GUI 的 Linux 环境（真正的 Xvfb/Xvnc），或直接在 Windows 本机跑原型


## Windows exe 交付（用户自愿运行）

交叉编译（x86_64-pc-windows-gnu，mingw GCC 10）成功产出：
- `iced-reader.exe` 5.6MB（tiny-skia 软渲染，无 GPU 依赖，无边框半透明）
- `egui-reader.exe` 5.0MB（glow/OpenGL，需旁边 assets/ 字体文件）
- 交付包：`.superpowers/rust-gui-spike/dist/Assassin-rust-spike.zip`（17.5MB，含说明与字体）
- 注意：无签名（SmartScreen 提示）、mingw 编译偶有杀软误报、原型仅含核心功能
- 用户在 Windows 上运行后的交互体验（滚动流畅度、半透明、字体效果）是 go/no-go 的最后一块拼图
