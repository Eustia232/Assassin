# 整体重写 Rust GUI 收益实证评估（已终止）

日期：2026-12-14
状态：**已按用户要求终止**。spike 运行会在用户的工作屏幕产生弹窗，且本环境无法做到完全离屏运行（原因见文末），原型与临时目录已删除，不留任何后台进程。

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
