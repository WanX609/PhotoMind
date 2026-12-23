"""Preflight a fixed revision. Publish complete files only, without executing project code."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, features

from .files import FORMATS, PROJECT_SUFFIX, publish
from .model import Layer, State, color, uid
from .render import pixels

_ORA_OP = {
    "normal": "src-over",
    "multiply": "multiply",
    "screen": "screen",
    "overlay": "overlay",
    "darken": "darken",
    "lighten": "lighten",
    "difference": "difference",
    "soft_light": "soft-light",
    "hard_light": "hard-light",
    "color_dodge": "color-dodge",
    "color_burn": "color-burn",
    "color": "color",
    "luminosity": "luminosity",
    "hue": "hue",
    "saturation": "saturation",
    "add": "plus",
}


class ExportError(ValueError):
    """Preflight blocked a lossy or unsupported delivery. Inspect report for affected layers."""

    def __init__(self, report):
        self.report = report
        super().__init__("; ".join(issue["reason"] for issue in report["issues"]))


class Plan:
    def __init__(self, doc, fmt, revision, layer, policy, background, proof=False, psd_depth=None):
        doc._idle()
        fmt = FORMATS.get(str(fmt).lower().lstrip("."))
        if not fmt:
            raise ValueError("supported formats: PNG, JPEG, WebP, TIFF, PSD, ORA, MP4, PhotoMind")
        if policy not in ("strict", "merge"):
            raise ValueError("policy must be 'strict' or 'merge'")
        if fmt != "JPEG" and background is not None:
            raise ValueError("background is used only to matte JPEG")
        self.matte = color(background) if background is not None else None
        if self.matte and self.matte[3] != 255:
            raise ValueError("JPEG background must be opaque")
        self.size = doc._size_at(revision)
        self.renderer = doc._renderer.for_size(self.size)
        if layer is not None:
            layer = doc.layer_id(layer, revision=revision)
        self.layer = layer
        self.fmt = fmt
        self.policy = policy
        if psd_depth is not None and (type(psd_depth) is not int or psd_depth not in (8, 16)):
            raise ValueError("psd_depth must be 8 or 16")
        self._surface = None
        self.merged = {}
        self.revision = doc.version if revision is None else revision
        self.source = doc._history[self.revision].state
        self.depth = (psd_depth or self.source.channel_depth) if fmt == "PSD" else 8
        self.linear = self.depth == 16 and self.source.composite_space == "linear"
        self.ppi = self.source.ppi
        self.tree = self.source.clone()
        self._image = None
        if layer is not None:
            n = self.tree.nodes[layer]
            n.visible, n.clip, n.mode = True, False, "normal"
            self.tree.roots = [layer]
        layered = fmt in ("PSD", "ORA")
        self.report = {
            "format": fmt,
            "size": self.size,
            "ppi": self.ppi,
            "revision": self.revision,
            "layer": layer,
            "depth": self.depth,
            "color": "PhotoMind Linear sRGB"
            if self.linear
            else "sRGB RGB"
            if fmt == "JPEG"
            else "sRGB RGBA",
            "flattened": not layered,
            "policy": policy,
            "ready": True,
            "issues": [],
            "omitted": ["individual strokes", "generation batches", "history", "tags", "brushes"],
            "baked_masks": [],
            "merged_layers": [],
            "warnings": [],
        }
        if not layered:
            self.report["omitted"].append("editable layers")
        w, h = self.size
        if layer is not None and self.source.nodes[layer].adjustment:
            self.issue("an adjustment has no isolated pixels, export its group or the canvas")
        if fmt == "JPEG":
            self.report["omitted"].append("transparency")
            self.report["background"] = self.matte
            if not self.matte and self.composite().getextrema()[3][0] != 255:
                self.issue("transparent pixels need an explicit opaque JPEG background")
        if fmt == "WEBP" and (max(w, h) > 16383 or not features.check("webp")):
            self.issue("WebP requires a WebP-enabled Pillow build and sides <= 16383")
        if fmt == "PSD" and max(w, h) > 30000:
            self.issue("PSD supports at most 30000 pixels per side. PSB is not available.")
        if layered:
            self.report["warnings"].append(
                "Keep the embedded linear sRGB profile when editing. External blending, layer opacity and clipping can vary."
                if self.linear
                else "Check blend modes, layer opacity and clipping in the destination editor."
                if self.source.composite_space == "srgb"
                else "Linear sRGB compositing can differ from external editor blending. "
                "Compare the saved preview and the recomposed layers."
            )
            self._plan_stack(self.tree.roots)
            nodes = list(self.nodes())
            records = sum(1 + (n.children is not None) for n in nodes)
            if fmt == "PSD" and records > 8000:
                self.issue("PSD export is limited to 8000 records including group dividers")
            self.report["layer_count"] = len(nodes)
            self.report["flattened"] = len(nodes) == 1 and bool(self.merged)
            self.report["preserved"] = [
                "layer order",
                "groups",
                "visibility",
                "opacity",
                "names",
                "transparent pixels",
            ]
            if fmt == "PSD":
                self.report["preserved"] += ["supported blend modes", "layer masks", "clipping"]
            else:
                self.report["omitted"].append("alpha locks")
        if psd_depth is not None and fmt != "PSD":
            self.issue("psd_depth is only available for PSD")
        if proof and not self.linear:
            self.issue("proof requires a 16-bit linear PSD")
        if self.linear and not features.check("littlecms2"):
            self.issue("16-bit PSD needs Pillow with ImageCms. Use an 8-bit PSD for compatibility.")
        self.report["ready"] = not self.report["issues"]

    def nodes(self):
        def children(keys):
            for key in keys:
                n = self.tree.nodes[key]
                yield n
                if n.children:
                    yield from children(n.children)

        return children(self.tree.roots)

    def issue(self, reason, node=None):
        item = {"reason": reason}
        if node is not None:
            item.update(id=node.id, name=node.name)
        self.report["issues"].append(item)

    def _plan_stack(self, ids):
        end = 0
        reasons = []
        for idx, key in enumerate(ids):
            n = self.tree.nodes[key]
            reason = None
            if n.adjustment:
                reason = "a live adjustment depends on the layers below"
            elif n.mode == "erase":
                reason = "an erase layer depends on the layers below"
            elif self.fmt == "ORA" and n.mode not in _ORA_OP and n.mode != "pass_through":
                reason = f"{n.mode} cannot be represented in baseline OpenRaster"
            elif n.clip and (idx == 0 or self.fmt == "ORA"):
                reason = "clipping needs its base and a compatible clipping stack"
            elif self.fmt == "ORA" and n.mask is not None and n.children is not None:
                reason = "a group mask cannot be represented in baseline OpenRaster"
            if reason:
                end = idx + 1
                reasons.append({"id": key, "name": n.name, "reason": reason})
        if end:
            while end < len(ids) and self.tree.nodes[ids[end]].clip:
                end += 1
            affected = []

            def collect(keys):
                for key in keys:
                    n = self.tree.nodes[key]
                    affected.append({"id": key, "name": n.name})
                    collect(n.children or ())

            collect(ids[:end])
            self.report["merged_layers"].append({"affected": affected, "reasons": reasons})
            if self.policy == "strict":
                self.report["issues"].extend(reasons)
            else:
                # Bake only the prefix required by this effect in its own isolated stack.
                # A clip chain above the affected base must stay attached to that base.
                baked = Layer(uid(), "Merged · " + self.tree.nodes[ids[end - 1]].name)
                self.merged[baked.id] = ids[:end]
                self.tree.nodes[baked.id] = baked
                ids[:end] = [baked.id]
        for key in ids:
            n = self.tree.nodes[key]
            if "\x00" in n.name or (self.fmt == "PSD" and len(n.name.encode("utf-16-be")) > 510):
                self.issue("layer name contains NUL or exceeds 255 UTF-16 code units", n)
            if self.fmt == "ORA" and any(ord(x) < 32 and x not in "\t\r\n" for x in n.name):
                self.issue("layer name is not valid XML", n)
            if n.children is not None:
                self._plan_stack(n.children)
            elif self.fmt == "ORA" and n.mask is not None:
                self.report["baked_masks"].append({"id": n.id, "name": n.name})

    def _read(self, surface):
        return Image.fromarray(pixels(surface, (0, 0, *self.size), parallel=self.renderer.parallel))

    def composite_surface(self):
        if self._surface is None:
            self._surface = self.renderer.draw(self.source, self.layer, committed=True)
        return self._surface

    def composite(self):
        if self._image is None:
            self._image = self._read(self.composite_surface())
        return self._image

    def paint_surface(self, node):
        if node.id in self.merged:
            part = State(
                self.merged[node.id],
                self.source.nodes,
                self.source.active,
                composite_space=self.source.composite_space,
            )
            surface = self.renderer.draw(part)
        else:
            surface = self.renderer.layer(node)
            if self.fmt == "ORA" and node.mask is not None:
                surface = surface.fork()
                surface.mask(node.mask, 1)
        return surface

    def cropped_paint(self, node):
        """Read allocated tiles only, then trim to visible bytes in canvas coordinates."""
        from .profiles import original_raster

        if self.fmt != "ORA" or node.mask is None:
            original = original_raster(node, 8, False)
            if original is not None:
                values, at = original
                return Image.fromarray(values), at
        surface = self.paint_surface(node)
        area = surface.tile_bounds()
        if area is None:
            return None, (0, 0)
        image = Image.fromarray(pixels(surface, area, parallel=self.renderer.parallel))
        tight = image.getbbox()
        if tight is None:
            return None, (0, 0)
        offset = area[0] + tight[0], area[1] + tight[1]
        if tight != (0, 0, *image.size):
            image = image.crop(tight)
        return image, offset

    def check_size(self, output_size):
        if output_size is not None:
            if self.fmt not in ("PNG", "JPEG", "WEBP", "TIFF"):
                raise ValueError("output_size applies to flattened images only")
            if (
                not isinstance(output_size, (tuple, list))
                or len(output_size) != 2
                or any(type(v) is not int or not 1 <= v <= 32768 for v in output_size)
                or output_size[0] * output_size[1] > 64_000_000
            ):
                raise ValueError("invalid export dimensions")

    def write(self, file, quality, output_size=None):
        self.check_size(output_size)
        if self.fmt == "PSD":
            from .psd import write_psd

            write_psd(self, file)
            return
        if self.fmt == "ORA":
            write_ora(self, file)
            return
        im = self.composite()
        if output_size is not None and tuple(output_size) != im.size:
            im = im.resize(tuple(output_size), Image.Resampling.LANCZOS)
        if self.fmt == "JPEG":
            if self.matte:
                im = Image.alpha_composite(Image.new("RGBA", self.size, self.matte), im)
            im.convert("RGB").save(
                file, "JPEG", quality=quality, subsampling=0, dpi=(self.ppi, self.ppi)
            )
        elif self.fmt == "WEBP":
            im.save(file, "WEBP", lossless=True, exact=True, method=4)
        elif self.fmt == "TIFF":
            im.save(file, "TIFF", compression="tiff_deflate", dpi=(self.ppi, self.ppi))
        else:
            im.save(file, "PNG", dpi=(self.ppi, self.ppi))


def _png(im):
    stream = io.BytesIO()
    im.save(stream, "PNG", compress_level=3)
    return stream.getvalue()


def write_ora(plan, file):
    import zipfile
    from xml.etree import ElementTree as ET

    from .layered import external_id
    from .ora import PM

    w, h = plan.size
    root = ET.Element(
        "image",
        w=str(w),
        h=str(h),
        version="0.0.3",
        name="PhotoMind",
        xres=str(plan.ppi),
        yres=str(plan.ppi),
    )
    root.set(PM + "composite", plan.source.composite_space)
    with zipfile.ZipFile(file, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr("mimetype", "image/openraster")

        def stack(parent, keys):
            for key in reversed(keys):
                n = plan.tree.nodes[key]
                item = ET.SubElement(
                    parent,
                    "stack" if n.children is not None else "layer",
                    name=n.name,
                    opacity=str(n.opacity),
                    visibility="visible" if n.visible else "hidden",
                )
                item.set(PM + "id", str(external_id(key)))
                through = n.mode == "pass_through"
                item.set("composite-op", "svg:" + ("src-over" if through else _ORA_OP[n.mode]))
                if n.locked:
                    item.set("edit-locked", "true")
                if n.children is not None:
                    item.set("isolation", "auto" if through else "isolate")
                    stack(item, n.children)
                else:
                    if key == plan.source.active:
                        item.set("selected", "true")
                    im, (x, y) = plan.cropped_paint(n)
                    if im is None:
                        im = Image.new("RGBA", (1, 1))
                    filename = "data/layer-" + str(len(archive.filelist)) + ".png"
                    item.attrib.update(src=filename, x=str(x), y=str(y))
                    archive.writestr(filename, _png(im))

        stack(ET.SubElement(root, "stack"), plan.tree.roots)
        archive.writestr("stack.xml", ET.tostring(root, encoding="utf-8", xml_declaration=True))
        im = plan.composite()
        archive.writestr("mergedimage.png", _png(im))
        thumb = im.copy()
        thumb.thumbnail((256, 256), Image.Resampling.LANCZOS)
        archive.writestr("Thumbnails/thumbnail.png", _png(thumb))


def _check_video_options(layer, policy, proof, psd_depth, quality=95):
    if layer is not None or policy != "strict" or quality != 95 or proof or psd_depth is not None:
        raise ValueError("MP4 uses the entire canvas and does not take image-only options")


def preflight(
    doc,
    fmt,
    revision,
    layer,
    policy,
    background,
    proof,
    psd_depth,
    *,
    duration=None,
    speed=None,
    resolution=None,
    output_size=None,
):
    if str(fmt).lower().lstrip(".") != "mp4":
        if duration is not None or resolution is not None or speed is not None:
            raise ValueError("duration, speed and resolution are only available for MP4")
        if str(fmt).lower().lstrip(".") == PROJECT_SUFFIX[1:]:
            from .storage import COMPACT_FORMAT, FORMAT

            doc._idle()
            if revision is not None and revision != doc.version:
                raise ValueError("a project copy needs the current revision")
            if (
                policy not in ("strict", "compact")
                or any(x is not None for x in (layer, background, psd_depth, output_size))
                or proof
            ):
                raise ValueError(
                    "a project copy needs the full canvas and strict or compact policy"
                )
            return {
                "format": "PhotoMind",
                "project_format": COMPACT_FORMAT if policy == "compact" else FORMAT,
                "policy": policy,
                "revision": doc.version,
                "size": doc.size,
                "history": len(doc._history),
                "ready": True,
                "issues": [],
            }
        plan = Plan(doc, fmt, revision, layer, policy, background, proof, psd_depth)
        plan.check_size(output_size)
        return {**plan.report, "size": tuple(output_size)} if output_size else plan.report
    if output_size is not None:
        raise ValueError("use resolution for MP4")
    from .video import Movie, Unavailable, dimensions, matte_color

    _check_video_options(layer, policy, proof, psd_depth)
    report = {"format": "MP4", "background": matte_color(background), "issues": [], "ready": False}
    try:
        movie = Movie(doc, revision)
        info = movie.info()
        frames, motion = movie.timing(duration, speed)
        size = dimensions(movie.tape.size, 1080 if resolution is None else resolution)
    except Unavailable as exc:
        report["issues"].append({"reason": str(exc)})
        return report
    return {**report, **info, "ready": True, "size": size, "frames": frames, "motionFrames": motion}


def export(
    doc,
    path,
    *,
    revision=None,
    layer=None,
    policy="strict",
    background=None,
    quality=95,
    overwrite=True,
    proof=False,
    psd_depth=None,
    duration=None,
    speed=None,
    resolution=None,
    output_size=None,
):
    path = Path(path)
    if path.suffix.lower() == PROJECT_SUFFIX:
        from .storage import save

        report = preflight(
            doc,
            path.suffix,
            revision,
            layer,
            policy,
            background,
            proof,
            psd_depth,
            duration=duration,
            speed=speed,
            resolution=resolution,
            output_size=output_size,
        )
        if quality != 95:
            raise ValueError("JPEG quality does not apply to a project copy")
        # Editable files are never replaced, even when image overwrite is allowed.
        if path.is_symlink() or path.resolve() in doc._file_versions:
            raise ValueError("cannot replace an editable project with an export")
        save(doc, path, copy_format=report["project_format"])
        return report
    if path.suffix.lower() == ".mp4":
        if output_size is not None:
            raise ValueError("use resolution for MP4")
        from .video import Movie

        _check_video_options(layer, policy, proof, psd_depth, quality)
        if path.resolve() in doc._file_versions:
            raise ValueError("cannot replace an editable project with an export")
        return Movie(doc, revision).encode(
            path,
            duration=duration,
            speed=speed,
            resolution=1080 if resolution is None else resolution,
            background=background,
            overwrite=overwrite,
        )
    if duration is not None or resolution is not None or speed is not None:
        raise ValueError("duration, speed and resolution are only available for MP4")
    plan = Plan(doc, path.suffix, revision, layer, policy, background, proof, psd_depth)
    if not plan.report["ready"]:
        raise ExportError(plan.report)
    if not isinstance(quality, int) or not 1 <= quality <= 100:
        raise ValueError("JPEG quality must be an integer in [1,100]")
    if path.resolve() in doc._file_versions:
        raise ValueError("cannot replace an editable project with an export")
    publish(path, lambda output: plan.write(output, quality, output_size), overwrite)
    return {**plan.report, "size": tuple(output_size)} if output_size else plan.report


def deliver(doc, folder, *, policy="strict", proof=False, psd_depth=None):
    """Publish a PSD, its exact reference render and editable history as one new folder."""
    snapshot = doc.draft()
    snapshot._choices = doc._choices.copy()
    snapshot._version_names = doc._version_names.copy()
    plan = Plan(doc, "psd", doc.version, None, policy, None, proof, psd_depth)
    return publish_delivery(plan, snapshot, folder)


def publish_delivery(plan, snapshot, folder, checkpoint=lambda: None):
    """Write a prepared plan and native snapshot, atomically exposing all three files."""
    import os
    import shutil

    from .storage import FORMAT, save

    if not plan.report["ready"]:
        raise ExportError(plan.report)
    target = Path(folder)
    if not target.name or target.name == ".." or os.path.lexists(target):
        raise FileExistsError(f"choose a new delivery folder: {target}")
    # Inherit the destination's permissions. Never put a new owner or the staging
    # filename in this canvas's autosave, version guard or live viewer.
    stage = target.with_name(f".photomind-{uid()}.tmp")
    stage.mkdir()
    # Keep the existing machine-readable receipt key for older agents.
    names = {
        "psd": f"{target.name}.psd",
        "png": f"{target.name}.png",
        "impasto": target.name + PROJECT_SUFFIX,
    }
    try:
        checkpoint()
        publish(stage / names["psd"], lambda f: plan.write(f, 95), False)
        checkpoint()
        publish(
            stage / names["png"],
            lambda f: plan.composite().save(f, "PNG", dpi=(plan.ppi, plan.ppi)),
            False,
        )
        checkpoint()
        save(snapshot, stage / names["impasto"], copy_format=FORMAT)
        checkpoint()
        if os.path.lexists(target):
            raise FileExistsError(f"delivery folder already exists: {target}")
        stage.rename(target)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return {"revision": plan.revision, "files": names, "psd": plan.report}
