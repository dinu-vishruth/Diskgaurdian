import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.providers import LLMProvider
from backend.service import Guardian


@pytest.fixture
def tree(settings, store, disks):
    root = disks["C"].root
    videos = root / "Videos"
    sub = videos / "100%_done"
    sub.mkdir()
    other = root / "Videos2"
    other.mkdir()
    (other / "wrong.mp4").write_bytes(bytes(99))
    (root / "here.zip").write_bytes(bytes(3))
    (sub / "secret.mp4").write_bytes(bytes(8))
    (sub / "empty.txt").touch()
    clip = videos / "clip.mp4"
    clip.write_bytes(bytes(12))
    os.utime(clip, (1000000000, 1000000000))
    g = Guardian(store, lambda: disks)
    g.configure(settings)
    g.investigate("C")
    with TestClient(
        create_app(g, "token", 8123), base_url="http://127.0.0.1:8123", headers={"X-Guardian": "token"}
    ) as c:
        yield g, c, root, dict(report=store.reports("C-id", 1)[0]["id"])


def post(c, folder, route="folders", **args):
    result = c.post("/api/" + route, json=dict(drive="C", folder=folder, **args))
    assert result.status_code == 200, result.text
    return result.json()


def test_scope_partition_breadcrumbs_and_literal_names(tree):
    _, c, root, ref = tree
    drive = post(c, ref)
    assert (drive["count"], drive["size"], drive["direct_size"]) == (5, 122, 3)
    assert [(x["name"], x["size"]) for x in drive["children"]] == [("Videos2", 99), ("Videos", 20)]
    videos = drive["children"][1]["ref"]
    folder = post(c, videos)
    assert sum(folder["categories"].values()) == 20
    assert folder["direct_count"] == 1 and folder["folder_count"] == 1
    assert Path(folder["path"]) == root / "Videos"
    child = folder["children"][0]["ref"]
    sub = post(c, child)
    assert sub["size"] == 8 and sub["count"] == 2
    assert [x["name"] for x in sub["crumbs"]] == ["C:", "Videos", "100%_done"]
    assert post(c, sub["crumbs"][1]["ref"])["path"] == folder["path"]

    def files(**args):
        return [x["size"] for x in post(c, videos, "folders/files", **args)["files"]]

    assert files() == [12, 8, 0]
    assert files(direct=True) == [12]
    assert files(q="%_") == [8, 0]
    assert files(category="missing") == []
    assert files(order="newest")[-1] == 12
    assert files(order="oldest")[0] == 12


def test_stale_and_untrusted_requests_fail_closed(tree):
    g, c, _, ref = tree
    child = post(c, ref)["children"][0]["ref"]
    for bad in [dict(depth=True), dict(depth=0), dict(anchor="../"), dict(path="C:\\Windows")]:
        assert c.post("/api/folders", json=dict(drive="C", folder=child | bad)).status_code == 422
    assert c.post("/api/folders", json=dict(drive="C", folder=child | dict(depth=3))).status_code == 409
    assert c.post("/api/folders", json=dict(drive="D", folder=child)).status_code == 409
    assert (
        c.post("/api/folders/files", json=dict(drive="C", folder=child, order="size;")).status_code
        == 422
    )
    g.investigate("C")
    for route in ["folders", "folders/files", "ask"]:
        body = dict(drive="C", folder=child)
        if route == "ask":
            body["text"] = "largest files"
        assert c.post("/api/" + route, json=body).status_code == 409


def test_folder_conversation_is_local_and_cannot_broaden(tree, monkeypatch, store):
    g, c, root, ref = tree
    videos = post(c, ref)["children"][1]["ref"]
    monkeypatch.setattr(LLMProvider, "request_tool_calls", lambda *args: pytest.fail("inference"))
    monkeypatch.setattr(Path, "read_bytes", lambda *args: pytest.fail("opened file"))
    settings, _, _ = g.watch("C")
    settings.provider = "ollama"
    monkeypatch.setattr(g, "watch", lambda drive: (settings, settings.drives[0], g.discover()[drive]))
    answer = post(c, videos, "ask", text="show top 2 largest videos")
    assert answer["folder"] == str(root / "Videos")
    assert answer["source"] == "offline" and not answer["savable"]
    assert [n for _, n in answer["evidence"][0]["rows"]] == [12, 8]
    assert "wrong.mp4" not in str(answer)
    second = post(c, videos, "ask", previous=answer["id"], text="Is the second one protected?")
    assert second["evidence"][0]["rows"] == [[str(root / "Videos" / "100%_done" / "secret.mp4"), "C"]]
    assert (
        post(c, videos, "ask", text="Can I move it?", previous=second["id"])["evidence"][0]["rows"] == []
    )
    for scope in [None, ref]:
        r = c.post(
            "/api/ask", json=dict(drive="C", text="Move those", folder=scope, previous=answer["id"])
        )
        assert r.status_code == 409
    assert (
        c.post("/api/searches", json=dict(drive="C", turn=answer["id"], title="no")).status_code == 409
    )
    assert c.post("/api/ask", json=dict(drive="C", folder=videos, text="forecast")).status_code == 409
    assert not store.pending()


def test_folder_paging_and_zero_sizes(tree, store):
    g, c, root, _ = tree
    for i in range(55):
        folder = root / f"sample{i}"
        folder.mkdir()
        (folder / "file.txt").touch()
    g.investigate("C")
    ref = dict(report=store.reports("C-id", 1)[0]["id"])
    top = post(c, ref)
    rest = post(c, ref, offset=50)
    assert top["folder_count"] == 57 and len(rest["children"]) == 7
    assert len({x["name"] for x in top["children"] + rest["children"]}) == 57
    first = post(c, ref, "folders/files")
    last = post(c, ref, "folders/files", offset=50)
    assert first["more"] and not last["more"]
    assert len({x["identity"] for x in first["files"] + last["files"]}) == 60


def test_growth_is_direct_and_never_leaks_sibling_totals(tree, store):
    g, c, root, _ = tree
    sub = root / "Videos" / "100%_done"
    (sub / "new.mp4").write_bytes(bytes(11))
    (root / "Videos2" / "new.mp4").write_bytes(bytes(33))
    g.investigate("C")
    ref = dict(report=store.reports("C-id", 1)[0]["id"])
    videos = next(x for x in post(c, ref)["children"] if x["name"] == "Videos")
    assert videos["growth"] is None
    child = post(c, videos["ref"])["children"][0]
    assert child["growth"] == 11 and child["since"] > 0
    answer = post(c, videos["ref"], "ask", text="What grew here?")
    assert answer["evidence"][0]["rows"] == [[str(sub), 11]]
    assert "Videos2" not in str(answer)
    assert "100%_done" not in str(store.rows("SELECT * FROM events WHERE trace=?", answer["id"]))
    folders = post(c, videos["ref"], "ask", text="Show largest folders")
    assert folders["evidence"][0]["rows"] == [["100%_done", 19]]


def test_index_only_with_missing_files_and_unavailable_context(tree, settings):
    g, c, root, ref = tree
    videos = post(c, ref)["children"][1]["ref"]
    (root / "Videos" / "clip.mp4").unlink()
    assert post(c, videos, "folders/files")["files"][0]["size"] == 12
    result = post(c, videos, "ask", text="Show the oldest modified files")
    assert result["evidence"][0]["rows"][0][0].endswith("clip.mp4")
    settings.protected = [str(root / "Videos")]
    g.configure(settings)
    assert (
        c.post(
            "/api/ask",
            json=dict(drive="C", folder=videos, text="Can I move those?", previous=result["id"]),
        ).status_code
        == 409
    )
    assert all(x["policy"][0] == "C" for x in post(c, videos, "folders/files")["files"])


def test_empty_root_and_no_cross_cycle_rows(tree, store):
    _, c, _, ref = tree
    store.set("cycle:C-id", "other")
    view = post(c, ref)
    assert (view["count"], view["size"], view["children"]) == (0, 0, [])
    assert post(c, ref, "folders/files") == dict(files=[], more=False)
    assert (
        c.post(
            "/api/folders", json=dict(drive="C", folder=ref), headers={"X-Guardian": "bad"}
        ).status_code
        == 403
    )
