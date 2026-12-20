# PhotoMind

[中文](README.md) · English　|　[User manual](https://wanx609.github.io/PhotoMind/guide/en.html) · [Repository copy](docs/MANUAL.en.md) · [CLI examples](docs/examples/) · [Comparative study](https://wanx609.github.io/PhotoMind/) · [Research plan](research/ROADMAP.md)

**A layered painting studio for agents and the people who work with them.** Give an agent a small crop and two stroke IDs to change the highlights in a painting. Inspect the change, keep an alternate version, or let a different agent resume from that exact file. The engine runs without a display. On Windows you can also watch the work arrive and take over when it's saved.

| Platform | Downloads |
|---|---|
| Windows x64 | [Installer](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/PhotoMind.Studio-win-Setup.exe) · [Portable ZIP](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/PhotoMind.Studio-win-Portable.zip) · [Checksums and updates](https://github.com/WanX609/PhotoMind/releases/tag/v0.17.0) |
| macOS 15 and newer | [Apple silicon](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0-mac.1/PhotoMind-macOS-arm64.zip) · [Intel](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0-mac.1/PhotoMind-macOS-x86_64.zip) · [Preview notes](https://github.com/WanX609/PhotoMind/releases/tag/v0.17.0-mac.1) |
| CLI and Python | [Install a wheel or use the bundled CLI](docs/MANUAL.en.md#command-line) · [Codex, Claude Code and DeepSeek Harness integrations](https://github.com/WanX609/PhotoMind-Integrations) |
| Offline reading | [English PDF](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/PhotoMind-Manual-en.pdf) · [Both manuals and CLI examples](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/PhotoMind-Manuals.zip) |

The Mac preview includes layered editing, undo, export and a standalone CLI. It is ad hoc signed and has no Apple notarization. Gatekeeper may block launch. The desktop live viewer, replay controls, updates and plugins are available on Windows.

## Open the paintings

Each thumbnail opens a full-size PNG. The files below it contain the layers, painting operations and revision history. Download a copy for your own edits.

| Vespers in the Mist | Among Mossy Ruins | Spring by the Lake |
|:---:|:---:|:---:|
| [![A gold reflection on a hazy river](experiments/finals/dusk-bend/雾里的晚祷.png)](experiments/finals/dusk-bend/雾里的晚祷.png) | [![Weathered columns in a moss-covered ruin](experiments/finals/moss-ruins/苔痕之间.png)](experiments/finals/moss-ruins/苔痕之间.png) | [![A boat, a parasol and the shimmer of a lake](experiments/finals/spring-lake/春日湖畔.png)](experiments/finals/spring-lake/春日湖畔.png) |
| [26 layers · native project](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/dusk-bend.photomind) | [15 layers · native project](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/moss-ruins.photomind) | [20 layers · native project](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/spring-lake.photomind) |

### Painting Vespers in the Mist

| Pass 2 · Sky and ridges | Pass 4 · Bell tower and reflection | Pass 8 · Trees and reeds |
|:---:|:---:|:---:|
| ![Sky and ridges](experiments/evidence/dusk-bend/02.png) | ![Bell tower and reflection](experiments/evidence/dusk-bend/04.png) | ![Trees and reeds](experiments/evidence/dusk-bend/08.png) |

[Ten passes and 47,577 painting operations](experiments/reports/DUSK_BEND.md) · [More field studies](experiments/README.md)

## Try an edit

With the Python wheel installed, run this in the repository root. The two tagged highlights move together. The result is written to a new project.

```python
from impasto import Canvas

c = Canvas.open("gallery/summer.impasto")
with c.edit("Move highlights"):
    c.transform(c.tags()["高光·近眼"], translate=(-21, 9))
c.save("retouched.photomind")
```

Or pass an agent this [CLI walkthrough](docs/MANUAL.en.md#command-line). It includes a crop, a trial edit, a stale-revision check, and a layered PSD handoff. No API key is needed to run the drawing engine. Bring your own model if you want an agent to make the artistic decisions.

## Compare workflows

A [photo-based study](https://wanx609.github.io/PhotoMind/) compares PhotoMind, Arachne and Klad with the same reference image, canvas and model budget. The Chinese report includes anonymous evaluation, individual attempts, costs and downloadable projects. Read the [protocol and native adapters](research/three-studios/) before generalizing from a single subject.

## License

[AGPL-3.0-only](LICENSE) for the studio and engine. See [licensing and commercial terms](LICENSING.md). The [plugin interface](plugins/), [Collaboration](https://github.com/WanX609/PhotoMind-Collaboration) and [Custom Shortcuts](https://github.com/WanX609/PhotoMind-Shortcuts) use MIT. [Third-party notices](docs/DEPENDENCIES.md).
