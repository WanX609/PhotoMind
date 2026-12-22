English · [简体中文](README_zh.md)

# PhotoMind

**AI agents can paint in layers and change a single brushstroke without redrawing the whole picture.**

<p align="center">
  <img src="assets/spring-lake.gif" width="660" alt="Spring by the Lake animated painting process">
</p>

https://github.com/user-attachments/assets/c5b421a2-a140-48ce-8ade-069852901a9a

*Spring by the Lake* · [30s film with music (MP4)](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/spring-lake.mp4) · [Download the editable painting (20 layers)](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/spring-lake.photomind) · [Full-size PNG](experiments/finals/spring-lake/春日湖畔.png)

## Quick Start

On Windows x64 with CPython 3.10+, run these commands in an empty folder to render **lake.png** from the layered project. No API key required.

```powershell
python -m pip install https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/impasto_paint-0.9.2-cp310-abi3-win_amd64.whl
curl.exe -fL -o lake.photomind https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/spring-lake.photomind
python -m impasto preview lake.photomind lake.png --size 1000
```

[Windows installer](https://github.com/WanX609/PhotoMind/releases/download/v0.20.1/PhotoMind.Studio-win-Setup.exe) · [Portable ZIP](https://github.com/WanX609/PhotoMind/releases/download/v0.20.1/PhotoMind.Studio-win-Portable.zip) · [macOS 15+ preview (unnotarized)](https://github.com/WanX609/PhotoMind/releases/tag/v0.20.0-mac.4) · [Linux and other CLI builds](docs/MANUAL.en.md#command-line)

## Pixel Art

<p align="center">
  <img src="assets/pixel-mono.png" width="38%" alt="Monochrome pixel art">
  <img src="assets/pixel-moon.png" width="38%" alt="Pixel art of a black cat in a red scarf on a crescent moon">
</p>

## Why PhotoMind?

- Give your agent [Python, CLI or MCP tools](docs/INTEGRATION.md) to paint directly, without clicking through menus.
- Preview a small crop and edit strokes by ID or tag. Leave the rest of the painting untouched.
- Watch the agent paint on Windows, then pick up where it stopped with undo history intact.
- Share a [reusable brush](docs/MANUAL.en.md#share-a-brush) with your agent. Try [Tide](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/artist.tide.pmpack) in the Windows tool library or through the CLI.
- [Exchange layered PSD or OpenRaster files](docs/LAYERED_EDITING.md) with another editor. Preview a returned edit before applying it.

[Connect Codex, Claude Code or DeepSeek Harness](https://github.com/WanX609/PhotoMind-Integrations). Your agent supplies the model. PhotoMind runs the drawing engine locally.

<details>
<summary>Python example · Move two highlights in one undoable edit</summary>

Run this from the repository root with the package installed. The original stays intact.

```python
from impasto import Canvas

c = Canvas.open("gallery/summer.impasto")
with c.edit("Move highlights"):
    c.transform(c.tags()["高光·近眼"], translate=(-21, 9))
c.save("retouched.photomind")
```

</details>

| Among Mossy Ruins | The Fading Tide |
|:---:|:---:|
| [![Light falling on stone steps in a ruined temple](assets/moss-ruins.jpg)](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/moss-ruins.mp4) | [![A red sail in the evening light](assets/ebb-light.jpg)](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/ebb-light.mp4) |
| [30s film with music (MP4)](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/moss-ruins.mp4) · [Editable project](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/moss-ruins.photomind) | [30s film with music (MP4)](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/ebb-light.mp4) |

[User manual](docs/MANUAL.en.md) · [CLI examples](docs/examples/) · [Painting studies](experiments/README.md) · [Tool comparison](https://wanx609.github.io/PhotoMind/) · [Research plan](research/ROADMAP.md)

Studio and engine licensed under [AGPL-3.0-only](LICENSE) · [Plugin interface (MIT)](plugins/) · [Commercial terms](LICENSING.md) · [Third-party notices](docs/DEPENDENCIES.md)
