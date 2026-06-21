"""Forensic evidence extractor — regex-based, no AI.

Extracts bank accounts, phone numbers, Telegram, emails,
e-wallet info, and deposit details.

Dual-pass: runs on BOTH raw HTML (catches attribute-injected data)
and visible text (clean context). Merges & deduplicates results.
"""

import re

# ── Banks that commonly appear in Indonesian gambling sites ──────
BANK_NAMES = [
    "BCA", "Mandiri", "BRI", "BNI", "BSI", "CIMB", "Danamon",
    "Permata", "Maybank", "Mega", "Panin", "OCBC", "BTN",
    "Neo", "Jenius", "Blu", "SeaBank", "Allo", "Krom", "Superbank",
    "Bank Jago", "Bank Saqu", "Motion",
]

BANK_JOIN = "|".join(b.replace(" ", r"\s+") for b in BANK_NAMES)

# ── CSS at-rules that look like Telegram usernames ────────────────
CSS_RULE_NAMES = {
    "keyframes", "media", "import", "font-face", "supports",
    "charset", "page", "document", "namespace", "layer",
    "property", "counter-style", "font-feature-values",
}

# ── Single/double quote helper ────────────────────────────────────
_Q = r"""["']"""  # matches either single or double quote


def extract_visible_text(html: str) -> str:
    """Strip script/style/head tags and return clean visible text."""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "lxml")
        for tag in soup(["script", "style", "meta", "head", "noscript"]):
            tag.decompose()
        return soup.get_text(separator=" ", strip=True)
    except ImportError:
        cleaned = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.I | re.S)
        cleaned = re.sub(r"<style[^>]*>.*?</style>", "", cleaned, flags=re.I | re.S)
        cleaned = re.sub(r"<[^>]+>", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned)
        return cleaned.strip()


def _clean_num(raw: str) -> str:
    return re.sub(r"[^0-9]", "", raw)


def _dedup(seen: set, key: str) -> bool:
    if key in seen:
        return False
    seen.add(key)
    return True


def _merge_lists(*lists: list) -> list:
    seen = set()
    result = []
    for lst in lists:
        for item in lst:
            key = str(item.get("_uid", item))
            if key not in seen:
                seen.add(key)
                result.append({k: v for k, v in item.items() if k != "_uid"})
    return result


# ═══════════════════════════════════════════════════════════════════
#  BANK ACCOUNTS
# ═══════════════════════════════════════════════════════════════════

BANK_ATTRIBUTE_PATTERNS = [
    # data-bank="BCA" data-rekening="1234567890"
    re.compile(
        rf'data-(?:bank|rekening|norek|account|nama|pemilik|member|akun)\s*=\s*{_Q}([^"\x27]*){_Q}',
        re.I,
    ),
    # data-bca="1234567890"  (generic: data-BANKNAME)
    re.compile(rf'data-({BANK_JOIN})\s*=\s*{_Q}(\d{{8,20}}){_Q}', re.I),
    # <span class="bank-bca" data-number="1234567890">
    re.compile(rf'class={_Q}[^"\x27]*\b(?:bank|rekenin)\S?-?({BANK_JOIN})\b[^"\x27]*{_Q}', re.I),
    # value="BCA-1234567890" (option values in select dropdowns)
    re.compile(rf'value={_Q}({BANK_JOIN})[:\-\s](\d{{8,20}}){_Q}', re.I),
]

# Pair data-bank + data-rekening on the same element
BANK_PAIR_PATTERN = re.compile(
    rf'<[^>]*?data-bank\s*=\s*{_Q}([^"\x27]*){_Q}[^>]*?data-rekening\s*=\s*{_Q}(\d{{8,20}}){_Q}[^>]*?>',
    re.I,
)

BANK_TEXT_PATTERNS = [
    # BCA: 1234567890  /  BCA = 1234567890
    re.compile(rf"({BANK_JOIN})\s*[:=]\s*(\d{{8,20}})", re.I),
    # norek: 1234567890 / no. rek 1234567890 / a/n: 1234567890
    re.compile(r"(?:no\s*\.?\s*rek|rekening|norek|a/?n|norekening)\s*[:=]\s*(\d{8,20})", re.I),
    # transfer ke BCA 1234567890
    re.compile(rf"(?:transfer|kirim|deposit|bayar|pembayaran)\s+(?:ke\s+)?({BANK_JOIN})\s+(\d{{8,20}})", re.I),
    # BCA 1234567890 (bank name right before number)
    re.compile(rf"({BANK_JOIN})\s{{0,3}}(\d{{8,20}})", re.I),
    # 1234567890 a.n. SUGENG / 1234567890 a/n SUGENG
    re.compile(r"(\d{8,20})\s+(?:a\.?n\.?|a/n|an\.?)\s+", re.I),
    # BCA a/n SUGENG no 1234567890
    re.compile(rf"({BANK_JOIN})\s+a\.?n\.?\s+[A-Za-z\s.]{{2,40}}\s+(?:no|norek|rekening|:)\s*(\d{{8,20}})", re.I),
]

# Reverse: number first, then bank name (uncommon but possible)
BANK_REVERSE_PATTERN = re.compile(
    rf"(\d{{8,20}})\s*(?:[-:]?\s*)({BANK_JOIN})\b",
    re.I,
)


def _extract_account_name(html: str, visible: str) -> dict[str, str]:
    """Extract account holder name (a/n) from visible text."""
    names = {}
    for m in re.finditer(r"(?:a\.?n\.?|a/n|an\.?)\s+\.?\s*([A-Za-z\s.]{2,60})(?:\d|[<\s]|$)", visible):
        name = m.group(1).strip().rstrip(".")
        if 2 <= len(name) <= 60 and not re.search(r"\d{4,}", name):
            near_match = re.search(rf"({BANK_JOIN})\s+.*?" + re.escape(name), visible[:300], re.I)
            bank_hint = near_match.group(1).upper().replace(" ", "") if near_match else ""
            names[name] = bank_hint
    for m in re.finditer(rf"({BANK_JOIN})\s+a\.?n\.?\s+([A-Za-z\s.]{{2,60}})", visible, re.I):
        name = m.group(2).strip().rstrip(".")
        bank = m.group(1).upper().replace(" ", "")
        if 2 <= len(name) <= 60:
            names[name] = bank
    return names


def extract_bank_accounts(html: str, visible: str) -> list[dict]:
    found_raw = []
    found_vis = []
    seen = set()

    # ── Pair: data-bank + data-rekening on same element ──
    for m in BANK_PAIR_PATTERN.finditer(html):
        bank = m.group(1).upper().replace(" ", "")
        number = _clean_num(m.group(2))
        uid = f"PAIR:{bank}:{number}"
        if _dedup(seen, uid) and len(number) >= 8:
            found_raw.append({
                "_uid": uid, "bank": bank, "number": number, "confidence": 1.0,
                "source": "html_pair",
            })

    # ── Single attribute values ──
    for p in BANK_ATTRIBUTE_PATTERNS:
        for m in p.finditer(html):
            g = m.groups()
            if len(g) >= 2:
                bank = g[0].upper().replace(" ", "")
                number = _clean_num(g[-1])
                uid = f"ATTR:{bank}:{number}"
                if _dedup(seen, uid) and len(number) >= 8:
                    found_raw.append({
                        "_uid": uid, "bank": bank, "number": number,
                        "confidence": 1.0, "source": "html_attribute",
                    })
            elif len(g) == 1:
                val = g[0].strip()
                bm = re.search(rf"\b({BANK_JOIN})\b.*?(\d{{8,20}})", val, re.I)
                if bm:
                    bank = bm.group(1).upper().replace(" ", "")
                    number = _clean_num(bm.group(2))
                    uid = f"ATTR:{bank}:{number}"
                    if _dedup(seen, uid) and len(number) >= 8:
                        found_raw.append({
                            "_uid": uid, "bank": bank, "number": number,
                            "confidence": 0.9, "source": "html_attribute",
                        })
                elif _clean_num(val):
                    number = _clean_num(val)
                    uid = f"RAW:{number}"
                    if _dedup(seen, uid) and len(number) >= 8:
                        found_raw.append({
                            "_uid": uid, "bank": "UNKNOWN", "number": number,
                            "confidence": 0.6, "source": "html_attribute",
                        })

    # ── Visible text: bank name + number ──
    for p in BANK_TEXT_PATTERNS:
        for m in p.finditer(visible):
            g = m.groups()
            if len(g) >= 2:
                bank = g[0].upper().replace(" ", "")
                number = _clean_num(g[-1])
                uid = f"VIS:{bank}:{number}"
                if _dedup(seen, uid) and len(number) >= 8:
                    found_vis.append({
                        "_uid": uid, "bank": bank, "number": number,
                        "confidence": 0.95, "source": "visible_text",
                    })
            elif len(g) == 1:
                number = _clean_num(g[0])
                uid = f"VIS:UNKNOWN:{number}"
                if _dedup(seen, uid) and len(number) >= 8:
                    found_vis.append({
                        "_uid": uid, "bank": "UNKNOWN", "number": number,
                        "confidence": 0.6, "source": "visible_text",
                    })

    # ── Reverse: number then bank name ──
    for m in BANK_REVERSE_PATTERN.finditer(visible):
        number = _clean_num(m.group(1))
        bank = m.group(2).upper().replace(" ", "")
        uid = f"REV:{bank}:{number}"
        if _dedup(seen, uid) and len(number) >= 8:
            found_vis.append({
                "_uid": uid, "bank": bank, "number": number,
                "confidence": 0.75, "source": "visible_text",
            })

    # ── Enrich with account holder names ──
    names = _extract_account_name(html, visible)
    results = _merge_lists(found_raw, found_vis)
    for r in results:
        for name, bank_hint in names.items():
            if r["bank"] == "UNKNOWN" or not bank_hint or r["bank"] == bank_hint:
                r["account_name"] = name
                r["confidence"] = min(1.0, r["confidence"] + 0.05)
                break

    return results


# ═══════════════════════════════════════════════════════════════════
#  PHONES / WHATSAPP
# ═══════════════════════════════════════════════════════════════════

PHONE_RAW_PATTERNS = [
    # wa.me/6281234567890
    re.compile(r"(?:wa\.me|wa\.link|whatsapp\.com)/0*(\d{9,15})", re.I),
    # whatsapp://send/?phone=62812...
    re.compile(r"(?:whatsapp|wa)[:/]+send[/?]*.*?phone=0*(\d{10,15})", re.I),
    # tel:+6281234567890
    re.compile(r"(?:tel|callto):\+?0*(\d{10,15})", re.I),
    # data-phone / data-wa attributes
    re.compile(rf'data-(?:phone|wa|whatsapp|hp|telepon|telp|kontak)\s*=\s*{_Q}\+?0*(\d{{9,15}}){_Q}', re.I),
]

PHONE_TEXT_PATTERNS = [
    # +62 812-3456-7890 / 0812 3456 7890 / 6281234567890
    re.compile(r"(?:(?:\+62|62|0)\s*)(\d{3,4})[\s\-]?(\d{3,4})[\s\-]?(\d{3,8})"),
    # wa: 08123456789 / whatsapp 08123456789 / telp 08123456789
    re.compile(r"(?:wa|whatsapp|call|telp|phone|hp|no\.?\s*hp|no\.?\s*wa)\s*[:=]\s*(?:\+?62|0)(\d{9,13})", re.I),
    # 08123456789 / 628123456789 (plain number patterns)
    re.compile(r"(?<!\d)(?:08|628)(\d{8,12})(?!\d)"),
]


def _fmt_phone(raw: str) -> str:
    """Normalize phone: strip country code, ensure 0 prefix, max 13 digits."""
    num = _clean_num(raw)
    if len(num) > 13:
        num = num[-13:]
    if num.startswith("62"):
        num = "0" + num[2:]
    elif num.startswith("+62"):
        num = "0" + num[3:]
    elif not num.startswith("0"):
        num = "0" + num
    return num


def extract_phones(html: str, visible: str) -> list[dict]:
    found = []
    seen = set()

    # ── Pass 1: Raw HTML attributes ──
    for p in PHONE_RAW_PATTERNS:
        for m in p.finditer(html):
            raw = m.group(0) if m.groups() else m.group(0)
            val = _fmt_phone(raw)
            if _dedup(seen, val) and len(_clean_num(val)) >= 9:
                found.append({
                    "_uid": f"PHONE:{val}",
                    "type": "whatsapp",
                    "value": val,
                    "confidence": 1.0,
                    "source": "html_attribute",
                })

    # ── Pass 2: Full Indonesian number (visible) ──
    for m in re.finditer(r"(?:(?:\+?62|0)\s*)(\d{3,4})[\s\-]?(\d{3,4})[\s\-]?(\d{3,8})", visible):
        raw = "0" + "".join(m.groups())
        val = _fmt_phone(raw)
        if _dedup(seen, val) and len(_clean_num(val)) >= 10:
            found.append({
                "_uid": f"PHONE:{val}",
                "type": "whatsapp",
                "value": val,
                "confidence": 0.85,
                "source": "visible_text",
            })

    # ── Pass 3: Labeled phone patterns (visible) ──
    for p in PHONE_TEXT_PATTERNS:
        for m in p.finditer(visible):
            raw = "".join(g for g in m.groups() if g)
            val = _fmt_phone(raw)
            if _dedup(seen, val) and len(_clean_num(val)) >= 8:
                found.append({
                    "_uid": f"PHONE:{val}",
                    "type": "whatsapp",
                    "value": val,
                    "confidence": 0.75,
                    "source": "visible_text",
                })

    return found


# ═══════════════════════════════════════════════════════════════════
#  TELEGRAM
# ═══════════════════════════════════════════════════════════════════

TELEGRAM_PATTERNS = [
    re.compile(r"t\.me\/([a-zA-Z0-9_]{5,})"),
    re.compile(r"@([a-zA-Z0-9_]{5,})"),
    re.compile(r"telegram\s*[:=]\s*@?([a-zA-Z0-9_]{5,})", re.I),
]


def extract_telegram(text: str) -> list[dict]:
    found = []
    seen = set()
    for pattern in TELEGRAM_PATTERNS:
        for m in pattern.finditer(text):
            username = m.group(1) if len(m.groups()) >= 1 else m.group(0)
            username = username.lstrip("@")
            if username.lower() in CSS_RULE_NAMES:
                continue
            if username not in seen and len(username) >= 4:
                seen.add(username)
                found.append({"type": "telegram", "value": f"@{username}", "confidence": 0.9})
    return found


# ═══════════════════════════════════════════════════════════════════
#  EMAILS
# ═══════════════════════════════════════════════════════════════════

EMAIL_PATTERNS = [
    re.compile(r"(?:cs|admin|support|info|contact|customer|help)\s*[:=]?\s*([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})", re.I),
    re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"),
]


def extract_emails(text: str) -> list[dict]:
    found = []
    seen = set()
    for pattern in EMAIL_PATTERNS:
        for m in pattern.finditer(text):
            email = m.group(1) if len(m.groups()) >= 1 else m.group(0)
            email = email.strip().lower()
            if email not in seen and "@" in email:
                seen.add(email)
                label = "admin" if "admin" in email else "cs" if "cs" in email or "support" in email else "general"
                found.append({"type": "email", "value": email, "label": label, "confidence": 0.9})
    return found


# ═══════════════════════════════════════════════════════════════════
#  E-WALLETS
# ═══════════════════════════════════════════════════════════════════

EWALLET_TEXT_PATTERNS = [
    re.compile(r"(OVO|DANA|GoPay|LinkAja|ShopeePay|Sakuku|PayTren)\s*[:=]?\s*(\d{8,16})", re.I),
    re.compile(r"(?:ovo|dana|gopay|linkaja|shopeepay)\s{0,3}(\d{8,16})", re.I),
]

EWALLET_RAW_PATTERNS = [
    re.compile(rf'data-(?:ewallet|ovo|dana|gopay)\s*=\s*{_Q}(\d{{8,16}}){_Q}', re.I),
]


def extract_ewallets(html: str, visible: str) -> list[dict]:
    found = []
    seen = set()

    for p in EWALLET_RAW_PATTERNS:
        for m in p.finditer(html):
            num = _clean_num(m.group(1))
            if len(num) >= 6:
                uid = f"EW:{num}"
                if _dedup(seen, uid):
                    found.append({
                        "_uid": uid, "type": "ewallet", "provider": "UNKNOWN",
                        "number": num, "confidence": 0.85, "source": "html_attribute",
                    })

    for p in EWALLET_TEXT_PATTERNS:
        for m in p.finditer(visible):
            g = m.groups()
            if len(g) >= 2:
                prov, num = g[0], _clean_num(g[1])
            else:
                prov, num = "UNKNOWN", _clean_num(g[0])
            if len(num) >= 6:
                uid = f"EW:{prov.upper()}:{num}"
                if _dedup(seen, uid):
                    found.append({
                        "_uid": uid, "type": "ewallet", "provider": prov.upper(),
                        "number": num, "confidence": 0.8, "source": "visible_text",
                    })
    return found


# ═══════════════════════════════════════════════════════════════════
#  DEPOSIT / WITHDRAW / PAYMENT METHODS
# ═══════════════════════════════════════════════════════════════════

DEPOSIT_PATTERNS = [
    re.compile(r"(?:min\s*deposit|deposit\s*min|minimal\s*deposit|min\.?\s*depo)\s*[:=]?\s*(?:Rp\.?\s*)?([\d.,]+)", re.I),
    re.compile(r"(?:deposit\s*dari|minimal\s*transaksi)\s*[:=]?\s*(?:Rp\.?\s*)?([\d.,]+)", re.I),
]

WITHDRAW_PATTERNS = [
    re.compile(r"(?:min\s*withdraw|withdraw\s*min|minimal\s*withdraw)\s*[:=]?\s*(?:Rp\.?\s*)?([\d.,]+)", re.I),
    re.compile(r"(?:withdraw\s*dari|penarikan\s*minimal)\s*[:=]?\s*(?:Rp\.?\s*)?([\d.,]+)", re.I),
]

PAYMENT_METHODS = BANK_NAMES + [
    "OVO", "DANA", "GoPay", "LinkAja", "ShopeePay", "Pulsa",
    "Telkomsel", "Indosat", "XL", "Axis", "QRIS", "Virtual Account",
    "GrabPay", "Maxim",
]


def _parse_amounts(text: str, patterns: list) -> list[int]:
    amounts = []
    for p in patterns:
        for m in p.finditer(text):
            raw = re.sub(r"[^0-9]", "", m.group(1))
            if raw:
                try:
                    amounts.append(int(raw))
                except ValueError:
                    pass
    return amounts


def extract_deposit_info(text: str) -> dict:
    deposits = _parse_amounts(text, DEPOSIT_PATTERNS)
    withdraws = _parse_amounts(text, WITHDRAW_PATTERNS)
    methods = [m for m in PAYMENT_METHODS if re.search(re.escape(m), text, re.I)]
    return {
        "min_deposit": min(deposits) if deposits else None,
        "max_deposit": max(deposits) if deposits else None,
        "min_withdraw": min(withdraws) if withdraws else None,
        "payment_methods": methods,
    }


# ═══════════════════════════════════════════════════════════════════
#  QRIS
# ═══════════════════════════════════════════════════════════════════

QRIS_RAW_PATTERNS = [
    re.compile(rf'data-qris\s*=\s*{_Q}([^"{_Q}]*){_Q}', re.I),
    re.compile(rf'src={_Q}[^"{_Q}]*qris[^"{_Q}]*(?:\.png|\.jpg|\.jpeg|\.svg){_Q}', re.I),
]

QRIS_TEXT_PATTERNS = [
    re.compile(r"(?:qris|qr\s*code|scan)\s*[:=]?\s*(?:https?://[^\s<>\"']+)", re.I),
    re.compile(r"\b(qris)\b", re.I),
]


def extract_qris(html: str, visible: str) -> list[dict]:
    found = []
    seen = set()
    for p in QRIS_RAW_PATTERNS:
        for m in p.finditer(html):
            uid = f"QRIS:{m.group(0)[:40]}"
            if _dedup(seen, uid):
                found.append({
                    "type": "qris", "value": m.group(0)[:100],
                    "confidence": 1.0, "source": "html_attribute",
                })
    for p in QRIS_TEXT_PATTERNS:
        for m in p.finditer(visible):
            uid = f"QRIS:TEXT:{m.group(0)[:40]}"
            if _dedup(seen, uid):
                found.append({
                    "type": "qris", "value": m.group(0)[:100],
                    "confidence": 0.8, "source": "visible_text",
                })
    return found


# ═══════════════════════════════════════════════════════════════════
#  FORMS (raw HTML only)
# ═══════════════════════════════════════════════════════════════════

def extract_forms(html: str) -> dict:
    login = re.search(r"(?:login|sign\s*in|masuk|log\s*in)", html, re.I)
    register = re.search(r"(?:register|sign\s*up|daftar|buat\s*akun)", html, re.I)
    form_count = len(re.findall(r"<form[^>]*>", html, re.I))
    return {
        "has_login_form": bool(login),
        "has_register_form": bool(register),
        "total_forms": form_count,
    }


# ═══════════════════════════════════════════════════════════════════
#  MAIN ENTRY POINT
# ═══════════════════════════════════════════════════════════════════

def extract_all(html: str) -> dict:
    """Dual-pass: extract from raw HTML attributes + visible text.

    Raw HTML pass catches data injected into HTML attributes
    (data-bank, data-rekening, wa.me links, etc.).
    Visible text pass catches naturally displayed content.
    Results are merged and deduplicated.
    """
    visible = extract_visible_text(html)

    banks = extract_bank_accounts(html, visible)
    phones = extract_phones(html, visible)
    telegrams = extract_telegram(visible)
    emails = extract_emails(visible)
    ewallets = extract_ewallets(html, visible)
    qris = extract_qris(html, visible)
    deposit = extract_deposit_info(visible)
    forms = extract_forms(html)

    qris_list = [q for q in qris if q.get("confidence", 0) >= 0.8]

    return {
        "bank_accounts": banks,
        "phones": phones,
        "telegram": telegrams,
        "emails": emails,
        "ewallets": ewallets,
        "qris": qris_list,
        "deposit_info": deposit,
        "page_analysis": forms,
    }


def extract_all_text(text: str) -> dict:
    """Extract from already-stripped plain text (visible-text only)."""
    return extract_all(text)


def has_sensitive_data(extraction: dict) -> bool:
    return bool(
        extraction.get("bank_accounts")
        or extraction.get("phones")
        or extraction.get("telegram")
        or extraction.get("emails")
        or extraction.get("ewallets")
        or extraction.get("qris")
    )
