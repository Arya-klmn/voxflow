"""Check the real HTTP service against a disposable database on loopback only."""

import time
from uuid import uuid4

import httpx

BASE_URL = "http://127.0.0.1:8765"


def expect(response: httpx.Response, status: int) -> httpx.Response:
    if response.status_code != status:
        method = response.request.method
        path = response.request.url.path
        raise RuntimeError(f"{method} {path}: expected {status}, got {response.status_code}")
    return response


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def wait_for_server(client: httpx.Client) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            response = client.get("/healthz", timeout=1)
        except (httpx.ConnectError, httpx.TimeoutException):
            time.sleep(0.3)
            continue
        require(expect(response, 200).json() == {"status": "ok"}, "Unexpected liveness response")
        return
    raise RuntimeError("The local online server did not start within 30 seconds")


def main() -> None:
    credentials = {"email": f"smoke-{uuid4().hex}@example.com", "password": uuid4().hex}
    text = "कल client meeting है"
    with httpx.Client(base_url=BASE_URL, timeout=5, trust_env=False) as client:
        wait_for_server(client)
        expect(client.get("/login.html"), 200)
        expect(client.get("/api/transcriptions"), 401)
        expect(client.post("/api/auth/register", json=credentials), 201)
        created = expect(
            client.post("/api/transcriptions", json={"title": "CI smoke", "text": text, "language": "hi"}),
            201,
        ).json()
        transcript = f"/api/transcriptions/{created['id']}"

    # Start a new client to prove the transcript survives re-authentication.
    with httpx.Client(base_url=BASE_URL, timeout=5, trust_env=False) as client:
        expect(client.post("/api/auth/login", json=credentials), 200)
        caps = expect(client.get("/api/capabilities"), 200).json()
        require(caps["speech"]["provider"] == "sarvam", "Server is not using the online runtime")
        require(expect(client.get(transcript), 200).json()["text"] == text, "Stored text changed")
        expect(client.put(transcript, json={"text": "Reviewed: " + text}), 200)
        versions = expect(client.get(f"{transcript}/versions"), 200).json()
        require(len(versions) == 1 and versions[0]["text"] == text, "Edit did not retain prior text")
        expect(client.delete(transcript), 204)
        expect(client.get(transcript), 404)
    print("Online smoke passed: liveness, signup/login, multilingual transcript CRUD and edit history.")


if __name__ == "__main__":
    main()
