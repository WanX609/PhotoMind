# 林中小径 · 规划、落笔与接手改稿

## 补测 · Klad 把时间花在哪儿了？

[左边移除覆画层，右边保留](../evidence/forestpath/klad-over.png) · [移除后的原图](../evidence/forestpath/klad-no-over.png) · [计时](../evidence/forestpath/paintover.json)

在第六稿副本中只移除 l17 BrokenColour 后重新导出。第五轮共增加 51,187 笔，单独的覆画层贡献 46,611 笔，全画最终 59,680 笔。这个对照展示整层的作用，无法单独归因于笔尖。

在第五稿副本去掉该层后重建，复跑 `paintover --sizes 28,13,6 --threshold 4 --brush oil-load --curve 0.68 --length 1,4`，同样生成 46,611 笔，耗时 49.052 秒，导出另用 0.832 秒。它沿原图色块分三档铺笔。Klad 随附 SKILL.md 有类似示例，可能影响选法。没有做移除提示的对照。

第四到第五稿间隔约 77 秒和 31 秒，差 46 秒，接近两边六轮总耗时差 45 秒。单次复跑可以解释这次差距的量级，无法推断两款软件的一般速度。

[旧版 Impasto](../finals/forestpath/baseline.png) · [新版 Impasto](../finals/forestpath/impasto.png) · [Klad](../finals/forestpath/klad.png) · [无参考绘画随笔](WORLD_WITHOUT_REFERENCES.md)

![从上至下为旧版、新版、Klad](../evidence/forestpath/comparison.png)

三位独立 gpt-6.3-astra 画师各从透明 960×640 画布作画六轮。题目为厚涂油画《林中小径》，森林深处有一间圆窗木屋，一条小径从画面底边通到门口，一棵醒目的白桦，无人。没有参考图，未指定方向、天气、技法和工具。第一步单独写 plan.json，第一稿时另存一份，打包核对两份一致。每组保存六份出图，工具日志确认两组 Impasto 各返回六次图片，Klad 返回五次，无法确认后者逐轮看完全部六张。

旧版为 20f0864，新版提前提供了 2ca78b8 中的 Python look、try_edit、accept 和速查示例，均由画师自由决定是否使用。跨层光晕查询是在接稿实验之后加的。Klad 1.0.4 使用随附 CLI 文档。画质由看图者判断。

## 计划与执行

[计划和实际坐标](../evidence/forestpath/landmarks.json) · [编号对照图](../evidence/forestpath/layout.png)

|偏移，单位像素|圆窗|门槛|小径入口|白桦接地点|
|---|---:|---:|---:|---:|
|旧版|0|1.1|12.6|3.1|
|新版|0|0|9.0|12.3|
|Klad|0|4.2|0|12.0|

按画师的造型代码手工提取圆窗外圈中心、门槛或首级台阶中心线、路径在 y=640 的插值位置、主干最后一个中心线控制点。计算与计划的直线距离，小径只比较横坐标。画笔宽度、覆画和草丛遮挡可能让可见中心偏离这些锚点。尤其白桦基部只有近似位置，表中小数表示计算结果。

## 工具采用

新版原画师没有调用 look、try_edit、accept。再让两位没见过工程的画师用同一新版 SDK 分别接手两幅 Impasto 成稿，任务是圆窗连框和窗棂上移约 8 像素，灯光改冰蓝，其余保持。均直接查找、变换、更新颜色，未用上述三个新接口。可用的三个会话里主动采用为 0/3。任务给定明确位移和颜色，试稿需求可能较弱。

![左原右改，上排接旧版、下排接新版](../evidence/forestpath/handoff.png)

上排改了 7 个窗体对象和 2 层光晕，下排改了 7 个窗体对象并保留暖色环境光。[变化像素](../evidence/forestpath/edits.json)分别为 8,582 和 3,470。第一位画师为找光晕遍历了各层。事后复测 `c.find((591,258,597,262),kind="shade")` 一次返回 entry 和 sun 两层光晕。默认查询范围保持不变。

[多区域观察](../evidence/forestpath/look.png)和[单独试移光晕](../evidence/forestpath/trial.png)由审计程序生成，未计入主动使用。试稿可单独存盘，回看后用 accept 直接采用，保留实际笔迹和 ID。原稿版本发生变化时拒绝采用。详见[速查](../../docs/QUICK_PAINT.md)。

## 时间与用量

|会话|非缓存输入|输出|缓存读取|秒|
|---|---:|---:|---:|---:|
|[旧版六轮](../evidence/forestpath/baseline-rounds.png)|10,986|5,209|233,266|206|
|[新版六轮](../evidence/forestpath/impasto-rounds.png)|11,197|5,535|234,879|209|
|[Klad 六轮](../evidence/forestpath/klad-rounds.png)|18,089|5,697|377,285|254|
|接旧稿|5,026|789|172,800|47|
|接新稿|5,407|807|173,971|51|

[原始用量](../evidence/forestpath/runs.json)仅含绘画和接稿会话。三位原画师软目标非缓存输入 16,000、输出 5,800，不限时。Klad 输入超出 2,089。方法名由工具调用文本统计，另查画师脚本。不同软件的文档和调用方式不同，单轮用量不能外推为固定成本。

本机解压 experiments/projects/forestpath.zip，执行 `python benchmarks/forest.py 解压目录 --klad 路径/klad.exe`。共 21 份主实验和 4 份接稿快照重开后与留档 PNG 一致，Impasto 另核对 14 次历史回读。[审计数据](../evidence/forestpath/audit.json)
