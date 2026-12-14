# 整体重写 Rust GUI 收益实证评估（进行中）

日期：2026-12-14
性质：**Spike（一次性原型）**——用户授权"token/时间成本忽略不计，评估收益"。原型留在 `.superpowers/rust-gui-spike/`，是否入库另议。

## 问题

PySide6 现状（Linux offscreen 实测，2.8MB 真书）：
- 启动到能读书：**1365.7 ms**（PySide6 import 625ms + 开书 603ms + 窗口 120ms）
- 内存（书加载后）：**115.2 MB**
- 发布体积：Windows zip **54.9 MB**
- 搜索响应：3.3 ms ✓（缓存后，不是瓶颈）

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

**评估完整性原则**：对比对象是"最优化的 Python 现状"，不允许用稻草人对比——评估中发现的现状便宜优化（如编码检测慢路径）先修掉再对比，数字两边都如实记录。

## 过程发现（随时追加）

### 发现 1（现状快速收益）：开书 603ms 中 357ms 是编码检测
charset_normalizer 对 2.8MB 全文件检测 357ms，而结果就是 utf_8；直接 utf-8 严格解码只要 7.4ms，解析 15.3ms，渲染 4.8ms。
**动作**：`detect_encoding` 加 utf-8 快速路径（严格解码成功即用 utf-8，失败才走完整检测链）——GBK 书不受影响。预计开书 603→~250ms、启动 1366→~1000ms。改完两边数字都进报告。

### 候选库筛选（paper pass）
| 库 | 富文本内联高亮 | 半透明浮窗 | 单文件发布 | 结论 |
|---|---|---|---|---|
| **egui/eframe 0.29** | RichText 原生支持 ✓ | NativeOptions transparent+decorations(false) ✓ | 纯 Rust ✓ | **Spike #1** |
| **iced 0.13** | `rich_text` widget ✓ | window settings ✓ | 纯 Rust ✓（tiny-skia 软渲染） | **Spike #2** |
| slint 1.x | Text 元素不支持内联彩色 span | ✓ | ✓ | 排除（高亮需自绘，成本≈自写渲染） |
| Tauri 2 | webview 全能 | ✓ | ~10MB 但内存 100MB+ 启动慢 | 排除（与收益目标相反） |
| gtk4-rs | ✓ | ✓ | Windows 需 GTK 运行时 DLL 一堆 | 排除（体积收益归零） |
| Dioxus/Xilem/Makepad | 不成熟/易变 | ? | ? | 排除（生态风险） |

### 测量环境说明
- Linux + 宿主真显示（DISPLAY=:0, rdp-0 1920×1080）；Rust 原型窗口定位 (-2200,-2200) 屏幕外测量，不干扰桌面
- 渲染为软件路径（llvmpipe/swrast 或 tiny-skia）——**帧率绝对值不代表用户 GPU 环境**，只做相对对比
- Windows 侧：尽力交叉编译 x86_64-pc-windows-gnu 提供真 exe 体积数字；启动/内存以 Linux 数据为准并注明

## 结果（待填充）

### egui/eframe 原型
- 构建：待填
- 功能可行性：待填
- 启动/内存/体积：待填
- 长文本渲染风险验证：待填

### iced 原型
- 构建：待填
- 功能可行性：待填
- 启动/内存/体积：待填

## 结论（待填充）
