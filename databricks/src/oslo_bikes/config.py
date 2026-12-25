"""Names and paths shared by the notebooks, scripts and tests."""

from __future__ import annotations

from dataclasses import dataclass

FEEDS = ("station_status", "station_information")


@dataclass(frozen=True)
class PipelineConfig:
    """Where the pipeline reads and writes.

    `schema_name` may be qualified with a catalog (``workspace.oslo_bikes``).
    """

    schema_name: str
    landing_path: str
    checkpoint_path: str

    @classmethod
    def for_unity_catalog(cls, catalog: str = "workspace", schema: str = "oslo_bikes") -> PipelineConfig:
        volume_root = f"/Volumes/{catalog}/{schema}"
        return cls(
            schema_name=f"{catalog}.{schema}",
            landing_path=f"{volume_root}/landing",
            checkpoint_path=f"{volume_root}/checkpoints",
        )

    def table(self, name: str) -> str:
        return f"{self.schema_name}.{name}"

    def bronze_table(self, feed: str) -> str:
        return self.table(f"bronze_{feed}")

    def landing(self, feed: str) -> str:
        return f"{self.landing_path}/{feed}"

    def checkpoint(self, name: str) -> str:
        return f"{self.checkpoint_path}/{name}"

    @property
    def silver_status(self) -> str:
        return self.table("silver_station_status")

    @property
    def silver_stations(self) -> str:
        return self.table("silver_stations")

    @property
    def silver_trips(self) -> str:
        return self.table("silver_trips")

    @property
    def silver_rejects(self) -> str:
        return self.table("silver_rejects")
