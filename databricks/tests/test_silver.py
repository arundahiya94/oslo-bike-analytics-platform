import json

from conftest import fixture_text

from oslo_bikes import silver

FIRST = "2026-12-25 11:48:00"
LATER = "2026-12-25 11:58:00"


def payload(**station_overrides):
    """The status fixture with its first station changed."""
    body = json.loads(fixture_text("station_status"))
    body["data"]["stations"][0].update(station_overrides)
    return json.dumps(body)


def test_status_fields_are_typed(bronze):
    rows = silver.clean_status(bronze((fixture_text("station_status"), FIRST, "a"))).collect()
    source = json.loads(fixture_text("station_status"))["data"]["stations"]
    by_id = {row["station_id"]: row for row in rows}

    assert set(by_id) == {station["station_id"] for station in source}
    for station in source:
        row = by_id[station["station_id"]]
        assert row["num_bikes_available"] == station["num_bikes_available"]
        assert row["num_docks_available"] == station["num_docks_available"]
        assert row["is_renting"] is station["is_renting"]
        assert row["report_date"] is not None


def test_ebikes_are_summed_from_vehicle_types(bronze):
    body = payload(
        vehicle_types_available=[
            {"vehicle_type_id": "YOS:VehicleType:bike", "count": 4},
            {"vehicle_type_id": "YOS:VehicleType:ebike", "count": 2},
        ]
    )
    station_id = json.loads(body)["data"]["stations"][0]["station_id"]
    rows = silver.clean_status(bronze((body, FIRST, "a"))).collect()
    assert {r["station_id"]: r["num_ebikes_available"] for r in rows}[station_id] == 2


def test_repeated_report_is_kept_once_with_first_ingestion(bronze):
    body = fixture_text("station_status")
    rows = silver.clean_status(bronze((body, LATER, "b"), (body, FIRST, "a"))).collect()

    assert len(rows) == 3
    assert {row["ingested_at"].minute for row in rows} == {48}


def test_new_report_time_is_a_new_row(bronze):
    newer = payload(last_reported=1798199999)
    rows = silver.clean_status(
        bronze((fixture_text("station_status"), FIRST, "a"), (newer, LATER, "b"))
    ).collect()
    assert len(rows) == 4


def test_wrongly_typed_required_field_is_rejected(bronze):
    frame = bronze((payload(num_bikes_available="many"), FIRST, "a"))

    assert silver.clean_status(frame).count() == 2
    rejects = silver.rejected(frame, "station_status").collect()
    assert [r["reason"] for r in rejects] == ["missing_required_field"]


def test_unparseable_payload_is_rejected(bronze):
    frame = bronze(("<html>502</html>", FIRST, "bad"))

    assert silver.clean_status(frame).count() == 0
    rejects = silver.rejected(frame, "station_status").collect()
    assert [(r["reason"], r["source_file"]) for r in rejects] == [("unparseable_payload", "bad")]


def test_stations_keep_latest_metadata(bronze):
    old = fixture_text("station_information")
    new_body = json.loads(old)
    new_body["last_updated"] += 3600
    new_body["data"]["stations"][0]["capacity"] = 99
    station_id = new_body["data"]["stations"][0]["station_id"]

    rows = silver.clean_stations(
        bronze((json.dumps(new_body), FIRST, "new"), (old, LATER, "old"))
    ).collect()

    assert len(rows) == 3
    assert {r["station_id"]: r["capacity"] for r in rows}[station_id] == 99
