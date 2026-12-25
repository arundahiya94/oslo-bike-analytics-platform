from datetime import datetime, timezone

import pytest
import requests

from oslo_bikes import gbfs


class FakeResponse:
    def __init__(self, text, status=200):
        self.text = text
        self.status = status
        self.encoding = None

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(str(self.status))


class FakeSession:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.headers = []

    def get(self, url, headers, timeout):
        self.headers.append(headers)
        return self.responses.pop(0)


def test_fetch_identifies_the_client_and_retries(monkeypatch):
    monkeypatch.setenv("ET_CLIENT_NAME", "me-app")
    monkeypatch.setattr(gbfs.time, "sleep", lambda _: None)
    session = FakeSession(FakeResponse("", 503), FakeResponse('{"ok": true}'))

    assert gbfs.fetch_feed("station_status", session=session) == '{"ok": true}'
    assert session.headers[0] == {"ET-Client-Name": "me-app"}


def test_fetch_gives_up_on_invalid_json(monkeypatch):
    monkeypatch.setattr(gbfs.time, "sleep", lambda _: None)
    session = FakeSession(FakeResponse("not json"), FakeResponse("not json"))
    with pytest.raises(ValueError):
        gbfs.fetch_feed("station_status", session=session, retries=2)


def test_file_name_is_partitioned_by_fetch_date():
    moment = datetime(2026, 12, 5, 7, 8, 9, 10, tzinfo=timezone.utc)
    first = gbfs.landing_file_name("station_status", moment)
    assert first.startswith("station_status/2026/12/05/20261205T070809000010Z-")
    assert first.endswith("-station_status.json")
    assert first != gbfs.landing_file_name("station_status", moment)


def test_poll_fetches_metadata_once(tmp_path):
    pauses = []
    written = gbfs.poll(
        gbfs.write_to_directory(str(tmp_path)),
        polls=3,
        interval_seconds=60,
        fetch=lambda feed: "{}",
        sleep=pauses.append,
    )

    assert written == 4
    assert pauses == [60, 60]
    assert len(list(tmp_path.glob("station_status/*/*/*/*.json"))) == 3
    assert len(list(tmp_path.glob("station_information/*/*/*/*.json"))) == 1
