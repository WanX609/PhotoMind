# Impasto 0.8 开发版验收

2026-12-18 · Windows 11，Core i9-14900HX，Python 3.12，CPU 后端。原型历史数据见 [Phase 0–4](VALIDATION.md)。[工作流提案](../openspec/changes/define-painting-workflow/tasks.md)的九项任务均已验收。

## 本轮绘画与修改

[离线画廊](../experiments/gallery.html)汇集 55 个独立画师会话的结果和 6 个同图铺笔版本。支持隐藏来源、原位揭晓、同图叠看。完整实验按[实验索引](../experiments/README.md)归档。成图由人判断。

|问题|结果和限制|
|---|---|
|会不会主动试新画法|[六题三轮](../experiments/reports/SIX_SCENES.md)中新版 5/6 查风格笔记，4/6 用覆画。Klad 0/6 用覆画。工具说明有示例，题目没有要求使用。三组输出总量接近，非缓存输入与实际时间不同|
|提示能带来什么|[两种题目，16 次收尾](../experiments/reports/QUIET_FINISH.md)。任务、先读的说明和选择的笔法都有关系。每个条件只做了两个题材，不能据此推断画质|
|他人能否复用画法|[七次接力](../experiments/reports/FIELD_KIT.md)。山谷和小岛复用云杉，渡船复用水面倒影。一对画师试用短目录，总 token 收益仍待验证|
|选区内能否直接铺笔|[50×50 选区](../experiments/reports/BRUSH_LAB.md)只给选区与重复传框的整层像素一致。另有 10,000 笔羽化选区测试，原生调用从一万次降到一次，修改前后线性读回一致|
|自动铺笔能否达到预算上限|[灯塔底稿](../experiments/evidence/brush-lab/overpaint-limit.json)单档 3 像素三次都生成 100,000 笔，规划和记录中位数 897 ms，首次渲染 887 ms，重开和重做后像素一致|
|试稿是否与落盘一致|[默认预览](INTEGRATION.md)接受拟提交的动作。可直接采用内存草稿，或读取并校验独立试稿。十万笔工程局部试改验证采用、撤销、完整重画的像素，单独计读取成本|
|无参考画面会重复什么|[14 张雨后街景](../experiments/reports/AFTER_RAIN.md)比较词序、语言、计划和店铺名。观察来自同模型同题材，结论以这批样本为限|

### 画师会话用量

以下仅计创作会话，包含画师看图、查资料和出错后的重试。另有程序开发、归档、验收和命令复跑，未计入本表。每行可打开逐会话记录，缓存读取与非缓存输入分列，不能直接当成同价用量。

|实验|会话|非缓存输入|输出|缓存读取|看图|
|---|---:|---:|---:|---:|---:|
|[六题三轮](../experiments/evidence/six-scenes/runs.json)|18|254,314|68,779|5,372,855|60|
|[加强油画笔触](../experiments/evidence/prompt-test/runs.json)|8|148,718|10,901|2,407,431|24|
|[Klad 自由收尾](../experiments/evidence/last-pass/runs.json)|4|33,283|6,078|908,211|8|
|[Impasto 自由收尾](../experiments/evidence/quiet-finish/runs.json)|4|23,664|5,886|781,695|8|
|[技法接力](../experiments/evidence/field-kit/runs.json)|7|59,503|20,548|2,070,985|14|
|[雨后街景](../experiments/evidence/bearings/runs.json)|8|34,334|10,579|1,161,734|8|
|[换店名和画风](../experiments/evidence/after-rain/runs.json)|6|25,825|7,365|795,813|6|
|合计|55|579,641|130,136|13,498,724|128|

加强油画笔触的一组受到大量逐笔 ID 回显影响。之后的同笔数测试只记回显字节数。Impasto 在动作列表中用简短回执返回笔数和首尾 ID，同批动作仍可通过引用编辑全部笔触。

## 基础工作流

| 使用者的目标 | 已验证的行为 | 可查证的记录 |
|---|---|---|
| 人类观看 Agent 画画 | 长批次出现暂存画面，异常时回退。断开后继续作画，重连能取到新版本。查看器只读，支持图层、取色、时间轴与父版本对比 | [观看说明](VIEWER.md)、[HTTP 测试](../tests/test_viewer.py)、[浏览器实测脚本](../benchmarks/browser.py) |
| 重画后仍可接手 | 3,000 笔树冠换成 2,000 笔，两笔独立高光的 ID、顺序与参数保持不变。跨会话撤销和重做后背景与树干的线性通道完全一致 | [三种观看条件各 3 次](canopy-workflow.json)、[可重开的工程](../gallery/canopy.impasto) |
| 交给人类继续编辑 | 六份原生工程的 PSD、ORA 内嵌合成均与 PNG 相同。在 Photoshop 24.5 中打开全部 PSD，并实测树冠移层、隐藏、嵌套组、中文名和蒙版 | [格式与实测](EXPORT.md)、[逐幅数据](handoffs.json)、[移层结果](photoshop.json) |
| 让现有 Agent 自主选择工具 | Python、CLI、可选 stdio MCP 共用同一工程。当前 MCP 默认 8 项，完整模式 23 项。实际子进程完成初始化和绘画操作。六次外部 Agent 局部修改均只新增一条修订，交付物独立解码通过 | [工具清单](TOOLS.md)、[MCP 客户端测试](../tests/test_mcp.py)、[外部试用](../experiments/reports/AGENT_TRIALS.md) |
| 可选地检查改画范围 | 《末班渡轮》从指定点的 31 个候选找到一笔与一个色块。小框因框外 273 个像素改变被拒绝，原工程摘要未变。扩大至眼睛后框内改变 1,179 个像素，框外 0 个，提交图与试画一致 | [局部试画](../examples/try_eye.ps1)、[试去数据](trace-eye.json) |
| 从空白画布画到分层成品 | [《锦池》](../gallery/koi.png)有 40,028 笔、23 个绘画层、3 个组、4 个蒙版和 52 个修订。末次修改提亮一处眼睛高光，框内 93 个像素改变，框外 0 个 | [工程](../gallery/koi.impasto)、[绘画程序](../examples/koi.py)、[实测](koi.json)、[其他作品](gallery.json) |

## 一轮优化的收益

[前后各三轮的测量](OPTIMIZATION.md)覆盖稠密和稀疏两种画布。4096 × 3072、16 个稀疏图层首次生成缩略图的中位用时从 705 ms 降到 84 ms，PSD 导出从 532 ms 降到 219 ms。2048 × 1536 满幅底色和 8,192 笔的图像，缓存合成结果读回从 14.05 ms 降到 5.34 ms。两种场景的显示、线性读回、图层和预览摘要与优化前一致。场景差异会影响加速幅度。

早期[命令行试用](../experiments/reports/AGENT_TRIALS.md)中，前 3 次有 2 次靠图层顺序推断标签。增加默认标签摘要和按名操作后又试 3 次，Agent 自报 CLI 调用次数的中位数从 32 降到 23。当时没有测量 token。后续六题对照有实际用量和软预算记录。专业画质盲评尚未开展。

## 如何复验

本轮通过 407 个 Python 测试、5 个 Rust 常规测试和 1 个 release 穷举测试。早期完整验收为 172 个 Python 测试。已安装 `.[dev]` 的 Windows 源码环境可运行以下检查，本机已具备所需依赖时可给第一条命令追加 `-Offline`。画室笔记和对照画廊的浏览器测试需要另装 `.[browser]` 与 Chrome，缺少时跳过。

```powershell
& .\scripts\check.ps1 -Benchmarks
openspec validate --all --strict
python scripts/studies.py check
```

检查包括 Rust 格式、Clippy、单测、release 构建、Ruff、pytest、画廊重开、精修脚本和早期三个外部 Agent 工程复核。`-Benchmarks` 增加 release 精确转换穷举、1 千至 10 万笔、4K、8K、九次树冠交付以及稠密和稀疏画布的读回与导出。数据写到 `.artifacts`，不覆盖文档中的历史测量。

若另装 `.[browser]` 与 Chrome，可在未使用的目录生成并检查[离线画册](../scripts/portfolio.py)。测试核对 ZIP 与磁盘上 31 个文件的摘要、六幅原图、首幅的三种下载与 PNG 新标签页，以及 1440、390、320 三种窗口宽度。`CHROME_BIN` 可以指定浏览器路径。

```powershell
.\.venv\Scripts\python.exe benchmarks/browser.py
.\.venv\Scripts\python.exe scripts/portfolio.py --output .artifacts/gallery-test
.\.venv\Scripts\python.exe benchmarks/portfolio.py --folder .artifacts/gallery-test
```

## 交付边界

- Windows 本机完成 CPU 渲染和浏览器实测。浏览器窗口宽度模拟了窄屏，未在真实手机或其他操作系统验收。基础安装只需 NumPy 与 Pillow，MCP、浏览器和 Photoshop 的实测分别使用可选依赖。
- PSD 和 ORA 保留可独立编辑的栅格层。Photoshop 重合成六幅图的 RGBA 平均绝对差为 0.33 至 2.63，最大单通道差为 73，取值范围 0 至 255。需要保留笔触、笔刷和历史，请交付 `.impasto`。PSD 导入和无损往返尚未实现。
- 试去只回答某些操作被拿掉时可见像素的变化。画面含义与修改范围由创作者判断。框外保护只检查当前合成 RGBA8。
