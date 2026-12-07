import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app.services import sarvam
from app.services.metrics import MetricsRegistry
from app.services.translation import TranslationUnavailable


@pytest.mark.parametrize(
    ("requested_stop", "provider_events", "terminal_code"),
    [
        (True, [{"event": "error", "is_fatal": True, "code": "service_failed"}], "provider_error"),
        (False, [{"event": "error", "is_fatal": True, "code": "service_failed"}], "provider_error"),
        (True, [None], "provider_closed"),
        (False, [None], "provider_closed"),
        (True, [], "provider_stop_timeout"),
    ],
)
def test_cloud_stop_requires_acknowledgement(
    monkeypatch, requested_stop, provider_events, terminal_code
):
    monkeypatch.setattr(sarvam, "STOP_ACK_TIMEOUT_SECONDS", 0.03)

    async def run():
        events = asyncio.Queue()
        sent = []
        provider_input = []
        closed = []

        def enqueue():
            for event in provider_events:
                events.put_nowait(event)

        class Remote:
            async def __aenter__(self):
                if not requested_stop:
                    enqueue()
                return self

            async def __aexit__(self, *_args):
                closed.append("provider")

            async def send(self, raw):
                event = json.loads(raw)["event"]
                provider_input.append(event)
                if event == "end":
                    enqueue()

            def __aiter__(self):
                return self

            async def __anext__(self):
                event = await events.get()
                if event is None:
                    raise StopAsyncIteration
                return json.dumps(event)

        async def receive():
            if requested_stop:
                return {"type": "websocket.receive", "text": '{"type":"stop"}'}
            await asyncio.Future()

        async def send_json(payload):
            sent.append(payload)

        async def close():
            closed.append("browser")

        await asyncio.wait_for(
            sarvam.stream(
                SimpleNamespace(receive=receive, send_json=send_json, close=close),
                "auto", None, False, key="unused", translator=None,
                metrics=MetricsRegistry(), connector=lambda *_args, **_kwargs: Remote(),
            ),
            2,
        )
        assert provider_input == (["end"] if requested_stop else [])
        assert sent[0]["type"] == "ready"
        assert [event["type"] for event in sent] == ["ready", "error"]
        assert sent[1]["code"] == terminal_code
        assert sent[1]["fatal"] is True
        assert closed == ["provider", "browser"]

    asyncio.run(run())


@pytest.mark.parametrize("payload", [None, [], {}, {"translated_text": None}, {"translated_text": "  "}])
def test_unexpected_translation_response_is_reported_as_unavailable(monkeypatch, payload):
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
    # Keep the JSON paths realistic without making external requests.
    client = httpx.Client(transport=transport)
    monkeypatch.setattr(httpx, "Client", lambda **_: client)
    with pytest.raises(TranslationUnavailable, match="Cloud translation failed"):
        sarvam.SarvamTranslation("unused").translate(["hello"], "eng_Latn", "tel_Telu")
