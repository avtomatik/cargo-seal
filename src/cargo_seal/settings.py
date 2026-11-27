import os
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy.engine import make_url


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str
    report_dir: Path
    forms_file: Path | None = None
    max_upload_bytes: int = 10 * 1024**2
    max_uncompressed_bytes: int = 64 * 1024**2
    max_bill_rows: int = 10_000
    timezone: str = "UTC"
    hour: int = 8
    minute: int = 0
    poll_seconds: int = 60
    agreed_class_providers: tuple[str, ...] = ()

    def __post_init__(self):
        ZoneInfo(self.timezone)
        if not isinstance(self.agreed_class_providers, (tuple, list)) or any(
            not isinstance(v, str) or not v.strip()
            for v in self.agreed_class_providers
        ):
            raise ValueError(
                "agreed_class_providers must contain nonempty strings"
            )
        object.__setattr__(
            self, "agreed_class_providers", tuple(self.agreed_class_providers)
        )
        if not 0 <= self.hour <= 23 or not 0 <= self.minute <= 59:
            raise ValueError("Invalid weekly report time")
        for field in (
            "max_upload_bytes",
            "max_uncompressed_bytes",
            "max_bill_rows",
            "poll_seconds",
        ):
            if (
                type(getattr(self, field)) is not int
                or getattr(self, field) <= 0
            ):
                raise ValueError(f"{field} must be a positive integer")
        if self.max_uncompressed_bytes < self.max_upload_bytes:
            raise ValueError(
                "Uncompressed limit must be at least upload limit"
            )


def load_settings(path: Path) -> Settings:
    path = path.resolve()
    with path.open("rb") as stream:
        config = tomllib.load(stream)
    allowed = {
        "storage": {"database_url", "report_dir"},
        "ingestion": {
            "forms_file",
            "max_upload_bytes",
            "max_uncompressed_bytes",
            "max_bill_rows",
        },
        "reporting": {"timezone", "hour", "minute", "poll_seconds"},
        "vessels": {"agreed_class_providers"},
    }
    for section, values in config.items():
        if (
            section not in allowed
            or not isinstance(values, dict)
            or values.keys() - allowed[section]
        ):
            raise ValueError(
                f"Unknown or malformed configuration section: {section}"
            )
    storage = config["storage"].copy()
    url = make_url(storage["database_url"])
    if (
        url.get_backend_name() == "sqlite"
        and url.database
        and url.database != ":memory:"
    ):
        url = url.set(database=str((path.parent / url.database).resolve()))
    storage["database_url"] = url.render_as_string(hide_password=False)
    storage["report_dir"] = (path.parent / storage["report_dir"]).resolve()
    ingestion = config.get("ingestion", {}).copy()
    if "forms_file" in ingestion:
        ingestion["forms_file"] = (
            path.parent / ingestion["forms_file"]
        ).resolve()
    return Settings(
        **storage,
        **ingestion,
        **config.get("reporting", {}),
        **config.get("vessels", {}),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings(
        Path(os.environ.get("CARGO_SEAL_CONFIG", "config/settings.toml"))
    )
