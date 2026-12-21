# PhotoMind · 春日湖畔

36 秒中文宣传片的 OpenFilm 工程。打开本目录的 film.html 即可编辑。片头对话与移动小船是动效演示，使用《春日湖畔》分层 PSD 分组呈现，移动时人物和倒影跟随船身。三段绘画过程取自 PhotoMind 导出的回放。

## 重建素材

本地 assets、OpenFilm 缓存和成片不随 Git 分发。准备以下原始导出文件，保留原始回放时长。遗迹和海景的短版配乐视频无法代替长回放。

| 原稿目录 | 同名文件 | 原始回放 |
| --- | --- | --- |
| 春日湖畔 | PNG、MP4、20 层 PSD | 30 秒 |
| 苔痕之间 | PNG、MP4 | 234 秒左右 |
| 潮声渐远 | PNG、MP4 | 194 秒左右 |

把三个目录放在同一父目录下。PNG、MP4 可在各自的导出子目录中，PSD 放在春日湖畔目录下。在仓库根目录使用已安装 Pillow、psd-tools、NumPy 的 Python 环境和 OpenFilm 0.5.7 运行以下命令。排版使用 Windows 系统字体 Segoe UI 和微软雅黑。

~~~powershell
python extras/spot/prepare.py "D:\Paintings"
python extras/spot/score.py
Set-Location extras/spot
openfilm film look 3 4.3 6 13.8 16.8 18.4 22.5 29.5 32.3 35
openfilm film render --fps 60 --4k --workers 3 --out PhotoMind-4K.mp4
~~~

配乐和拟音在 score.py 中以 48 kHz 立体声合成，时间线中可分别调音。改动输入节奏、发送或转场时间后，同步调整对应的声音落点并重新运行脚本。
