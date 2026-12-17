# Impasto 绘画速查

```python
from impasto import Canvas, reference
c=Canvas.open("art.impasto")
v=c.version
with c.edit("灯光"):
    c.layer("light")
    c.stroke([(40,50,.2),(60,62,1),(90,90,.1)],"#ffc683",6,brush="silk",opacity=.8)
c.save("art.impasto")
```

- 坐标为画布像素，颜色 #rrggbb 或 #rrggbbaa。用 `print(reference("shade","ribbon","gouache"))` 查选定接口与笔刷。图层可用唯一名字，c.activate("light") 切换，c.layers() 看列表。
- 形状与光影。c.polygon([(0,0),(0,20),(30,0)],"red")，c.ellipse(cx,cy,rx,ry,color)，c.gradient(start,end,color1,color2)，c.shade(start,end,[(0,"#ffbb88"),(1,"#ffbb8800")],radial=True,aspect=.6,smooth=True)。`with c.inside("light",feather=1):` 限制新增笔触。SVG 绝对路径可用 impasto.geometry.path("M0 0 Q5 4 20 0") 转点列。
- 笔触。stroke 支持 xy 或 xy压力，笔刷有 ink、silk、gouache、airbrush、soft。可用 ribbon 画有宽度变化的笔束，broken_stroke 断笔，flow_fill 排笔。笔触、形状会返回 ID。
- 查询。盒子左上右下，右下不含。 `q=c.find((10,10,100,100),layers="light",size=[1,9]); print(q)` 看笔触与色块，q.ids 与显示行对应，可按 color、tolerance、opacity、shape、brush 筛选。visible=True 逐笔试去，较慢。默认一页12项，offset=q.next 翻页，None 为结尾。c.inspect(id) 取细节。
- 表格的 shape 列可以直接用于筛选，例如 `c.find(shape="polygon")` 查多边形。
- 改稿。c.update(id,path=新点列) 原位换笔触或多边形，笔触可传 preserve_channels=True 保留压力等。c.recolor 改渐变。c.delete(ids,detach=True) 同时解除被删对象标签。c.transform(ids,translate=(3,0)) 整体移动，c.push(ids,center,delta,radius) 局部推移。f=c.focus(box) 只选完整路径，f.image() 同框对照，f.trial((4,0)) 返回试稿。
- 查看。c.image(box).save("crop.png")，c.edit_report(v) 返回改到的图层和实际像素变化，c.review_versions().save("pair.png") 看多稿。
