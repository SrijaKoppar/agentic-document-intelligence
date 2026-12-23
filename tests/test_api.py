import pytest
from fastapi.testclient import TestClient

from docintel import config
from docintel.api import app
from docintel.identity import make_document_id, safe_filename


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    return TestClient(app)


def upload(client, name, content):
    return client.post("/documents", files={"file": (name, content)})


def test_upload_then_read_back(client):
    created = upload(client, "a.csv", b"x,y\n1,2\n").json()
    assert created["upload_status"] == "new"
    document = client.get(f"/documents/{created['document_id']}").json()
    assert "x: 1 | y: 2" in document["sections"][0]["text"]
    assert [d["document_id"] for d in client.get("/documents").json()] == [
        created["document_id"]]


def test_duplicate_and_changed_uploads(client, tmp_path):
    first = upload(client, "a.csv", b"x,y\n1,2\n").json()
    renamed = upload(client, "b.csv", b"x,y\n1,2\n").json()
    changed = upload(client, "a.csv", b"x,y\n1,3\n").json()
    assert renamed["upload_status"] == "duplicate"
    assert renamed["document_id"] == first["document_id"]
    assert changed["upload_status"] == "same_name_new_content"
    assert changed["previous_ids"] == [first["document_id"]]
    assert len(list((tmp_path / "uploads").iterdir())) == 2


def test_rejected_uploads(client, monkeypatch):
    assert upload(client, "a.exe", b"x").status_code == 415
    bad = upload(client, "a.pdf", b"garbage")
    assert bad.status_code == 422
    assert bad.json()["detail"]["code"] == "malformed_file"
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 4)
    assert upload(client, "a.csv", b"x,y\n1,2\n").status_code == 413


def test_paths_cannot_be_escaped(client, tmp_path):
    body = upload(client, "../../evil.csv", b"x\n1\n").json()
    assert (tmp_path / "uploads" / body["document_id"] / "evil.csv").exists()
    assert client.get("/documents/..%2F..").status_code == 404
    assert safe_filename("..\\..\\a.pdf") == "a.pdf"
    assert make_document_id("abc", "one") != make_document_id("abc", "two")
