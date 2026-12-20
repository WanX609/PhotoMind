"""Titles can be filed automatically. Explicit paths and existing projects stay in place."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from impasto import Canvas, projects
from impasto.bridge import Workspace
from impasto.cli import invoke, parser

from desktop.engine import Studio


@pytest.fixture(autouse=True)
def locations(tmp_path, monkeypatch):
    settings = tmp_path / "locations.json"
    monkeypatch.setattr(projects, "_locations_file", lambda: settings)
    return settings


def test_agent_group(monkeypatch):
    for key in [*projects._MARKERS, "PHOTOMIND_AGENT"]:
        monkeypatch.delenv(key, raising=False)
    assert projects.agent_folder() == "其他 Agent"
    monkeypatch.setenv("CODEX_THREAD_ID", "test")
    assert projects.agent_folder() == "Codex"
    monkeypatch.setenv("CLAUDECODE", "1")
    assert projects.agent_folder() == "其他 Agent"
    monkeypatch.setenv("PHOTOMIND_AGENT", "DSH")
    assert projects.agent_folder() == "DeepSeek Harness"
    assert projects.agent_folder("claude") == "Claude Code"
    assert projects.agent_folder("../Codex") == "其他 Agent"


def test_first_save_and_handoff(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "projects_root", lambda: tmp_path)
    doc = Canvas(40, 20)
    path = doc.save(name="云", agent="Codex")
    assert path == tmp_path / "Codex/云/云.photomind"
    doc.fill("red")
    assert doc.save() == path
    other = Canvas.open(path)
    other.fill("blue")
    assert other.save(agent="DSH") == path
    assert Canvas.open(path).version == other.version
    assert doc.draft().save(name="云", agent="Codex") == tmp_path / "Codex/云 (2)/云 (2).photomind"
    assert not (tmp_path / "DeepSeek Harness").exists()
    manual = tmp_path / "manual.impasto"
    assert Canvas(10, 10).save(manual) is None
    assert Canvas.open(manual).save() == manual


def test_workspace_new_title_and_bad_paths(tmp_path):
    ws = Workspace(tmp_path)
    receipt = ws.create("落雪", 20, 20, agent="Cursor", box=[0, 0, 5, 5])
    assert Path(receipt["project"]) == Path("Cursor/落雪/落雪.photomind")
    assert ws.open(receipt["project"]).version == receipt["revision"]
    for value in ("../escape", "C:/test", "x.png", "dir/file", "a:b", "."):
        with pytest.raises(ValueError):
            ws.create(value, 40, 20)
    with pytest.raises(ValueError):
        ws.create("failed", 20, 20, [{"op": "nonsense"}], agent="Cursor")
    assert not (tmp_path / "Cursor" / "failed").exists()


def test_reservations(tmp_path):
    def reserve(i):
        with projects.new_project("A:B", "unknown", root=tmp_path) as path:
            path.write_text(str(i))
            return path

    with ThreadPoolExecutor(4) as pool:
        files = list(pool.map(reserve, range(8)))
    assert len(set(files)) == 8 and all(p.parent.parent == tmp_path / "其他 Agent" for p in files)
    assert [int(p.read_text()) for p in files] == list(range(8))
    with projects.new_project("CON", "dsh", root=tmp_path) as dest:
        assert dest.name == "_CON.photomind"


def test_cli_and_desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "projects_root", lambda: tmp_path)

    def cli(*values):
        args = vars(parser().parse_args(values))
        return invoke(args.pop("command"), args)

    out = cli("new", "沙洲", "32", "24", "--agent", "DSH")
    assert Path(out["project"]) == tmp_path / "DeepSeek Harness/沙洲/沙洲.photomind"
    assert cli("info", out["project"])["revision"] == out["revision"]
    auto = cli("new", "36", "28", "--agent", "Unknown")
    assert Path(auto["project"]) == tmp_path / "其他 Agent/未命名/未命名.photomind"
    studio = Studio(tmp_path)
    doc = Canvas(20, 20)
    studio._register(1, doc)
    body = {"name": "沙洲", "agent": "DSH", "base": doc.version}
    result = studio.request("agentSave", 1, body)
    assert Path(result["path"]) == tmp_path / "DeepSeek Harness/沙洲 (2)/沙洲 (2).photomind"
    with pytest.raises(ValueError):
        studio.request("agentSave", 1, body)


def test_default_exports_are_alongside_projects_and_never_overwrite(tmp_path):
    doc = Canvas(20, 16)
    doc.fill("blue")
    project = tmp_path / "溪水.photomind"
    doc.checkpoint(project)
    first = doc.export()
    second = doc.export(format="png")
    assert Path(first["output"]) == tmp_path / "导出/溪水.png"
    assert Path(second["output"]) == tmp_path / "导出/溪水 (2).png"
    assert Path(first["output"]).read_bytes() == Path(second["output"]).read_bytes()
    ws = Workspace(tmp_path)
    receipt = ws.export(project.name, format="psd")
    assert Path(receipt["output"]) == Path("导出/溪水.psd")
    assert receipt["bytes"] == (tmp_path / receipt["output"]).stat().st_size
    out = ws.export(project.name, bundle=True)
    assert Path(out["output"]) == Path("导出/溪水")
    assert ws.open(Path(out["output"]) / out["files"]["impasto"]).version == doc.version
    args = vars(parser().parse_args(["export", str(project), "--format", "webp"]))
    assert Path(invoke(args.pop("command"), args)["output"]) == tmp_path / "导出/溪水.webp"
    with pytest.raises(ValueError):
        ws.export(project.name, format="../unsafe")
    assert ws.export(project.name, "user.png")["output"] == "user.png"


def test_desktop_continues_old_project_then_saves_photomind_copy(tmp_path):
    old = tmp_path / "海.impasto"
    new = tmp_path / "海.photomind"
    doc = Canvas(60, 40)
    doc.fill("green")
    doc.save(old)
    studio = Studio(tmp_path)
    studio.request("open", 1, {}, old)
    assert studio.sessions[1].path == old
    studio.request("save", 1, {"base": doc.version}, new)
    assert Canvas.open(new).history() == Canvas.open(old).history()
    assert studio.sessions[1].path == new


def test_shared_locations_and_live_changes(tmp_path, locations):
    root = tmp_path / "我的作品"
    fixed = tmp_path / "图片与视频"
    root.mkdir()
    fixed.mkdir()
    locations.write_text(json.dumps({"projects": str(root), "exports": str(fixed)}))

    def cli(*values):
        args = vars(parser().parse_args(values))
        return invoke(args.pop("command"), args)

    source = Path(cli("new", "春水", "36", "24", "--agent", "Codex")["project"])
    assert source == root / "Codex/春水/春水.photomind"
    doc = Canvas.open(source)
    assert Path(doc.export()["output"]) == fixed / "春水.png"
    assert Path(cli("export", str(source))["output"]) == fixed / "春水 (2).png"
    assert Path(doc.deliver()["output"]) == fixed / "春水"
    assert projects.export_path(source, "mp4") == fixed / "春水.mp4"
    assert projects.export_path(None, "psd") == fixed / "未命名.psd"
    explicit = tmp_path / "单次.png"
    doc.export(explicit)
    assert explicit.exists() and not (fixed / explicit.name).exists()
    locations.write_text(json.dumps({"projects": str(root), "exports": None}))
    assert Path(doc.export()["output"]) == source.parent / "导出/春水.png"
    assert projects.export_path() == root / "导出/未命名.png"
    locations.write_text(json.dumps({"projects": str(fixed)}))
    assert doc.save() == source
    assert (
        Canvas(32, 24).save(name="晚霞", agent="DSH")
        == fixed / "DeepSeek Harness/晚霞/晚霞.photomind"
    )
    assert (fixed / "春水.png").exists()


def test_custom_locations_respect_explicit_and_confined_paths(tmp_path, locations):
    missing = tmp_path / "已断开的磁盘"
    locations.write_text(json.dumps({"projects": str(missing), "exports": str(missing)}))
    doc = Canvas(32, 16)
    manual = tmp_path / "自选.photomind"
    with pytest.raises(OSError, match="不可用"):
        doc.save(name="云")
    doc.save(manual)
    with pytest.raises(OSError, match="不可用"):
        doc.export()
    doc.export(tmp_path / "自选.png")
    ws = Workspace(tmp_path, source="MCP")
    result = ws.create("近岸", 20, 16, agent="Cursor")
    assert Path(ws.export(result["project"])["output"]) == Path("Cursor/近岸/导出/近岸.png")
    assert not missing.exists()
    outside = tmp_path.parent
    locations.write_text(json.dumps({"exports": str(outside)}))
    assert Path(ws.export(manual.name)["output"]) == Path("导出/自选.png")
    assert (tmp_path / "导出/自选.png").is_file()
    assert doc.save() == manual


@pytest.mark.parametrize("value", ['{"projects":"relative/folder"}', "[]", "{bad"])
def test_invalid_location_does_not_redirect_automatic_saves(locations, value):
    locations.write_text(value)
    with pytest.raises((ValueError, OSError), match="保存"):
        projects.projects_root()


def test_desktop_new_location_does_not_move_open_sessions(tmp_path):
    studio = Studio(tmp_path)
    dest = tmp_path / "新位置"
    dest.mkdir()
    first = Canvas(22, 18)
    studio._register(1, first)
    body = {"base": first.version, "name": "月", "agent": "Codex", "path": "ignored"}
    old = studio.request("agentSave", 1, body)["path"]
    second = Canvas(22, 18)
    studio._register(2, second)
    body["base"] = second.version
    new = studio.request("agentSave", 2, body, str(dest))["path"]
    assert Path(old) == tmp_path / "Codex/月/月.photomind"
    assert Path(new) == dest / "Codex/月/月.photomind"
    assert studio.sessions[1].path == Path(old)
    assert studio.workspace == tmp_path


def test_alternate_storage_does_not_require_default_directory(tmp_path):
    home = tmp_path / "原作品位置"
    library = tmp_path / "自选位置"
    library.mkdir()
    studio = Studio(home)
    doc = Canvas(16, 16)
    studio._register(1, doc)
    result = studio.request("agentSave", 1, {"base": doc.version, "name": "光"}, str(library))
    assert Path(result["path"]).is_relative_to(library)
    assert not home.exists()
    assert studio.request("toolCatalog", 1, {})["ignored"] == []
    assert home.is_dir()
