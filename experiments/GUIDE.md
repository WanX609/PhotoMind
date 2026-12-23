# 如何归档绘画实验

在仓库根目录用 PowerShell 执行以下命令。脚本只使用 Python 3.10+ 标准库，没有虚拟环境时也可用 Python 解释器直接运行。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py scripts/studies.py new morning-light
& $py scripts/studies.py check
```

用简短英文名替换 `morning-light`，以小写字母开头，可含数字和单个连字符。创建前会检查同名工作目录、成稿、过程目录、报告和工程包。继续已有实验时直接打开原目录。

|位置|放什么|
|---|---|
|`.artifacts/studies/morning-light/`|进行中的本机工作区。结项时按下方规则归档。|
|`experiments/reports/MORNING_LIGHT.md`|填写实验问题、对照条件、轮次、结果和局限，链接到支撑结论的文件。|
|`experiments/finals/morning-light/`|每幅成稿一张独立 PNG。不同画法可各留一张。|
|`experiments/evidence/morning-light/`|对比图、过程图、局部 PNG 和测量、审计、用量 JSON。|
|`experiments/projects/morning-light.zip`|需要保留可编辑稿时，按[工程说明](projects/README.md)手工打包。|

工作区、成稿目录、过程目录和报告由 `new` 创建。整理好后，在[实验索引](README.md)中加入报告、成稿和过程的相对链接。Git 不保存空目录，分享前请链接到实际归档的内容。早期报告沿用原名，改帆实验直接使用画廊底稿。

`check` 检查四类目录、文件位置和扩展名、每个成稿目录对应的过程目录，以及实验区 Markdown 行内相对链接和[离线画廊](gallery.html)图片、报告的目标是否存在。失败时打印路径并返回非零退出码。它不访问外网、不检查页内锚点或图片用途，也不要求有本机工作区和 ZIP。

精选对照可加入 gallery.html 内的 studies 清单。每行的 images 按展示顺序列出名称和文件相对路径，process 可链接过程拼图。只有同一底稿、坐标对齐的作品才启用 match，第一幅固定为底稿。成图沿用已有路径，无需复制。

工程包只收指定文件，路径相对于本次工作区。如 `python scripts/studies.py pack morning-light sketch.py 00.impasto 01.impasto 01.png`。命令保留相对目录、校验 ZIP，遇到同名包会停止。不要把整个 SDK、缓存或外部程序打包。对 .klad 等目录型工程须提供全部关联文件，解压后重新导出检查。

## 保留与清理

1. 创作期间在 `.artifacts/studies/<英文短名>/` 工作。可重新生成且丢失也无影响的文件放 `.artifacts/cache/`。不在缓存里保存唯一原稿。
2. 结项时先整理上表中的公开文件，使用 `pack` 保存可编辑稿，运行 `check`。大型私有交付按项目放 `archives/deliveries/<英文短名>/`，保留源文件、成片和校验清单。原始测量、脚本和过程稿按原相对结构归入 `archives/studies/<英文短名>/`。对外链接只指向已发布的文件。
3. 核对文件校验值并试开工程后再清理。已发布的下载包、仅本机保存的工程和历史备份分别管理。`archives/` 与工程 ZIP 默认不入 Git，请另做异盘备份。程序运行目录、更新源和用户工程不参与缓存清理。
4. 停止本次构建与测试，运行 `.\scripts\clean-cache.ps1 -CacheName morning-light` 预览 `.artifacts/cache/morning-light` 的路径和字节数，追加 `-Apply` 执行。多个会话共用工作区时只清理自己的目录。省略 `-CacheName` 会选中全部白名单缓存和桌面编译输出。脚本遇到链接或 Git 工作树会停止，其他目录默认保留。

## 多轮创作

继续上一次画稿时，用 `Canvas.open("art.impasto")` 打开原工程，每轮放进一次命名的 `edit`，保存后导出当轮 PNG。如果选择改脚本从空白重画，先把每次真正看过的稿子存成同名的一对文件，如 `01.impasto` 和 `01.png`。同一份源码也可按轮留副本。因为第三轮改掉了第一轮的代码时，新工程的第一条编辑记录可能已和原来看到的画不同。见[逐轮核对](reports/SIX_SCENES.md)。

仓库自带的局部改稿检查把各次副本放在 `.artifacts/guard-eye/`，精修和追溯示例分别留在 `.artifacts/retouch/` 和 `.artifacts/trace/`。

## 六轮原图同步对照

本机有 `experiments/projects/long-studio.zip` 和 Pillow 时，可运行 `python scripts/studies.py review long-studio`。双击输出的 `.artifacts/studies/long-studio/review/index.html`，或把整个 review 目录放到另一台电脑上观看。打开页面无需 Python，不启动服务。左右键切换轮次，按住 B 暂看上一稿，放大后上下键换画师。

目前这条命令适配本次 864×576 六轮实验。它使用本地 ZIP、`evidence/long-studio/review.json` 的对照分组、`package.json` 的压缩包摘要和 `replay.json` 的逐帧 RGBA 摘要。只读指定的 PNG，按内容去重，不解包或运行创作脚本。新实验可以沿用普通画廊。

## 本机历史资料

早期工作目录保留原路径。已整理的散落文件在 `.artifacts/history/`，其中 `performance` 为测量结果，`gallery` 为画廊检查，`interchange` 为 PSD 和 ORA，`previews` 为预览，`koi` 为锦鲤脚本，`scripts` 为其他试验脚本，`packages` 为历史构建与源码压缩包。基准结果集中在 `.artifacts/benchmarks/`，锦鲤旧图在 `.artifacts/history/koi/`。
