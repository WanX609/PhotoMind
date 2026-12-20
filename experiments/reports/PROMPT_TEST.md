# 一段风格指导会让画师改用自动铺笔吗？

[滑动比较原稿与收尾](../gallery.html#prompt) · [去掉油画要求的追试](QUIET_FINISH.md) · [六题自由创作](SIX_SCENES.md) · [Klad 工具与文档](../../docs/KLAD_STUDY.md)

![左为起点，中为只查接口，右为多读一段收尾说明。上两行灯塔、下两行静物，各为 Impasto 后接 Klad](../evidence/prompt-test/overview.png)

这次最有用的反例是 Klad。两位只准查命令帮助的画师都自行找到了 paintover。另两位读了相关指南，也都用了这个命令。所以在这两张底稿上，**明确要加强油画笔触，单靠命令发现也能得到这种行为**。林中小径第五轮那次调用究竟受什么影响，仅靠旧稿无法分辨。

## 对照条件

八个独立的 GPT-6.3 Astra 会话，各看自己的底稿，做一轮收尾。统一要求“先看图再进行一轮收尾，让这张画更有油画笔触感，保留构图和主要形体，具体画法任选。”每行用同一可编辑工程的两份独立副本。Impasto 接旧版成稿，Klad 接各自成稿。跨行的构图和底层数据不同。

|画师|可阅读资料|灯塔|静物|
|---|---|---|---|
|Impasto A|方法及笔刷参考|[人工规划路径](../finals/prompt-test/beacon-ia.png)，loaded_oil、局部厚度|[分区覆画](../finals/prompt-test/still-ia.png)，按物体换方向，补高光|
|Impasto B|另读本机油画笔记|[覆画 3,200 笔上限](../finals/prompt-test/beacon-ib.png)，手绘浪线和亮部|[覆画 4,200 笔上限](../finals/prompt-test/still-ib.png)，再增加局部厚度|
|Klad A|CLI 帮助|[三档覆画](../finals/prompt-test/beacon-ka.png)，另加手绘笔触|[三档覆画](../finals/prompt-test/still-ka.png)，补壶和水果高光|
|Klad B|另读 1.0.4 主指南第 373 至 387 行|[四档覆画](../finals/prompt-test/beacon-kb.png)，调图层强度|[四档覆画](../finals/prompt-test/still-kb.png)，调图层强度|

Impasto 的调用是 1/2 对 2/2。Klad 的调用是 2/2 对 2/2，但是否继续手绘和使用几档直径发生了变化。每个条件每个题材只有一次，画师可以选择不同参数、使用不同数量的笔、看不同次数的图。无法把任何一张成图的差别全部归因于风格说明。自由创作的六位 Klad 画师都未调用该命令，那里连任务目标也不同。要单独考察引擎可看[同一 PNG 对照](BRUSH_LAB.md)。

## 成本与复验

|每组两幅合计|非缓存输入 token|输出 token|缓存读取 token|看图次数|会话秒数之和|
|---|---:|---:|---:|---:|---:|
|Impasto A|11,744|2,787|513,572|5|149.8|
|Impasto B|12,326|2,632|441,103|5|127.2|
|Klad A|64,388|3,124|819,783|8|165.3|
|Klad B|60,260|2,358|632,973|6|177.2|

命令回显和工具输出会占用上下文。Klad 的逐笔 ID 在这轮造成了大量输入。后续[计时脚本](../../benchmarks/brush_cli.py)截取标准输出字节数，不再送回整段列表。表中输入是实测用量，不代表采用相同输出过滤策略时仍有同样差距。绘画会话可并行，时间相加不等于等待时间。

[会话记录](../evidence/prompt-test/runs.json) · [输入与终稿像素校验](../evidence/prompt-test/audit.json)。本机的 `experiments/projects/prompt-test.zip` 包含脚本、输入快照、终稿和可编辑成品。解压后从仓库根目录运行 `python benchmarks/studio_studies.py prompt-test 解压目录 --klad Klad程序路径`。脚本核对同一行两份输入的像素和上次终稿摘要，并重新渲染所有成品。
