"""Titles can be filed automatically. Explicit paths and existing projects stay in place."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from impasto import Canvas, projects
from impasto.bridge import Workspace
from impasto.cli import invoke, parser

from desktop.engine import Studio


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
    assert path == tmp_path / "Codex/云/云.impasto"
    doc.fill("red")
    assert doc.save() == path
    other = Canvas.open(path)
    other.fill("blue")
    assert other.save(agent="DSH") == path
    assert Canvas.open(path).version == other.version
    assert doc.draft().save(name="云", agent="Codex") == tmp_path / "Codex/云 (2)/云 (2).impasto"
    assert not (tmp_path / "DeepSeek Harness").exists()
    manual = tmp_path / "manual.impasto"
    assert Canvas(10, 10).save(manual) is None
    assert Canvas.open(manual).save() == manual


def test_workspace_new_title_and_bad_paths(tmp_path):
    ws = Workspace(tmp_path)
    receipt = ws.create("落雪", 20, 20, agent="Cursor", box=[0, 0, 5, 5])
    assert Path(receipt["project"]) == Path("Cursor/落雪/落雪.impasto")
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
        assert dest.name == "_CON.impasto"


def test_cli_and_desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "projects_root", lambda: tmp_path)

    def cli(*values):
        args = vars(parser().parse_args(values))
        return invoke(args.pop("command"), args)

    out = cli("new", "沙洲", "32", "24", "--agent", "DSH")
    assert Path(out["project"]) == tmp_path / "DeepSeek Harness/沙洲/沙洲.impasto"
    assert cli("info", out["project"])["revision"] == out["revision"]
    auto = cli("new", "36", "28", "--agent", "Unknown")
    assert Path(auto["project"]) == tmp_path / "其他 Agent/未命名/未命名.impasto"
    studio = Studio(tmp_path)
    doc = Canvas(20, 20)
    studio._register(1, doc)
    body = {"name": "沙洲", "agent": "DSH", "base": doc.version}
    result = studio.request("agentSave", 1, body)
    assert Path(result["path"]) == tmp_path / "DeepSeek Harness/沙洲 (2)/沙洲 (2).impasto"
    with pytest.raises(ValueError):
        studio.request("agentSave", 1, body)
