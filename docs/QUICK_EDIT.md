# Impasto 改稿速查

|想做的事|短写法|
|---|---|
|查最近几稿、看改动前后|`print(c.recent_versions(6))` 从旧到新。`c.look(since=v).save("check.png")` 自动定位局部|
|藏起一层或几笔看底稿|`c.image(without="提箱").save("base.png")`。可混传图层名和笔触 ID，只影响这次观察|
|试两种方案，换进程接着选|`c.try_edit({"a":fn1,"b":fn2},keep="options.photomind").save("pair.png")`。函数只接收画布、直接画。重开原稿后 `c.accept("options.photomind",choice="a")`，再保存|
|只拿到候选工程|`d=Canvas.open("options.photomind")`，`print(d.summary()["choices"])` 看名字和版本。`d.review_versions().save("pair.png")` 依次显示底稿和各方案|
|选稿后又在上面画了，想换另一稿|`c.accept("options.photomind",choice="a",replace="b")` 把 b 换成 a，保留独立顶层和无关层的修改。方案涉及的层又改过会报冲突|
|找改过的笔|`q=c.find(box,since=v,limit=100)` 查新增或改过参数的对象，`print(q)` 核对后取 q.ids。还有下一页时用 offset=q.next|
|找散在不同图层的红笔|`q=c.find(box,hue="red",limit=16)`。先看 `print(q)` 或 `c.preview_selection(q,box=box)` 确认范围。色相容差默认 ±15°，不含近灰色|
|换色保留明暗|`c.tint(ids,"#259c99")`。保留每笔的原始灰度和透明度。`c.palette(box)` 取常用色|
|取回旧稿的一部分|`c.restore_marks(ids,v)` 恢复还在的笔。加 remove_new=True 可删所选中后来新增的笔。或用 `c.restore_region("ink",v,box)` 盖回该层旧像素，含透明。整层用 restore_layer_content|

落笔前记下 `v=c.version`。保存前用 `print(c.edit_report(v))` 核对实际改到的层、笔数净变化及合成像素。也可以用 `c.checkpoint("art.photomind",before=v)` 一起保存并拿到报告。可把版本 v 换成另一个已打开的同尺寸画布，例如 `c.look(since=other)` 和 `c.edit_report(other,within=box)["pixels"]["outside"]`。图层按来源和内容比较，全透明改动也会列出。

```python
from impasto import Canvas, reference
c = Canvas.open("art.photomind")
print([(l["name"],l["count"]) for l in c.layers()])
print(reference("stroke", "shade"))  # 按需查询方法签名或笔刷
```

坐标是画布像素，盒子为左上右下，右下不含。颜色支持 #rrggbb。以下操作自由组合。

框选为空时查看 `f.nearby`。它按层列出包围盒相交但未完整落框的候选数，可以扩大框或按层用 operations 细查。笔刷留白也可能命中。这些候选不参与试移。

需要连同渐变一起移动时，给 focus 加 `shading=True`。只检查两个控制点是否都在框内，渐变可能影响框外。可用 transform 变换它们，局部 push 和 mesh 仅支持笔触与多边形。

- 观察局部和图层。 `c.image(box=(20,20,120,100),max_side=256).save("detail.png")`。图层可用唯一名字。 `c.operations("ink",box=(20,20,120,100),limit=5)` 返回包围盒相交候选。 `c.inspect(id)` 有 points 等详细参数。
- 找旧笔。 `q=c.find((20,20,120,100),color="#886655",tolerance=12)`，用 `print(q)` 看简表，再取 `q.ids[0]` 等对应 ID。可加 `visible=True` 仅保留移除后框内像素会变的对象。即使结果为空也要看 q.next 是否还有下一页。
- 改色和笔径。 `c.update(ids,color="#886655",size=3)`，多边形没有笔径。渐变和局部光影用 `c.recolor`。用 `c.update(id,path=points)` 替换多边形或笔迹，笔迹可加 `preserve_channels=True`。用 `c.delete(ids)` 删除对象，有标签引用时显式传 `detach=True` 同步清理。
- 补画。 `c.activate("ink")` 后 `c.stroke([(25,30),(56,38)],"#952a44",3,brush="silk",opacity=.6)`。另有 polygon、shade、ribbon、broken_stroke、flow_fill。 `with c.inside("ink",feather=1):` 可限定新增笔触。
- 框选。 `f=c.focus((20,20,120,100))` 可指定 `layers=["ink"]`。 `print(f.groups)` 查看各层在 f.ids 中的切片 [start:stop]。 `f.image().save("area.png")` 显示全图、局部、临时隐藏所选后的局部。只选完整落框的笔触中心线和多边形，可能包含遮挡对象。
- 试改。 `d=f.trial((5,-2), scale=(.95,.95), angle=0)` 围绕框中心变换，可传 `ids=f.ids[:2]` 选子集，或 `d=f.trial((4,0),radius=22,origin=(50,52))` 局部推移。 `f.image(d).save("try.png")` 对比，采用则 `c=d`。也可直接用 c.transform、c.push、c.mesh。
- 图层属性用 c.configure，整体调色用 c.adjustment。多笔可以放在 `with c.edit("说明"):`。保存用 `c.save("art.photomind")`，预览用 `c.export("out.png")`，历史对照用 `c.review_versions().save("past.png")`。
