"""Multi-vector takedown orchestrator.

Coordinates simultaneous attacks on all fronts:
registrar, hosting, Cloudflare, SSL, payment, social media.
Auto follow-up every 24h until domain is confirmed dead.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum

from engine.core.infrastructure.dns import resolve_dns
from engine.core.infrastructure.whois import lookup_whois
from engine.core.reporting.cloudflare_abuse import report_to_cloudflare
from engine.core.reporting.google_safe import report_to_gsb
from engine.core.reporting.hosting import report_to_hosting
from engine.core.reporting.registrar import report_to_registrar


class TakedownChannel(Enum):
    REGISTRAR = "registrar"
    HOSTING = "hosting"
    CLOUDFLARE = "cloudflare"
    GOOGLE_SAFE_BROWSING = "gsb"
    SSL_CA = "ssl_ca"
    PAYMENT = "payment"


class TakedownStatus(Enum):
    PENDING = "pending"
    REPORTED = "reported"
    FOLLOWUP = "followup"
    RESOLVED = "resolved"
    FAILED = "failed"


@dataclass
class TakedownResult:
    domain: str
    channels: dict[str, TakedownStatus] = field(default_factory=dict)
    first_reported: datetime | None = None
    last_followup: datetime | None = None
    resolved: bool = False
    notes: list[str] = field(default_factory=list)


class TakedownEngine:
    """Orchestrates multi-vector takedown across all channels.

    Usage:
        engine = TakedownEngine()
        result = engine.execute("slotgacor88.site")
    """

    def __init__(self):
        self.channel_handlers = {
            TakedownChannel.REGISTRAR: report_to_registrar,
            TakedownChannel.HOSTING: report_to_hosting,
            TakedownChannel.CLOUDFLARE: report_to_cloudflare,
            TakedownChannel.GOOGLE_SAFE_BROWSING: report_to_gsb,
        }

    def execute(self, domain: str, channels: list[TakedownChannel] | None = None) -> TakedownResult:
        """Execute takedown on all (or specified) channels."""
        if channels is None:
            channels = list(self.channel_handlers.keys())

        result = TakedownResult(
            domain=domain,
            first_reported=datetime.now(UTC),
        )

        for channel in channels:
            handler = self.channel_handlers.get(channel)
            if not handler:
                continue

            try:
                success = handler(domain)
                status = TakedownStatus.REPORTED if success else TakedownStatus.FAILED
                result.channels[channel.value] = status
                if success:
                    result.notes.append(f"{channel.value}: report sent")
                else:
                    result.notes.append(f"{channel.value}: report failed")
            except Exception as e:
                result.channels[channel.value] = TakedownStatus.FAILED
                result.notes.append(f"{channel.value}: error - {e}")

        return result

    def followup(self, result: TakedownResult) -> TakedownResult:
        """Follow up on pending/failed channels after 24h."""
        result.last_followup = datetime.now(UTC)

        for channel_key, status in result.channels.items():
            if status in (TakedownStatus.PENDING, TakedownStatus.FAILED):
                try:
                    channel = TakedownChannel(channel_key)
                    handler = self.channel_handlers.get(channel)
                    if handler:
                        success = handler(result.domain)
                        result.channels[channel_key] = (
                            TakedownStatus.REPORTED if success else TakedownStatus.FAILED
                        )
                        result.notes.append(f"followup {channel_key}: {'sent' if success else 'failed'}")
                except Exception as e:
                    result.notes.append(f"followup {channel_key}: error - {e}")

        return result

    def check_status(self, domain: str) -> dict:
        """Check current domain status (still alive?)."""
        dns = resolve_dns(domain)
        whois = lookup_whois(domain)

        return {
            "domain": domain,
            "resolves": len(dns.ips) > 0,
            "has_whois": bool(whois.registrar),
            "age_days": whois.age_days,
            "ips": dns.ips,
            "registrar": whois.registrar,
            "alive": len(dns.ips) > 0,
        }
