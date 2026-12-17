# 涌浪 · 让画师自己选工具

三个方向贯穿这轮实验。编程让画师自由创造技法，独立对象和历史让局部修改可回退，原位试画让画师少花步骤看见结果。时间、Token 和计算开销一起记录。

[旧版原图](../finals/breakers/baseline.png) · [新版原图](../finals/breakers/impasto.png) · [Klad 原图](../finals/breakers/klad.png) · [构图观察](WORLD_WITHOUT_REFERENCES.md)

![从上至下，旧版、新版、Klad](../evidence/breakers/comparison.png)

## 方法

三个独立 gpt-6.3-astra 子 Agent，从透明 960×640 画布各画六轮，每轮保存原生版本、查看 PNG 再继续。题目为横幅厚涂油画《涌浪》，透明的海浪正要卷破，远处有一座红色灯塔。无人。要求油彩肌理、水体和光，其他内容、构图、技法自由。禁止外部参考、图像生成、扁平化和直接写像素。未指定要用哪些工具，未做审美评分。

旧版为 590ced8，新版含 4970773 的笔刷、沿路径绘制和试画功能，shade 的 box 和相关文档在实验后补齐。两组均用 Python SDK 和各自速查，Klad 1.0.4 用 CLI 和配套文档。画师可以自己写辅助函数。每组仅一次，三图的差异同时包含构图、选笔和操作策略。

## 实际采用情况

新版画师将 palette_knife 设为辅助函数的默认笔刷。第 4 至 6 轮用了 1,051 笔 relief_stroke。第 5 轮用 find 在“玻璃内壁”层定位并删除了 19 条旧笔迹。未观察到 fan、wet_push、try_brushes、follow_stroke 主动调用。Klad 画师用 apply、压力曲线及分层绘制，报告短墨线收尖问题，后续改用 chalk 和 oil-load。旧版画师用渐变、选区、浓油、干刮和双色厚涂。

- 新版厚涂按单笔局部高度场的梯度计算受光。方向和光影烘焙到独立透明位图，可移动或删除，改光要重画。多笔间不累积高度。笔径最小 1 像素，画师在辅助函数中加入下限。
- [试笔示例](../evidence/breakers/light.png)由审计程序生成。依次为原图、旧双色厚涂接口、零高度、上方光、下方光、刮刀。试画不改变原工程。
- 普通渐变支持 box，多色渐变以前不支持。旧版画师遇到这一差异后换用普通渐变。现在两者都能限制范围，可与当前选区叠加。

## 两个同图对照

从第三稿重跑后三轮，逐轮逐像素一致。将重跑记录的路径、双色、种子、光向、透明度与尺寸重新渲染，通过位置和 RGBA 哈希匹配工程内全部 1,051 个局部资产。只把高度设为零，其他操作、层序不动。左为[零高度](../evidence/breakers/flat.png)，右为新版原图。

![高度对照](../evidence/breakers/height.png)

另一份独立副本保留原厚涂，将匹配新刮刀的 4,623 笔换成旧 flat。保留路径、笔径、种子、颜色、不透明度与层序。左为[旧平笔](../evidence/breakers/legacy.png)，右为新版原图。

![刮刀对照](../evidence/breakers/matched.png)

按预乘 RGBA 任一通道相差至少 16 计，前者改变 [1.89%](../evidence/breakers/height.json)，后者改变 [9.75%](../evidence/breakers/swap.json)。百分比只反映差异范围。

## 工程与用量

|六轮过程|普通笔触|独立厚涂位图|非缓存输入|输出|缓存读取|秒|
|---|---:|---:|---:|---:|---:|---:|
|[旧版](../evidence/breakers/baseline-rounds.png)|30,899|0|11,058|5,255|260,378|209|
|[新版](../evidence/breakers/impasto-rounds.png)|12,748|1,051|12,869|6,071|335,192|240|
|[Klad](../evidence/breakers/klad-rounds.png)|30,351|0|18,495|5,360|369,138|215|

[会话用量](../evidence/breakers/runs.json)仅含三个画师，软目标每组非缓存输入 17,000、输出 6,200，不限时。Klad 输入超出 1,495。各软件绘画操作的粒度不同。方法名来自命令文本，使用结论另查了工程和脚本。

[审计](../evidence/breakers/audit.json)重开 21 份工程，重渲染与留档一致。Impasto 额外完成 12 次历史回读。解压本机 experiments/projects/breakers.zip，运行 `python benchmarks/breakers.py 解压目录 --klad 路径/klad.exe`。包内 recipes.json 供本次高度对照使用，普通工程不会自动保存光照配方。
