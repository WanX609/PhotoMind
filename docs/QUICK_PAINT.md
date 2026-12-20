# Impasto 绘画速查

```python
from impasto import Canvas, reference
c = Canvas(864, 576)  # 续画用 Canvas.open("art.photomind")
with c.edit("灯光"):
    c.layer("light")
    c.stroke([(20,40),(90,42)], "#ffc879", 8, brush="oil")
c.save("art.photomind")  # 保存可编辑工程，默认返回 None
c.export("final.png")  # 图像另行导出
```

渐变默认铺满图层，局部用整数像素 `box=(左,上,右,下)`。单条路径可用点列或绝对坐标字符串，如 `"M10 20 Q50 4 80 40"`。要原位保存就打开目标工程，另存请用新文件名。

想直接看改动，用 `c.save("art.photomind", feedback="look").save("check.png")` 替代普通保存。已有图层用 c.activate(名字)，c.image() 看原图，c.find(box) 查笔，c.update 或 c.transform 改旧笔。

可选笔刷有 ridged_oil（油彩笔脊）、wet_oil（湿混）、dry_knife（干刮）、watercolor（水彩积边）、ink（净线）。用 `c.palette(box)` 取色。多方案对照、换色和恢复局部见 [改稿速查](QUICK_EDIT.md)。

用 `reference("index")` 看名称，`print(reference("stroke","path","oil"))` 查签名、坐标和笔刷。试画用 `d=c.draft()`，在 d 上做一次编辑，看过 `d.image()` 后可用 `c.accept(d)` 采用。[按需工具](PAINT_TOOLS.md) · [复用自己的 Python 技法](KIT.md)

`reference("guides")` 列出可选笔记，`reference("guide:oil")` 只读油画一条。想沿已有色块铺笔，可用 `c.overpaint(budget=2500, threshold=8)`。细笔优先补色差和空隙，`focus=(左,上,右,下)` 可只让最后一档画在重点区域。默认在独立层，记得在其上另建层补细节。

Windows 管道里读中文笔记可直接用 `impasto guide oil`。通过 Python 打印时，若出现乱码，使用 `python -X utf8 -c "import impasto; print(impasto.painting_guide('oil'))"`。
