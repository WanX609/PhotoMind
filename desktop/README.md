# PhotoMind · Windows 桌面版

[山湖小屋同底稿对照](../experiments/reports/BRUSHWORK.md) · [画廊](../experiments/gallery.html#brushwork) · [Agent 接入](../docs/INTEGRATION.md) · [自建技法](../docs/KIT.md) · [导出限制](../docs/EXPORT.md)

双击桌面上的 **PhotoMind**，或打开 `dist\PhotoMind\PhotoMind.exe`。可将一份工程或图像拖到程序图标上。运行时请保留整个目录。本机版仅构建了 Windows x64，依赖 .NET 9 Windows Desktop Runtime 和 Edge WebView2 Runtime。绘画、回放和文件保存都在本机完成。无需另开浏览器、启动服务或配置模型。

## 第一次试用

1. 进入「海岬灯塔」，点右上角「回放」。空格暂停，左右方向键逐步查看，拖进度条定位，Esc 退出。切换「逐笔回放」和「工程历史」可以分别看落笔和整次修改。内置原作以副本打开。
2. 退出回放，按 B，在顶部画笔名称处查看 12 种笔迹预览。`[` 和 `]` 调整笔径，E 橡皮，I 取色。右侧管理图层，按 Tab 收起面板。空格拖动画布，0 适应窗口。
3. 选择「自动铺笔」，试一下厚涂油彩、湿油彩或干刮刀。可先框选一块区域，限制所有笔触或只限制最细一档。试画时切换预览与原图，点「采用」后会得到可继续编辑的笔迹。「取消」丢弃试稿。Ctrl Z 一次撤回整次铺笔，Ctrl Shift Z 重做。
4. Ctrl S 保存为 `.impasto` 原生工程，保留画笔、图层和历史。Ctrl Shift S 另存副本，Ctrl O 重开。成图从右上角导出，支持 PNG、JPEG、WebP、TIFF、分层 PSD 和 OpenRaster。跨软件保留的图层能力依格式而定，继续画请保留原生工程。

回放按实际记录排序。内置《海岬灯塔》有 58,159 步，包括画笔、形状和渐变。预生成的逐笔回放以半分辨率按需解码，速度以步数计。新工程会保存一次编辑跨多个图层落笔的先后次序。旧工程只在能够确定先后的地方逐笔展开，无法排序的混合修改、删除和整体调整保留为一次编辑。普通图片从导入后的操作开始记录。回放不改变撤销位置。

## 把一支笔或一次试验交给 Agent

- 画完一笔，在「技法库」点「从当前图层最后一笔提取画笔」。保留颜色、笔径、参数和种子，复用时更换路径。当前支持可独立保存的程序笔刷，外部纹理资源不随配方打包。画笔菜单也能找回本标签最近选过的自存画笔。
- 在「自动铺笔」点「存为技法」，给常用组合命名。保存过的工程在同目录的 `techniques` 下用 JSON 存放技法，未保存工程使用默认工作目录。只分享工程时，请按需一起复制这个文件夹。Agent 可以按词检索、查看参数、按原笔编号提取、试用和采用。见[技法格式和入口](../docs/KIT.md)。
- 保存工程后点「交给 Agent」，或在画布下方输入任务并回车。默认带上工程名、当前版本和选中层编号。框选后还会带上可直接给 `preview` 的 `box` 坐标，若要限制写入范围，`apply` 可以用同一组坐标作 `within`。需要带上设置里的完整说明时点「附加工程约定」。展开「交接原文」可检查将要复制的完整内容。MCP 的根目录是**工程所在文件夹**，同一目录里的其他文件也在工具的工作范围内。建议给每个独立项目使用自己的文件夹。外部客户端自身的权限由该客户端管理。
- 检测到支持的本机原生客户端时，可「复制并打开 Codex」或打开 Claude Code。仅在这一会话传入绘画工具配置，不改全局设置。指令复制到剪贴板，由你在终端粘贴、确认并发送。也能单独复制 TOML 或 JSON 给已有的客户端。参见 [Codex CLI](https://developers.openai.com/codex/cli/reference/)、[Codex MCP](https://developers.openai.com/codex/mcp/) 和 [Claude Code CLI](https://code.claude.com/docs/en/cli-reference)。
- 已验证本机 Codex 对本次生成的配置的解析，以及独立 MCP 客户端对打包引擎的实际读写。未发起计费模型会话，未在本机实跑 Claude Code 或 DSH。DSH 使用手动配置。设置中的通用 API 信息不触发模型调用。
- 当前可见、空闲且没有本地修改的工程约每 1.8 秒检查一次磁盘版本。Agent 保存后会更新画布。试画、回放、后台标签和手头的未保存修改不会被自动替换。若双方都改过，另存本地副本再重新读取磁盘版本。保存间隔内看不到对方内存中的笔迹。

## 数据与界面

默认保存位置为系统「文档」下的 `PhotoMind`。最近工程列表和 WebView2 配置位于 `%LOCALAPPDATA%\PhotoMind`。桌面编辑目前限制单边 8,192 像素、总计 1,600 万像素。文字按像素落到画面，裁切和翻转创建合成副本，原工程保留。独立的[网页原型](../prototypes/studio/README.md)和[旧版画室](../docs/VIEWER.md)仍可使用。

布局参考 [Photoshop 工作区](https://helpx.adobe.com/photoshop/desktop/get-started/learn-the-basics/workspace-overview.html)，工具参数靠近顶部画笔，试画和技法共用侧栏。最近用笔参考 [Krita 的弹出调色板](https://docs.krita.org/en/reference_manual/popup-palette.html)。[Photoshop 油画滤镜](https://helpx.adobe.com/photoshop/desktop/effects-filters/artistic-stylize-filters/oil-paint-filter-settings.html)提供了边看效果边调参数的交互参考，PhotoMind 用原生笔触记录结果。

WinForms 宿主使用 [WebView2 本地目录映射](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/working-with-local-content)，只加载随程序打包的界面，限制外部导航和主机接口，参见 [WebView2 安全说明](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/security)。绘画进程按需启动，使用包内隔离的 CPython、Rust 扩展和依赖。画布更新通过共享缓冲区传输，关闭所有工程后空闲进程会退出。首页不预读整幅图或回放轨道。

## 在本机重新构建

先按[根目录说明](../README.md#安装和打开)装好开发环境。桌面版使用 x64 CPython 3.12 和 .NET 9 SDK 构建。首次构建通过锁文件还原 [WebView2 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4402.50)。从仓库根目录运行，更新前先退出正在使用同一份程序文件的 PhotoMind。

```powershell
.\.venv\Scripts\python.exe desktop\build.py
.\desktop\shortcut.ps1
.\dist\PhotoMind\PhotoMind.exe
```

首次可省略创建快捷方式的第二行。已完成打包和还原后，单改界面或宿主可用 `--fast --no-restore`。画廊原作或回放编码改变时使用完整构建加 `--refresh`。分发时要保留运行目录、依赖文件及许可声明。仓库只保存源码，构建结果位于本机。

## 验证

```powershell
.\scripts\check.ps1 -Offline
.\.venv\Scripts\python.exe desktop\check_handoff.py
.\.venv\Scripts\python.exe -m benchmarks.desktop_edits --output .artifacts\desktop-check\engine.json
```

离线引擎检查要求依赖已缓存。第二项在隔离目录启动打包的实际窗口，执行模拟手绘、试稿、保存、回放、六种导出及 MCP 交接，并检查并发修改时的副本。自测只记录外部客户端的启动参数，不打开终端或修改用户剪贴板。第三项只测绘画进程。要测桌面端，在 PowerShell 运行以下命令。

```powershell
$env:PHOTOMIND_TEST_PERF = '1'
try {
    $app = Start-Process -FilePath .\dist\PhotoMind\PhotoMind.exe -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
    if ($app.ExitCode -ne 0) { throw 'PhotoMind 自测失败' }
} finally {
    Remove-Item Env:PHOTOMIND_TEST_PERF
}
Get-Content .\.artifacts\desktop-check\report.json
```

测试产物位于 `.artifacts/desktop-check/`。两项窗口测试共用报告目录，请依次执行。模拟指针的耗时测到界面完成更新，和实物数位板到屏幕的延迟不同。具体条件及三轮数据见[桌面响应](../experiments/reports/BRUSHWORK.md#桌面响应)。
