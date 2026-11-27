import tomllib
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path


@dataclass(frozen=True, slots=True)
class FormContracts:
    layouts: dict[int, tuple[str, ...]]
    placeholders: frozenset[str]
    clean_fields: frozenset[str]
    port_replacements: dict[str, str]


def load_contracts(path: Path | None = None) -> FormContracts:
    resource = path or files("cargo_seal").joinpath("resources/forms.toml")
    with resource.open("rb") as stream:
        raw = tomllib.load(stream)
    layouts = {
        int(key): tuple(value["columns"])
        for key, value in raw["columns"].items()
    }
    required = {
        "vessel",
        "imo",
        "date_built",
        "ccy",
        "sum_insured",
        "loadport_locality",
        "loadport_country",
        "disport_locality",
        "disport_country",
    }
    for count, fields in layouts.items():
        if (
            count != len(fields)
            or len(set(fields)) != count
            or not required.issubset(fields)
        ):
            raise ValueError(f"Invalid declaration contract: {count}")
    if not layouts:
        raise ValueError("No declaration layouts configured")
    return FormContracts(
        layouts,
        frozenset(s.casefold() for s in raw["default"]["values_to_remove"]),
        frozenset(raw["default"]["rows_to_clean"]),
        {k.casefold(): v for k, v in raw["port_replacements"].items()},
    )
