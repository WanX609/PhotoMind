[English](README.md) · 简体中文

# PhotoMind

**让 AI Agent 分层画画，想挪两笔高光时，就只改那两笔，不用重画整张图。**

<p align="center">
  <img src="assets/spring-lake.gif" width="660" alt="《春日湖畔》绘画过程 GIF">
</p>

https://github.com/user-attachments/assets/c5b421a2-a140-48ce-8ade-069852901a9a

《春日湖畔》 · [30 秒配乐版（MP4）](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/spring-lake.mp4) · [下载可编辑工程（20 层）](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/spring-lake.photomind) · [查看原尺寸 PNG](experiments/finals/spring-lake/春日湖畔.png)

## 快速开始

在装有 CPython 3.10 及以上版本的 Windows x64 电脑上，打开空文件夹，用 PowerShell 运行三行命令，从分层工程导出 **lake.png**。无需 API 密钥。

```powershell
python -m pip install https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/impasto_paint-0.9.2-cp310-abi3-win_amd64.whl
curl.exe -fL -o lake.photomind https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/spring-lake.photomind
python -m impasto preview lake.photomind lake.png --size 1000
```

[Windows 安装版](https://github.com/WanX609/PhotoMind/releases/download/v0.20.1/PhotoMind.Studio-win-Setup.exe) · [便携版](https://github.com/WanX609/PhotoMind/releases/download/v0.20.1/PhotoMind.Studio-win-Portable.zip) · [macOS 15+ 预览版（未经 Apple 公证）](https://github.com/WanX609/PhotoMind/releases/tag/v0.20.0-mac.4) · [Linux 等平台命令行版](docs/CLI.md#选择启动方式)

## 像素画

<p align="center">
  <img src="assets/pixel-mono.png" width="38%" alt="黑白像素画">
  <img src="assets/pixel-moon.png" width="38%" alt="像素画，系红围巾的黑猫坐在月牙上">
</p>

## 为什么用 PhotoMind？

- Agent 通过 [Python、命令行或 MCP](docs/INTEGRATION.md) 直接落笔，省去模拟鼠标、逐级点菜单的步骤。
- 只看局部预览，按编号或标签修改笔触，画面其余部分保持原样。
- 在 Windows 上实时看 Agent 作画，保存后随时接手，撤销历史也保留在工程里。
- 把一组笔触存为[可复用的画笔](docs/MANUAL.md#分享画笔)，画师和 Agent 共用同一组参数。可下载[水光画笔](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/artist.tide.pmpack)试用。
- 与其他绘画软件[交换分层 PSD 或 OpenRaster 文件](docs/LAYERED_EDITING.md)，先预览改动，再决定是否接回原稿。

[接入 Codex、Claude Code 或 DeepSeek Harness](https://github.com/WanX609/PhotoMind-Integrations)。模型由你的 Agent 提供，绘画引擎在本地运行。

<details>
<summary>Python 示例 · 一次移动两笔高光，也能一次撤销</summary>

安装上面的 Python 包后，在仓库根目录运行。结果另存为新工程，原稿保持不变。

```python
from impasto import Canvas

c = Canvas.open("gallery/summer.impasto")
with c.edit("Move highlights"):
    c.transform(c.tags()["高光·近眼"], translate=(-21, 9))
c.save("retouched.photomind")
```

</details>

| 苔痕之间 | 潮声渐远 |
|:---:|:---:|
| [![天光照在遗迹的石阶上](assets/moss-ruins.jpg)](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/moss-ruins.mp4) | [![暮色中驶向远方的红帆](assets/ebb-light.jpg)](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/ebb-light.mp4) |
| [30 秒配乐版（MP4）](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/moss-ruins.mp4) · [可编辑工程](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/moss-ruins.photomind) | [30 秒配乐版（MP4）](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/ebb-light.mp4) |

[使用手册](docs/MANUAL.md) · [命令行示例](docs/CLI.md) · [绘画实验](experiments/README.md) · [三款工具实测](https://wanx609.github.io/PhotoMind/) · [研究计划](research/ROADMAP.md)

桌面版与引擎采用 [AGPL-3.0-only](LICENSE) · [插件接口（MIT）](plugins/) · [商业许可](LICENSING.md) · [第三方声明](docs/DEPENDENCIES.md)
