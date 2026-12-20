# 退潮以后

[查看高清成稿](../finals/stranded-ship/退潮以后.png) · [船艏局部](../evidence/stranded-ship/head.png) · [旅人与绿洲局部](../evidence/stranded-ship/traveller.png)

旧船还朝着落日扬帆，走到它身边的最后一位乘客却是徒步来的。船首金色圆雕和天上的太阳相互呼应，远处的水面只够映下几棵枣椰树。

## 目的与条件

本画检验两件事。半埋船腹之后，能否让人同时看清搁浅的大船、干河床和远处的绿洲？一份画稿同时交给两位编辑，各自改动后，较早打开的副本能否覆盖已更新的稿子？

用本机 PhotoMind 的 Python 接口从空白画布起稿。底色、路径、木板、破帆、索具、旅人和沙粒均用 Canvas 原生操作绘制，未导入底图或使用图像生成服务。笔触随木板、帆布和岸线走向变化，局部叠加刮刀和带笔脊的油彩。每轮保存主稿后观察导出图，下一轮重开工程继续画。

## 十轮主稿

| 轮次 | 观察与修改 |
|---|---|
| [一](../evidence/stranded-ship/01.png) → [二](../evidence/stranded-ship/02.png) | 暮色中日轮过淡，提亮太阳，用暗崖围出一条通向远方的亮缝。 |
| [三](../evidence/stranded-ship/03.png) | 在亮缝右侧画一小片青绿水面，枣椰剪影映在水中。 |
| [四](../evidence/stranded-ship/04.png) → [五](../evidence/stranded-ship/05.png) | 在破口露出船肋，把过于整齐的舷线打断，给艏柱加金翅鱼雕和索具。 |
| [六](../evidence/stranded-ship/06.png) → [七](../evidence/stranded-ship/07.png) | 大块帆布撕开，让天空从中穿过。船底全露时像靠岸，改用积沙压住艉部和龙骨，留出破舱。 |
| [八](../evidence/stranded-ship/08.png) | 以旅人的高度给出船的尺度，近景加上碎石和耐旱草木。 |
| [九](../evidence/stranded-ship/09.png) → [成稿](../finals/stranded-ship/退潮以后.png) | 将围巾调到和旗子同一风向，压暗脚印。新加的沙光挡住旅人的腰部和船雕，于是把旅人层提到上方，并移除覆盖圆雕的 30 笔。 |

## 同稿交接试验

在第八轮保存后，以 IMPASTO_LIVE=0 同时打开主稿两次。两个会话均从第八轮独立修改。主稿校正风向和夕照，另稿尝试[暮紫色调和横过干河床的水光](../evidence/stranded-ship/alternative.png)。水光削弱了干河床的辨识度，最终保留暖金色方案。

主稿先保存，另一个会话随后写回同一文件，触发 ConflictError。被拒绝前后主稿的 SHA-256 相同。另稿转存为独立工程，分别重开两份文件，版本均与各自保存的版本一致。第十轮重开主稿继续修订，检查父版本仍是第九轮主稿。[交接记录](../evidence/stranded-ship/handoff.json)

## 交付与局限

主稿 2400 × 1500，共 10 次命名编辑、19 个图层、43,609 个绘制动作，另有初始空白版本。本机工作区下保留退潮以后.photomind 和暮紫海市-分支.photomind。新进程重开主稿后再次导出，PNG 文件和解码后的 RGBA 像素摘要均与交付图一致。[图层、版本与导出核对](../evidence/stranded-ship/verification.json)

这次模拟覆盖同一进程中的两个独立 Canvas 会话，以及一次跨进程重开。没有启动实时观看，也没有测试人手操作桌面端、并发抢锁或自动合并两份稿件。
