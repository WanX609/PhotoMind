# 赤岸 · 戈壁海滩厚涂

用 PhotoMind 的 Python 绘画接口在同一份 1800 × 1100 工程里起稿、改稿、保存，再导出分层 PSD。用户在桌面观看，审美留给用户判断。

[天光](../evidence/salt-cape/0.png) → [远山](../evidence/salt-cape/1.png) → [台地](../evidence/salt-cape/2.png) → [修正水线](../evidence/salt-cape/3.png) → [浪与退潮痕迹](../evidence/salt-cape/4.png) → [近景](../evidence/salt-cape/5.png) → [岬角油彩](../evidence/salt-cape/6.png) → [飞鸟与闪光](../evidence/salt-cape/7.png)

## 观看与保存

前七个阶段使用旧的合并刷新。观看者反馈成块出现，最后 77 次绘制刻意分开提交，未测得现场每笔可见率。改版后本机直接观看默认跟随笔触，绘画端不等屏幕刷新。另用 640 × 400 的小画布一次提交 8 笔，在桌面收到了 1 到 8 的中间画面。复杂画面或高速连续提交会跳过中间帧。

原生工程含 9 个历史节点（含初始状态）、111642 次绘制动作、21 个图层和 2 个蒙版。绘制动作包括渐变和形状。核对 PSD 内嵌合成图像素、图层名与顺序。笔迹及历史由原生工程保留。

在 Photoshop 24.5.0 打开 PSD 副本，读到 21 层。另存 PNG 与原图对比，透明度完全一致，RGB 每通道平均绝对差为 1.12 / 255。约 3.97% 的像素至少一个通道差值大于 10，最大差值 60。需要精确对色时请参照原尺寸 PNG。

用同一工程另存 PSD 对色版，在相同 Photoshop 版本重新合成。原 21 层之外添加一个静态线性减淡层，估计普通 sRGB 混合与原生线性光合成的差值。RGB 每通道平均绝对差降至 0.046 / 255，最大差值为 2。该结果只覆盖本图和本机混合设置，图层修改后需要关闭静态补偿。

[原尺寸成稿](../finals/salt-cape/赤岸.png) · [测量](../evidence/salt-cape/result.json) · 本机工程包 `experiments/projects/salt-cape.zip`
