# PhotoMind user manual

[Home](../README.en.md) · [中文手册](MANUAL.md) · [Command examples](examples/) · [Research](../research/ROADMAP.md)

For Windows 0.17.0, Mac Preview 1 and the Impasto 0.9.0 engine. Most of the Windows interface is in Chinese. This guide includes the labels to look for. The Mac preview uses English.

## Try a painting

Download [Vespers in the Mist](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/dusk-bend.photomind). Keep the original and practice on a copy. Choose Open (Ctrl+O on Windows, ⌘O on Mac). Look for 26 layers. In Windows, play the history with **回放**. Leave replay before editing. Create a layer, add a small reflection on the water and use undo and redo to compare. Save a copy before exporting.

Try [Among Mossy Ruins](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/moss-ruins.photomind) for an architectural subject or [Spring by the Lake](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/spring-lake.photomind) for densely layered brushwork. The three files contain the editable originals. When you distribute a flat image or a PSD, keep your original `.photomind` document for future revisions.

## Installation and updates

- **Windows x64**　Download the [installer or portable ZIP](https://github.com/WanX609/PhotoMind/releases/tag/v0.17.0). The installer is per user. For the ZIP, extract the entire folder to a writable location and launch the outer `PhotoMind.exe`. Keep `current` and `packages` in place. Windows bundles .NET and Python and needs the Edge WebView2 Runtime. Initial setup may need network access.
- **Verify**　Compare `Get-FileHash -Algorithm SHA256 -LiteralPath .\dusk-bend.photomind` or `shasum -a 256 filename` with the matching checksum list attached to the release. If it differs, download the intended file again before use.
- **Updates**　Under 设置 → 软件更新, choose automatic checks with notification, automatic download with a restart prompt, or manual checks. Save outstanding work, finish active jobs and close live views before choosing to restart. A custom folder remains selected until you explicitly switch to GitHub. For older installations without an online feed, put `releases.win.json` and the matching full `.nupkg` in the same folder and select it as the source. Alternatively extract the new portable archive to a new folder. Install plugins and independent Python wheels separately.
- **Remove**　Back up projects, recovery copies and personal tools outside the program directory. Exit the app and use Windows Installed Apps for the installer version. A closed portable copy can be removed by deleting only its extracted program directory.

## Mac preview

Choose [Apple silicon or Intel](https://github.com/WanX609/PhotoMind/releases/tag/v0.17.0-mac.1) for macOS 15 or newer. These builds are ad hoc signed, without a Developer ID signature or Apple notarization. Gatekeeper may block them. Read [Apple’s guidance](https://support.apple.com/102445), check the release hashes or [build from a reviewed checkout](../macos/README.md).

Unzip the app and move it to Applications. Use **New Canvas** to set dimensions and a save location, or ⌘O to open an existing project. Pick a brush, color and size in the right sidebar. Select or add a layer, paint and toggle visibility. Each committed gesture saves to the open project. Use ⌘Z to undo and ⇧⌘Z to redo. Choose **Save a Copy** to keep a separate version, especially if another process has updated the source. Export PNG, JPEG, PSD or ORA. The standalone CLI works with the window closed.

The preview has one window. Windows live sessions, replay controls, client orchestration, extension management and in-app updates are not included. To upgrade, close the app, keep a backup and replace the application with a newer release.

**Pixel consistency.** All three gallery projects reopen on Windows and both Mac architectures. Compared with the Windows PNGs, the Mac preview differed by one 8-bit channel level on 2–3 of 3.84 million pixels in Among Mossy Ruins and 8–10 pixels in Spring by the Lake. Vespers in the Mist matched exactly. See the [measurements](RELEASE_CHECKS.md) and [release checks](https://github.com/WanX609/PhotoMind/actions/runs/50667412944).

## Projects and recovery on Windows

**Create and manage.** Use + to open a project, start a session or make a canvas. Set pixel dimensions or choose a preset. PPI describes the print scale. Resizing the canvas changes the space around the artwork. Resampling changes the image. For a smaller deliverable use export dimensions. Duplicate important originals before destructive resizing.

The home page shows your last four items. The project catalog **工程目录** includes the works folder and previously opened files. Search, switch views, pin or open a project. The context menu lets you locate files, remove an entry, create a copy, or rename a closed project. Removing the entry keeps the disk file. Use **重新定位** if a file has moved. Reconnect external disks and refresh the catalog when needed.

**Paths.** In 设置 → 保存与导出 choose where new works and exports go. Automatic filing normally creates a separate folder under Documents/PhotoMind for the client and each work. Unrecognized clients share an Other Agents category. Explicit paths take precedence. By default exports go to the `导出` subfolder next to the project, or under the works directory for an unsaved canvas. Select a fixed export directory to collect deliverables in one place. Always use the actual `project` path in an Agent response.

**Save.** Ctrl+S writes the original. Ctrl+Shift+S creates a copy. Desktop recovery is scheduled about 1.2 seconds after editing stops or about every eight seconds while you work. Disk writes take additional time. **已备份** means the recovery copy under `%LOCALAPPDATA%\PhotoMind\Recovery` was updated. The original still needs a save. On restart inspect the recovery prompt or use **恢复工程** from the main menu. Save the recovered work as a separate file. Also check unfinished Agent working copies. Discarding a change discards its desktop recovery copy. The most recent unsaved operations could be lost.

**History.** The 历史记录 panel shows the current branch. Open 全部版本 to compare, name a revision, open a separate copy or restore as a new revision to keep later work. Save after naming. Use Ctrl+Tab to switch tabs, drag to reorder, middle click to close and Ctrl+Shift+T to reopen a closed project. Session restore is optional in 工作区 settings.

## Paint and revise

| Goal | Windows control |
|---|---|
| Brush, size, opacity | B, then the top options bar |
| Move a layer | V or M |
| Select a rectangle, select all, clear | R, Ctrl+A, Ctrl+D. The brush and eraser respect the selection |
| New or duplicate layer | Ctrl+Shift+N or Ctrl+J. Drag rows to reorder and double click a name to rename |
| Undo or redo | Ctrl+Z or Ctrl+Shift+Z. Return focus from a text field to the canvas first |
| Find a technique | Ctrl+K. Search for its name or command. Star tools you use often |
| Preview automatic brushwork | 自动铺笔. Accept a trial to commit it as an edit or cancel to discard it |
| Manage plugins | Ctrl+Shift+X. Check the publisher and requested permissions before enabling a package |

Use separate layers for the background, subject and areas that need recoloring. Save a named version at visual milestones. To create reusable techniques see [the toolkit](KIT.md) and [plugin interface](../plugins/API.md).

## Give an agent the canvas

**Integrated Codex.** In 设置 → Agent 连接 choose Codex and CLI. Use a signed-in local client with App Server support. Describe the work and confirm what will be sent. You can attach an overview or selection preview. Cropping the preview still allows the client to access the complete working copy. Use a dedicated workspace, review edits before accepting and keep the original if another writer is active. The external client handles the model account and billing.

**Other clients.** Use manual handoff, the [integrations repository](https://github.com/WanX609/PhotoMind-Integrations), Python, the CLI or MCP. The API settings page manages profiles, keys and model discovery. Saving a provider there does not start an autonomous drawing task. Local editing and the painting engine work without a model account.

Try giving your agent this brief.

> Create a layered 1800 × 1200 landscape in PhotoMind. Keep the storm, ridge and grass separate. Step back to review the composition. Inspect the focal point and correct one structural issue. Keep the native project, export a PNG and a layered PSD, and give me the actual file paths and the current revision. Work in the agreed directory without replacing an existing file.

For a handoff, include the selected project path, current revision, intended edit and details to preserve. In Python, reuse `Canvas.open(path)`, group edits with `with c.edit("…")`, then `c.save()`. For a long job use `c.autosave(path)` to save on commits.

## Live and replay

Open **实时绘画** to join an existing local session or await the next one. Natural drawing spreads bursts over time, so the displayed image can trail the latest save. Follow original speed shortens the delay. Fast preview shows the latest composite. The floating stroke detail view can be disabled in settings. Ending a session may skip queued frames to show the finished work.

A live view is read-only. Install and enable [Collaboration](https://github.com/WanX609/PhotoMind-Collaboration) to see layers, request a stop or create a separate editable copy. Wait for a confirmed stop and synchronization before taking over the original. For unsupported clients or conflicting edits, keep both copies. [Custom Shortcuts](https://github.com/WanX609/PhotoMind-Shortcuts) is a separate extension. Plugin installation and updates are optional.

From **打开保存版** open replay. Recorded timing (**实录**) keeps pauses and batches. Original speed (**原速**) distributes the steps uniformly across the first-to-last stroke interval. Speed multiples use the uniform rhythm. Choose a fixed number of steps per second for close inspection. Use left/right arrows to step and Space to pause or resume. Switching tabs pauses and preserves your progress in the current version. Pausing a local replay leaves the Agent running.

## Command line

The Windows edition includes `.\current\runtime\python.exe -m impasto` in the portable folder. On Mac, use `/Applications/PhotoMind.app/Contents/Resources/bin/photomind`. You can substitute either for `photomind` below. For a standalone interpreter, use a fresh Python 3.10+ virtual environment and download the wheel matching your platform.

[Windows x64](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/impasto_paint-0.9.0-cp310-abi3-win_amd64.whl) · [Mac arm64](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0-mac.1/impasto_paint-0.9.0-cp310-abi3-macosx_15_0_arm64.whl) · [Mac Intel](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0-mac.1/impasto_paint-0.9.0-cp310-abi3-macosx_15_0_x86_64.whl)

Run `python -m pip install ./filename.whl` with the real filename. This installs NumPy, Pillow and both `photomind` and `impasto` commands. For source builds use Rust, Python and `python -m pip install .` from the repository root. To include MCP use `python -m pip install ".[mcp]"` and set the client's command to `photomind mcp --root /path/to/workspace`. Grant access only to the intended workspace.

In a new folder, save [light.json](examples/light.json) and [retouch.json](examples/retouch.json). Here is a shell example with POSIX syntax. See the [PowerShell equivalent](CLI.md). Check each command's exit code. On a conflict, inspect the current revision and redo the proposed edit against it, or keep a separate file.

```sh
export IMPASTO_LIVE=0
photomind new study.photomind 480 300
head_id() { photomind info study.photomind | python -c 'import sys,json; print(json.load(sys.stdin)["revision"])'; }
base=$(head_id)
photomind apply study.photomind --base "$base" --input light.json
photomind preview study.photomind crop.png --box 160 90 320 210 --size 480
base=$(head_id)
photomind stage-edit study.photomind option.photomind compare.png --base "$base" --input retouch.json
```

Inspect `compare.png`. To keep the trial use the **same** base you captured before staging it.

```sh
photomind accept study.photomind option.photomind --base "$base"
photomind history study.photomind
photomind preflight study.photomind psd
photomind export study.photomind study.psd
photomind export study.photomind study.png
```

Use `photomind reference` to discover methods, `find` to narrow a region, `diff --help` to inspect the effect of individual operations and `--help` on each subcommand for its flags. The [executable example](examples/check_cli.py) tests the whole workflow including a rejected stale edit and undo/redo.

Headless jobs can set `IMPASTO_LIVE=0` to disable live connections. On Windows, unset that variable before requesting `photomind new "Rain" 1800 2400 --watch "D:\PhotoMind\PhotoMind.exe"` with the actual launcher path. Wait for a ready viewer. Open the returned `project` to continue. A failed viewer handshake may still leave a saved project. Check it before creating anything else. `photomind view study.photomind` starts a local read-only viewer for saved changes. Stop with Ctrl+C.

## Delivery and troubleshooting

- **Photoshop.** Use 导出 → 交付 Photoshop to get a layered PSD, a reference PNG and a native original. Keep the embedded linear sRGB profile when opening the default 16-bit PSD. The legacy 8-bit option can darken overlapping translucent layers. Check compatibility before exporting complex groups and adjustments.
- **Publishing.** Use PNG, JPEG, WebP or TIFF and choose output dimensions separately. ORA provides another layered exchange format. For video install FFmpeg. Original duration uses the time from the first to the last stroke and spreads steps evenly. Choose 0.25×–64×, a specific duration or one frame per step. Older projects may lack timing. Quick export recalls the last successful settings. Batch export is available in the catalog.
- **Missing strokes.** Check the selected layer, visibility, lock, selection, replay status and focus. For stale live images confirm the working directory, the exact path and whether live connections are disabled. For missing exports check the destination setting and disk permissions.
- **Help.** Open [an issue](https://github.com/WanX609/PhotoMind/issues) with your OS, exact version, a minimal case and the expected behavior. Remove private paths, images, credentials and prompts from diagnostics before sharing.
