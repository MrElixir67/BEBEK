"""Chain of custody — tamper-proof evidence manifest.

Each domain's evidence directory contains:
  evidence/{domain_slug}/
    000-manifest.json       ← SHA256 chain metadata
    001-screenshot.png
    002-html.html
    003-bank_accounts.json
    004-phones.json
    ...

The manifest records every file, its hash, and the hash
of the previous manifest entry (blockchain-style).
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from engine.config import settings
from engine.core.evidence.hasher import sha256_file

MANIFEST_FILENAME = "000-manifest.json"


def sanitize_domain(url_or_domain: str) -> str:
    """Convert a URL or domain name to a safe filesystem slug."""
    parsed = urlparse(url_or_domain)
    domain = parsed.hostname or url_or_domain
    safe = "".join(c if c.isalnum() or c in ".-_" else "_" for c in domain)
    return safe.lower().strip(".")


def get_evidence_dir(domain_slug: str, base_path: str | None = None) -> Path:
    if base_path:
        p = Path(base_path)
    else:
        p = settings.DATA_DIR / "evidence"
    ev_dir = p / domain_slug
    ev_dir.mkdir(parents=True, exist_ok=True)
    return ev_dir


def load_manifest(ev_dir: Path) -> dict:
    mf = ev_dir / MANIFEST_FILENAME
    if mf.exists():
        with open(mf, encoding="utf-8") as f:
            return json.load(f)
    return {"entries": [], "previous_hash": None}


def save_manifest(ev_dir: Path, manifest: dict) -> str:
    mf = ev_dir / MANIFEST_FILENAME
    with open(mf, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, default=str)
    return sha256_file(str(mf))


def add_entry(
    domain_slug: str,
    filename: str,
    data_type: str,
    metadata: dict | None = None,
    base_path: str | None = None,
) -> dict:
    """Add an entry to the evidence manifest.

    Returns the updated manifest for persistence.
    """
    ev_dir = get_evidence_dir(domain_slug, base_path)
    manifest = load_manifest(ev_dir)
    manifest["domain_name"] = domain_slug
    filepath = ev_dir / filename

    if not filepath.exists():
        raise FileNotFoundError(f"Cannot add to chain: {filepath} not found")

    prev_hash = manifest["previous_hash"]
    entry = {
        "sequence": len(manifest["entries"]) + 1,
        "filename": filename,
        "type": data_type,
        "sha256": sha256_file(str(filepath)),
        "timestamp": datetime.now(UTC).isoformat(),
        "previous_hash": prev_hash,
        "metadata": metadata or {},
    }

    # Compute this entry's hash (blockchain-style link)
    entry_json = json.dumps(entry, sort_keys=True, default=str)
    from engine.core.evidence.hasher import sha256_bytes
    entry_hash = sha256_bytes(entry_json.encode("utf-8"))
    entry["entry_hash"] = entry_hash

    manifest["entries"].append(entry)
    manifest["previous_hash"] = entry_hash

    new_manifest_hash = save_manifest(ev_dir, manifest)
    return {"entry": entry, "manifest_hash": new_manifest_hash}


def verify_chain(domain_slug: str, base_path: str | None = None) -> dict:
    """Verify integrity of the entire evidence chain.

    Returns dict with verification status and any mismatches.
    """
    ev_dir = get_evidence_dir(domain_slug, base_path)
    manifest = load_manifest(ev_dir)
    entries = manifest.get("entries", [])

    from engine.core.evidence.hasher import sha256_bytes, sha256_file

    mismatches = []
    previous_hash = None

    for entry in entries:
        # 1. Verify file still exists and hash matches
        filepath = ev_dir / entry["filename"]
        if not filepath.exists():
            mismatches.append({
                "sequence": entry["sequence"],
                "filename": entry["filename"],
                "error": "FILE_MISSING",
            })
            continue

        actual_hash = sha256_file(str(filepath))
        if actual_hash != entry["sha256"]:
            mismatches.append({
                "sequence": entry["sequence"],
                "filename": entry["filename"],
                "error": "HASH_MISMATCH",
                "expected": entry["sha256"],
                "actual": actual_hash,
            })

        # 2. Verify chain link
        expected_prev = previous_hash if previous_hash else None
        if entry["previous_hash"] != expected_prev:
            mismatches.append({
                "sequence": entry["sequence"],
                "filename": entry["filename"],
                "error": "CHAIN_BROKEN",
                "expected_prev": expected_prev,
                "actual_prev": entry["previous_hash"],
            })

        # 3. Verify entry_hash
        entry_copy = dict(entry)
        entry_hash = entry_copy.pop("entry_hash", None)
        if entry_hash:
            entry_json = json.dumps(entry_copy, sort_keys=True, default=str)
            computed = sha256_bytes(entry_json.encode("utf-8"))
            if computed != entry_hash:
                mismatches.append({
                    "sequence": entry["sequence"],
                    "filename": entry["filename"],
                    "error": "ENTRY_HASH_INVALID",
                    "expected": entry_hash,
                    "actual": computed,
                })
        previous_hash = entry_hash

    return {
        "domain_slug": domain_slug,
        "verified": len(mismatches) == 0,
        "total_entries": len(entries),
        "mismatches": mismatches,
    }


def verify_domain(domain_slug: str, base_path: str | None = None) -> bool:
    """Quick boolean integrity check."""
    return verify_chain(domain_slug, base_path)["verified"]
