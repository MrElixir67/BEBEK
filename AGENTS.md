# BEBEK — Basmi Ekosistem Bandar Elektronik Kriminal

## Aturan Git
- Setiap perubahan kode langsung `git add`, `git commit`, `git push` ke branch `main`
- Jangan commit file `.env`, `*.db`, `data/`, screenshot, atau API key
- Commit message: `<type>: <deskripsi singkat>` (feat/fix/refactor/docs)

## Identitas Proyek
- **Nama**: BEBEK (Basmi Ekosistem Bandar Elektronik Kriminal)
- **Tujuan**: OSINT + Automated Reporting untuk memberantas website judi online di Indonesia
- **Target Users**: Pemerintah (Kominfo, BSSN, Polri) + Masyarakat (ISP, relawan, jurnalis)
- **Lisensi**: GNU GPL v3

## Tech Stack
- **Bahasa**: Python (MVP), Go (future)
- **CLI**: `typer`
- **Web**: FastAPI (backend API) + HTML dashboard
- **Database**: PostgreSQL
- **Queue**: Redis + RQ (future)
- **HTTP**: `httpx` (async)
- **Scraping**: `BeautifulSoup4` + `lxml`
- **Screenshot**: `Playwright`
- **DNS/WHOIS**: `dnspython`, `python-whois`
- **ML (Fase 6)**: `scikit-learn` (TF-IDF + Logistic Regression), `joblib`

## Konvensi Kode
- **Style**: PEP 8, type hints wajib
- **Testing**: `pytest` + `pytest-asyncio`
- **Formatting**: `black` + `isort`
- **Linting**: `ruff`
- **Docstrings**: Google style (fungsi publik saja)

## Arsitektur

### Validation Engine — 8 Stages (+ Forensics):
| Stage | Nama | Metode | Output | Status |
|-------|------|--------|--------|--------|
| 0 | Normalisasi | Canonical dedup, www/non-www, trailing slash | Clean URL | ✅ |
| 1 | Quick Filter | Regex keyword + URL pattern + TLD blacklist | PASS/FAIL | ✅ |
| 2 | Cloaking Detection | UA normal vs Googlebot, IP Indo vs luar | SCORE | ✅ |
| 3 | Content Analysis | DOM parsing, keyword density | SCORE | ✅ |
| 4 | Link Graph | Affiliate ID pattern, referral chain | SCORE | ✅ |
| 5 | ML Classifier | TF-IDF + Logistic Regression (local, zero API) | SCORE | ✅ |
| 6 | Visual Analysis | Playwright screenshot + OpenRouter vision | SCORE | ✅ |
| 7 | AI Verifier | OpenRouter LLM verify/reject final verdict | SCORE | ✅ |
| 8 | Forensics Extraction | Regex: bank, WA, Telegram, email, e-wallet, deposit | Evidence | ✅ |

> Stage 8 is **0% weight** — pure evidence extraction, does not affect confidence.

### Confidence → Action (Binary):
- **≥ 50%**: GAMBLING (proceed to reporting)
- **< 50%**: NOT_GAMBLING (no action)
- Confidence % ditampilkan sebagai indikator "seberapa yakin"

### Queue Priority:
- 🔴 HIGH — Domain baru < 7 hari
- 🟡 MEDIUM — >=3 user berbeda melaporkan
- 🟢 NORMAL — Submission biasa

## Database Schema
```
Operator (id, fingerprint, first_seen, domain_count, hosting_pattern, nameservers, shared_banks, shared_phones, total_bank_accounts, total_phones)
Domain (id, url, operator_id, status, confidence_score, priority, first_seen, last_active, stages_result, ai_report, forensics)
Evidence (id, domain_id, type, path, sha256, captured_at)
ForensicEvidence (id, domain_id, evidence_type, label, value, confidence, source, extra, captured_at)
Report (id, domain_id, channel, status, reported_at, blocked_at)
```

## CLI Commands (Penjelasan)

```bash
# ─── PERTAMA KALI SETUP ───
python -m venv venv              # Bikin lingkungan Python khusus project ini
pip install -r requirements.txt  # Install semua library yang dibutuhin

# ─── SCAN (CEK URL) ───
python -m engine scan --url https://example.com
  # Cek 1 URL: apakah judi atau bukan?
  # Hasil: JUDOL (≥50%) atau BUKAN (<50%)

python -m engine scan --file urls.txt
  # Cek banyak URL sekaligus dari file teks

python -m engine scan --url https://example.com --dry-run
  # Cek tapi gak disimpen ke database (coba-coba aja)

python -m engine scan --url https://example.com --save
  # Cek + simpen hasil ke database

# ─── TRAIN (AJARIN ML) ───
python -m engine ml train
  # Ngajarin model ML pake data yang udah dikumpulin
  # Biar makin pinter bedain situs judi vs bukan

python -m engine ml train-visual
  # Ngajarin model visual (pake screenshot)
  # Biar bisa kenali situs judi dari tampilannya

# ─── DATA COLLECT (KUMPULIN DATA TRAINING) ───
python -m engine data collect
  # Ambil screenshot + teks dari URL di daftar
  # Terus otomatis latih ulang model ML

# ─── SERVE (JALANIN API) ───
python -m engine serve
  # Jalanin server API (biar program lain bisa akses data)
  # Buka http://localhost:8000
  # API = JSON — data mentah (bukan website tampilan)
  # Contoh: http://localhost:8000/api/v1/stats → statistik

# ─── FORENSIK (BUKTI-BUKTI) ───
python -m engine forensics extract --domain-id 1
  # Ambil bukti dari domain ID 1 (no rekening, WA, dll)

python -m engine forensics verify --domain-id 1
  # Verifikasi bukti: hash cocok? rantai bukti aman?

python -m engine forensics bundle --domain-id 1
  # Bikin paket bukti (zip) buat laporan

# ─── OPERATOR (SIAPA PEMILIKNYA) ───
python -m engine operator list
  # Lihat daftar operator (bandar) yang udah terdeteksi

python -m engine operator show --operator-id 1
  # Detail operator ID 1 — domain apa aja punya dia

# ─── DATABASE ───
python -m engine db init
  # Bikin tabel database pertama kali

python -m engine db init --sqlite
  # Bikin database lokal (SQLite) — gak perlu PostgreSQL

# ─── TEST (NGETES KODE) ───
pytest
  # "Apakah kode yang gue tulis gak error?"
  # Otomatis jalanin semua tes — kalo ada yang merah, ada yang salah

# ─── LINT (NGECEK RAPIH GRAMMAR KODE) ───
ruff check engine/ tests/
  # "Apakah kode gue rapi dan sesuai aturan?"
  # Cek: spasi, nama variabel, format import, dll.
  # Kayak grammar checker tapi buat kode Python

# ─── FORMAT (MERAPIHIN KODE OTOMATIS) ───
ruff check engine/ tests/ --fix
  # Otomatis benerin yang bisa dibenerin
```

## Apa itu ...?
- **API / JSON API** — Cara program untuk ngomong sama program lain pake data mentah (JSON), bukan tampilan website. Contoh: `python -m engine serve` jalanin server, terus program lain bisa minta data lewat `http://localhost:8000/api/v1/stats`.
- **pytest** — Tools buat ngejalanin tes. Misal lo bikin fungsi baru, pytest bakal cek "apa fungsi ini ngelakuin yang bener?" Kalo ada yang salah, muncul warna merah.
- **ruff (lint)** — Tools buat ngecek "kode lo udah rapi belum?". Cek: penamaan variable, import yang gak dipake, spasi yang salah. Mirip grammar checker di Microsoft Word.

## Fase Pengembangan
| Fase | Modul | Key Deliverable |
|------|-------|----------------|
| **Fase 1** | ✅ Struktur + Ingestion + Validation Stage 0-1 | CLI bebek scan |
| **Fase 2** | ✅ Intelligence + Graph Analysis + Validation Stage 2-4 | Operator clustering + content analysis |
| **Fase 3** | ✅ Takedown Engine + Blockade System + Reporting | Scorched Earth multi-vector |
| **Fase 4** | ✅ API Layer (FastAPI) + Public Submission + Spam Protection | Warga bisa submit & track |
| **Fase 5** | ✅ API Layer (FastAPI) + Public Submission + Spam Protection | Warga bisa submit & track |
| **Fase 6** | ✅ Local ML Classifier (TF-IDF + Logistic Regression) | Zero API calls, fully offline |
| **Fase 7** | ✅ Visual Analysis + AI Verifier | Playwright screenshot + OpenRouter vision + LLM verifier |
| **Fase 8** | ✅ Forensics Extraction + Chain of Custody + Operator Clustering + Gov API | E2E intelligence pipeline |

## Catatan Penting
- **TIDAK ADA** DDoS, hacking, atau aktivitas ilegal lainnya
- **False positive prevention adalah PRIORITAS #1**
- Semua bukti di-hash SHA256
- URL list di `data/urls/` — update tiap minggu
- Jangan commit API key ke repo
- Evidence archive: framing "dokumentasi forensik kepentingan publik"
- Stage 8 (Forensics) adalah **0% weight** — tidak mempengaruhi confidence score
- Stage 8 hanya jalan untuk domain status GAMBLING (≥50%), bukan NOT_GAMBLING
- Operator clustering jalan async setelah scan selesai, tidak blocking pipeline
# Government API removed — no government dependencies

## Takedown Engine — Multi-Vector
| Channel | Metode | Status |
|---------|--------|--------|
| Registrar Abuse | RDAP → abuse email | ✅ |
| Hosting Provider | IP → RDAP → abuse email | ✅ |
| Cloudflare Abuse | API form | ✅ |
| Google Safe Browsing | API | ✅ |
| Kominfo (aduankonten.id) | Form / email | ⏳ minor |
| Trustpositif | Email | ⏳ minor |
| BSSN | Email + PGP | ⏳ minor |

## Reporting Channels (BEBEK Sendiri)
| Channel | Format | Fungsi |
|---------|--------|--------|
| Webhook Push | POST → subscriber URL | Notifikasi real-time |
| RSS Feed | XML | Jurnalis & peneliti |
| Public Dashboard | Web | Transparansi + shame board |
