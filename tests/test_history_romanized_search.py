def test_history_search_matches_romanized_text_and_preserves_literal_wildcards(client):
    path = "/api/transcriptions"
    for text, romanized in (("నా పేరు ఆర్య", "Na peru Arya_1"), ("ఇది పరీక్ష", "Na peru AryaX1")):
        response = client.post(path, json={"text": text, "language": "te", "romanized_text": romanized})
        assert response.status_code == 201
    response = client.get(path, params={"q": "arya_1"})
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["text"] == "నా పేరు ఆర్య"
