---
name: wpf-offscreen-render
description: '把 WPF 界面离屏渲染成 PNG，用于在无法显示窗口的环境（DSH 沙箱、无交互会话、CI）里目视核对界面。当用户反馈"某个控件没显示/看不见/被截断"，或你改了 XAML 想确认布局，或需要给用户看界面效果时使用。'
metadata:
  trigger: 用户说"这个没显示"、"界面对不对"、"截个图看看"；或你刚改完 XAML/layout 需要自证
---

# WPF 界面离屏渲染成 PNG

**问题**：沙箱/无头环境里 `Window.Show()` 静默失败，看不到界面，于是"控件到底显示没有"只能靠猜——而猜经常猜错。

**办法**：不调用 `Show()`，对窗口的**内容根元素**执行 `Measure` → `Arrange` → `UpdateLayout` → `RenderTargetBitmap.Render`。离屏渲染也可能得到空图，需读回核验。

## 什么时候用

- 用户说某个控件/选项"没显示"、"看不出来"——**先用它看一眼再回答**，别猜。
- 改完 XAML / 布局，想确认没有被挤出可视区。
- 需要给用户展示界面效果。
- 验证绑定：渲染出来的图能直接看出空值、错位、错行。

## 隔离副本与产物落位

WPF 构建和离屏验证统一用 `<工作区根>/.agent-test/wpf/<唯一任务或运行标识>/`，每次运行独立子目录。先解析工作区根和本次目录的绝对路径；源码副本、临时入口、`bin`/`obj`、PNG 和日志都留在本次目录内，不写真实仓库的 `bin`/`obj` 或项目目录。

- 从仓库根递归复制到本次目录时明确排除 `.agent-test`、`.git`、`bin`；`obj` 仅在核对还原资产仍可用时复用。
- 保持原有的设备/数据库/网络隔离和模拟依赖：不连真实设备或生产数据，不启动正常业务启动路径，不调用 `Show()`。保持沙箱的低完整性限制，不提升权限或完整性级别；副本产物只用于验证，不拷回、不发布、不交付。
- 构建、渲染输出、读图和清理都用绝对路径；结束时只清理本次目录，先核对绝对路径确属 `.agent-test/wpf/<标识>/`。写入前确认目标仓库根 `.gitignore` 已有且有效应用根锚定的 `/.agent-test/`，并确认 `.agent-test` 没有已跟踪项；验证产物不入索引。

## 最短路径

在本次隔离源码副本中添加临时入口。先隔离设备、数据库和网络，构造函数也要使用模拟依赖。不要启动真实硬件。
1. 给应用加一个**无头入口**（不要让它走正常启动分支去真开窗），例如 `--render <png>`。
2. 在该分支里：构造 Window → 设 DataContext → （可选）加载数据 → 渲染。
3. 用 `read_image` **亲自看图**，然后才下结论。

### 关键代码

```csharp
using System;
using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

/// <summary>把窗口内容离屏渲染成 PNG（不需要 Show()）。</summary>
static void RenderToPng(Window window, string path, int width, int height)
{
    if (window.Content is not FrameworkElement root)
        throw new InvalidOperationException("窗口没有可渲染的内容。");

    root.Measure(new Size(width, height));
    root.Arrange(new Rect(0, 0, width, height));
    root.UpdateLayout();

    var bitmap = new RenderTargetBitmap(width, height, 96, 96, PixelFormats.Pbgra32);
    bitmap.Render(root);

    var encoder = new PngBitmapEncoder();
    encoder.Frames.Add(BitmapFrame.Create(bitmap));

    path = Path.GetFullPath(path);
    Directory.CreateDirectory(Path.GetDirectoryName(path)!);
    using var stream = File.Create(path);
    encoder.Save(stream);
}
```

### 无头入口要怎么写才对

- **入口判断要和"正常启动"分开**：例如 `if (args.Contains("--selftest") || args.Contains("--render"))` 才走无头分支，否则老老实实 `Show()`。
  ⚠️ 只判断 `--selftest`、却用 `--render` 传参，会掉进正常分支**真的弹出窗口**（踩过）。
- 入口放在 `Application.OnStartup` 里——**那里本来就是 STA 线程**，WPF 元素必须在 STA 上创建。
- 写完并关闭输出流后再 `Shutdown`。自检异常时返回非零退出码并记录错误；WinExe 不一定有可用的 stdout。

## 常见问题

1. 使用异步等待，不在 UI 线程同步阻塞 Dispatcher。准备好数据后在 STA 线程绑定并布局。
2. **渲染的是 `Window.Content`（根元素），不是 `Window` 本身**。渲染未 `Show()` 的 `Window` 拿不到内容。
3. **必须先 `Measure` + `Arrange` + `UpdateLayout`**，否则尺寸为 0、图是空的。
4. **绑定要在 `Measure` 之前设好**（先设 `DataContext`、先加载数据），否则渲染到的是空状态。
5. **异步/延时状态**（动画、异步加载、定时器驱动的状态）不会自己就位；必要时在渲染前等一下，或直接构造目标状态。
6. **别只信"文件生成了"**：文件是空的/全白的也可能"成功"。用 `read_image` 真看，必要时检查像素或文件大小。
7. **输出目录跟着本次副本走**（`<工作区根>/.agent-test/wpf/<唯一任务或运行标识>/` 内，绝对路径），别往项目目录写——沙箱写入会污染产物标签，按当前宿主与仓库的隔离规则处理。
8. **一次只渲染一个标签页**：`TabControl` 只渲染当前选中页；要看别的页就先把 `SelectedIndex` 设过去（或分别渲染）。
9. 尺寸给实际窗口尺寸（例如 `1240×880`），太小会自己骗自己——**"被挤出可视区"正是靠这个才发现的**。
10. 弹窗/对话框要单独渲染：离屏渲染不会包含运行时才弹出的 `MessageBox`。

## 空图诊断：先做同次对照

遇到全透明、全黑、全白、异常小，或不同页面输出完全相同的 PNG 时，先别改布局。只在隔离副本里做以下检查。

1. **确认是本次输出。** 使用新文件名，核对实际运行的程序路径、参数、目标页和输出路径。没出图或进程卡住，先查无头入口、异常日志和 Dispatcher 等待；怀疑运行了旧程序时，在副本中 `-t:Rebuild` 后从实际输出路径复测。
2. **同一进程渲染两张图。** 在同一个 STA / Dispatcher 上，除目标页外，再画一个不依赖业务数据的 `Border`（浅蓝色不透明背景，内放黑字 `WPF TEST` 和橙红色块）。把上例从 `root.Measure` 开始的代码提取为接收 `FrameworkElement` 的函数，两者共用布局、尺寸、DPI 和编码流程，各用一张新的位图、不同的绝对路径。不要在目标页上叠加测试图案。
3. **先查内存，再查文件。** 对两张 `Pbgra32` 位图分别用 `CopyPixels` 读取全部像素（步幅 `PixelWidth * 4`），每四字节的第 4 个是 Alpha。记录非透明像素数和可见颜色数：前者为 0 是全透明，不是黑底；只有一种可见颜色时检查是否只画了背景。关闭输出流后再统计字节数、SHA-256，用 `read_image` 打开两图，核对基准文字和色块。退出码、文件大小和哈希都不能单独证明画面有效。

| 观察结果 | 下一步 |
| --- | --- |
| 内存有预期内容，读回却为空 | 核对编码帧、流是否已关闭、写出和读回路径是否一致，以及是否误读旧图。 |
| 基准图也异常 | 本轮对照无效。先查共用渲染代码、实际加载的 WPF 运行时和宿主会话；不要据此判定页面缺失或断言宿主故障。 |
| 基准图正常，只有目标页异常 | 核对选中页、绑定和 `RenderSize`。若内容仍挂在未显示的窗口上，试将其脱离后放入独立容器，保留资源、背景、字体和 `DataContext`，重新布局再对照。 |
| 两图内容正常 | 再按验证清单检查目标控件、绑定值和裁剪。 |

无法取得有效画面时，明确记录“本轮视觉未验证”。控件树、命令状态和历史截图只能作补充，不能替代本次目视验收。

## 验证清单

- [ ] 已读回本次 PNG，确认不是全透明、全白或全黑；若曾出现空图，已在同次复测中确认基准图和目标页都正常。
- [ ] 目标控件真的在图里，且完整可见（没有被 `ScrollViewer` 截断）
- [ ] 绑定有值（不是空字符串占位）
- [ ] 改完后重新渲染一次复看（不要只渲染"改之前"的）

## 变体

- **类库 / 没有 Application**：自己建一个隐藏的 `Application`（`new Application()`），或直接渲染一个 `UserControl`（同样 `Measure/Arrange/Render`）。
- **要渲染多个页面/状态**：让入口支持重复 `--render`（或用参数指定标签页/状态），一次跑完出多张图。
- **WinForms**：用 `Control.DrawToBitmap`；但 WinForms 控件通常需要真实句柄，离屏可靠性不如 WPF，优先考虑真机截图。
- **高 DPI**：`RenderTargetBitmap` 的 dpi 参数给 96 即按逻辑像素出图，够用；要更高清就把 dpi 与尺寸等比放大。

分别检查常用窗口尺寸、最小尺寸与不同 DPI 下的文字和按钮裁剪。位图放大不能代替真实系统缩放测试。完成后核对绝对路径，只清理本次 `.agent-test/wpf/<标识>/` 副本目录，不碰真实仓库。

## 失败处理

- PNG 缺失、空白或多页同图 → 按「空图诊断：先做同次对照」排查，保留两图和像素统计。
- 控件不见或被截断 → 按实际窗口尺寸（如 1240×880）与最小尺寸重渲染，确认不是 `ScrollViewer` 截断。
- 绑定为空 → 在 `Measure` 前设 `DataContext` 并加载数据；异步或动画状态先构造目标状态。
- 渲染到错误标签页 → 先设 `SelectedIndex`，一次只渲染一个 Tab。
- 入口参数判断不匹配导致真的弹出窗口 → 入口判断必须接受实际参数名，任何情况下不调用 `Show()`。
- 渲染异常时不得提升权限或完整性级别，不连真实设备、数据库或生产数据。

## 备份与回滚

- 只在 `<工作区根>/.agent-test/wpf/<标识>/` 的隔离副本内改源码、构建和出图；不写真实仓库 `bin`/`obj`，不拷回、不发布、不交付。
- 写入前确认仓库根 `.gitignore` 有效忽略 `/.agent-test/`，且 `.agent-test` 无已跟踪项。
- 结束只清理本次目录，先核对绝对路径确属本次标识；失败时保留日志与 PNG 供复核，不清理其他运行目录。
