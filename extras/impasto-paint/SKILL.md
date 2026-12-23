---
name: impasto-paint
description: 用 PhotoMind 从空白画布逐笔绘画，或精修已有 .photomind 和 .impasto 工程，按需交付带历史的原稿、分层文件和成图。
---

## 选择入口

默认无头绘画。用户要求现场观看时，在 Windows 用 `photomind new "标题" 1800 1200 --watch <PhotoMind.exe路径>`，按需要换尺寸。等 `watch=ready` 后打开返回的 `project` 落笔。已就绪就复用，失败时保留原工程。

- 大量落笔时直接用 Python 的 `from impasto import Canvas`。`c = Canvas(1200, 900)` 创建透明画布，`c = Canvas.open(path)` 继续已有项目。
- 命令行用 `impasto reference index` 看名称，已知动作可直接查 `impasto reference stroke`。接手已有工程用 `impasto info FILE`。MCP 对应 `painting_reference` 与 `info`。

## 画与改

- 依据画面选择技法。可以先用 `c.stroke([(x,y,pressure), ...], color, size, brush="filbert")` 试一笔。压力在 0 到 1 之间，笔宽用原画布像素。`c.strokes` 接受多笔数组，`c.batch` 组织可独立重画的一组。批次外的手工修饰单独保留。
- 判断构图可看小图，判断边缘和用色再看局部。`c.snapshot()` 固定底图，`c.sample` 读实时颜色。CLI 或 MCP 返回的 `frame` 可以原样用于局部落笔和取色。
- 精修先查图层与标签。只知道坐标时可用 `probe`，再用 `without` 试去候选。`c.draft()` 或 `preview_edit` 可先看修改结果。范围明确时，提交可带 `within` 检查框外的可见像素。修订冲突后重新观察。
- `c.save("work.photomind")` 保留历史和笔刷。`c.export_info("psd")` 检查分层损失，同一修订可导出 PSD 与对照 PNG。交付前重开工程，核对局部修改和整体外观。
