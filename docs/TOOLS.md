# Agent 工具入口与收拢记录

先看[绘画速查](QUICK_PAINT.md)。MCP 默认提供八项。用 painting_reference 查用法，create 新建，info 看工程，preview 看图，find 找笔，apply 修改，navigate 回退或前进，export 导出。需要改后看图时，直接在 apply 里选 feedback 为 preview 或 changes。默认只回执，重放同批次也只回执。见[接入说明](INTEGRATION.md)。

在 `preview` 传当前 revision 和 actions 即可临时试画。长动作在同一条 MCP 连接里用 `preview` 的 `actions={"try":[...]}` 试画，再用 `apply` 的 `actions={"accept":"返回的 trial"}` 采用，无需重复提交动作。也可比较多套候选、试笔或查看编号位置。要跨会话留稿，用 `apply` 暂存或采用候选。风格与技法按需查询，可在[画室](VIEWER.md#绘画提示词)编辑。CLI 或 Python 只看目录用 `impasto reference index` 或 `reference("index")`。只查动作或笔刷名可以指定 `actions` 或 `brushes`。

需要一边修改一边看局部时，可以直接给 create、apply 或 navigate 传 box。目标明确时用 `ids={"find":{"hue":"red"},"expect":3}` 匹配三笔，多一笔或少一笔均回滚。见[边改边看](INTEGRATION.md#边改边看)。

## 按需启用

启动 `impasto-mcp --root <目录> --full` 或 `python -m impasto mcp --root <目录> --full` 可恢复以下十五个入口。已有客户端若按名称调用它们，请在升级时加此参数。两种模式均可给 painting_reference 传 topics 查单项，或传 full=true 读长说明。读取说明不会注册工具。Python 和普通 CLI 仍保留原有能力。

|场景|收起的 MCP 名称|保留理由|
|---|---|---|
|笔刷与选区|try_brushes、preview_selection|校样和精确遮罩|
|局部观察|focus、review、sample、look|多区域比对、取色|
|定位与追踪|operations、inspect_mark、probe、changes|接手旧稿、查笔和追溯变化|
|候选|preview_edit、stage_edit、accept|需要隔离改动或交给别人选择|
|版本与交付|history、preflight|查历史、检查导出兼容性|

较早的[同一客户端实测](../experiments/reports/NATIVE_LOOP.md)的工具清单序列化为默认 4,875 字符、完整 13,481 字符。0.8 的[测量](../experiments/evidence/field-kit/tools.json)为 8,014 和 19,892。两种模式均保留读写标记和参数类型。客户端缓存、懒加载和分词会影响实际消耗。

[早期改光](../experiments/reports/DAYBREAK.md)中两位画师自行组织候选。[六轮换人](../experiments/reports/LONG_STUDIO.md)中两位画师主动使用了 SDK 的多候选接口。[浮标追改](../experiments/reports/HARBOR_SIGNALS.md)单独记录两位画师用默认 MCP 改稿的实际步骤。

[详细画法](PAINT_TOOLS.md) · [保存可复用的技法](KIT.md) · [桌面与 Agent 交接](MANUAL.md#分享画笔)

| 需要什么 | 给 `painting_reference` 的 `topics` | 接下来 |
|---|---|---|
| 找笔 | `["pens:金边"]` 或 `["techniques:金边"]` | 前者只列能直接试笔的画法，后者也可找需要额外参数的工具 |
| 取调用 | `["tool:tide"]` | 将返回的 `use` 放进 `preview` 或 `apply` 的动作列表，按需改 `params` |
| 做自己的工具 | `["authoring"]` | 按示例用 `create` 写入 `techniques/名字.json`。用 `compose` 组合时固定来源版本 |
| 查共享包 | `["packs"]`，再查 `["tool:tide:artist.tide.pmpack"]` | 按文件名选择工作区里的数据包。查看动作源码时才查 `technique:tide:artist.tide.pmpack` |

即使两个人使用同名工具，版本也可能不同。接手时保留 `use.revision`。版本变化后，先重新检查参数和效果，再决定要不要采用。
