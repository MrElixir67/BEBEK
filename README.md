<p align="center">
  <img src="assets/bebekcoy.png" alt="BEBEK Logo" width="200">
</p>

<h1 align="center">BEBEK</h1>

<h3 align="center">Basmi Ekosistem Bandar Elektronik Kriminal</h3>

<p align="center">
  OSINT + Automated Reporting untuk memberantas website judi online di Indonesia.
</p>

---

<h2 align="center">Cara Kerja</h2>

<p align="center">
  BEBEK memindai URL melalui <strong>8-stage validation engine</strong>:
</p>

| Stage | Analisis | Metode |
|-------|----------|--------|
| 0 | Normalisasi | Canonical dedup, www/non-www |
| 1 | Quick Filter | Regex keyword + TLD blacklist |
| 2 | Cloaking Detection | UA normal vs Googlebot, IP Indo vs luar |
| 3 | Content Analysis | DOM parsing + 50+ keywords |
| 4 | Link Graph | Affiliate pattern + referral chain |
| 5 | ML Classifier | TF-IDF + Logistic Regression (offline) |
| 6 | Visual Analysis | Playwright screenshot + OpenRouter vision |
| 7 | AI Verifier | OpenRouter LLM verify/reject final verdict |
| 8 | Forensics Extraction | Bank account, WA, Telegram, email, e-wallet |

<p align="center">
  Hasil akhir: <strong>JUDOL</strong> (>= 50% confidence) atau <strong>BUKAN</strong> (&lt; 50%).
</p>

---

<h2 align="center">Quick Start</h2>

```bash
# 1. Clone & masuk
git clone https://github.com/MrElixir1945/BEBEK.git
cd BEBEK

# 2. Setup Python
python -m venv venv
venv\Scripts\activate     # Windows
source venv/bin/activate  # Linux/Mac
pip install -r requirements.txt

# 3. Setup Playwright (opsional ΓÇö untuk Stage 6 screenshot)
pip install playwright
playwright install chromium

# 4. Setup .env
copy .env.example .env

# 5. Init DB & jalanin server
python -m engine db init --sqlite
python -m engine serve
```

<p align="center">
  Buka <code>http://localhost:8000</code> untuk dashboard.
</p>

---

<h2 align="center">CLI Usage</h2>

```bash
# Scan satu URL
python -m engine scan --url https://curigain.xyz

# Scan dari file
python -m engine scan --file urls.txt

# Scan + save ke database
python -m engine scan --url https://curigain.xyz --save

# Scan + publish ke SEO pages
python -m engine scan --url https://curigain.xyz --publish

# Scan cepat (skip network stages)
python -m engine scan --url https://curigain.xyz --quick

# Generate blocklist
python -m engine blocklist --format pihole
python -m engine blocklist --format hosts --output blocklist.txt

# Generate gov intel report
python -m engine gov report --domain-id 1

# Forensics extraction
python -m engine forensics extract --domain-id 1
python -m engine forensics bundle --domain-id 1
```

---

<h2 align="center">API Endpoints</h2>

| Method | Path | Fungsi |
|--------|------|--------|
| GET | `/api/v1/stats` | Statistik dashboard |
| GET | `/api/v1/status?limit=20` | Domain terbaru |
| GET | `/api/v1/status/{token}` | Tracking scan progress |
| POST | `/api/v1/submit` | Submit URL baru |
| GET | `/api/v1/check?url=...` | Cek status domain |
| GET | `/api/v1/shame` | Still Active board |
| GET | `/api/v1/blocklist/{format}` | Download blocklist |
| GET | `/api/v1/domain/{id}/evidence` | Evidence archive |
| GET | `/api/v1/stream` | SSE real-time events |

---

<h2 align="center">Testing</h2>

```bash
pytest
ruff check .
```

---

<h2 align="center">Tech Stack</h2>

- **Backend**: Python + FastAPI + SQLAlchemy + Playwright + OpenRouter AI
- **Database**: PostgreSQL (prod) / SQLite (dev)
- **ML**: scikit-learn (TF-IDF + Logistic Regression) ΓÇö fully offline
- **Deploy**: Docker + nginx

---

<h2 align="center">Lisensi</h2>

<p align="center">
  GNU General Public License v3.0
</p>

