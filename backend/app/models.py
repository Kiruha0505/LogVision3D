import hashlib
import json
import os
import re
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, Field, field_validator

Level = Literal["INFO", "WARN", "ERROR", "CRITICAL"]
Mode = Literal["semantic", "projected"]


PRIVATE_FIELD = re.compile(
    r"password|passwd|secret|token|authorization|cookie|api.?key|session.?id|private.?key|signature|passphrase|credential|x.?auth|client.?key|pwd",
    re.I,
)


def scrub(value):
    # Remove complete and truncated PEM private keys before handling fields.
    value = re.sub(
        r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----.*?(?:-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|\Z)",
        "[hidden]",
        value,
        flags=re.DOTALL,
    )
    # Hide the entire request cookie header, including any secondary cookies.
    value = re.sub(r"(?im)(\b(?:set-)?cookie\s*:\s*)[^\r\n]+", r"\1[hidden]", value)
    value = re.sub(
        r"(?i)(\b[a-z][a-z0-9+.-]*://)[^/\s?#@]+@",
        r"\1[hidden]@",
        value,
    )
    value = re.sub(
        r"""(?i)(["']?(?:authorization|password|passwd|passphrase|credential[s]?|pwd|secret|access_token|token|client[_-]?key|x[_-]?auth|api[_-]?key|cookie|session[_-]?id|private[_-]?key|signature)["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*(?:"|\Z)|'(?:\\.|[^'\\])*(?:'|\Z)|(?:(?:basic|bearer)\s+)?[^\s,;]+)""",
        r"\1[hidden]",
        value,
    )
    value = re.sub(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.\w+", "[email]", value)

    value = re.sub(
        r"(?i)\bbasic\s+[a-z0-9+/]{8,}={0,2}(?=\s|[,;]|\Z)", "Basic [hidden]", value
    )
    value = re.sub(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+", "[hidden]", value)
    value = re.sub(r"(?i)\bbearer\s+[^\s,;]+", "Bearer [hidden]", value)
    value = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "[ip]", value)
    return value


def template(value):
    value = re.sub(
        r"(?i)\s*\|?\s*(?:request|trace|session)[_-]?id[=: ]+[\w-]+", "", value
    )
    value = re.sub(
        r"(?i)\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|\b\d{4,}\b", "#", value
    )
    return " ".join(value.split()) or "[empty]"


class Log(BaseModel):
    timestamp: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    service: str = Field(pattern=r"^[a-zA-Z0-9._-]{1,60}$")
    level: Level
    message: str = Field(min_length=1, max_length=4096, pattern=r"\S")
    metadata: dict[str, str] = Field(default_factory=dict, max_length=24)

    @field_validator("timestamp")
    @classmethod
    def validate_time(cls, value):
        if value > datetime.now(UTC) + timedelta(seconds=30) or value.year < 1970:
            raise ValueError("Invalid timestamp")
        return value

    @field_validator("metadata")
    @classmethod
    def validate_fields(cls, fields):
        if sum(len(k) + len(v) for k, v in fields.items()) > 8192:
            raise ValueError("Metadata too large")
        return fields

    def normalized(self):
        msg = scrub(self.message.strip())
        text = template(msg)
        fields = os.getenv("INGEST_METADATA_FIELDS", "*").strip()
        allowed = {k.strip() for k in fields.split(",") if k.strip()}
        attrs = {
            scrub(k): "[hidden]" if PRIVATE_FIELD.search(k) else scrub(v)
            for k, v in self.metadata.items()
            if fields == "*" or k in allowed
        }
        return {
            "id": uuid4().hex,
            "ts": int(self.timestamp.timestamp() * 1000),
            "service": self.service.lower(),
            "level": self.level,
            "message": msg,
            "metadata": json.dumps(attrs, ensure_ascii=False),
            "text": text,
            "key": hashlib.sha256(text.encode()).hexdigest()[:24],
        }


class Demo(BaseModel):
    mode: str
    paused: bool = False
    rate: int = Field(default=10, ge=1, le=50)
