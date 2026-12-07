def test_restore_at_version_limit_keeps_recent_undo_and_prunes_oldest(client):
    path = "/api/transcriptions"
    tid = client.post(path, json={"title": "Meeting", "text": "original"}).json()["id"]
    item = f"{path}/{tid}"
    for i in range(1, 21):
        assert client.put(item, json={"text": f"draft {i}"}).status_code == 200
    versions = client.get(f"{item}/versions").json()
    oldest = versions[-1]["id"]

    restored = client.post(f"{item}/versions/{oldest}/restore")
    assert restored.status_code == 200
    assert restored.json()["text"] == "original"
    versions = client.get(f"{item}/versions").json()
    assert len(versions) == 20
    assert versions[0]["text"] == "draft 20"
    assert versions[-1]["text"] == "draft 1"
    assert all(v["id"] != oldest for v in versions)
