"""Broadcast system — pushes new validated domains to subscribers.

Supports:
- Webhook POST to ISP/community subscribers
- RSS feed for journalists/researchers
- Real-time via API endpoint
"""

import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field

import httpx


@dataclass
class Subscriber:
    url: str
    secret: str = ""
    channels: list[str] = field(default_factory=lambda: ["default"])
    last_ping: float = 0.0
    failures: int = 0


_subscribers: dict[str, Subscriber] = {}


def register_subscriber(url: str, secret: str = "", channels: list[str] | None = None) -> str:
    """Register a new webhook subscriber.

    Args:
        url: Callback URL.
        secret: Shared secret for HMAC signing.
        channels: Event types to subscribe to.

    Returns:
        Subscriber ID.
    """
    sub_id = hashlib.sha256(f"{url}:{time.time()}".encode()).hexdigest()[:12]
    _subscribers[sub_id] = Subscriber(
        url=url,
        secret=secret,
        channels=channels or ["default"],
    )
    return sub_id


def remove_subscriber(sub_id: str) -> bool:
    """Remove a subscriber."""
    return _subscribers.pop(sub_id, None) is not None


def broadcast_event(event_type: str, payload: dict) -> int:
    """Broadcast an event to all subscribed webhooks.

    Args:
        event_type: Event type (e.g., "domain_validated", "new_domain").
        payload: Event data.

    Returns:
        Number of successfully notified subscribers.
    """
    success_count = 0
    body = json.dumps({
        "event": event_type,
        "timestamp": time.time(),
        "data": payload,
    }).encode()

    for sub_id, sub in list(_subscribers.items()):
        if event_type not in sub.channels and "all" not in sub.channels:
            continue

        headers = {"Content-Type": "application/json"}
        if sub.secret:
            sig = hmac.new(sub.secret.encode(), body, hashlib.sha256).hexdigest()
            headers["X-BEBEK-Signature"] = sig

        try:
            resp = httpx.post(sub.url, content=body, headers=headers, timeout=10)
            sub.last_ping = time.time()
            if resp.status_code < 500:
                success_count += 1
                sub.failures = 0
            else:
                sub.failures += 1
        except Exception:
            sub.failures += 1

        if sub.failures >= 5:
            _subscribers.pop(sub_id, None)

    return success_count


def get_subscribers() -> list[dict]:
    """List all active subscribers."""
    return [
        {"id": sid, "url": s.url, "channels": s.channels, "last_ping": s.last_ping}
        for sid, s in _subscribers.items()
    ]
