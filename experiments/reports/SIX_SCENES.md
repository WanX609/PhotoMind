# 六个题材 · 18 位独立画师

[打开对照画廊](../gallery.html) · [同稿提示实验](PROMPT_TEST.md) · [同图自动铺笔](BRUSH_LAB.md) · [无参考速写](BEARINGS.md)

![各行依次为灯塔、山谷、街道、湖畔、静物、拱门，左旧版、中新版、右 Klad](../evidence/six-scenes/overview.png)

|题目（三轮缩略图）|旧版 Impasto|新版 Impasto|Klad 1.0.4|新版主动选择|
|---|---|---|---|---|
|[灯塔与巨浪 · 油画](../evidence/six-scenes/beacon-rounds.png)|[旧稿](../finals/six-scenes/beacon-old.png)|[新稿](../finals/six-scenes/beacon-new.png)|[Klad](../finals/six-scenes/beacon-klad.png)|查油画笔记，第二轮覆画，另建层画灯室和细线|
|[秋日山谷 · 板绘厚涂](../evidence/six-scenes/valley-rounds.png)|[旧稿](../finals/six-scenes/valley-old.png)|[新稿](../finals/six-scenes/valley-new.png)|[Klad](../finals/six-scenes/valley-klad.png)|查油画笔记，全幅与下半区各覆画一次|
|[雨后街角 · 日系插画](../evidence/six-scenes/street-rounds.png)|[旧稿](../finals/six-scenes/street-old.png)|[新稿](../finals/six-scenes/street-new.png)|[Klad](../finals/six-scenes/street-klad.png)|用形状、渐变和笔触，覆画层不透明度降至 24%|
|[湖边村庄 · 水彩](../evidence/six-scenes/lake-rounds.png)|[旧稿](../finals/six-scenes/lake-old.png)|[新稿](../finals/six-scenes/lake-new.png)|[Klad](../finals/six-scenes/lake-klad.png)|查水彩笔记，wash 画山体和建筑，后续拉长水纹|
|[铜壶与水果 · 古典油画](../evidence/six-scenes/still-rounds.png)|[旧稿](../finals/six-scenes/still-old.png)|[新稿](../finals/six-scenes/still-new.png)|[Klad](../finals/six-scenes/still-klad.png)|查油画笔记，覆画后降低图层不透明度，局部加 relief_stroke|
|[石拱门 · 铅笔素描](../evidence/six-scenes/arch-rounds.png)|[旧稿](../finals/six-scenes/arch-old.png)|[新稿](../finals/six-scenes/arch-new.png)|[Klad](../finals/six-scenes/arch-klad.png)|查素描笔记，自行排线，用 pencil|

## 条件与行为

每组各六个独立 GPT-6.3 Astra 会话，无参考，864×576。每幅三轮，每轮导图后查看，可自行决定修改。提供相同的画题和限制，未指定画法。两版 Impasto 分别使用 19b0b17 与 66c978d 对应的 SDK 和速查快照，Klad 使用本机 CLI 及随附材料。只允许目标软件作画，Python 可组织操作。每组都是独立构图，画面不能作为某一功能的因果证据。

六位新版画师中，五位查询了单项笔记，四位调用 overpaint，共五次。其中街道画师未查风格笔记，山谷画师跨风格借用油画说明。速查和 SDK 开头展示了如何查笔记和覆画。这里的主动选择指任务没有要求采用，画师可以在查文档时看到用法。六幅 Klad 自由创作都未调用 paintover，包括两幅油画。加强油画笔触的[单轮收尾](PROMPT_TEST.md)出现了不同结果。

三份街景都有条纹雨棚、自行车和暖色橱窗。Klad 街景使用 2,354 个矢量节点，绘画笔触为零，另五幅各用一个绘画层。新版各有 5 至 11 层。数据只记录组织方式和动作，图层数、节点数与笔数不能直接衡量画质或改稿难度。

## 看过图后改了什么

下表合并第二、三轮的画师交接记录。可以点击上表的题名对照各自三轮。新增细节、修正位置、遮盖旧线、改源码重画都记作改稿，不能据此断言画师能用单笔编辑工具修好任意结构。

|题材|旧版|新版|Klad|
|---|---|---|---|
|灯塔|打散浪脊，补塔顶轮廓、撞礁雾和斜雨|补浪腹，重绘灯室和栏杆，末轮加底座、塔窗和雨丝|补前景海水、塔身细节、光芯与反射|
|山谷|加入木桥，补雪峰、暗松和桥面亮笔|分出桥墩和栏杆，补倒影、草石与波光|重画被遮挡的溪流和断开的桥面，加栏杆|
|街道|补窗内陈设，改穿过雨棚的窗框和悬线|调路缘透视，缩短穿棚电线，补树枝和水纹|添吊灯、车和涟漪，检查后移走树冠下误放的花盆|
|湖畔|修瓦纹遮挡，加深船底，补柳叶|换山体笔向和密度，把倒影圆斑拉成长水纹|补船桨、座板和接水暗影，发现穿墙屋檐后撤回再画|
|静物|将壶把悬笔收成卷饰，补反光和果肉纹|延长布褶，覆画后降低强度，加厚壶口亮部|衔接壶腹反光，连接壶嘴与壶口|
|石拱门|收窄台阶，添钟面、石缝、草和飞鸟|收回穿越右门柱的台阶，加深接触处，补行人|给悬空墙脚加基座，补台阶裂纹、草丛和柏树|

## 预算与复验

|每组 6 幅合计|非缓存输入 token|输出 token|缓存读取 token|看图次数|会话耗时合计|
|---|---:|---:|---:|---:|---:|
|旧版|74,262|22,893|1,738,744|18|829 秒|
|新版|81,112|23,062|1,801,841|20|794 秒|
|Klad|98,940|22,824|1,832,270|22|786 秒|

每幅软目标为非缓存输入 11,000、输出 3,500 token，无硬时限。各组均有超出，尤其文档检索和出错重试。六幅新版总非缓存输入高于旧版，未验证整场创作节省 token。Klad 的合计时间略短。时长来自各会话起止，含模型思考、查阅、尝试和渲染，任务并行，求和不代表实际等待。不同模型计费和缓存命中可能改变成本。

[用量记录](../evidence/six-scenes/runs.json)的 mentions 只标明调用文本中出现过的词。采用还按脚本和实际查询核对。[重开审计](../evidence/six-scenes/audit.json)记录所有 18 份终稿的像素摘要。[逐轮核对](../evidence/six-scenes/rounds.json)包含 54 张原始快照的摘要、与前一张的变化像素数，以及任一 RGBA 通道差超过 8 的像素数。每一轮相对于上一轮都有变化。

12 份 Impasto 工程最后三次命名编辑与过程图比较，36 张有 31 张直接吻合。[另五张复跑](../evidence/six-scenes/rerun.json)表明，旧版街景第二轮和拱门第一轮的脚本后来改写了旧段落。两份湖畔稿在不同轮次给屋檐、山脊和水纹传入不同参数。最终工程里的历史保存了最终脚本的执行过程。

已用当时参数[重建另外五份](../evidence/six-scenes/recovered.json)，并核对重开、撤销和重做后的像素。补存稿位于本机 `experiments/projects/six-scenes/`。它们保留可编辑的图层和笔触，重新生成的操作 ID 和时间戳与初次执行不同。Klad 仅核对 6 份终稿的独立重开，过程图按原始快照保存。

本机解压 `experiments/projects/six-scenes.zip`，用 `python benchmarks/studio_studies.py six-scenes 解压目录 --klad Klad程序路径` 核验。Klad 副本不含缓存。每幅先按画师实际使用的导出选项复验，再统一以保留原工程背景的 PNG 展示。轮次缩略图用画师实际保存的图。工程包未上传。
