"""Event formats shared by the sensor, the collector and the dashboard.

Field names on the wire are camelCase (eventId, srcIp, ...), as the dashboard and the stored
payloads expect. Timestamps and ids stay strings so they round-trip unchanged.
"""

import re
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter
from pydantic.alias_generators import to_camel

Protocol = Literal["ssh", "telnet", "local"]
IosMode = Literal["user", "privileged", "config", "config-if"]
OutputSource = Literal["template", "error", "trap"]
SessionLabel = Literal["scanner", "script", "human", "ai_agent", "unknown"]
EndReason = Literal[
    "client_exit", "idle_timeout", "max_duration", "max_commands", "error", "auth_failed",
    # The honeypot cut the connection because the source IP was blocked mid-session.
    "blocked",
]

# Same rule as zod's .datetime(): ISO 8601 in UTC with a trailing Z, fractional seconds optional.
_ISO_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")


def _check_uuid(value: str) -> str:
    UUID(value)
    return value


def _check_datetime(value: str) -> str:
    if not _ISO_UTC.match(value):
        raise ValueError("expected an ISO 8601 UTC timestamp ending in Z")
    datetime.fromisoformat(value)
    return value


UuidStr = Annotated[str, AfterValidator(_check_uuid)]
DatetimeStr = Annotated[str, AfterValidator(_check_datetime)]


class CamelModel(BaseModel):
    # Fields with defaults (like each event's `type`) are always sent, so the generated TypeScript
    # types mark them required and the dashboard can narrow on `type`.
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
        json_schema_serialization_defaults_required=True,
    )

    def wire(self) -> dict[str, Any]:
        """The JSON-ready form sent over the network and stored as the payload."""
        return self.model_dump(by_alias=True, mode="json")


class EventBase(CamelModel):
    event_id: UuidStr
    session_id: UuidStr
    sensor_id: str = Field(min_length=1)
    ts: DatetimeStr


class SessionStartEvent(EventBase):
    type: Literal["session_start"] = "session_start"
    protocol: Protocol
    src_ip: str
    src_port: int
    client_version: str | None
    region: str


class AuthAttemptEvent(EventBase):
    type: Literal["auth_attempt"] = "auth_attempt"
    username: str
    password: str
    accepted: bool


class KeystrokeStats(CamelModel):
    chunks: int
    median_inter_key_ms: float | None
    backspaces: int


class CommandEvent(EventBase):
    type: Literal["command"] = "command"
    mode: IosMode
    input: str
    output_source: OutputSource
    output_chars: int
    latency_ms: float
    think_ms: float | None
    keystrokes: KeystrokeStats
    violations: list[str]
    # What the attacker saw: the prompt before the command and the reply (cut at OUTPUT_LIMIT),
    # so a session can be replayed as a terminal. Absent in sessions recorded before they existed.
    prompt: str | None = None
    output: str | None = None


OUTPUT_LIMIT = 4096


class TrapHitEvent(EventBase):
    type: Literal["trap_hit"] = "trap_hit"
    trap_id: str
    evidence: str


class SessionEndEvent(EventBase):
    type: Literal["session_end"] = "session_end"
    reason: EndReason
    login_success: bool


SensorEvent = Annotated[
    SessionStartEvent | AuthAttemptEvent | CommandEvent | TrapHitEvent | SessionEndEvent,
    Field(discriminator="type"),
]
sensor_event_adapter: TypeAdapter[SensorEvent] = TypeAdapter(SensorEvent)


class EventBatch(BaseModel):
    events: list[SensorEvent] = Field(min_length=1, max_length=500)


def parse_event(data: Any) -> SensorEvent:
    return sensor_event_adapter.validate_python(data)
