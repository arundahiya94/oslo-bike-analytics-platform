from pyspark.sql import functions as F

from oslo_bikes.bronze import apply_trigger, to_bronze


def test_bronze_keeps_raw_payload(spark):
    files = spark.createDataFrame([('{"a": 1}', "/landing/x.json")], "value string, source_file string")
    row = to_bronze(files, "station_status").withColumn("today", F.current_date()).first()

    assert row["raw_payload"] == '{"a": 1}'
    assert row["feed"] == "station_status"
    assert row["ingest_date"] == row["today"]


class FakeWriter:
    def trigger(self, **kwargs):
        return kwargs


def test_available_now_is_the_default_trigger():
    assert apply_trigger(FakeWriter()) == {"availableNow": True}
    assert apply_trigger(FakeWriter(), "1 minute") == {"processingTime": "1 minute"}
