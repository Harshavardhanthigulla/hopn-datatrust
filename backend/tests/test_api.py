from fastapi.testclient import TestClient

from app.main import app
from app.quality import MAX_BYTES

client = TestClient(app)


def test_size_limit_and_bad_files_give_clear_errors(analyst):
    too_big = client.post("/api/check", headers=analyst, content=b"a,b\n" + b"1,2\n" * (MAX_BYTES // 4 + 1))
    assert too_big.status_code == 413
    assert "5 MB" in too_big.json()["detail"]

    assert "empty" in client.post("/api/check", headers=analyst, content=b"").json()["detail"]
    assert "no data rows" in client.post("/api/check", headers=analyst, content=b"a,b\n").json()["detail"]
    assert "UTF-8" in client.post("/api/check", headers=analyst, content="a,b\nü,1\n".encode("cp1252")).json()["detail"]

    ok = client.post("/api/check", headers=analyst, content=client.get("/api/sample.csv", headers=analyst).content)
    assert ok.status_code == 200
    assert ok.headers["cache-control"] == "no-store"
