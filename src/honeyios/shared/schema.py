"""Exports the event formats as JSON Schema, from which the dashboard's TypeScript types are generated.

    uv run honeyios-schema        (then: npm run gen:types in dashboard/)
"""

import json
from typing import Any

from pydantic import TypeAdapter

from honeyios.config import ROOT_DIR

from .events import SensorEvent, SessionLabel

OUT = ROOT_DIR / "dashboard" / "src" / "generated" / "events.schema.json"


def build_schema() -> dict[str, Any]:
    event_schema = TypeAdapter(SensorEvent).json_schema(by_alias=True, mode="serialization")
    defs: dict[str, Any] = event_schema.pop("$defs")
    # The discriminator mapping is OpenAPI-only; the union itself is all TypeScript needs.
    event_schema.pop("discriminator", None)
    # Field titles would become one named TypeScript alias per field (Eventid1, Ts3, ...).
    for definition in defs.values():
        for prop in definition.get("properties", {}).values():
            prop.pop("title", None)
    defs["SensorEvent"] = {**event_schema, "title": "SensorEvent"}
    defs["SessionLabel"] = {**TypeAdapter(SessionLabel).json_schema(), "title": "SessionLabel"}
    return {
        "title": "HoneyiosSchema",
        "type": "object",
        "properties": {
            "event": {"$ref": "#/$defs/SensorEvent"},
            "label": {"$ref": "#/$defs/SessionLabel"},
        },
        "required": ["event", "label"],
        "additionalProperties": False,
        "$defs": defs,
    }


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(build_schema(), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
