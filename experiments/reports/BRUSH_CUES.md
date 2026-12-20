# 看见笔迹会改变选笔吗

[盲看四幅灯塔](../gallery.html?blind=1#cues) · [四支笔的试色](../evidence/brush-cues/tips.png) · [四幅并排](../evidence/brush-cues/overview.png)

三位先拿到文字信息的画师里，两位看到试笔图后交换了岩石与浪花用笔。第四位只看试笔图也选了相同的组合。这个小实验支持把真实笔迹预览放在画师随时能用的地方。

![同一渐变底上的 A、B、C、D 试笔](../evidence/brush-cues/tips.png)

四个独立 gpt-6.3-astra 会话，各画一张 432×288 的「雾中的白色灯塔，浪花拍上岩石」。按雾、岩石、浪花、塔轮廓的顺序选笔，可以重复。前三人各自只看一类提示，先写下选择，看到编号图再决定是否改选。第四人直接看图。画师通过 A 到 D 调用笔刷，可以用形状铺底，作画后都看了成稿。

|可见提示|看图前|看图后|工程记录的 A / B / C / D 落笔次数|
|---|---|---|---|
|笔名|A B C D|A C B D|31 / 123 / 203 / 6|
|一句笔迹描述|A C B D|A C B D|24 / 150 / 80 / 13|
|物理与渲染参数|A B C D|A C B D|19 / 88 / 143 / 10|
|只有图|未预选|A C B D|17 / 81 / 96 / 13|

A 为 watercolor，B 为 dry_knife，C 为 ridged_oil，D 为 ink。试笔图从同一底稿出发，每支笔经过相同的三条路径。四个工程解压重绘后与成稿逐像素一致。计数取自工程中的笔刷记录，未把形状算成笔刷，也没有仅凭笔刷反推每笔的语义。

![上排为笔名、短描述，下排为参数、只看图](../evidence/brush-cues/overview.png)

每组仅一人，顺序固定，第一轮 A B C D 可能受题目次序影响。看图是实验要求，不能作为主动调用新接口的证据。本题只测试 Impasto，未比较 Klad 或评定画质。实际产品将试笔合入现有 MCP `preview`，无需多注册工具。使用方法见[接入说明](../../docs/INTEGRATION.md)。

[完整提示条件](../evidence/brush-cues/conditions.json) · [预选、改选和重放](../evidence/brush-cues/replay.json) · [会话用量](../evidence/brush-cues/runs.json) · [工程存放](../projects/README.md)
