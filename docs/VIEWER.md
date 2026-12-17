# 实时观看

## 绘画提示词

在画室顶栏点「提示词」即可修改、复制或恢复默认文字。「保存设置」写入当前用户的 `~/.impasto/guide.json`，可用环境变量 `IMPASTO_CONFIG_DIR` 更换目录。关掉窗口前没有保存的文字只在本页暂存。关闭「随本机绘画参考提供给 Agent」后保存，仍能手动复制。

![绘画提示词编辑器](../experiments/evidence/revision/guide.png)

默认不开启共享。开启后同一配置目录下的 `impasto guide`、`impasto reference`、MCP 的 `painting_reference` 和 Python 的 `impasto.painting_guide()` 可返回这些文字。外部 Agent 需要主动读取或由你粘贴。不会向已有对话注入指令。请勿在提示词中填写秘密信息。

## 观看工程

![打开海岬的只读工作台](studio.png)

在一个终端运行下面的命令，用默认浏览器观看已经保存的工程。改画程序在其他进程保存后，页面会自动重新读取。关闭浏览器不会打断创作，Ctrl+C 结束本地服务。

```powershell
.\.venv\Scripts\impasto.exe view gallery/headland.impasto
```

Windows 下双击[打开画室.cmd](../打开画室.cmd)默认打开《海岬》，也可将任意 `.impasto` 文件拖放到这个启动器。命令行追加 `--no-browser` 只打印链接，追加 `--max-side 4096` 可提高传输分辨率。

要看见保存之前的绘画过程，把 Viewer 接在画布会话上。以下示例分批添加星光，预览期间标记为暂存。取消或异常退出批次时，观看者会看到最近一次提交。提交、撤销和重做都会推送画面状态。

```python
from impasto import Canvas
import numpy as np
import time

c = Canvas(960, 540)
c.gradient((0, 0), (0, 540), "#17162e", "#e08f79")
rng = np.random.default_rng(93)
with c.viewer(title="晚星", open_browser=True) as viewer:
    print(viewer.url)
    c.layer("星光")
    with c.batch("星群"):
        for step in range(36):
            pts = rng.uniform((0, 0), (960, 355), (24, 1, 2))
            c.strokes(pts, "#fff3c6", rng.uniform(1, 5, len(pts)), brush="soft")
            time.sleep(.15)
    viewer.wait()
```

- 滚轮缩放，拖动画布，`0` 适应窗口，`1` 原始大小。按 `I` 点选工程像素，点击色值复制。取色以当前图层显示状态和原始工程分辨率为准。
- 点击眼睛图标仅改变本页的图层显隐，双击图层单独查看，右上角还原。历史页和进度条浏览近期提交，空格播放，`C` 与父版本左右对比，`L` 返回实时画面。拨动时间轴不改变工程的撤销位置。
- 对比时左侧显示父版本，右侧显示当前画面。临时显隐只作用于右侧，取色跟随点击的一侧。查看暂存进度时，左侧是上一次提交。停在历史版本时，新提交会出现在时间轴上，所选版本仍在近期窗口内就能继续查看。
- 默认只监听 `127.0.0.1` 的随机端口，会话链接含随机凭据。持有链接的本机使用者可以查看画面和历史，读写提示词设置。不要转发链接。页面不能写画作、执行脚本或浏览磁盘。页面资源随包安装。
- `fps=8` 限制发布暂存状态的频率，实际帧率还取决于图像大小和绘制成本。长向量批次每 1024 笔有一次发布机会，短批次可能直接显示终稿。提交不受帧率限制。工作台按需渲染，慢客户端可以跳帧。按 `max_side=2048` 限制传输长边，可改至 8192。
- 近期窗口展示最近 256 条历史，必要时额外带上当前版本和父版。缩略图最多 96 份。完整历史和所有图层仍留在工程内。文件观看只显示保存过的状态。无 Viewer 时不启动服务或预览线程。

[自动化检查](../tests/test_viewer.py)覆盖长批次、回滚、重试、慢客户端、重连及独立持久化。[浏览器验收](../benchmarks/browser.py)用 Playwright 驱动本机 Chrome，打开桌面与窄屏两个窗口。
