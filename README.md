# PhotoMind

English · [**简体中文**](README.zh-CN.md)　|　[User manual](https://wanx609.github.io/PhotoMind/guide/en.html) · [Repository copy](docs/MANUAL.en.md) · [CLI examples](docs/examples/) · [Comparative study](https://wanx609.github.io/PhotoMind/) · [Research plan](research/ROADMAP.md)

**A layered painting studio for agents and the people who work with them.** Give an agent a small crop and two stroke IDs to change the highlights in a painting. Inspect the change, keep an alternate version, or let a different agent resume from that exact file. The engine runs without a display. On Windows you can also watch the work arrive and take over when it's saved.

| Platform | Downloads |
|---|---|
| Windows x64 | [Installer](https://github.com/WanX609/PhotoMind/releases/download/v0.19.0/PhotoMind.Studio-win-Setup.exe) · [Portable ZIP](https://github.com/WanX609/PhotoMind/releases/download/v0.19.0/PhotoMind.Studio-win-Portable.zip) · [Checksums and updates](https://github.com/WanX609/PhotoMind/releases/tag/v0.19.0) |
| macOS 15 and newer | [Apple silicon](https://github.com/WanX609/PhotoMind/releases/download/v0.19.0-mac.3/PhotoMind-macOS-arm64.zip) · [Intel](https://github.com/WanX609/PhotoMind/releases/download/v0.19.0-mac.3/PhotoMind-macOS-x86_64.zip) · [Preview notes](https://github.com/WanX609/PhotoMind/releases/tag/v0.19.0-mac.3) |
| CLI and Python | [Standalone Headless, Python wheels and CLI](docs/MANUAL.en.md#command-line) · [Codex, Claude Code and DeepSeek Harness integrations](https://github.com/WanX609/PhotoMind-Integrations) |
| Offline reading | [English and Chinese Markdown manuals with CLI examples (ZIP)](https://github.com/WanX609/PhotoMind/releases/download/v0.19.0/PhotoMind-Manuals.zip) |

**Display language**　Windows includes English and Simplified Chinese. Choose **Settings → Appearance → Display language**. For 日本語 and 한국어, install and enable [PhotoMind Languages](https://github.com/WanX609/PhotoMind-Languages/releases/latest) in Plugins. Reopen PhotoMind to apply. macOS includes all four languages.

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

**In the source build** you can [bring a layered PSD or ORA back](docs/LAYERED_EDITING.md). Keep the native master, review what changed in the other editor, then have the agent continue on the original layers. If sampling is allowed, the agent can [use a reference palette as it paints](docs/COLOR_MATCH.md#guide-new-paint) in the same edit. You can also [review a color adjustment](docs/COLOR_MATCH.md#adjust-a-finished-painting) on a finished painting.

## Compare workflows

We asked the same vision model to paint one barn and mountain range three times in each tool. Each run started from scratch and ended with a local revision. Here is the first round in full.

| [Reference · Z3lvs, CC0](https://commons.wikimedia.org/wiki/File:T._A._Moulton_Barn_and_the_Teton_Range_in_the_morning,_Grand_Teton_National_Park.jpg) | PhotoMind 0.17.0 | Arachne 0.4.0 | Klad 1.0.7 |
|---|---|---|---|
| ![Teton range and barn](research/three-studios/teton.jpg) | ![PhotoMind, round one](experiments/finals/three-studios/03-pm.png) | ![Arachne, round one](experiments/finals/three-studios/02-ar.png) | ![Klad, round one](experiments/finals/three-studios/01-kl.png) |

Median local execution took **12.0 s** with PhotoMind, **129.0 s** with Arachne and **40.4 s** with Klad, including process startup, scripts, saves and previews. With model requests included, the corresponding medians were 496, 630 and 540 seconds. Median estimated model costs were within two US cents. Klad used the least peak process memory and produced the smallest project files. This was a PhotoMind team test on one subject and one Windows machine.

[Blind gallery](https://wanx609.github.io/PhotoMind/?blind=1#gallery) · [Interactive report in Chinese](https://wanx609.github.io/PhotoMind/) · [22-second comparison film](https://github.com/WanX609/PhotoMind/releases/download/study-teton-2026/teton-r1-compare.mp4) · [36 native checkpoints, videos and logs](https://github.com/WanX609/PhotoMind/releases/tag/study-teton-2026) · [Protocol and native adapters](research/three-studios/)

## License

[AGPL-3.0-only](LICENSE) for the studio and engine. See [licensing and commercial terms](LICENSING.md). The [plugin interface](plugins/), [Collaboration](https://github.com/WanX609/PhotoMind-Collaboration) and [Custom Shortcuts](https://github.com/WanX609/PhotoMind-Shortcuts) use MIT. [Third-party notices](docs/DEPENDENCIES.md).
