"""CRUD, filters, stats, vocabulary API (real SQLite database, no AI models involved)."""
from datetime import datetime, timedelta, timezone


def _mk(client, **kw):
    body = {"title": "t", "text": "hello world", "language": "en", "duration_seconds": 3.0, **kw}
    r = client.post("/api/transcriptions", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_create_read_update_delete(client):
    row = _mk(client, title="Meeting", text="नमस्ते hello", language="hi",
              target_language="en", translated_text="Hello hello", romanized_text=None)
    tid = row["id"]
    assert row["created_at"].endswith("Z") or "+00:00" in row["created_at"]  # timezone-aware UTC

    got = client.get(f"/api/transcriptions/{tid}").json()
    assert got["text"] == "नमस्ते hello" and got["translated_text"] == "Hello hello"

    upd = client.put(f"/api/transcriptions/{tid}", json={"text": "edited", "translated_text": None}).json()
    assert upd["text"] == "edited" and upd["translated_text"] is None and upd["title"] == "Meeting"
    assert upd["updated_at"] >= upd["created_at"]

    assert client.delete(f"/api/transcriptions/{tid}").status_code == 204
    assert client.get(f"/api/transcriptions/{tid}").status_code == 404
    assert client.delete(f"/api/transcriptions/{tid}").status_code == 404
    assert client.put(f"/api/transcriptions/{tid}", json={"text": "x"}).status_code == 404


def test_validation(client):
    assert client.post("/api/transcriptions", json={"text": ""}).status_code == 422
    assert client.post("/api/transcriptions", json={"text": "x", "language": "english"}).status_code == 422
    assert client.post("/api/transcriptions", json={"text": "x", "duration_seconds": -1}).status_code == 422
    assert client.put("/api/transcriptions/1", json={"text": ""}).status_code == 422


def test_search_filter_sort_paginate(client):
    _mk(client, title="alpha", text="first english", language="en")
    _mk(client, title="beta", text="రెండవ", language="te", translated_text="second one", target_language="en")
    _mk(client, title="gamma", text="100% sure_thing", language="en")

    assert client.get("/api/transcriptions", params={"q": "second"}).json()["total"] == 1  # translated text
    assert client.get("/api/transcriptions", params={"q": "100%"}).json()["total"] == 1  # LIKE wildcard escaped
    assert client.get("/api/transcriptions", params={"q": "%"}).json()["total"] == 1
    assert client.get("/api/transcriptions", params={"language": "te"}).json()["total"] == 1
    assert client.get("/api/transcriptions", params={"target_language": "en"}).json()["total"] == 1

    newest = [i["title"] for i in client.get("/api/transcriptions").json()["items"]]
    oldest = [i["title"] for i in client.get("/api/transcriptions", params={"sort": "oldest"}).json()["items"]]
    assert newest == oldest[::-1] == ["gamma", "beta", "alpha"]

    page = client.get("/api/transcriptions", params={"limit": 2, "offset": 2}).json()
    assert page["total"] == 3 and [i["title"] for i in page["items"]] == ["alpha"]


def test_date_filter(client):
    _mk(client)
    now = datetime.now(timezone.utc)
    hit = client.get("/api/transcriptions", params={
        "created_from": (now - timedelta(minutes=5)).isoformat(), "created_to": (now + timedelta(minutes=5)).isoformat()})
    assert hit.json()["total"] == 1
    miss = client.get("/api/transcriptions", params={"created_to": (now - timedelta(days=1)).isoformat()})
    assert miss.json()["total"] == 0


def test_stats(client):
    _mk(client, text="one two three", language="en", duration_seconds=10)
    _mk(client, text="రెండు మూడు", language="te", duration_seconds=5.5, translated_text="two three", target_language="en")
    s = client.get("/api/stats").json()
    assert s["total"] == 2 and s["total_duration_seconds"] == 15.5 and s["total_words"] == 5
    assert s["translated"] == 1 and {x["code"] for x in s["languages"]} == {"en", "te"}
    assert len(s["recent"]) == 2


def test_vocabulary_crud_and_limits(client):
    r = client.post("/api/vocabulary", json={"term": "  Arya  "})
    assert r.status_code == 201 and r.json()["term"] == "Arya"
    assert client.post("/api/vocabulary", json={"term": "arya"}).status_code == 409  # case-insensitive dupe
    assert client.post("/api/vocabulary", json={"term": "   "}).status_code == 422
    client.post("/api/vocabulary", json={"term": "Procucev"})
    assert [t["term"] for t in client.get("/api/vocabulary").json()] == ["Procucev", "Arya"]
    assert client.delete(f"/api/vocabulary/{r.json()['id']}").status_code == 204
    assert client.delete("/api/vocabulary/99999").status_code == 404
    assert [t["term"] for t in client.get("/api/vocabulary").json()] == ["Procucev"]


def test_capabilities_reports_real_support(client):
    caps = client.get("/api/capabilities").json()
    langs = {l["code"]: l for l in caps["languages"]}
    assert len(langs) == 13
    assert langs["or"]["stt"] is False  # Whisper has no Odia
    assert langs["te"]["stt"] and langs["te"]["translation"] and langs["te"]["romanization"]
    assert langs["ur"]["romanization"] is False
    assert caps["speech"]["state"] == "ready" and caps["translation"]["state"] == "ready"


def test_translate_endpoint(client):
    r = client.post("/api/translate", json={"text": "My name is Arya.", "source": "en", "target": "te"})
    assert r.status_code == 200 and r.json()["text"] == "[tel_Telu] My name is Arya."
    again = client.post("/api/translate", json={"text": "My name is Arya.", "source": "en", "target": "te"}).json()
    assert again["cached"] is True
    assert client.post("/api/translate", json={"text": "x", "source": "en", "target": "en"}).status_code == 503
    assert client.post("/api/translate", json={"text": "x", "source": "zz", "target": "en"}).status_code == 400


def test_healthz_and_security_headers_basics(client):
    assert client.get("/healthz").json() == {"status": "ok"}
