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

用 `print(reference("stroke","shade","oil"))` 只查需要的签名。试稿、采用候选、选区与其他笔刷见[按需工具](PAINT_TOOLS.md)。可用[Kit](KIT.md)把自己的 Python 函数组成可撤销、可复用的绘画工具。

`reference("guides")` 列出可选笔记，`reference("guide:oil")` 只读油画一条。想沿已有色块铺笔，可用 `c.overpaint(budget=2500)`。默认在独立层，记得在其上另建层补细节。
