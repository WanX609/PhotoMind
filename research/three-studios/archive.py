"""Package allowlisted public evidence. Private installation files and service registries stay local."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path

from aggregate import TOKENS, compile_data, high, project_path, read, source_files, total
from metrics import changed_pixels
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BANNED = re.compile(
    rb"(?i)(?:[a-z]:[\\/]+(?:users|documents|dsh-workspaces|program files)|(?:ghp_|github_pat_|sk-proj-)[a-z0-9_-]{12,}|authorization:\s*(?:bearer|basic)\s|[/\\]appdata[/\\]|\.codex[/\\]|-----BEGIN [A-Z]+ PRIVATE KEY)"
)
LOG_NAMES = {
    "request.txt",
    "answer.json",
    "stats.json",
    "events.jsonl",
    "schema.json",
    "feedback.txt",
    "stderr.log",
    "accepted",
    "stage.txt",
}
ATTEMPT_NAMES = {
    "native.json",
    "samples.json",
    "layers.json",
    "source.py",
    "error.txt",
    "stdout.txt",
    "final.png",
    "service.log",
}


def digest(file):
    with file.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def check_bytes(alias, data):
    if BANNED.search(data):
        raise ValueError(f"Private path or credential-like content in {alias}")


def clean(data, lab):
    text = data.decode("utf-8", errors="replace")
    for base, name in [(lab, "<lab>"), (ROOT, "<repo>"), (Path.home(), "<home>")]:
        for token in [str(base).replace("\\", "\\\\"), str(base), base.as_posix()]:
            text = text.replace(token, name)
    text = re.sub(r'("thread_id"\s*:\s*")[^"]+(")', r"\1<redacted>\2", text)
    text = re.sub(r'(?i)\b([A-Z]:[\\/]+Users[\\/]+)[^\\/\r\n" ]+[\\/]+', "<home>/", text)
    return text.encode()


def is_cache_entry(alias):
    return any(k in Path(alias).parts for k in (".git", ".cache", "__pycache__", "service"))


class Evidence:
    def __init__(self, path, lab):
        self.path = path
        self.lab = lab
        self.archive = zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=3)
        self.entries = {}

    def add(self, path, alias=None, *, scrub=False):
        if path.is_symlink() or not path.is_file():
            raise ValueError(path)
        key = alias or path.relative_to(self.lab).as_posix()
        if (
            key in self.entries
            or is_cache_entry(key)
            or ".." in key.split("/")
            or key.startswith("/")
        ):
            raise ValueError(f"Bad archive key {key}")
        data = path.read_bytes()
        if scrub:
            data = clean(data, self.lab)
        if path.suffix == ".arcd":
            with zipfile.ZipFile(path) as item:
                for member in item.namelist():
                    if member.endswith(".json"):
                        check_bytes(key, item.read(member))
        elif path.suffix not in (".png", ".jpg", ".mp4"):
            check_bytes(key, data)
        self.entries[key] = hashlib.sha256(data).hexdigest()
        kind = (
            zipfile.ZIP_STORED
            if path.suffix in (".png", ".jpg", ".mp4", ".arcd")
            else zipfile.ZIP_DEFLATED
        )
        item = zipfile.ZipInfo(key)
        item.compress_type = kind
        item.external_attr = 0o100644 << 16
        self.archive.writestr(item, data, compresslevel=3)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, trace):
        try:
            self.archive.writestr(
                zipfile.ZipInfo("SHA256SUMS.txt"),
                "".join(f"{sha}  {key}\n" for key, sha in sorted(self.entries.items())),
            )
        finally:
            self.archive.close()
        if not exc_type:
            with zipfile.ZipFile(self.path) as z:
                for key, sha in self.entries.items():
                    if hashlib.sha256(z.read(key)).hexdigest() != sha:
                        raise ValueError(key)
            print(
                self.path.name,
                len(self.entries),
                self.path.stat().st_size,
                digest(self.path),
                flush=True,
            )


def logs(bundle, work):
    for path in sorted(work.iterdir()):
        if path.name in {"shared.py", "brief.txt", "stopped.txt"} or re.fullmatch(
            r"s\d\.py|stage\d\.json", path.name
        ):
            bundle.add(path)
        elif path.name.startswith("call-"):
            for file in sorted(path.iterdir()):
                if file.name in LOG_NAMES:
                    bundle.add(file, scrub=True)
        elif path.name.startswith("attempt-"):
            for file in sorted(path.iterdir()):
                if file.name in ATTEMPT_NAMES or re.fullmatch(
                    r"frame-\d+\.png|batch-\d+\.jsonl?", file.name
                ):
                    bundle.add(file, scrub=file.name in {"service.log", "stdout.txt", "error.txt"})
    for check in sorted((bundle.lab / "reopened" / work.name).glob("check-*")):
        for filename in ("outcome.json", "log.txt", "reopened.png", "native.json"):
            file = check / filename
            if file.exists():
                bundle.add(file, scrub=filename == "log.txt")


def round_bundle(lab, out, number):
    trials = sorted((lab / "trials").glob("0?-*"))[3 * (number - 1) : 3 * number]
    if len(trials) != 3 or {w.name[-2:] for w in trials} != {"pm", "ar", "kl"}:
        raise ValueError("Missing participant")
    guide = [
        f"同一座谷仓，三种画法 · 第 {number} 轮 / Teton study · Round {number}",
        "https://wanx609.github.io/PhotoMind/",
        "",
        "请先完整解压。第 4 稿为成稿，第 1–3 稿为独立的中间工程。",
        "Extract the whole archive. Stage 4 is the final. Stages 1–3 are editable checkpoints.",
        "Klad 的 .klad 是整个工程目录，需保持内部结构。可在副本上试改。",
        "Keep the entire .klad folder together. Work on a copy to preserve the original.",
        "trials 内每份 stageN.png 为原生预览。Each stageN.png is the original native render.",
        "参考照片 / Reference · Z3lvs, CC0 1.0 · See PROTOCOL.md for source.",
        "",
    ]
    names = {"pm": "PhotoMind 0.17.0", "ar": "Arachne 0.4.0", "kl": "Klad 1.0.7"}
    for work in trials:
        guide.append(names[work.name[-2:]])
        for meta in sorted(work.glob("stage[1-4].json"), reverse=True):
            n = read(meta)["stage"]
            native = project_path(work, n).relative_to(lab).as_posix()
            guide.append(f"  {n}  {native}")
        guide.append("")
    index = lab / f"guide-r{number}.txt"
    index.write_text("\n".join(guide), encoding="utf-8-sig")
    with (
        Evidence(out / f"teton-r{number}-projects.zip", lab) as projects,
        Evidence(out / f"teton-r{number}-records.zip", lab) as trace,
    ):
        for work in trials:
            for rec in sorted(work.glob("stage[1-4].json")):
                stage = read(rec)["stage"]
                art = project_path(work, stage)
                for file in source_files(art):
                    projects.add(file)
                projects.add(work / f"stage{stage}.png")
                projects.add(rec)
            logs(trace, work)
            trace.add(lab / f"films/{work.name}.json")
        for case in sorted((lab / "judging" / f"round-{number}").glob("panel-*")):
            trace.add(case / "key.json")
            for file in sorted(case.glob("call-*/*")):
                if file.name in LOG_NAMES:
                    trace.add(file, scrub=True)
        for archive in (trace, projects):
            archive.add(index, "START-HERE.txt")
            archive.add(lab / "references/teton.jpg")
            archive.add(HERE / "PROTOCOL.md", "PROTOCOL.md")


def export_table(data, target):
    """One row per completed stage, with cumulative cost, time and token counts."""
    with target.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "trial",
                "round",
                "software",
                "stage",
                "active_s",
                "client_s",
                "execution_s",
                "paint_s",
                "sampled_cpu_s_min",
                "peak_tree_rss_mib",
                "usd_equivalent",
                "input_tokens",
                "cached_input_tokens",
                "cache_write_input_tokens",
                "output_tokens",
                "reasoning_output_tokens",
                "model_calls",
                "submissions",
                "lookups",
                "source_bytes",
                "ssim_96x64",
                "mean_delta_e76",
                "texture_ratio",
                "native_layers",
                "native_records",
                "native_bytes",
                "area_changed_pct",
                "mean_blind_score",
                "composition",
                "color",
                "detail",
                "stroke",
                "expression",
                "png_sha256",
            ]
        )
        for row in data["trials"]:
            name = {"pm": "PhotoMind", "kl": "Klad", "ar": "Arachne"}[row["engine"]]
            for stage in row["stages"]:
                n = stage["stage"]
                calls = [call for call in row["calls"] if call["stage"] <= n]
                runs = [trial for trial in row["attempts"] if trial["stage"] <= n]
                panel = row["judgment"] if n == 4 else {}
                writer.writerow(
                    [
                        row["id"],
                        row["round"],
                        name,
                        n,
                        stage["time"],
                        total(c["model"] for c in calls),
                        *(total(run[key] for run in runs) for key in ("time", "draw", "cpu")),
                        high(run["rss"] for run in runs),
                        stage["usd"],
                        *(sum(c["usage"].get(key, 0) for c in calls) for key in TOKENS),
                        len(calls),
                        sum(c["tool"] for c in calls),
                        sum(c["lookup"] for c in calls),
                        *(
                            stage[key]
                            for key in (
                                "source",
                                "ssim",
                                "deltaE",
                                "texture",
                                "layers",
                                "operations",
                                "bytes",
                            )
                        ),
                        (stage.get("changes") or {}).get("changed"),
                        *(
                            panel.get(key)
                            for key in (
                                "score",
                                "composition",
                                "color",
                                "detail",
                                "stroke",
                                "expression",
                            )
                        ),
                        stage["sha"],
                    ]
                )


def catalog(lab, out):
    data = compile_data(lab)
    data["comparisons"] = {
        str(i): digest(file)
        for i in range(1, 4)
        if (file := out / f"teton-r{i}-compare.mp4").exists()
    }
    evidence = ROOT / "experiments/evidence/three-studios"
    finals = ROOT / "experiments/finals/three-studios"
    for dest in (evidence, finals):
        dest.mkdir(exist_ok=True, parents=True)
    for row in data["trials"]:
        name = row["id"]
        for stage in row["stages"]:
            src = lab / f"trials/{name}/stage{stage['stage']}.png"
            if stage == row["stages"][-1]:
                dest = finals / f"{name}.png"
            else:
                dest = evidence / f"{name}-{stage['stage']}.png"
            shutil.copyfile(src, dest)
            if digest(dest) != stage["sha"]:
                raise ValueError(dest)
        mask = changed_pixels(evidence / f"{name}-3.png", finals / f"{name}.png")
        change_file = evidence / f"{name}-change.png"
        if round(float(mask.mean()) * 100, 4) != row["stages"][-1]["changes"]["changed"]:
            raise ValueError(f"Unexpected change mask {name}")
        Image.fromarray(mask).save(change_file)
        row["maskSha"] = digest(change_file)
        film = read(lab / "films" / f"{name}.json")
        row["video"] = {
            "duration": float(film["stream"]["duration"]),
            "frames": len(film["frames"]),
        }
        row["visibility"] = [
            read(check)
            for check in sorted((lab / "visibility" / name).glob("check-*/outcome.json"))
        ]
    target = evidence / "results.json"
    summary = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    check_bytes("summary", summary.encode())
    target.write_text(summary, encoding="utf-8", newline="\n")
    shutil.copyfile(target, out / "teton-results.json")
    export_table(data, out / "teton-stages.csv")
    print("Published stages", len(data["trials"]), "controls", len(data["controls"]))


def extras(lab, out):
    with Evidence(out / "teton-layers.zip", lab) as layers:
        for check in sorted((lab / "visibility").glob("0?-*/check-*")):
            for src in sorted(check.rglob("*")):
                relative = src.relative_to(check)
                if (
                    len(relative.parts) <= 2
                    and src.is_file()
                    and (
                        src.name
                        in {
                            "outcome.json",
                            "layer.json",
                            "native.json",
                            "log.txt",
                            "still-hidden.png",
                            "final.png",
                        }
                    )
                ):
                    layers.add(src, scrub=src.suffix == ".txt")
    with Evidence(out / "teton-controls.zip", lab) as obj:
        for work in sorted((lab / "trials").glob("control-??-*")):
            logs(obj, work)
            art = project_path(work, 1)
            for file in source_files(art):
                obj.add(file)
    with Evidence(out / "teton-process.zip", lab) as films:
        for path in sorted((lab / "films").iterdir()):
            if path.suffix in {".mp4", ".json"}:
                films.add(path)
    with Evidence(out / "teton-replay.zip", lab) as replays:
        videos = sorted((lab / "replays").glob("0?-*.mp4"))
        if len(videos) != 9:
            raise ValueError("Expected nine verified reconstructions")
        for movie in videos:
            detail = movie.with_suffix(".json")
            if read(detail)["sha256"] != digest(movie):
                raise ValueError(movie)
            replays.add(movie)
            replays.add(detail)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lab", type=Path)
    parser.add_argument("--round", type=int, choices=[1, 2, 3], action="append")
    parser.add_argument("--extras", action="store_true")
    parser.add_argument("--catalog", action="store_true")
    args = parser.parse_args()
    folder = args.lab.resolve()
    downloads = folder / "downloads"
    downloads.mkdir(exist_ok=True)
    for number in args.round or []:
        round_bundle(folder, downloads, number)
    if args.catalog:
        catalog(folder, downloads)
    if args.extras:
        extras(folder, downloads)
