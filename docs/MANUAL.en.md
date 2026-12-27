# PhotoMind user manual

[Home](../README.md) · [中文手册](MANUAL.md) · [Command examples](examples/) · [Research](../research/ROADMAP.md)

For Windows 0.21.2, Mac preview 0.21.0 and the Impasto 0.9.2 engine. Windows controls are shown in English.

## Try a painting

Download [Vespers in the Mist](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/dusk-bend.photomind). Keep the original and practice on a copy. Choose Open (Ctrl+O on Windows, ⌘O on Mac). Look for 26 layers. In Windows, play the history with **Playback**. Leave replay before editing. Create a layer, add a small reflection on the water and use undo and redo to compare. Save a copy before exporting.

Try [Among Mossy Ruins](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/moss-ruins.photomind) for an architectural subject or [Spring by the Lake](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/spring-lake.photomind) for densely layered brushwork. The three files contain the editable originals. When you distribute a flat image or a PSD, keep your original `.photomind` document for future revisions.

**Windows language**　Open **Settings → Appearance → Display language** (设置 → 外观 → 显示语言). The default follows your system. English and Simplified Chinese are built in. For 日本語 or 한국어, open **Plugins** with Ctrl+Shift+X, install [PhotoMind Languages](https://github.com/WanX609/PhotoMind-Languages) and click **Enable**. Choose your language and reopen PhotoMind. Disable, update or roll back the pack in Plugins. If it becomes unavailable, the interface falls back to English. Project paths and existing layer names stay unchanged.

## Installation and updates

- **Windows x64**　Download the [installer or portable ZIP](https://github.com/WanX609/PhotoMind/releases/tag/v0.21.2). The installer is per user. For the ZIP, extract the entire folder to a writable location and launch the outer `PhotoMind.exe`. Keep `current` and `packages` in place. The app bundles .NET and Python, requires Edge WebView2 and has no Authenticode signature.
- **Verify**　On Windows run `Get-FileHash .\dusk-bend.photomind`. On Mac run `shasum -a 256 filename`. Check SHA-256 against the release, or check the original projects against the checksums on [0.17.0](https://github.com/WanX609/PhotoMind/releases/tag/v0.17.0).
- **Updates**　From 0.21.1, Windows reads one stable release index and downloads the version you checked. PhotoMind checks automatically and asks before downloading by default. In **Settings → Software updates**, you can select automatic downloads or manual checks. If an older portable copy still checks a local folder, choose **Switch to GitHub** when available. Save, finish jobs and close live views before restarting. You can also extract a new portable ZIP in a separate folder. Update plugins and Python wheels separately.
- **If a transfer stalls**　Starting with 0.20.1, you can cancel an online check or a download. Starting with 0.21.2, PhotoMind retries temporary network failures up to twice. After a cancellation or interruption, downloading the same package resumes where you left off if the server supports byte ranges. Your old version handles the first upgrade. If it gets stuck, download the installer or a fresh portable ZIP from the release page.
- **Remove**　Back up projects, recovery files and tools elsewhere. Exit the app and use Windows Installed Apps or remove just the extracted portable folder.

### Recover a stalled Windows update from a folder

This example updates an older version to 0.21.2. Keep your projects, installation and cache in place.

1. Download the [index](https://github.com/WanX609/PhotoMind/releases/download/v0.21.2/releases.win.json) and [full update package](https://github.com/WanX609/PhotoMind/releases/download/v0.21.2/PhotoMind.Studio-0.21.2-full.nupkg) from the same official release. Verify the [checksums](https://github.com/WanX609/PhotoMind/releases/download/v0.21.2/SHA256SUMS.txt). Put both files in one empty folder. Keep their names and leave the package compressed.
2. If the old version is still waiting for the network, save your work, quit normally and reopen PhotoMind. In **Settings → Software updates**, click **Change folder** or **Choose folder** and select that folder.
3. Check for updates, confirm the version and download the update. Save your work and choose **Restart to update**. To resume online updates, return to **Software updates**, choose **Restore defaults** or **Switch to GitHub** and check that the location reads **GitHub Releases**.

### Windows plugins

Starting with 0.21.0, PhotoMind opens each active script view in a separate process with resource limits by default. If an older plugin fails to run, check for updates first. Use browser compatibility mode in Plugins only for trusted plugins.

Press Ctrl+Shift+X. Check the source, version and permissions before installing and enabling a plugin. With two or more plugins installed, select **Check all for updates**. Review each result separately. An unavailable source does not block the others. If an update needs more permissions, enable it again after review. Choose **Earlier versions** for up to three retained releases. Rolling back switches to manual checks.

Each plugin defaults to manual updates. Choose **Notify only** for a catalog or HTTPS source. Signed plugins installed through the official catalog can also apply compatible updates at next launch. New permissions and plugins shared with agents require manual review. Choose **Check manually** to cancel a staged update.

An enabled plugin can share techniques, palettes and canvas presets. Select **Share with local agents → Allow sharing**. From another workspace, run `photomind reference capabilities`. This excludes scripts and prompts. Revoking access leaves independent copies and existing artwork intact.

If a view fails or times out, choose **Retry** and reopen the relevant page. For damaged files, check for updates and select **Repair plugin**. If the contents of the same version changed, obtain the original package or a newer version from its author. Removing a plugin leaves artwork and separately saved tools intact.

## Share a brush

Try [tidelight.json](examples/tidelight.json), a brush that lays down blue-green paint and catches light along the crest. In an empty folder with that file, use the [command line](#command-line) to register it and inspect what it accepts.

```sh
photomind technique tide --input tidelight.json
photomind reference tool:tide
```

1. On Windows, open a project saved in that folder. In **Tool library**, select `tide`. Change the glint color or the width (6–120 px), try it on a draft, then apply the result or discard it. **Use as brush** follows your own path on the selected layer.
2. **View call parameters** gives you a short call for an agent that already has the tool. **Hand off to Agent** then **Save tool** gives this project's agent a copy with your chosen settings. Check the destination and name before saving.
3. For another workspace, run `photomind technique tide --pack artist.tide.pmpack`. Copy the pack there and inspect it with `photomind reference tool:tide:artist.tide.pmpack`. On Windows, look under **Tool library → Plugins**. These data packs contain drawing instructions and parameter definitions. No scripts run when a brush loads.

An agent can use `photomind reference authoring` to design a tool. To combine brushes, save their versioned `use` calls in a new technique. The result includes the drawing steps it needs. Changes to the original brushes cannot alter it. If a direct call reports a changed revision, inspect the tool again before using it.

## Mac preview

Choose [Apple silicon or Intel](https://github.com/WanX609/PhotoMind/releases/tag/v0.21.0) for macOS 15 or newer. These builds are ad hoc signed, without a Developer ID signature or Apple notarization. Gatekeeper may block them. Read [Apple’s guidance](https://support.apple.com/102445), check the release hashes or [build from a reviewed checkout](../macos/README.md).

Unzip the app into Applications. Set English, Simplified Chinese, Japanese or Korean under **System Settings → General → Language & Region → Applications**. Reopen the app. Use **New Canvas** to set dimensions and a save location, or ⌘O to open an existing project. Pick a brush, color and size in the right sidebar. Select or add a layer, paint and toggle visibility. Each committed gesture saves to the open project. Use ⌘Z to undo and ⇧⌘Z to redo. Choose **Save a Copy** to keep a separate version, especially if another process has updated the source. Export PNG, JPEG, PSD or ORA. The standalone CLI works with the window closed.

This single-window preview omits live sessions, replay, client orchestration, plugins and in-app updates. To upgrade, back up your work, quit and replace the app.

**Pixel consistency.** All three gallery projects reopen on Windows and both Mac architectures. Compared with the Windows PNGs, the Mac preview differed by one 8-bit channel level on 2–3 of 3.84 million pixels in Among Mossy Ruins and 8–10 pixels in Spring by the Lake. Vespers in the Mist matched exactly. See the [measurements](RELEASE_CHECKS.md) and [release checks](https://github.com/WanX609/PhotoMind/actions/workflows/published.yml).

## Projects and recovery on Windows

**Create and manage.** Use + to open a project, start a session or make a canvas. Set pixel dimensions or choose a preset. PPI describes the print scale. Resizing the canvas changes the space around the artwork. Resampling changes the image. For a smaller deliverable use export dimensions. Duplicate important originals before destructive resizing.

The home page shows your last four items. **Projects** includes the works folder and previously opened files. Search, switch views, pin or open a project. The context menu lets you locate files, remove an entry, create a copy, or rename a closed project. Removing the entry keeps the disk file. Use **Locate again…** if a file has moved. Reconnect external disks and refresh the catalog when needed.

**Paths.** In Settings → Save and export choose where new works and exports go. Automatic filing normally creates a separate folder under Documents/PhotoMind for the client and each work. Unrecognized clients share the `其他 Agent` folder. Explicit paths take precedence. By default exports go to the `导出` subfolder next to the project, or under the works directory for an unsaved canvas. Select a fixed export directory to collect deliverables in one place. Always use the actual `project` path in an Agent response.

**Save.** Ctrl+S writes the original. Ctrl+Shift+S creates a copy. Desktop recovery is scheduled about 1.2 seconds after editing stops or about every eight seconds while you work. Disk writes take additional time. **Backed up** means the recovery copy under `%LOCALAPPDATA%\PhotoMind\Recovery` was updated. The original still needs a save. On restart inspect the recovery prompt or use **Recover projects** from the main menu. Save the recovered work as a separate file. Also check unfinished Agent working copies. Discarding a change discards its desktop recovery copy. The most recent unsaved operations could be lost.

**History.** The History panel shows the current branch. Open All versions to compare, name a revision, open a separate copy or restore as a new revision to keep later work. Save after naming. Use Ctrl+Tab to switch tabs, drag to reorder, middle click to close and Ctrl+Shift+T to reopen a closed project. Session restore is optional in Workspace settings.

## Paint and revise

| Goal | Windows control |
|---|---|
| Brush, size, opacity | B, then the top options bar |
| Move a layer | V or M |
| Select a rectangle, select all, clear | R, Ctrl+A, Ctrl+D. The brush and eraser respect the selection |
| New or duplicate layer | Ctrl+Shift+N or Ctrl+J. Drag rows to reorder and double click a name to rename |
| Undo or redo | Ctrl+Z or Ctrl+Shift+Z. Return focus from a text field to the canvas first |
| Find a technique | Ctrl+K. Search for its name or command. Star tools you use often |
| Preview automatic brushwork | Auto strokes. Accept a trial to commit it as an edit or cancel to discard it |
| Manage plugins | Ctrl+Shift+X. Check the publisher and requested permissions before enabling a package |

Use separate layers for the background, subject and areas that need recoloring. Save a named version at visual milestones. To create reusable techniques see [the toolkit](KIT.md) and [plugin interface](../plugins/API.md).

## Give an agent the canvas

**Integrated Codex.** In Settings → Agent connection choose Codex and CLI. Use a signed-in local client with App Server support. Describe the work and confirm what will be sent. You can attach an overview or selection preview. Cropping the preview still allows the client to access the complete working copy. Use a dedicated workspace, review edits before accepting and keep the original if another writer is active. The external client handles the model account and billing.

**Other clients.** Use manual handoff, the [integrations repository](https://github.com/WanX609/PhotoMind-Integrations), Python, the CLI or MCP. The API settings page manages profiles, keys and model discovery. Saving a provider there does not start an autonomous drawing task. Local editing and the painting engine work without a model account.

Try giving your agent this brief.

> Create a layered 1800 × 1200 landscape in PhotoMind. Keep the storm, ridge and grass separate. Step back to review the composition. Inspect the focal point and correct one structural issue. Keep the native project, export a PNG and a layered PSD, and give me the actual file paths and the current revision. Work in the agreed directory without replacing an existing file.

For a handoff, include the selected project path, current revision, intended edit and details to preserve. In Python, reuse `Canvas.open(path)`, group edits with `with c.edit("…")`, then `c.save()`. For a long job use `c.autosave(path)` to save on commits.

## Live and replay

On Windows, an explicit watch request switches from a finished live view on the first mark of the new work. The previous tab stays open. Pin it with the button next to the canvas name to stay there. When the view is pinned or paused, another tab is active, or another agent is drawing, click the **New painting** notice to switch.

**Pixel art.** Click the zoom percentage in the editor, the arrow beside it in Live painting, or the magnifier in replay. Under **Magnification**, choose Auto, Sharp pixels or Smooth. Auto shows sharp pixels at 200% for canvases up to 256 × 256 and at 800% for larger ones. Select 1600% to inspect individual cells. Drag a zoomed replay to pan. This preference leaves the document and exports unchanged.

Open **Live painting** to join an existing local session or await the next one. **Natural painting** spreads bursts over time, so the displayed image can trail the latest save. **Original speed** shortens the delay. **Quick preview** shows the latest composite. The floating stroke detail view can be disabled in settings. Ending a session may skip queued frames to show the finished work.

A live view is read-only. Install and enable [Collaboration](https://github.com/WanX609/PhotoMind-Collaboration) to see layers, request a stop or create a separate editable copy. Wait for a confirmed stop and synchronization before taking over the original. For unsupported clients or conflicting edits, keep both copies. [Custom Shortcuts](https://github.com/WanX609/PhotoMind-Shortcuts) is a separate extension. Plugin installation and updates are optional.

From **Open saved version** open replay. **Recorded timing** keeps pauses and batches. **Original speed** distributes the steps uniformly across the first-to-last stroke interval. Speed multiples use the uniform rhythm. Choose a fixed number of steps per second for close inspection. Use left/right arrows to step and Space to pause or resume. Switching tabs pauses and preserves your progress in the current version. Pausing a local replay leaves the Agent running.

## Command line

**Run without a desktop or system Python.** The [Codex, Claude Code and DeepSeek Harness plugins](https://github.com/WanX609/PhotoMind-Integrations) look for a compatible engine before asking for permission to install a shared copy. For a manual setup, download [Windows x64](https://github.com/WanX609/PhotoMind/releases/download/v0.21.0/photomind-windows-x86_64.zip), [Linux x64](https://github.com/WanX609/PhotoMind/releases/download/v0.21.0/photomind-linux-x86_64.tar.gz), [Mac arm64](https://github.com/WanX609/PhotoMind/releases/download/v0.21.0/photomind-macos-arm64.tar.gz) or [Mac Intel](https://github.com/WanX609/PhotoMind/releases/download/v0.21.0/photomind-macos-x86_64.tar.gz). Check the matching SHA-256 file on the [release page](https://github.com/WanX609/PhotoMind/releases/tag/v0.21.0). Extract the whole archive. Use `./impasto` on macOS and Linux or `.\runtime\python.exe -I -B -X utf8 -m impasto` on Windows in place of `photomind`. Keep artwork outside this folder. Video export requires FFmpeg.

To pick up a large project, run `photomind info work.photomind --brief` to get the current revision and layer outline. Use `info` on its own to inspect more detail.

The Windows edition includes `.\current\runtime\python.exe -m impasto` in the portable folder. On Mac, use `/Applications/PhotoMind.app/Contents/Resources/bin/photomind`. You can substitute either for `photomind` below. For a standalone interpreter, use a fresh Python 3.10+ virtual environment and download the wheel matching your platform.

[Windows x64](https://github.com/WanX609/PhotoMind/releases/download/v0.20.0/impasto_paint-0.9.2-cp310-abi3-win_amd64.whl) · [Mac arm64](https://github.com/WanX609/PhotoMind/releases/download/v0.21.0/impasto_paint-0.9.2-cp310-abi3-macosx_15_0_arm64.whl) · [Mac Intel](https://github.com/WanX609/PhotoMind/releases/download/v0.21.0/impasto_paint-0.9.2-cp310-abi3-macosx_15_0_x86_64.whl)

Run `python -m pip install ./filename.whl` with the real filename. This installs NumPy, Pillow and both `photomind` and `impasto` commands. For source builds use Rust, Python and `python -m pip install .` from the repository root. To include MCP use `python -m pip install ".[mcp]"` and set the client's command to `photomind mcp --root /path/to/workspace`. Grant access only to the intended workspace.

In a new folder, save [light.json](examples/light.json) and [retouch.json](examples/retouch.json). Here is a shell example with POSIX syntax. See the [PowerShell equivalent](CLI.md). Check each command's exit code. On a conflict, inspect the current revision and redo the proposed edit against it, or keep a separate file.

```sh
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

Ordinary drawing works without opening a window. Keep discovery enabled so a Windows user can join through **Live painting** while the agent is still drawing. If no canvas appears, check the desktop's local reception setting, Windows account and the producer's environment. Reserve `IMPASTO_LIVE=0` for explicit offline work, batch jobs or benchmarks. The SDK reads it on startup. Restore the default before starting the next ordinary session.

To watch from the first mark on Windows, run `photomind new "Rain" 1800 2400 --watch "D:\PhotoMind\PhotoMind.exe"` with the actual launcher path. Wait for a ready viewer. Open the returned `project` to continue. A failed viewer handshake may still leave a saved project. Check it before creating anything else. `photomind view study.photomind` starts a local read-only viewer for saved changes. Stop with Ctrl+C.

## Delivery and troubleshooting

**Editing layers with attached sources.** Current Windows source builds show a tag such as `HTML` before the layer name. It stays with the layer ID when you rename it. Press Ctrl+Shift+N to paint on a separate layer. Painting directly on a tagged layer can prevent the original editor from updating it safely. Verify the source in that editor before handing it back. Older builds may omit the tag and lose the source on save. Use a copy if you are unsure.

**Hand off an editable project.** Keep the original. Current source builds can write a compatible copy with `photomind export original.photomind handoff.photomind`, including layers, marks and history. If both clients list `compact` in `photomind export --help`, add `--policy compact` to reduce repeated brush data. Older clients cannot open these v2 files. To convert back to v1, export to a new filename from a current build without that option.

- **Photoshop.** Use **Export → Export for Photoshop** to get a layered PSD, a reference PNG and a native original. Keep the embedded linear sRGB profile when opening the default 16-bit PSD. The legacy 8-bit option can darken overlapping translucent layers. Check compatibility before exporting complex groups and adjustments.
- **Publishing.** Use PNG, JPEG, WebP or TIFF and choose output dimensions separately. ORA provides another layered exchange format. For video install FFmpeg. Original duration uses the time from the first to the last stroke and spreads steps evenly. Choose 0.25×–64×, a specific duration or one frame per step. Older projects may lack timing. Quick export recalls the last successful settings. Batch export is available in the catalog.
- **Missing strokes.** Check the selected layer, visibility, lock, selection, replay status and focus. For stale live images confirm the working directory, the exact path and whether live connections are disabled. For missing exports check the destination setting and disk permissions.
- **Help.** Open [an issue](https://github.com/WanX609/PhotoMind/issues) with your OS, exact version, a minimal case and the expected behavior. Remove private paths, images, credentials and prompts from diagnostics before sharing.

## Receive changes from another editor

Windows 0.20.0 and Mac Preview 4 can open PSD and ORA files. Older downloads may only support export.

**Starting with an artist's file** · Open an RGB 8/16-bit PSD or ORA directly and save a new `.photomind` project. The layers are editable. A PSD or ORA has no PhotoMind stroke history.

**Continuing a PhotoMind painting** · Keep the native master and send a separate layered export to the artist. Ask them to keep the canvas size, distinct layer names and embedded profile and return the complete layer stack in a new file.

1. Open the original `.photomind` project. Choose **Receive changes…** in the top-left application menu on Windows or in the toolbar on Mac.
2. Select the returned file. Check the preview and the list of replaced or removed layers. **Missing layers will be removed in the new revision.** If you received a flattened proof, cancel and open it separately.
3. Choose **Apply changes**. Unchanged layers can keep their original strokes. Local retouching and erasing cover just the affected pixels. You can undo the entire update in one step. Save on Windows, then ask the agent to reopen the master at its latest revision.

Text and smart objects use rendered pixels. For unsupported adjustments or effects, work on a copy and merge only the necessary layers in the original editor. Compare with a proof PNG. See [commands, compatibility and measured results](LAYERED_EDITING.md).

## Match paint colors to a reference

**While painting**, you can ask an agent to use a photo's palette for new paint, such as distant hills, while keeping your foreground untouched. The [`reference_palette` option](COLOR_MATCH.md#guide-new-paint) works within the same edit in Python, CLI and MCP. The reference can have a different composition. Normal undo, save and replay still work. Leave it off for exact swatches, deliberate shifts or visual-only references. Use it only when sampling is allowed.

**After painting**, use the following option if the work has a color cast and the reference has the same framing.

Open a native painting and choose **Match colors to a reference…** in the Windows application menu or the Mac toolbar. Pick a photo or color proof with the same framing. Check the preview, especially skin tones and intentional shadows. Windows lets you drag the divider. **Apply changes** keeps the edit as a single undoable revision. Save the project on Windows. Mac saves on acceptance.

PhotoMind recolors editable paint and leaves imported pixels and locked layers alone. Lock any layer you want to protect. If you only have a PSD, add native paint first. A lower error score means colors are closer on average. Keep the version that suits the painting. [What changes and how to measure it](COLOR_MATCH.md)
