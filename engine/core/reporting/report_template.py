"""Template-based report generator (replaces OpenRouter AI report).

Zero API calls, 100% offline. Generates structured LAPORAN FORENSIK BEBEK
in Bahasa Indonesia from stage results.
"""

import logging
from datetime import UTC, datetime

logger = logging.getLogger(__name__)


def _stage_to_line(stage: dict) -> str:
    name = stage.get("name", "Unknown")
    score = stage.get("score", 0.0)
    details = stage.get("details", "")
    status = "GAMBLING" if score >= 0.50 else "NOT_GAMBLING"
    detail_preview = (details or "")[:150]
    return (
        f"  Stage {stage.get('stage', '?')} - {name}: "
        f"{status} (score: {score:.0%})\n"
        f"    Detail: {detail_preview}"
    )


def _confidence_label(confidence: float) -> str:
    if confidence >= 0.85:
        return "SANGAT TINGGI"
    if confidence >= 0.70:
        return "TINGGI"
    if confidence >= 0.50:
        return "SEDANG"
    return "RENDAH"


def generate_report(
    url: str, domain: str, confidence: float, stages: list[dict]
) -> str:
    stage_lines = "\n".join(_stage_to_line(s) for s in stages)
    kesimpulan = (
        "TERINDIKASI sebagai situs judi online"
        if confidence >= 0.50
        else "TIDAK terindikasi sebagai situs judi online"
    )
    confidence_lbl = _confidence_label(confidence)
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    # Count how many stages passed
    gambling_stages = [
        s for s in stages if s.get("score", 0) >= 0.50 and s.get("stage", 0) > 0
    ]
    not_gambling_stages = [
        s for s in stages if s.get("score", 0) < 0.50 and s.get("stage", 0) > 0
    ]
    skipped_stages = [
        s
        for s in stages
        if s.get("result") == "SKIP"
    ]

    report = f"""=============================================
LAPORAN FORENSIK BEBEK
=============================================
Tanggal       : {now}
URL           : {url}
Domain        : {domain}
Keyakinan     : {confidence:.0%} ({confidence_lbl})
Kesimpulan    : {kesimpulan}

-----------------------------------------------
1. RINGKASAN EKSEKUTIF
-----------------------------------------------
BEBEK melakukan pemindaian forensik terhadap {domain}
pada {now}. Hasil analisis menunjukkan tingkat keyakinan
{confidence:.0%} ({confidence_lbl}) bahwa domain ini {kesimpulan}.

Dari {len(stages)} stage validasi:
  - {len(gambling_stages)} stage mendeteksi indikasi judi
  - {len(not_gambling_stages)} stage tidak mendeteksi indikasi
  - {len(skipped_stages)} stage tidak dapat diproses (skip)

-----------------------------------------------
2. HASIL PER-STAGE
-----------------------------------------------
{stage_lines}

-----------------------------------------------
3. METODOLOGI
-----------------------------------------------
Stage 0 - Normalisasi     : Canonical URL + deduplikasi
Stage 1 - Quick Filter    : Regex keyword + URL pattern + TLD blacklist
Stage 2 - Cloaking        : Deteksi cloaking (UA normal vs Googlebot)
Stage 3 - Content Analysis : DOM parsing + keyword density
Stage 4 - Link Graph       : Affiliate ID pattern + referral chain
Stage 5 - ML Classifier   : TF-IDF + Logistic Regression (offline)
Stage 6 - Visual Analysis : Screenshot + Logistic Regression (130 fitur)
Stage 7 - Rule Verifier   : Pola deposit/WD/bank/kontak (offline)

-----------------------------------------------
4. REKOMENDASI TINDAKAN
-----------------------------------------------
{_rekomendasi(confidence, gambling_stages)}

-----------------------------------------------
5. INFORMASI HUKUM
-----------------------------------------------
Berdasarkan:
- Undang-Undang Informasi dan Transaksi Elektronik (UU ITE)
- Undang-Undang Tindak Pidana Perjudian
- Peraturan Menteri Kominfo tentang Konten Negatif

Domain ini {'direkomendasikan untuk diblokir' if confidence >= 0.50
    else 'tidak memerlukan tindakan blokir'}
melalui mekanisme Trustpositif dan/atau ISP.

=============================================
END OF REPORT — BEBEK Intelligence System
============================================="""

    return report


def _rekomendasi(confidence: float, gambling_stages: list) -> str:
    if confidence < 0.50:
        return (
            "Tidak ada rekomendasi tindakan. Domain ini tidak terindikasi "
            "sebagai situs judi online berdasarkan analisis BEBEK."
        )

    lines = [
        "- Blokir akses domain di seluruh ISP Indonesia melalui Trustpositif/Kominfo",
        "- Laporkan ke registrar domain untuk suspend (abuse contact via RDAP)",
        "- Laporkan ke penyedia hosting untuk take-down konten",
    ]

    if confidence >= 0.85:
        lines.append(
            "- Prioritas TINGGI: Teruskan laporan ke BSSN untuk investigasi lanjutan"
        )

    if len(gambling_stages) >= 5:
        lines.append(
            "- Terdeteksi oleh 5+ stage — indikasi sangat kuat, "
            "proses takedown multi-channel"
        )

    return "\n".join(lines)
