import tempfile

from engine.core.evidence.hasher import sha256_bytes, sha256_file


def test_sha256_bytes():
    digest = sha256_bytes(b"test data")
    assert len(digest) == 64
    assert isinstance(digest, str)


def test_sha256_file():
    with tempfile.NamedTemporaryFile(mode="w", delete=False) as f:
        f.write("test data")
        f.flush()
        digest = sha256_file(f.name)
    assert len(digest) == 64
