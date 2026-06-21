"""Operator clustering — groups domains by shared PII and infrastructure.

Uses bank accounts, phone numbers, nameservers, and IP addresses
to identify related gambling operators (single syndicate behind
multiple domains).
"""

import json

from sqlalchemy import select

from engine.storage.database import async_session
from engine.storage.models import Domain, Operator
from engine.storage.repositories import DomainRepo, ForensicEvidenceRepo, OperatorRepo


async def cluster_domain(domain_id: int) -> dict:
    """Cluster a domain by finding matching operators via shared PII.

    Steps:
    1. Collect all forensic evidence for this domain (bank, phone, telegram, email).
    2. For each bank account / phone, search for other forensic evidence with same value.
    3. Collect all domain IDs that share at least one PII.
    4. Find existing operator or create new one.

    Returns:
        Dict with operator_id, match_type, linked_domains.
    """
    async with async_session() as session:
        evidences = await ForensicEvidenceRepo.get_by_domain(session, domain_id)
        domain = await DomainRepo.get(session, domain_id)
        if not domain:
            return {"operator_id": None, "match_type": "none", "linked_domains": []}

        banks = [e for e in evidences if e.evidence_type == "bank_account"]
        phones = [e for e in evidences if e.evidence_type == "whatsapp"]
        telegrams = [e for e in evidences if e.evidence_type == "telegram"]
        emails = [e for e in evidences if e.evidence_type == "email"]

        # Collect all PII values
        pii_values = []
        pii_values.extend((e.value, "bank_account") for e in banks)
        pii_values.extend((e.value, "phone") for e in phones)
        pii_values.extend((e.value, "telegram") for e in telegrams)
        pii_values.extend((e.value, "email") for e in emails)

        # Find other domains sharing any PII
        linked_domain_ids: set[int] = set()
        match_reasons = []

        for val, ptype in pii_values:
            matches = await ForensicEvidenceRepo.search_by_value(session, val)
            for m in matches:
                if m.domain_id != domain_id:
                    linked_domain_ids.add(m.domain_id)
                    match_reasons.append(f"shared_{ptype}:{val}")

        # Check infrastructure similarity (nameservers)
        if domain.operator_id:
            linked_domain_ids.discard(domain_id)
            return {
                "operator_id": domain.operator_id,
                "match_type": "existing",
                "linked_domains": list(linked_domain_ids),
                "match_reasons": match_reasons,
            }

        linked_domain_ids.discard(domain_id)

        # If linked domains have an operator, reuse it
        for lid in list(linked_domain_ids):
            ld = await DomainRepo.get(session, lid)
            if ld and ld.operator_id:
                op = await OperatorRepo.get(session, ld.operator_id)
                if op:
                    # Update operator with this domain's PII
                    all_banks = json.loads(op.shared_banks) if op.shared_banks else []
                    all_phones = json.loads(op.shared_phones) if op.shared_phones else []
                    new_banks = [e.value for e in banks if e.value not in all_banks]
                    new_phones_list = [e.value for e in phones if e.value not in all_phones]
                    if new_banks:
                        all_banks.extend(new_banks)
                    if new_phones_list:
                        all_phones.extend(new_phones_list)
                    op.shared_banks = json.dumps(all_banks)
                    op.shared_phones = json.dumps(all_phones)
                    op.total_bank_accounts = len(all_banks)
                    op.total_phones = len(all_phones)
                    op.domain_count += 1
                    domain.operator_id = op.id
                    await session.commit()
                    return {
                        "operator_id": op.id,
                        "match_type": "linked_existing",
                        "linked_domains": list(linked_domain_ids),
                        "match_reasons": match_reasons,
                    }

        # Create new operator
        all_banks = list(set(e.value for e in banks))
        all_phones_list = list(set(e.value for e in phones))
        all_ns = json.loads(domain.stages_result or "{}").get("dns", {}).get("ns_records", [])

        fingerprint = _generate_fingerprint(all_banks, all_phones_list, all_ns)
        new_op = await OperatorRepo.create(
            session,
            fingerprint=fingerprint,
            domain_count=1 + len(linked_domain_ids),
            shared_banks=json.dumps(all_banks),
            shared_phones=json.dumps(all_phones_list),
            total_bank_accounts=len(all_banks),
            total_phones=len(all_phones_list),
        )

        domain.operator_id = new_op.id
        await session.commit()

        return {
            "operator_id": new_op.id,
            "fingerprint": fingerprint,
            "match_type": "new",
            "linked_domains": list(linked_domain_ids),
            "match_reasons": match_reasons,
        }


def _generate_fingerprint(banks: list, phones: list, nameservers: list) -> str:
    """Generate a deterministic fingerprint from shared attributes."""
    import hashlib

    raw = json.dumps(sorted(set(banks + phones + nameservers)), sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


async def get_operator_summary(operator_id: int) -> dict:
    """Get summary of an operator and all linked domains."""
    async with async_session() as session:
        op = await OperatorRepo.get(session, operator_id)
        if not op:
            return {"error": "Operator not found"}

        domains_list = []
        stmt = select(Domain).where(Domain.operator_id == operator_id)
        result = await session.execute(stmt)
        for d in result.scalars().all():
            domains_list.append({
                "id": d.id,
                "url": d.url,
                "status": d.status,
                "confidence": d.confidence_score,
                "first_seen": d.first_seen.isoformat() if d.first_seen else None,
            })

        banks = json.loads(op.shared_banks) if op.shared_banks else []
        phones = json.loads(op.shared_phones) if op.shared_phones else []

        return {
            "id": op.id,
            "fingerprint": op.fingerprint,
            "first_seen": op.first_seen.isoformat() if op.first_seen else None,
            "domain_count": op.domain_count,
            "shared_banks": banks,
            "shared_phones": phones,
            "total_bank_accounts": op.total_bank_accounts,
            "total_phones": op.total_phones,
            "domains": domains_list,
        }


async def list_operators(min_domains: int = 1) -> list[dict]:
    """List all operators with domain count >= min_domains."""
    async with async_session() as session:
        stmt = select(Operator).where(Operator.domain_count >= min_domains).order_by(Operator.domain_count.desc())
        result = await session.execute(stmt)
        ops = []
        for op in result.scalars().all():
            ops.append({
                "id": op.id,
                "fingerprint": op.fingerprint,
                "domain_count": op.domain_count,
                "total_bank_accounts": op.total_bank_accounts,
                "total_phones": op.total_phones,
                "first_seen": op.first_seen.isoformat() if op.first_seen else None,
            })
        return ops
