# Impasto 0.9 开发版验收

2026-12-18 · Windows x64，Python 3.12.14，CPU 渲染。[上次验收](ACCEPTANCE-0.8.md) · [创作和接手速查](QUICK_EDIT.md) · [实验目录](../experiments/README.md) · [变更清单](../openspec/changes/simplify-painting-revisions/tasks.md)

**最有把握的用途是让不同会话对同一幅画继续工作。** 选稿、检查和恢复有了更短的做法，原始笔触和历史能一起交接。实际画师会用其中一部分。总 token、观察次数和最终画质没有一致胜负。

## 画师如何使用

这一轮由 48 个独立强视觉画师会话参与。六轮实验有 21 个会话，技法接力 10 个，站钟研究 6 个，换光追改 4 个，选笔 4 个，默认 MCP 改稿 3 个（含 1 次复测）。补充委托沿用原会话，报告按实际任务区分强制使用、主动选择和事后程序重放。样本不足以比较不同模型的能力。

|使用问题|实测结果|
|---|---|
|中途换人还能继续吗|[车站、温室、水乡](../experiments/reports/LONG_STUDIO.md)共 63 个独立轮次。12 组完整历史的 72 张图均从工程包重开复现，其中 9 张为共用起稿。可[同步盲看](../experiments/GUIDE.md#六轮原图同步对照)|
|哪些功能有人主动用|新版 6 份接手脚本中，4 份用了恢复旧笔，2 份用了多候选和采用，2 份用了保明暗换色。没有直接调用自动观察、调色板和按区恢复。两份船稿仍靠画师自行挑选要移的内容|
|不用画师自己找出每处变化可以吗|[车站换灯光](../experiments/reports/NIGHT_SHIFT.md)首次漏改两层，Klad 在另一份工程上一次成功。同稿复测的手动改笔和按候选切换都成功，保留后加的 35 笔。新接口要显式说明原选项和目标选项，遇到同层后改会拒绝替换|
|默认 MCP 够用吗|[两人接手同样 180 笔](../experiments/reports/HARBOR_SIGNALS.md)。双方只改目标 5 笔，保留两只新鸟，各能一次撤销。Impasto 画师用预览试画和范围保护，Klad 画师本地筛选后批量提交。Impasto 首轮对照回执较短，实际未缓存输入较多。之后的新画师主动选择并排试色，15 次 MCP 请求完成两轮|
|技法会积累吗|[五幅接力](../experiments/reports/STUDIO_KIT.md)的 4 位接手画师都用了前人的画法，2 位在提醒后才将新画法封装。保留显式导入与短目录，工程不执行外部程序|
|笔名能替代试笔吗|[灯塔试笔](../experiments/reports/BRUSH_CUES.md)三位预选画师中两位在看笔迹图后对调岩石和浪花用笔。看图是实验要求|
|画师会画什么时间|[中英日三种题面与先规划条件](../experiments/reports/STATION_CLOCK.md)下，6 张站钟的指针都接近十点过几分。它是对这个模型在这些任务中的观察|

## 和 Klad 的区别

两边都有原生笔触、图层、查询、脚本接口和撤销。Klad 1.0.4 的编辑器可与 Agent 共同工作，7 项默认 MCP 包含通用命令入口。Impasto 采用 Python 画布、按需图像与版本操作，默认 8 项 MCP，另有 15 项可选。Klad 的简短回执和通用命令仍值得借鉴。[功能与定位](KLAD_STUDY.md) · [MCP 逐次测量](../experiments/reports/NATIVE_LOOP.md)

- 交接完整原生工程时双方都保留历史。Impasto 的单文件另存也保留历史。Klad 的 save-as 生成独立工程，本次从新工程查不到之前的撤销步骤。
- 新旧 SDK 处理同样三份第三稿，累计输出分别为 9,422 和 9,191 token。一次换光复测从 1,940 降到 977，不能代替完整成本。选择、判断与画面语义仍由 Agent 负责。
- 输入另一份画布、层名或标记 ID 时，工具只检查真实结构、颜色与前后差异。不会自动断定船、水纹、反光必须一起移动。

## 性能与交付

[十万笔、三套灯光、48 次连续修改](../experiments/reports/NATIVE_LOOP.md#十万笔工程连续改-48-次)在独立进程中前后各跑三次。读取旧候选并切换从 844.0 ms 降到 109.5 ms，追加保存 24.8 ms。重开工程数据约 643 ms，首帧另需 1,905 ms，进程峰值工作集约 410 MiB。6 次切换均能逐次撤销和重做。性能数字仅适用于给出的画幅、笔型和机器。

[本机构建与独立读取](../experiments/evidence/native-loop/wheel.json)使用 Windows x64 的 abi3 wheel。本次文件 452,000 字节，解包约 1.09 MiB。只提供 NumPy 与 Pillow，禁用源码目录、用户站点和可选扩展。两项依赖的已安装文件合计约 54.2 MiB，不含 Python 和字节码。没有在其它系统或 Python 版本安装验证。未对外发布。

- 站台 12 层、7,070 个对象。隔离进程重开、换光、撤销与重做后像素符合留稿，随包提供的画室返回相同图像。
- 站台和港湾均生成 PNG、JPEG、WebP、TIFF、分层 PSD 和 ORA。独立解码器核对了各层名称与数量。PSD 和 ORA 的内嵌预览逐像素一致。
- 用 psd-tools 强制重合成，站台与港湾每通道平均绝对差分别为 3.3911、0.0323，最大值 74、47，范围 0 至 255。隐藏提箱和近处海鸥后画面均有相应变化。本轮未在 Photoshop 重新实测这两张画。PSD 和 ORA 交付的是栅格图层，逐笔编辑和修订历史请保留原生工程。

## 复验

[整套性能基准的中位数](../experiments/evidence/native-loop/regression.json) · [交付样稿核验](../experiments/evidence/native-loop/delivery.json)。本机 `experiments/projects/native-loop.zip` 含站台和浮标的分层交付文件、原生画稿和换光示例。已在另一个目录解压，重开两稿并把站台切回冷色，像素与上一个版本相同。

本轮 503 项 Python 测试、5 项常规 Rust 测试和 1 项 release 穷举测试通过。另验证示例重绘、接手、批次替换、局部恢复、双份文件校验、浏览器盲看和 OpenSpec。浏览器以 Chrome 模拟桌面和窄屏。需要离线缓存、开发依赖，浏览器检查还需要 Playwright 和 Chrome。

```powershell
.\scripts\check.ps1 -Offline -Benchmarks
.\.venv\Scripts\python.exe benchmarks/revision_cost.py
.\.venv\Scripts\python.exe scripts/studies.py check
openspec validate --all --strict
```

可编辑实验工程与逐轮原图包在本机 `experiments/projects/`。Git 记录代码、测试、文档、成稿、对比与测量文件。没有安装包、第三方可执行文件和外部创作程序依赖也可以看[普通画廊](../experiments/gallery.html)。
