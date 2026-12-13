from fastapi.testclient import TestClient
from app.web import app


def test_admin_workflow(add):
    add()
    with TestClient(app) as client:
        assert client.get("/api/messages").status_code == 401
        assert client.get("/api/qr").status_code == 401
        assert client.post("/api/login", json={"password": "x"}).status_code == 403
        client.headers["X-Academic-Request"] = "1"
        assert (
            client.post(
                "/api/login", json={"password": "a private test password"}
            ).status_code
            == 200
        )
        assert len(client.get("/api/groups").json()) == 2
        assert (
            client.put("/api/groups/13@g.us", json={"selected": True}).status_code
            == 200
        )
        assert client.get("/api/messages?q=optics").json()[0]["sender"] == "Lecturer"
        cfg = client.get("/api/settings").json()
        assert (
            client.put(
                "/api/settings", json=cfg | {"timezone": "NoSuch/Zone"}
            ).status_code
            == 422
        )
        assert (
            client.put("/api/settings", json=cfg | {"schedule": "21:05"}).status_code
            == 200
        )
        assert client.get("/api/export").json()["messages"][0]["mid"] == "m1"
        assert client.post("/api/erase", json={"confirmation": "no"}).status_code == 422
        assert (
            client.post(
                "/api/erase", json={"confirmation": "DELETE COLLECTED DATA"}
            ).status_code
            == 200
        )
        assert client.get("/api/messages").json() == []
        assert client.post("/api/logout").status_code == 200
        assert client.get("/api/settings").status_code == 401
        assert client.get("/api/openapi.json").status_code == 404
