# 人机接力与审阅

Windows 启用支持 `project.open` 的实时工作区后，在已保存的原稿中选择「交给 Agent → 创建审阅副本」。普通画布观看、直接交接和内置客户端仍沿用原流程。无头使用无需插件或窗口。

- 在预览上拖框，或输入画布像素的左、上、右、下边界。右、下边界不计入。蓝框限制可改范围，红框保护区域，黄框添加批注。添加完标记再创建副本。
- 工作稿与同名 `.review.json` 放在原稿旁边。只把工作稿交给编辑者，保留原始任务记录用于核对。两份原生工程均可独立重开，批注不进入绘画或导出。
- 编辑者每完成一个阶段就保存。停止当前写入者会保留最后成功保存的内容，并丢弃未完成的批次。尚未保存的内存内容没有恢复保证。连接在确认前中断时只提供副本。桌面未保存的内容需要先保存再交接。
- 编辑者结束写入并关闭工作稿后，在原稿中选择「交给 Agent → 审阅 Agent 改稿」。核对任务、图层、保护区和变化像素，拖动分隔线比较版本。取消会保留工作稿。采用后手动保存，可一步撤销整轮。继续交接时从新版本重新创建工作稿。

## 无头流程

```python
from impasto import Canvas
from impasto.review import issue, inspect, accept

source = "poster.photomind"
owner = Canvas.open(source)
request = issue(source, owner.version, task="标题左侧加橙色圆点",
                layers=[owner.layer_id("标题")], within=[0, 0, 400, 180],
                protect=[[300, 0, 400, 180]],
                notes=[{"box": [20, 20, 70, 70], "text": "对齐左边距"}])
work = request["project"]

# 编辑端可单独运行，只需要工作稿和 request["brief"]。
agent = Canvas.open(work)
agent.autosave(work)
with agent.edit("标题圆点"):
    agent.ellipse(45, 45, 12, 12, "orange", layer="标题")

report = inspect(source, work, preview="compare.png")
print(report)
# 审稿人看完对比图并明确同意后，才调用 accept(source, work, report["ticket"])。
```

CLI 使用相同的校验。任务文件最小内容为 `{"task":"更新日期"}`，可附加示例中的 layers、within、protect 和 notes。已有客户端可以直接用 SDK、CLI 或 MCP 编辑工作稿。

```sh
python -m impasto handoff poster.photomind --issue task.json --base REV
python -m impasto handoff poster.photomind --inspect WORK.photomind --preview compare.png
python -m impasto handoff poster.photomind --accept WORK.photomind --ticket TICKET
python -m impasto undo poster.photomind --base ACCEPTED_REV
```

## 校验边界

工作稿走原有 SQLite 一致性备份和续稿检查。采用前校验文档身份、保存令牌、父版、历史记录、绘画顺序和计时。CLI 再核对审过的工作稿保存令牌和版本摘要。桌面使用内存中已审的试稿。最终状态作为一次原生编辑进入原稿，中间保存、撤销分支和详细时间线留在工作稿。原稿更新后保留两份文件，不自动合并。

指定层按 ID 校验可编辑内容，包含隐藏层。限制区域或指定层时不接受层树或标签变化。区域限制还比较合成图与变更图层的原始 RGBA8 像素，拒绝更改蒙版和图层属性。像素校验针对交回时的结果，无法证明以后移除某一笔、调整遮挡关系或改变输出精度时仍完全一致。调整画布尺寸、附件或工程色彩设置请另行处理。

任务文件的内容摘要用于发现错配。交接没有隔离同一账户的文件写权限。有权直接改原稿的程序仍可绕开审阅。给不受信任的客户端只提供隔离的工作稿和指令，收回时保留原文件名和本机任务记录。
