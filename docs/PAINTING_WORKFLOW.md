# 从绘画软件到 Agent 工作流

[接手与选稿实验](../experiments/reports/LONG_STUDIO.md) · [MCP 和工程历史实测](../experiments/reports/NATIVE_LOOP.md) · [Klad 版本与许可](KLAD_STUDY.md)

## 借鉴什么

| 传统软件中的做法 | Impasto 中要解决的动作 | 取舍 |
|---|---|---|
| [Procreate 参考窗口](https://help.procreate.com/articles/ZWopfZ-reference)可以在绘制细节时跟踪全画 | 把缩略图、变化位置和局部并在一张图里 | 画师明确请求才生成，位置用原画布坐标 |
| [Clip Studio Paint 导航器](https://help.clip-studio.com/en-us/manual_en/270_canvas/Navigating_the_canvas.htm)可在观察时翻转，[参考图](https://help.clip-studio.com/en-us/manual_en/210_file/Import_reference_images.htm)可辅助取色 | 翻转、灰度和概括明暗时只转换观察图，源图取色不变 | 避免把查看操作写进工程历史 |
| [Photoshop 图层复合](https://helpx.adobe.com/photoshop/desktop/create-manage-layers/create-layer-compositions/create-and-manage-layer-comps.html)可保留多种显隐、位置与外观组合 | 从共同底稿产生多个候选，允许每个候选单独增加或改动笔触 | 选稿采用实际结果，避免依赖随机绘制重跑 |
| [Krita 快照](https://docs.krita.org/en/reference_manual/dockers/snapshot_docker.html)方便比较。该手册提示关闭前需另存以保留快照 | 允许临时比较，也可把可编辑候选交给新进程 | 同时报告保存、重开与复用缓存的成本 |
| [Photoshop 历史记录画笔](https://helpx.adobe.com/photoshop/using/tool-techniques/history-brush-tool.html)可以按位置从历史状态取回内容 | 旧笔恢复与按选区恢复分开提供 | 仍有稳定 ID 时保留笔触参数。需要精确取回一小块时说明像素化边界 |

按上述公开手册研究交互思路，独立设计接口。未引入这些软件的代码、笔刷或素材。使用者仍可用普通 Python 组织绘画。

## 哪些重复劳动值得减少

- [林中改光](../experiments/reports/DAYBREAK.md)的两位画师自己写了方案函数，尝试从旧文件覆盖已有工程时均遇到版本保护。候选需要能跨进程保留，原稿也要能拒绝过期采用。
- [六题三轮](../experiments/reports/SIX_SCENES.md)中，最后的脚本重跑后有 5 个中间版本和画师当时看到的图不一致。新实验逐轮继续原工程，保存当时画师实际看到的 PNG，单独验证历史。
- [林中小径](../experiments/reports/FOREST_PATH.md)接手时，一位画师逐层搜索光晕。按位置找笔和看图层要保留短入口。已有的试画、局部检查工具不因出现新接口而要求每次调用。

## 一次具体的取舍

[车站换光](../experiments/reports/NIGHT_SHIFT.md)里，Klad 画师读出所选图层、比较旧值并批量提交颜色，手提箱逐笔保留。Impasto 第一位画师也尝试了这个办法，但只比较了最像灯光的那一层。其余两层一共六笔没换到。

由此加入显式换稿。程序能从共同底稿和两套候选推导哪些层不同，画师只需说明要从哪套换到哪套。程序保留无关的后续独立层，涉及重叠编辑时整次拒绝。图层属于哪艘船、反光应不应该移走，仍由画师决定。原始层级和输入条件不同，实测无法证明某个软件总能更准确地选笔。

[默认 MCP 浮标试验](../experiments/reports/HARBOR_SIGNALS.md)又给出一个更简单的情形。只有五笔单色时，两位画师都直接更新颜色。为这类临时比较，预览可以一次接收两至四组动作，只返回图片和顺序。需要保留随机结果或跨会话换稿时再显式保存候选。
