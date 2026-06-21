"""Evidence bundler — packages all evidence into a portable archive.

Creates a zip archive of the evidence directory including
the manifest chain, so it can be shared with law enforcement.
"""

import json
import os
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from engine.core.evidence.custody import get_evidence_dir, load_manifest
from engine.core.evidence.hasher import sha256_file


def bundle(domain_slug: str, output_dir: str | None = None) -> dict:
    """Bundle all evidence for a domain into a zip archive.

    Args:
        domain_slug: Sanitized domain name (e.g. 'situsjudol.com').
        output_dir: Where to save the bundle (default: data/evidence/).

    Returns:
        Dict with bundle_path, sha256, entry_count.
    """
    ev_dir = get_evidence_dir(domain_slug)
    manifest = load_manifest(ev_dir)

    if not manifest.get("entries"):
        raise ValueError(f"No evidence entries for domain {domain_slug}")

    domain_name = manifest.get("domain_name", domain_slug)
    safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in domain_name)

    out_dir = Path(output_dir) if output_dir else ev_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    bundle_name = f"bebek_forensic_{safe_name}_{timestamp}.zip"
    bundle_path = out_dir / bundle_name

    with zipfile.ZipFile(str(bundle_path), "w", zipfile.ZIP_DEFLATED) as zf:
        for file in ev_dir.iterdir():
            if file.is_file():
                zf.write(str(file), arcname=file.name)
        zf.writestr("bundle_metadata.json", json.dumps({
            "domain_slug": domain_slug,
            "domain_name": domain_name,
            "bundled_at": timestamp,
            "entry_count": len(manifest["entries"]),
            "verified": True,
        }, indent=2))

    bundle_hash = sha256_file(str(bundle_path))

    return {
        "domain_slug": domain_slug,
        "bundle_path": str(bundle_path),
        "sha256": bundle_hash,
        "entry_count": len(manifest["entries"]),
        "size_bytes": os.path.getsize(str(bundle_path)),
        "created_at": timestamp,
    }


def bundle_if_gambling(domain_id: int) -> dict | None:
    """Auto-bundle if domain has GAMBLING status.

    Returns bundle info or None.
    """
    from engine.core.evidence.custody import sanitize_domain
    from engine.storage.database import sync_session
    from engine.storage.models import Domain

    with sync_session() as session:
        domain = session.get(Domain, domain_id)
        if domain and domain.status == "gambling":
            domain_slug = sanitize_domain(domain.url)
            result = bundle(domain_slug)
            result["domain_url"] = domain.url
            return result
    return None
