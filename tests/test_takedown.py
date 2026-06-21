from engine.core.reporting.broadcast import (
    get_subscribers,
    register_subscriber,
    remove_subscriber,
)
from engine.core.reporting.registrar import _find_abuse_contact
from engine.core.reporting.takedown import TakedownChannel, TakedownEngine


def test_takedown_engine_creates_result():
    engine = TakedownEngine()
    result = engine.execute("test.com", channels=[TakedownChannel.GOOGLE_SAFE_BROWSING])
    assert result.domain == "test.com"
    assert TakedownChannel.GOOGLE_SAFE_BROWSING.value in result.channels


def test_takedown_check_status():
    engine = TakedownEngine()
    status = engine.check_status("google.com")
    assert status["domain"] == "google.com"
    assert "alive" in status


def test_broadcast_register_subscriber():
    sub_id = register_subscriber("https://example.com/webhook")
    assert sub_id
    assert len(get_subscribers()) > 0


def test_broadcast_remove_subscriber():
    sub_id = register_subscriber("https://test.com/webhook")
    assert remove_subscriber(sub_id) is True
    assert remove_subscriber("nonexistent") is False


def test_find_abuse_contact_known():
    assert _find_abuse_contact("Cloudflare, Inc.") == "abuse@cloudflare.com"
    assert _find_abuse_contact("GoDaddy LLC") == "abuse@godaddy.com"
    assert _find_abuse_contact("Namecheap") == "abuse@namecheap.com"


def test_find_abuse_contact_unknown():
    assert _find_abuse_contact("Some Unknown Registrar") is None
