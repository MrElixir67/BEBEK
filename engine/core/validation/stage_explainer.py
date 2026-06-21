import json
import re
from typing import Any


def _parse_signals(details_raw: str) -> list[str]:
    return [s.strip() for s in details_raw.split(";") if s.strip()]


_SIGNAL_DESCRIPTIONS: dict[str, str] = {
    "suspicious TLD": "TLD murah/mencurigakan",
    "domain keyword": "Domain mengandung kata",
    "path keyword": "Path URL mengandung kata",
    "affiliate pattern": "Pola afiliasi terdeteksi",
    "deep subdomain chain": "Subdomain bertingkat",
    "very different page size": "Ukuran halaman sangat berbeda antar User-Agent",
    "moderantly different page size": "Ukuran halaman berbeda antar User-Agent",
    "similar page size": "Ukuran halaman mirip antar User-Agent",
    "one page empty": "Satu halaman kosong",
    "no cloaking": "Tidak ada cloaking",
    "indonesian ua blocked": "UA Indonesia diblokir",
    "keyword:": "Keyword judi ditemukan",
    "login form": "Form login terdeteksi",
    "registration form": "Form registrasi/daftar terdeteksi",
    "deposit form": "Form deposit terdeteksi",
    "withdrawal form": "Form WD/withdraw terdeteksi",
    "customer service": "Layanan CS/live chat tersedia",
    "bank transfer": "Transfer bank tersedia",
    "e-wallet payment": "Pembayaran e-wallet tersedia",
    "bonus offer": "Penawaran bonus terdeteksi",
    "min transaction": "Minimal transaksi terdeteksi",
    "has both login": "Login & register tersedia",
    "gambling in title": "Judul halaman mengandung kata judi",
    "affiliate params": "Parameter afiliasi ditemukan",
    "known affiliate domain": "Domain afiliasi dikenal",
    "suspicious redirect pattern": "Pola redirect mencurigakan",
    "known affiliate id": "ID afiliasi dikenal",
    "deep path": "Path URL dalam",
    "multi-level subdomain": "Subdomain bertingkat",
}


_TRAILING_WORDS = {"detected", "found", "terdeteksi"}


def _friendly_signal(signal: str) -> str:
    for key, desc in _SIGNAL_DESCRIPTIONS.items():
        if signal.lower().startswith(key.lower()):
            rest = signal[len(key):].strip(": ")
            if rest and rest != signal:
                words = rest.split()
                if words and words[-1].lower() in _TRAILING_WORDS:
                    rest = " ".join(words[:-1]).strip()
                return f"{desc}: {rest}" if rest else desc
            return desc
    return signal


_STAGE_WEIGHTS = {
    "Quick Filter": 0.15,
    "Cloaking Detection": 0.10,
    "Content Analysis": 0.30,
    "Link Graph": 0.15,
    "ML Classifier": 0.20,
    "Visual Analysis": 0.10,
    "AI Verifier": 0.10,
}


def _weight_label(name: str) -> str:
    w = _STAGE_WEIGHTS.get(name, 0)
    return f"Bobot: {w:.0%}"


def _confidence_icon(score: float) -> str:
    if score >= 0.8:
        return "[HIGH]"
    elif score >= 0.5:
        return "[MED]"
    return "[LOW]"


def _detail_to_str(details_raw: str | Any) -> str:
    if isinstance(details_raw, dict):
        return json.dumps(details_raw, ensure_ascii=False)
    return str(details_raw)


def explain_stage(name: str, score: float, details_raw: str | dict) -> dict:
    details_str = _detail_to_str(details_raw)

    base = {
        "name": name,
        "score": score,
        "score_pct": f"{score:.0%}",
        "icon": _confidence_icon(score),
        "weight": _weight_label(name),
    }

    if name == "Normalisasi":
        return {
            **base,
            "signals": [],
            "summary": f"URL dinormalisasi ke: {details_str}" if details_str else "URL sudah dalam format standar",
        }

    if name in ("Quick Filter", "Content Analysis", "Link Graph", "Cloaking Detection"):
        signals = _parse_signals(details_str)
        friendly_signals = [_friendly_signal(s) for s in signals if s]
        if not friendly_signals or friendly_signals == ["no gambling signals detected"]:
            return {
                **base,
                "signals": [],
                "summary": "Tidak ada sinyal mencurigakan yang terdeteksi",
            }
        if name == "Cloaking Detection":
            status = "Cloaking terdeteksi" if score >= 0.5 else "Tidak ada cloaking"
            return {
                **base,
                "signals": friendly_signals,
                "summary": status,
            }
        if name == "Quick Filter":
            return {
                **base,
                "signals": friendly_signals,
                "summary": f"Ditemukan {len(friendly_signals)} indikasi awal judi" if friendly_signals else "Tidak ada indikasi awal",
            }
        if name == "Content Analysis":
            kw_signals = [s for s in friendly_signals if s.startswith("Keyword judi")]
            other_signals = [s for s in friendly_signals if not s.startswith("Keyword judi")]
            kw_count = len(kw_signals)
            if kw_signals or other_signals:
                parts = []
                if kw_count:
                    parts.append(f"Ditemukan {kw_count} keyword judi")
                if other_signals:
                    parts.append(f"{len(other_signals)} sinyal struktur halaman")
                return {
                    **base,
                    "signals": friendly_signals,
                    "summary": " - ".join(parts),
                }
            return {
                **base,
                "signals": [],
                "summary": "Tidak ada konten judi terdeteksi",
            }
        if name == "Link Graph":
            if friendly_signals:
                return {
                    **base,
                    "signals": friendly_signals,
                    "summary": f"Ditemukan {len(friendly_signals)} pola afiliasi/tautan",
                }
            return {
                **base,
                "signals": [],
                "summary": "Tidak ada pola afiliasi",
            }

    if name == "ML Classifier":
        lower = details_str.lower()
        if "local ml" in lower:
            if "gambling" in lower:
                conf = re.search(r"confidence:\s*(\d+%)", details_str)
                conf_str = f" ({conf.group(1)})" if conf else ""
                return {
                    **base,
                    "signals": [f"Local ML mengklasifikasikan sebagai GAMBLING{conf_str}"],
                    "summary": "Model ML lokal mendeteksi pola bahasa khas situs judi",
                }
            else:
                conf = re.search(r"confidence:\s*(\d+%)", details_str)
                conf_str = f" ({conf.group(1)})" if conf else ""
                return {
                    **base,
                    "signals": [f"Local ML mengklasifikasikan sebagai NOT_GAMBLING{conf_str}"],
                    "summary": "Model ML lokal tidak menemukan pola bahasa judi",
                }
        elif "belum di-training" in lower or "no model" in lower:
            return {
                **base,
                "signals": ["Model ML lokal belum di-training"],
                "summary": "Stage ML dilewati - model belum tersedia",
            }
        elif "failed to fetch" in lower:
            return {
                **base,
                "signals": ["Halaman tidak bisa di-fetch"],
                "summary": "Stage ML gagal - halaman tidak bisa diakses",
            }
        else:
            return {
                **base,
                "signals": [details_str] if details_str else [],
                "summary": details_str or "Stage ML tidak memberikan hasil",
            }

    if name == "Visual Analysis":
        try:
            parsed = json.loads(details_str) if isinstance(details_str, str) else details_str
            label = parsed.get("label", "TIDAK ADA")
            score_detail = parsed.get("score")
            if label == "GAMBLING":
                score_txt = f" ({score_detail:.0%})" if isinstance(score_detail, (int, float)) else ""
                return {
                    **base,
                    "signals": [f"Local Visual ML mendeteksi tampilan khas situs judi{score_txt}"],
                    "summary": "Screenshot diklasifikasikan sebagai GAMBLING oleh model visual lokal",
                }
            elif label == "NOT_GAMBLING":
                score_txt = f" ({score_detail:.0%})" if isinstance(score_detail, (int, float)) else ""
                return {
                    **base,
                    "signals": [f"Local Visual ML tidak mendeteksi tampilan judi{score_txt}"],
                    "summary": "Screenshot tidak menunjukkan tampilan judi menurut model visual lokal",
                }
            elif label == "NO_MODEL":
                return {
                    **base,
                    "signals": ["Model visual ML lokal belum di-training"],
                    "summary": "Stage visual dilewati - model belum tersedia",
                }
            else:
                return {
                    **base,
                    "signals": [f"Visual: {label}"],
                    "summary": f"Hasil visual: {label}",
                }
        except (json.JSONDecodeError, TypeError):
            lower = details_str.lower()
            if "tidak terinstall" in lower:
                return {
                    **base,
                    "signals": ["Playwright/Chromium belum diinstall"],
                    "summary": "Stage visual dilewati - Playwright/Chromium belum diinstall",
                }
            if "timeout" in lower or "down" in lower or "gagal" in lower:
                return {
                    **base,
                    "signals": ["Halaman website tidak bisa dijangkau atau timeout"],
                    "summary": "Stage visual gagal - halaman tidak bisa di-load",
                }
            if "playwright" in lower or "chromium" in lower:
                return {
                    **base,
                    "signals": [],
                    "summary": "Stage visual dilewati - Playwright/Chromium tidak tersedia",
                }
            return {
                **base,
                "signals": [details_str] if details_str else [],
                "summary": details_str or "Stage visual tidak memberikan hasil",
            }

    if name == "AI Verifier":
        lower = details_str.lower()
        if "confirms" in lower or "gambling" in lower:
            conf = re.search(r"confidence:\s*(\d+%)", details_str)
            conf_str = f" ({conf.group(1)})" if conf else ""
            return {
                **base,
                "signals": [f"AI Verifier mengkonfirmasi sebagai GAMBLING{conf_str}"],
                "summary": "LLM verifier mengkonfirmasi bahwa situs ini adalah judi online",
            }
        elif "rejects" in lower or "not_gambling" in lower:
            conf = re.search(r"confidence:\s*(\d+%)", details_str)
            conf_str = f" ({conf.group(1)})" if conf else ""
            return {
                **base,
                "signals": [f"AI Verifier menolak — menyarankan NOT_GAMBLING{conf_str}"],
                "summary": "LLM verifier tidak mengkonfirmasi sebagai situs judi",
            }
        elif "skipped" in lower:
            reason = details_str.replace("AI verifier skipped", "").strip()
            reason = reason.removeprefix("(").removesuffix(")").strip()
            return {
                **base,
                "signals": [f"AI Verifier dilewati{f' ({reason})' if reason else ''}"],
                "summary": "Stage AI Verifier dilewati",
            }
        else:
            return {
                **base,
                "signals": [details_str] if details_str else [],
                "summary": details_str or "Stage AI Verifier tidak memberikan hasil",
            }

    return {
        **base,
        "signals": [details_str] if details_str else [],
        "summary": details_str or "Tidak ada informasi",
    }


def explain_all_stages(stages_data: list[dict]) -> dict:
    explanations = [explain_stage(s["name"], s["score"], s.get("details", "")) for s in stages_data]

    gambling_stages = [e for e in explanations if e["score"] >= 0.5]
    strong_stages = [e for e in explanations if e["score"] >= 0.8]

    if not stages_data:
        reasoning = "Belum ada data scan"
    elif len(gambling_stages) == len(stages_data):
        if strong_stages:
            strongest = max(gambling_stages, key=lambda e: e["score"])
            reasoning = (
                f"Semua stage mendeteksi indikasi judi. "
                f"Stage paling meyakinkan: {strongest['name']} ({strongest['score_pct']})."
            )
        else:
            reasoning = "Semua stage mendeteksi indikasi judi walau dengan confidence sedang."
    elif len(gambling_stages) >= 3:
        if strong_stages:
            strongest = max(gambling_stages, key=lambda e: e["score"])
            reasoning = (
                f"{len(gambling_stages)} dari {len(stages_data)} stage mendeteksi "
                f"indikasi judi. Kontribusi terbesar: {strongest['name']} ({strongest['score_pct']})."
            )
        else:
            reasoning = (
                f"Mayoritas stage ({len(gambling_stages)}/{len(stages_data)}) "
                f"menunjukkan indikasi judi."
            )
    elif gambling_stages:
        reasoning = (
            f"Hanya {len(gambling_stages)}/{len(stages_data)} stage mendeteksi "
            f"indikasi judi - confidence rendah."
        )
    else:
        reasoning = "Tidak ada stage yang mendeteksi indikasi judi yang signifikan."

    return {
        "stages": explanations,
        "reasoning": reasoning,
    }
