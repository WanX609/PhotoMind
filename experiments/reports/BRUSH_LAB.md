# 同一底稿的铺笔、耗时和可编辑性

[打开滑杆对照](../gallery.html#brush) · [自由创作](SIX_SCENES.md) · [收尾提示](PROMPT_TEST.md) · [SDK](../../docs/SDK.md#从底稿沿色块铺笔)

![原图、Impasto 无保护、Impasto 细节保护 0.65、Klad。上排灯塔，下排静物](../evidence/brush-lab/matched.png)

## 先分开看两个问题

**比较外观。** 从[旧版灯塔](../finals/six-scenes/beacon-old.png)和[Klad 静物](../finals/six-scenes/still-klad.png)各取一张 864×576 的完整 PNG。两套程序导入后核对 RGBA，双图最大通道差都是 0。只执行铺笔，不加任何人工修饰。三档笔径 32、14、6，种子 29，数字相同无法保证两套算法的路径相同。

|来源|Impasto · protect 0|Impasto · protect 0.65|Klad · threshold 6|
|---|---:|---:|---:|
|灯塔|[6,000 笔](../finals/brush-lab/beacon-old-free.png)|[6,000 笔](../finals/brush-lab/beacon-old-guarded.png)|[16,819 笔](../finals/brush-lab/beacon-old-klad.png)|
|静物|[6,000 笔](../finals/brush-lab/still-klad-free.png)|[6,000 笔](../finals/brush-lab/still-klad-guarded.png)|[12,120 笔](../finals/brush-lab/still-klad-klad.png)|

Impasto 两列的差别只在保护强度。高反差区域按原图与轻度模糊图的差异降低覆画层权重。建议放大灯室的栏杆和壶口的高光看。每一笔仍能单独编辑。四份 Impasto 工程重开后笔数和像素吻合，撤销一次都精确恢复底稿。两份 Klad 工程去除缓存重新导出后也与展示图相同。[原始记录](../evidence/brush-lab/matched.json)

**比较处理时间。** 另跑一组相同笔数的 CLI。Klad 改用 threshold 10，先计实际生成笔数，再给 Impasto 同样的预算并核对实际数量。每种组合三次，轮换执行顺序。计时从启动铺笔命令到保存工程，再启动第二条命令导出 PNG，排除底稿导入、统计笔数和核对图片。

|输入|两边各自的笔数|Impasto 保存完成 / 导出完成|Klad 保存完成 / 导出完成|铺笔标准输出字节，前者 / 后者|
|---|---:|---:|---:|---:|
|灯塔|9,417|0.492 / 1.779 秒|3.288 / 4.249 秒|215 / 46,014|
|静物|8,264|0.473 / 1.701 秒|2.767 / 3.683 秒|215 / 40,249|

表中为从同一开始时刻起算的中位数，两列阶段耗时不相加。每个程序每张图三次导出的像素摘要一致。笔刷、笔路长度、重叠面积和文件组织不同。这里测量的是两个具体任务的本机命令成本，与包含思考和查资料的[整轮绘画时间](SIX_SCENES.md)分开。[全部 12 次计时](../evidence/brush-lab/cli.json)

## 选区与十万笔工程

Windows 11，i9-14900HX，Python 3.12.14，Release 构建，Rayon 8 线程。各三次独立进程，取中位数。[选区优化前](../evidence/brush-lab/before.json) · [复测](../evidence/brush-lab/after.json)

|1024² 测试|原值|复测值|
|---|---:|---:|
|同一羽化选区，10,000 笔油画渲染|1,073.863 ms|166.567 ms|
|跨 Python 和 Rust 的画笔调用|10,000|1|
|上述进程峰值工作集|102.9 MiB|103.4 MiB|
|100,000 笔，首次渲染|523.021 ms|515.334 ms|
|中间改一笔，局部重画|1.365 ms|1.357 ms|
|初次存盘 / 续存|300.947 / 10.096 ms|283.410 / 8.718 ms|
|重开含历史的工程|389.127 ms|379.278 ms|
|一次性替换整批，记录阶段|353.982 ms|346.005 ms|
|改一笔的数据库增量|40,960 字节|40,960 字节|

同一选区的短笔共享原生调用，逐笔执行湿混和遮罩，保留中间状态。前后选区线性像素、十万笔改稿和替换后的像素摘要均相同。十万笔的多项小幅差别可能来自波动，主要变化落在带选区的渲染。另有定向测试验证零笔压不额外分配空图块，水彩沉积按自定义纸纹强度限制。

### 自动铺满十万笔的成本

上表的十万笔直接传入两点轨迹。另用[灯塔原图](../finals/six-scenes/beacon-old.png)驱动覆画规划，单档直径 3 像素，预设 loaded_oil，种子 29，笔数上限 100,000。三次均用满预算。每次都核对重开后可按 ID 查看中间一笔，撤销还原原图，重做后线性像素与第一次渲染一致。三次独立进程的成图摘要一致。[原始数据](../evidence/brush-lab/overpaint-limit.json)

|规划和记录|首次渲染|存盘|重开|重做后渲染|文件大小|进程峰值|
|---:|---:|---:|---:|---:|---:|---:|
|897.179 ms|886.580 ms|500.241 ms|442.452 ms|889.609 ms|14,991,360 字节|258.7 MiB|

各列为中位数，取样时底稿已渲染。该例侧重笔数上限，实际耗时还受笔径、轨迹长度、画布范围和湿混影响。

### 已经选中了局部，还要再报一次坐标吗？

在铺满单色的 1024² 画布上选中 50×50 的区域，使用油画笔、15/7/3 像素三档、上限 480 笔、种子 9。对照组把同一个矩形再传给 box。计时从已有合成缓存到写入笔触为止，不含后续渲染与落盘。各三次独立进程的中位数。

|参数|[修复前](../evidence/brush-lab/detail-before.json)|[修复后](../evidence/brush-lab/detail-after.json)|
|---|---:|---:|
|只给选区|2 笔，628 像素，128.727 ms|25 笔，2,474 像素，3.706 ms|
|重复传入 box|25 笔，2,474 像素，3.197 ms|25 笔，2,474 像素，3.076 ms|

旧版在整幅画布分配采样点，最后才排除选区外的落点。现在先按选区收紧读取范围，分散的小块还可按有效像素补采。表中所有组的框外落色均为 0。修复后两种用法的整层像素摘要与原先显式传框一致。像素计数只表示覆画层透明度非零的范围。[回归测试](../../tests/test_overpaint.py)另检查旧层追加、分散选区、稀疏来源和空交集。

## 同一张十万笔底稿，交给另一会话时的成本

将相同的局部改动分别从内存和独立工程采用。原稿已经渲染并留有缓存。文件路径包含完整历史，采用时仍会读取、校验。先测未恢复共享页面的版本，再测[按内容摘要复用](../../ARCHITECTURE.md)的版本。每组重复三次，比较预览、采用后和撤销后的线性像素。

|操作|[初测](../evidence/brush-lab/trial-initial.json)|[复测](../evidence/brush-lab/trial.json)|
|---|---:|---:|
|保存独立试稿|289.688 ms|286.385 ms|
|读取并采用独立试稿|373.871 ms|379.420 ms|
|文件试稿采用后的第一次重画|556.617 ms|1.372 ms|
|同进程直接采用草稿后的第一次重画|1.465 ms|1.423 ms|
|进程峰值工作集|221.5 MiB|171.1 MiB|

不计最终正式存盘。若原稿没有保留渲染缓存，或改动涉及读取邻域的湿笔和滤镜，可能仍需重画整层。

## 试色

![从上到下是边缘积色关闭、预设、最大，炭笔和铅笔](../evidence/brush-lab/paper.png)

前三行使用相同路径，依次为 wash 的 pooling 关闭、预设与最大值。底部为 charcoal 和 pencil。水彩沿整条笔触的覆盖边缘积色，目前没有水分随时间流动的模拟。想调笔刷见[画笔说明](../../docs/SDK.md#纸面积色和风格笔记)。

## 复跑

仓库根目录，先激活开发环境，将 Klad 路径和输出位置换为本机路径。work 使用新目录，dest 作为结果根目录。本机工程包为 `experiments/projects/brush-lab.zip`。

```powershell
$env:RAYON_NUM_THREADS = "8"
python benchmarks/brush_lab.py --klad Klad程序路径 --work .artifacts/studies/brush-lab/repeat --dest .artifacts/studies/brush-lab/results
python benchmarks/brush_cli.py --klad Klad程序路径
python benchmarks/run.py --cases selected detail 100k overpaint-100k trial --rounds 3
```
