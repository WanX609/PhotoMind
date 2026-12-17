# Agent 工具入口与收拢记录

先看[绘画速查](QUICK_PAINT.md)。MCP 默认提供八项。用 painting_reference 查用法，create 新建，info 看工程，preview 看图，find 找笔，apply 修改，navigate 回退或前进，export 导出。需要改后看图时，直接在 apply 里选 feedback 为 preview 或 changes。默认只回执，重放同批次也只回执。见[接入说明](INTEGRATION.md)。

要先试画，给 preview 同时传当前 revision 和拟提交的 actions。默认入口不写工程。需要固化试稿时再用完整版的 stage_edit。风格与技法按需查询，可在[画室](VIEWER.md#绘画提示词)编辑。CLI 或 Python 只看目录用 `impasto reference index` 或 `reference("index")`。查多项时一个拼错的名称会带有建议，其余有效条目仍然返回。

## 按需启用

启动 `impasto-mcp --root <目录> --full` 或 `python -m impasto mcp --root <目录> --full` 可恢复以下十五个入口。已有客户端若按名称调用它们，请在升级时加此参数。两种模式均可给 painting_reference 传 topics 查单项，或传 full=true 读长说明。读取说明不会注册工具。Python 和普通 CLI 仍保留原有能力。

|场景|收起的 MCP 名称|保留理由|
|---|---|---|
|笔刷与选区|try_brushes、preview_selection|校样和精确遮罩|
|局部观察|focus、review、sample、look|多区域比对、取色|
|定位与追踪|operations、inspect_mark、probe、changes|接手旧稿、查笔和追溯变化|
|候选|preview_edit、stage_edit、accept|需要隔离改动或交给别人选择|
|版本与交付|history、preflight|查历史、检查导出兼容性|

[增加试画参数后的复测](../experiments/evidence/field-kit/tools.json)中，工具描述序列化默认 8,014 字符，完整 19,892 字符。通用提示关闭时，无参数参考回复为 777 字符，详细回复为 4,917 字符。[之前的测量](../experiments/evidence/daybreak/tools.json)留作对照。客户端的缓存、懒加载和分词方式会影响实际开销。

[两次改稿](../experiments/reports/DAYBREAK.md)都用了底层查询和修改，画师自行组织候选。样本来自 Python，不能据此统计 MCP 调用频率。下次记录哪些操作被反复手写、哪些入口需要临时开启、缺少它们是否导致返工，再决定是否恢复默认展示。

[详细画法](PAINT_TOOLS.md) · [用 Kit 创建自己的工具](KIT.md)。自定义工具由调用方显式导入，工程不携带自动执行逻辑，也不会扩充默认 MCP 清单。
