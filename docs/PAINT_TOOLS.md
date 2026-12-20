# 按需绘画工具

[最短示例](QUICK_PAINT.md) · [MCP 入口](TOOLS.md)

风格和技法可用 `reference("guides")` 看目录，按需读一条，如 `reference("guide:watercolor")`。基础铺色后可用 [overpaint](SDK.md#从底稿沿色块铺笔) 自动顺色块铺笔。

水彩试 `c.stroke([(20,60),(120,80)], "#26699a", 40, brush="watercolor", pooling=.85)`。积色作用于一次提笔后的整条轨迹，wicking 控制纸面吸收造成的轮廓起伏。柔和边缘可用 wash。大面积侧锋可用 charcoal，单线可用 pencil。

想保留可改参数的油彩脊线可用 `brush="ridged_oil", relief=.7`。小直径时脊线会减弱。已有画面上试笔可直接用 `c.try_brushes([(40,80),(180,50)],"#ce7b42",36,["loaded_oil","ridged_oil","wet_oil"]).save("tips.png")`。

按需看图、试画、修改（在 edit 外调用）：

- `c.look((30,40,160,190),(310,80,490,240),grid=40).save("areas.png")` 一张图看全局与放大局部，最多四框。坐标用原画布像素，网格可省略。
- `c.try_edit(lambda d:d.transform(ids,translate=(8,0)),keep="a.photomind").save("try.png")` 看原图、试稿、差异，自动裁变化区。也能传自写绘画函数，在 d 上直接画多笔。keep 可省略，指定时用新文件名。
- 看完想采用时重新打开原稿，`c.accept("a.photomind"); c.save("art.photomind")`，精确保留试稿，一次撤销。原稿版本须与试画起点一致。

```python
from impasto import Canvas, reference
c=Canvas.open("art.photomind")
v=c.version
with c.edit("灯光"):
    c.layer("light")
    c.stroke([(40,50,.2),(60,62,1),(90,90,.1)],"#ffc683",6,brush="silk",opacity=.8)
c.save("art.photomind")
```

- 坐标为画布像素，颜色 #rrggbb 或 #rrggbbaa。用 `print(reference("shade","ribbon","gouache"))` 查选定接口与笔刷。图层可用唯一名字，c.activate("light") 切换，c.layers() 看列表。
- 形状与光影。c.polygon([(0,0),(0,20),(30,0)],"red")，c.ellipse(cx,cy,rx,ry,color)，c.gradient(start,end,color1,color2)，c.shade(start,end,[(0,"#ffbb88"),(1,"#ffbb8800")],radial=True,aspect=.6,smooth=True)。`with c.inside("light",feather=1):` 限制新增笔触。SVG 绝对路径可用 impasto.geometry.path("M0 0 Q5 4 20 0") 转点列。
- 笔触。stroke 支持 xy 或 xy压力，笔刷有 ink、silk、gouache、airbrush、soft。可用 ribbon 画有宽度变化的笔束，broken_stroke 断笔，flow_fill 排笔。笔触、形状会返回 ID。
- 油画。stroke 可选 brush="oil"、"loaded_oil"（浓颜料）、"wet_oil"（同层湿混）、"dry_knife"（干刮）。`ids=c.impasto([(10,20),(60,35)],"#ba6139",24,secondary="#f8cd76",relief=.6,ridges=3,seed=8)` 沿 XY 或 SVG 路径拉出双色厚涂，返回底笔和脊线明暗笔 ID。relief 0..1，ridges 0..12。
- 查询。盒子左上右下，右下不含。 `q=c.find((10,10,100,100),layers="light",size=[1,9]); print(q)` 看笔触与色块，q.ids 与显示行对应，可按 color、tolerance、opacity、shape、brush 筛选。visible=True 逐笔试去，较慢。默认一页12项，offset=q.next 翻页，None 为结尾。c.inspect(id) 取细节。
- 选中预览。`c.preview_selection(q,box=(10,10,100,100),indices=[0],variants=[dict(translate=(4,0))]).save("check.png")` 看原图、编号高亮、试移。可省略 indices 或 variants，最多16项、4个方案，不改原稿。
- 渐变端点控制颜色，默认覆盖全层。只画下半幅水面可用 `c.gradient((0,320),(0,640),"#cc9966","#263547",box=(0,320,960,640))`，范围与当前选区相交。用 `c.operations("Water",details=True)` 查看包括渐变在内的操作。
- 试笔。编辑块外 `c.try_brushes([(20,60),(160,42)],"#f2d69b",24,["fan","palette_knife","wet_push","relief_stroke"],box=(0,0,200,110)).save("tips.png")` 同底图试画，不落盘到工程。扇形、刮刀、湿推也可直接用 stroke。
- 有厚度的笔触。`c.relief_stroke([(20,60),(160,42)],"#eac578",24,height=3,light=(-1,-1,1))` 用局部高度计算照明，生成独立透明位图，能移动删除，改光需重画。沿已有笔迹或多边形画新笔用 `c.follow_stroke(id,"#fffada",3,offset=-2,span=(.1,.8),brush="silk")`，按弧长截段，向右画时负偏移朝上。
- wet_push 拖动同层已有颜料，透明空层无色可推。try_brushes 可传包含 brush 和设置的字典，裁切框只影响预览。relief_stroke 各笔高度独立，light 为朝向光源的向量，x 右 y 下 z 朝观察者，z 必须为正。
- 多色渐变 shade 也支持 box，可与 inside 同时用，取交集。
- 表格的 shape 列可以直接用于筛选，例如 `c.find(shape="polygon")` 查多边形。
- 改稿。c.update(id,path=新点列) 原位换笔触或多边形，笔触可传 preserve_channels=True 保留压力等。c.recolor 改渐变。c.delete(ids,detach=True) 同时解除被删对象标签。c.transform(ids,translate=(3,0)) 整体移动，c.push(ids,center,delta,radius) 局部推移。f=c.focus(box) 只选完整路径，f.image() 同框对照，f.trial((4,0)) 返回试稿。
- 查看。c.image(box).save("crop.png")，c.edit_report(v) 返回改到的图层和实际像素变化，c.review_versions().save("pair.png") 看多稿。
- `c.find(box,kind="shade")` 按起点找多色渐变与径向光晕，`kind="gradient"` 找双色渐变。颜色筛选对应首色。普通 find 默认只找笔迹和多边形。
