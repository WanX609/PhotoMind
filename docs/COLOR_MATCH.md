# Match paint colors to a reference

[中文操作](MANUAL.md#参考图校色) · [English walkthrough](MANUAL.en.md#match-paint-colors-to-a-reference) · [Palette measurements](reference-palette.json) · [Finishing measurements](color-match.json)

Available in source builds. The Windows 0.19.0 and Mac Preview 3 downloads predate this tool.

By default PhotoMind uses the pigments you specify. It never runs a finishing pass automatically. For a visual-only study, exact color codes or deliberate changes to the light, keep that default. If only an export looks different, [check the file's profile and compositing first](LAYERED_EDITING.md#format-boundaries).

## Guide new paint

When sampling is allowed, an agent can borrow a palette **during the original edit**. The photo can have any framing. This option is available in Python, CLI and MCP.

```python
from impasto import Canvas

doc = Canvas(1200, 800)
with doc.reference_palette("reference.jpg", amount=0.8), doc.edit("Distant hills"):
    doc.gradient((0, 0), (0, 800), "#87a6c2", "#d8ccb5")
    doc.stroke([(0, 410), (520, 225), (1200, 370)], "#697e95", 90, brush="wet_oil")
doc.save("hills.photomind")
```

In the CLI, substitute the current revision for `REV` and use a new output name. In MCP, send the same `actions` object to `create`, `preview` or `apply`. Paths must stay inside the workspace. Ask for the `reference_palette` topic only if needed.

```sh
photomind apply work.photomind --base REV --json '{"actions":{"reference_palette":"reference.jpg","amount":0.8,"paint":[{"op":"stroke","path":[[10,20],[390,50]],"color":"#589ae1"}]}}' --preview preview.png
```

- The engine converts the reference to display sRGB, samples it at up to 144 pixels on its longest side and builds an alpha-weighted distribution of colors. It discards spatial positions. Each new paint color moves toward nearby colors in that distribution. Distant accents get less pull. The same input color gets the same adjustment throughout the scope.
- `amount` runs from 0 to 1. At full strength the input to each RGB channel changes by at most 12 levels out of 255. Secondary pigments and gradient stops are included. Wet pickup, relief and blending still affect the final pixels. Lower the strength if fine texture loses contrast.
- The scope adds no separate edit, render or reference layer. Existing strokes, imported pixels, erasers and paint sampled by `overpaint` keep their colors. Saved strokes contain the chosen pigments. Reopening, replay and undo work without the photo. Exit the scope for an exact swatch. Drafts have independent scopes.

## Adjust a finished painting

Use this if a finished painting still has an unwanted cast and the photograph or approved color proof has **the same composition**.

In the Windows application menu or Mac toolbar, choose **Match colors to a reference…**. Review the candidate before applying it. Cancel if it weakens a deliberate color choice. To protect a paint layer, lock it before starting.

## What changes

- The reference can be a PNG, JPEG, WebP, BMP or TIFF up to 64 million pixels. Embedded color profiles and EXIF orientation are taken into account. Crop to the same aspect ratio first. A 1% tolerance allows rounding.
- The engine estimates the overall color difference from the visible overlap. It fits one color transform across the whole composition. The same source color gets the same correction wherever it appears. A feature in the reference cannot paint a new shape.
- A common brightness adjustment and limited chroma changes protect highlights and shadows. Each source channel can move by at most 24 levels out of 255 at full strength. Clipping, wet pickup and layer blending can still change local contrast.
- Strokes, including secondary pigments, filled shapes and gradient stops keep their IDs, geometry, settings and input alpha. Erasers, hidden and locked layers, imported raster pixels and external retouch patches are left alone. The appearance of transparent layers can change when the paint behind them changes.
- The trial is rendered and scored. It is available only if the estimated mean color error decreases. You can undo it in one step. An editable revision increases project size. No reference bitmap or color correction layer is added.

## Use from an agent

In the Python SDK, use a detached draft to examine the exact result before accepting it. Use the same project revision for the entire review.

```python
from impasto import Canvas

doc = Canvas.open("work.photomind")
trial = doc.draft()
result = trial.match_colors("reference.jpg", amount=0.8, base=doc.version)
print(result)
if result["changed"]:
    trial.export("preview.png", overwrite=False)
    # After reviewing preview.png, in the same process
    # doc.accept(trial)
    # doc.save("work.photomind")
```

Use `amount=0` to measure only. Optionally specify `layer="Sky"` to estimate the correction from that layer's footprint and edit only its paint. The measurement still covers the full composition. `before` and, when evaluated, `candidate` include the mean [CIE76 color difference](https://www.w3.org/TR/css-color-4/#color-difference) and a signed Lab bias (painting minus reference). A positive L* value means the painting is lighter on average. Both inputs are reduced in display sRGB to at most 144 pixels on the longest side. Photometric similarity alone cannot judge a composition.

MCP uses the existing tools. Request the `match_colors` topic from `painting_reference`, then use `preview` with the project revision and `actions={"match_colors":"reference.jpg","amount":0.8}`. If a trial was returned, use `apply` with the same base and `actions={"accept":"TRIAL_ID"}`. Keep both inputs inside the workspace. Only the latest retained proposal in that session can be accepted.

## Save a candidate for another session

Run these commands in the folder containing the master and reference. Choose unused file names. Substitute the current revision from the first command for `REV`.

```sh
photomind info work.photomind --brief
photomind stage-edit work.photomind option.photomind compare.png --base REV --json '{"actions":{"match_colors":"reference.jpg","amount":0.8}}'
```

Read the before, after and difference panels in `compare.png`. This leaves the master unchanged. To keep the result later, use `photomind accept work.photomind option.photomind --base REV`. If the master has changed, review again. You can also stage a returned layer stack with `{"actions":{"from_layers":"edited.psd"}}`. Use `preview-edit` instead of `stage-edit` if you only want a preview and the measurements.

## Replaying the same operations with a palette

We rebuilt the three paintings from their recorded operations, once with exact pigments and once with the reference palette at full strength. We repeated the pairs in reverse order. All three use the same subject, which was also used while developing the palette. The original [study instructions](../research/three-studios/prompt.txt) excluded sampling. These follow-ups measure the two editing options and **do not change the comparison with other applications**.

| Painting | Marks | Edits | Mean ΔE76, original → guided ↓ | Luminance SSIM | Texture ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| 03-pm | 62,719 | 18 | 7.9056 → 7.6757 | 0.54682 → 0.55143 | 0.6260 → 0.6186 |
| 04-pm | 53,972 | 18 | 7.8611 → 7.5103 | 0.56305 → 0.56579 | 0.6508 → 0.6427 |
| 08-pm | 82,199 | 19 | 8.3436 → 8.0358 | 0.53493 → 0.53951 | 0.6050 → 0.5974 |

The median color error fell from 7.91 to 7.68. Local brightness contrast fell by about 1.2% relative to each original. No model was called. Across six pairs the median additional engine time was 0.37 s including setup, excluding final rendering, saving and scoring. The paired differences ranged from 0.002 to 0.62 s. File size differences ranged from −40 to +68 KiB. A replay creates fresh IDs. Without guidance every replay matched the published painting pixel for pixel. Both paths kept the same layer layout, stroke paths, final alpha, edit boundaries and mark counts. Save, reopen and undo/redo were checked.

With the archives described below, run `python -m benchmarks.reference_palette path/to/trials` and repeat with `--guided-first`. See [both orders and the separate finishing check](reference-palette.json).

## Static preview accuracy

The same brushwork can look brighter in a small preview if colors are averaged in linear light instead of display sRGB. Previously the preview filter changed on large canvases. The SDK now uses an alpha-weighted Lanczos reduction in display sRGB for stills, matching a direct resize of the exported RGBA image. The native path works in bands, skips empty regions and follows [Pillow's pass order](https://github.com/python-pillow/Pillow/blob/13.0.0/src/libImaging/Resample.c#L821-L825). Brush blending and incremental live and video rendering retain their existing behavior.

Run `python -m benchmarks.observe --proof --repeat 7 --output observation.json`. The 18 static previews matched the resized full render byte for byte on this machine. For the photograph at 384 px, median warmed preview time changed from 16.08 to 4.86 ms on a 1920 × 1080 canvas and from 8.02 to 16.55 ms at 4096 × 2304. At the larger size, preview error relative to the resized render fell from 1.74 to 0. This metric measures **preview consistency**. It says nothing about whether the painter chose the right colors.

We also reopened the three archived 1200 × 800 masters on both builds. We compared `doc.image(max_side=n)` against the published RGBA PNG resized directly to the same dimensions with Pillow Lanczos. At 144 and 256 px the previous build differed by mean ΔE76 0.39–0.48. At 320, 384, 512 and 768 px **the old previews already matched exactly**. The new build matched at all six sizes. That rules out the 384 px resize as an explanation for the study's painting-to-photo gap.

## Check on archived paintings

We reopened all three [PhotoMind finals in the Teton study](../experiments/reports/THREE_STUDIOS.md). Each original render matched its published PNG byte for byte in RGBA. One extra full-strength color adjustment was applied per painting. No prompt, model call or new drawing was involved. These are post-study edits on the same subject. The original comparison and blind votes stand as published.

| Source | Mean ΔE76 before → after ↓ | Luminance SSIM | Texture ratio | Adjustment |
| --- | ---: | ---: | ---: | ---: |
| [03-pm](../experiments/finals/three-studios/03-pm.png) | 7.9056 → 7.3710 | 0.54682 → 0.54670 | 0.6260 → 0.6264 | 1.87–1.93 s |
| [04-pm](../experiments/finals/three-studios/04-pm.png) | 7.8611 → 7.1389 | 0.56305 → 0.56289 | 0.6508 → 0.6509 | 1.93–2.03 s |
| [08-pm](../experiments/finals/three-studios/08-pm.png) | 8.3436 → 7.6952 | 0.53493 → 0.53584 | 0.6050 → 0.6054 | 2.88–3.06 s |

The median dropped from 7.91 to 7.37. The three unmodified Klad 1.0.7 finals scored 8.49, 7.33 and 8.33. They received no corresponding extra pass. This cannot establish a winner at equal cost. SSIM fell slightly in two cases, and none reached the study's structural threshold. No result here establishes how well this will generalize to another subject.

The scores above use the study's [independent script](../research/three-studios/metrics.py) on 1200 × 800 exported images. It measures color and luminance structure on a 96 × 64 grid and adjacent luminance differences at full resolution, relative to the photo. The in-app estimate uses its own grid. The time range covers two runs, each starting from the rendered original, excluding opening, saving and external evaluation. We repeated the check after unifying large-canvas sampling. Scores and file sizes matched. The new projects with undo history grew by 4.1–8.4 MiB. Every file was reopened and checked for pixel equality. Undo restored each original exactly.

To repeat, unpack the three `teton-rN-projects.zip` archives from the [study release](https://github.com/WanX609/PhotoMind/releases/tag/study-teton-2026) into the same folder. Use a source build from this checkout. Set `RAYON_NUM_THREADS=8` to match this run. From the repository root run `python -m benchmarks.color_match path/to/trials`. The benchmark uses temporary copies and checks the original layers, mark IDs, bounds and alpha. [Host and per-project results](color-match.json) include file sizes, timings and both sets of scores.

Run `python -m pytest tests/test_color_match.py` for controls including an identical high-frequency PNG above the large-canvas threshold, an accent that needs the opposite correction to its background, protected layers, two-pigment wet paint, EXIF rotation and a linear ICC profile.
