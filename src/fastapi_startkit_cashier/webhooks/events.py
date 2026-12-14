from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class WebhookReceived:
    payload: dict[str, Any]


@dataclass(frozen=True)
class WebhookHandled:
    payload: dict[str, Any]


__all__ = [
    "WebhookHandled",
    "WebhookReceived",
]
