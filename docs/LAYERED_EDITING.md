# Layered editing with another studio

Requires Windows 0.20.0, Mac Preview 4 or Impasto 0.9.2 or later. Older desktop builds may only support export.

## Which file to keep

Keep a **.photomind master** and exchange a separate PSD or OpenRaster file. A painter can change a layer, mask or group in Photoshop, and an agent can continue in PhotoMind without tracing a flattened image. The master holds the editable marks, brush settings, tags and earlier versions. An external file alone cannot restore that history.

| Task | Recommended route |
| --- | --- |
| Start from an artist’s PSD or ORA | Open it as a new document, save the result as a native project |
| Continue a native painting | Export a layered copy, make changes in the other editor and **return the entire stack** to the original project |
| Keep a different canvas size or a different project lineage | Open separately |
| Deliver to Photoshop | Keep the embedded profile. A native linear project defaults to 16-bit linear RGB |
| Work with Krita or GIMP | Use ORA for ordinary paint layers. Check the receiving editor’s blending and opacity. Use PSD if you need editable pixel masks |

## Desktop

Use **Open** to start a new project from an artist's file. Save it as a new native document. On Mac, choose the destination when prompted.

To keep your original strokes, open the native master first. Choose **Receive changes…** in the Windows application menu or Mac toolbar, then pick the returned PSD or ORA. Check the preview, particularly replaced or missing layers. On Windows drag the divider to compare before and after. Cancel to leave the master alone. **Apply changes** accepts one reviewed revision. Save on Windows. Mac saves the revision on acceptance. If either file changes during review, reopen the current version and review it again.

For a file that already looks different immediately after export, check its embedded profile and the editor’s blend settings first. If the painting itself has a color cast relative to a photo, try [matching the editable paint to a reference](COLOR_MATCH.md) in a separate revision.

## Commands

```sh
impasto import-layers artist.psd work.photomind
impasto info work.photomind --brief
impasto export work.photomind for-artist.psd
# After editing in another application, substitute the current revision for REV.
impasto import-layers edited.psd work.photomind --base REV --preview
impasto import-layers edited.psd work.photomind --base REV
impasto export work.photomind reviewed.ora
```

The first import refuses an existing destination. An update checks the current revision, then checks the native save token again in the write transaction. The CLI preview makes no changes. The second command reads the external file again. Use a retained MCP trial when the exact reviewed bytes must survive a subsequent change to the returned file.

```python
from impasto import Canvas

doc = Canvas.open("work.photomind")
base = doc.version
report = doc.receive_layers("edited.psd", base=base, preview=True)
print(report["warnings"], report["removed"], report["replaced"])
# After review
doc.receive_layers("edited.psd", base=base)
with doc.edit("Evening highlights"):
    doc.layer("Glints")
    doc.stroke([(80, 82), (112, 79)], "#efd392", 6, brush="wet_oil")
doc.save()
doc.export("returned.psd", overwrite=False)
```

MCP uses the standard tools. For an initial import, pass `actions={"from_layers":"artist.psd"}` to `create` without dimensions. On an existing project use `preview` with the current revision and the same action shape. To apply a returned trial, pass `actions={"accept":"TRIAL_ID"}` to `apply` with the original base. There is no trial if nothing changed. Use paths inside the workspace.

## What happens to the original

* PhotoMind matches stable layer identifiers, then names unique on both sides. It verifies the pixels before reusing native marks. Keep names distinct when the other application removes IDs.
* A local retouch becomes an editable raster operation over the original marks. A coverage mask keeps the pixels between disconnected changes editable. Clearing existing paint also works. A wholesale repaint, changes to a baked mask or an ambiguous match may require replacement. The previous version keeps all prior marks.
* The returned file sets layer order, groups and visibility. **Layers missing from the returned stack disappear from the new version.** Check the preview, especially after someone flattened or merged layers. Undo the receipt in one step.
* Standalone imports follow the embedded colour space for linear sRGB or encoded sRGB. Returning edits keeps the original blend space by default. Use `--blend file` or `blend="file"` to adopt external blending and bit depth. This can change how untouched translucent layers look. The engine keeps brush mixing in linear light.
* The source file stays separate. Use a new delivery name to keep the previous PSD available, including its editable Photoshop-specific content.

## Format boundaries

| Feature | PSD | OpenRaster |
| --- | --- | --- |
| Pixel layers | RGB version 1, 8 or 16 bits/channel, raw, PackBits, ZIP and ZIP prediction | PNG layers, converted to sRGB8 |
| Groups | Isolated and pass-through, opacity and visibility | Standard stacks and isolation |
| Masks | Editable pixel masks, stored as 8-bit coverage. Check feathering and density | A paint mask is baked into that layer. Group masks and clipping require merging the affected stack or choosing PSD |
| Text and smart objects | Cached pixels when available. Font, object contents, external links and effects are not editable | Convert to paint layers in a copy first |
| Unsupported effects | Adjustment layers, unsupported blend modes and uncached vector masks can block import. Rasterize the affected group in a copy. Check warnings for styles, fill opacity and Blend If | Convert effects and nonstandard blends in a copy. Inspect export preflight before choosing a merge |
| Colour | Linear sRGB and sRGB. Other supported RGB profiles use LittleCMS through an 8-bit conversion with a warning. Convert CMYK, Lab, 32-bit and PSB to RGB PSD first | Embedded PNG profiles are interpreted on import. Third-party software may ignore PhotoMind’s blend-space hint |

PhotoMind does not execute linked content or extract an archive to disk. Files must be below 2 GiB. Decoded layers and masks have a 512 MiB import budget. The engine accepts up to 64 million canvas pixels for exchange, the desktop up to 16 million and 8192 on either side. Untransformed single rasters retain off-canvas pixels. Repainting, applying effects or transforming a layer may crop delivery to the canvas. Native history remains the recovery path.

## Interoperability checks

The following measurements use local Photoshop 24.5.0 and three published native paintings. They describe file exchange, independent of any comparison between a painting and its reference photograph. The edits rename the top layer, change its opacity to 65%, paint a small rectangle, add a group and one paint layer, and save a new layered PSD. The native project receives the edit and adds a wet-oil mark on a new layer. After saving and reopening the project, Photoshop reopens the new PSD and toggles layer visibility to force recomposition. Comparison uses an 8-bit sRGB PNG from Photoshop and PhotoMind’s PNG at the same resolution.

| Painting | Size | Original paint layers retained intact | Locally patched | Final RGB mean absolute error, 0–255 | Max per channel |
| --- | --- | ---: | ---: | ---: | ---: |
| Vespers in the Mist | 1800 × 1200 | 25 of 26 | 1 | 0.25043 | 1 |
| Spring Lake | 2400 × 1600 | 19 of 20 | 1 | 0.25020 | 1 |
| Moss Ruins | 2400 × 1600 | 14 of 15 | 1 | 0.24336 | 1 |

All three comparisons had identical alpha. A separate synthetic strip tested 20 PSD blends at opaque colours. Its largest difference was 2 for sRGB8 and 1 for linear RGB16. These samples do not establish bounds for arbitrary files.

Krita 5.2.14 opened and resaved an ORA and two RGB PSDs containing the same nested sample. PhotoMind’s reimport differed from Krita’s PNG by at most one channel level. **The external editors still differ.** In this sample Krita read an 82% PSD group at 100% and dropped a lock. ORA preserved group opacity but used encoded-sRGB blending. The default 16-bit PSD matched Photoshop most closely. Check a visible proof after changing editors.

Run `python -m pytest tests/test_layered.py tests/test_exports.py tests/test_mcp.py` for portable checks. On Windows with Photoshop and the development dependencies, `python -m benchmarks.linear_delivery SOURCE.photomind NEW_DIRECTORY` also exercises an actual editor opacity edit, reimport, undo, reopening and continued painting on copies. Use an opaque painting with a visible unlocked top layer.

## Measuring review latency

The Windows engine now compares layers in the returned stack order and hands verified tiles directly to the compositor. Accepting a direct draft reuses its rendered frame. An explicit UI refresh can also reuse unchanged layer thumbnails. Neither cache is written into the painting.

| Painting | Review before → after, median of 3 | Full refresh after acceptance, single check |
| --- | ---: | ---: |
| Moss Ruins | 26.99 → 7.03 s | 23,479 → 9 ms |
| Spring Lake | 7.76 → 2.74 s | 15,668 → 9 ms |
| Vespers in the Mist | 2.00 → 2.12 s | 102 → 7 ms |

The smaller painting did not benefit at review time. Each timed run used a fresh engine process with eight Rayon threads. Review starts after opening the master and ends with the proposed full image in the worker. The separate refresh check forces a complete sync, including all thumbnails, which ordinary acceptance does not require. It ran once per build and painting. Timings exclude WebView transfer, file pickers, disk save and application startup. The accepted frame matched the preview byte for byte. All output hashes matched [the baseline](https://github.com/WanX609/PhotoMind/commit/55259682db3e2297fe3abd7c04b9cd5b76bc6e89).

See the [measurements](layer-review.json). To check an edited copy, run `python -m benchmarks.layer_review ORIGINAL.photomind RETURNED.psd --proof PROOF.png` with a PNG from the same external save. The check runs in memory and leaves both inputs unchanged.

File layout follows the [Photoshop specification](https://www.adobe.com/devnet-apps/photoshop/fileformatashtml/) and the [OpenRaster layer stack specification](https://www.openraster.org/baseline/layer-stack-spec.html). The colour component modes use the [W3C compositing equations](https://www.w3.org/TR/compositing-1/#blendingnonseparable).
