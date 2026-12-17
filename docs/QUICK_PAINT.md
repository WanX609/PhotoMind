# Impasto 绘画速查

```python
from impasto import Canvas, reference
c = Canvas.open("art.impasto")
with c.edit("灯光"):
    c.layer("light")
    c.stroke([(20,40),(90,42)], "#ffc879", 8, brush="oil")
c.save("art.impasto", feedback="changes").save("check.png")
```

渐变默认铺满图层，局部用 `box=(左,上,右,下)`。要原位保存就打开目标工程，另存请用新文件名。

画布像素坐标。feedback 可省略，preview 返回缩略图，changes 返回上次编辑前后和差异。已有图层用 c.activate(名字)，c.image() 看原图，c.find(box) 查笔，c.update 或 c.transform 改旧笔。

用 `reference("index")` 看名称，`print(reference("stroke","path","oil"))` 查签名、坐标和笔刷。试画用 `d=c.draft()`，在 d 上做一次编辑，看过 `d.image()` 后可用 `c.accept(d)` 采用。[按需工具](PAINT_TOOLS.md) · [复用自己的 Python 技法](KIT.md)

`reference("guides")` 列出可选笔记，`reference("guide:oil")` 只读油画一条。想沿已有色块铺笔，可用 `c.overpaint(budget=2500)`。默认在独立层，记得在其上另建层补细节。

Windows 管道里读中文笔记可直接用 `impasto guide oil`。通过 Python 打印时，若出现乱码，使用 `python -X utf8 -c "import impasto; print(impasto.painting_guide('oil'))"`。
