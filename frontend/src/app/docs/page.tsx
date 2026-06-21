import { BookOpen, Terminal, Database, Search, Brain, Camera, Shield, Fingerprint, Cpu } from 'lucide-react'

const stages = [
  { stage: 0, name: 'Normalisasi', icon: <Database className="w-4 h-4" />, desc: 'Canonical dedup, www/non-www, trailing slash' },
  { stage: 1, name: 'Quick Filter', icon: <Search className="w-4 h-4" />, desc: 'Regex keyword + URL pattern + TLD blacklist' },
  { stage: 2, name: 'Cloaking Detection', icon: <Shield className="w-4 h-4" />, desc: 'UA normal vs Googlebot, IP Indo vs luar' },
  { stage: 3, name: 'Content Analysis', icon: <BookOpen className="w-4 h-4" />, desc: 'DOM parsing, keyword density, rule fallback' },
  { stage: 4, name: 'Link Graph', icon: <Fingerprint className="w-4 h-4" />, desc: 'Affiliate ID pattern, referral chain' },
  { stage: 5, name: 'ML Classifier', icon: <Brain className="w-4 h-4" />, desc: 'TF-IDF + Logistic Regression (local, zero API)' },
  { stage: 6, name: 'Visual Analysis', icon: <Camera className="w-4 h-4" />, desc: 'Playwright screenshot + local visual ML' },
  { stage: 7, name: 'AI Verifier', icon: <Cpu className="w-4 h-4" />, desc: 'Final rule-based verification' },
  { stage: 8, name: 'Forensics', icon: <Fingerprint className="w-4 h-4" />, desc: 'Ekstraksi: bank, WA, Telegram, email, e-wallet (0% weight)' },
]

const cliCommands = [
  { cmd: 'python -m engine scan --url <url>', desc: 'Scan 1 URL secara manual' },
  { cmd: 'python -m engine scan --file urls.txt', desc: 'Scan banyak URL dari file' },
  { cmd: 'python -m engine run', desc: 'Jalankan autonomous loop (discover → scan → learn → repeat)' },
  { cmd: 'python -m engine force retrain', desc: 'Paksa retrain ML + visual classifier' },
  { cmd: 'python -m engine force rescan --id N', desc: 'Rescan domain by ID' },
  { cmd: 'python -m engine serve', desc: 'Start FastAPI server + dashboard ini' },
  { cmd: 'python -m engine ml train', desc: 'Train ML classifier manual' },
  { cmd: 'python -m engine data collect', desc: 'Kumpulin screenshot + training data' },
  { cmd: 'python -m engine forensics extract --domain-id N', desc: 'Ekstrak bukti forensik' },
  { cmd: 'python -m engine db init --sqlite', desc: 'Init database SQLite (local dev)' },
]

export default function DocsPage() {
  return (
    <div className="space-y-8 max-w-4xl">
      <div>
        <h1 className="text-2xl font-extrabold gradient-text">📖 Dokumentasi BEBEK</h1>
        <p className="text-dark-400 text-sm mt-2">Basmi Ekosistem Bandar Elektronik Kriminal</p>
      </div>

      {/* Overview */}
      <Section title="Apa itu BEBEK?">
        <p className="text-dark-300 leading-relaxed">
          BEBEK adalah sistem OSINT + Automated Reporting untuk mendeteksi dan mendokumentasikan website judi online di Indonesia.
          Sistem berjalan secara <strong className="text-dark-100">autonomous 24/7</strong>: mencari domain baru, memindai, mengekstrak bukti forensik, dan terus belajar dari data yang dikumpulkan.
        </p>
      </Section>

      {/* Architecture */}
      <Section title="Arsitektur">
        <p className="text-dark-400 text-sm mb-4">Validation Engine — 8 Stages + Forensics:</p>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {stages.map((s) => (
            <div key={s.stage} className="bg-dark-900/50 rounded-lg p-3.5 border border-dark-700 flex items-start gap-3">
              <div className="flex-shrink-0 w-8 h-8 rounded-lg bg-dark-800 flex items-center justify-center text-bebek-cyan">
                {s.icon}
              </div>
              <div>
                <div className="text-sm font-semibold text-dark-100">
                  Stage {s.stage} — {s.name}
                </div>
                <div className="text-xs text-dark-400 mt-0.5">{s.desc}</div>
              </div>
            </div>
          ))}
        </div>
        <p className="text-xs text-dark-500 mt-3 italic">Stage 8 adalah 0% weight — murni ekstraksi bukti, tidak mempengaruhi confidence score.</p>
      </Section>

      {/* Confidence */}
      <Section title="Confidence → Action">
        <div className="space-y-3">
          <div className="flex items-center gap-3 bg-dark-900/50 rounded-lg p-3.5 border border-dark-700">
            <span className="tag-green">≥ 50%</span>
            <span className="text-sm text-dark-300">GAMBLING — disimpan, diekstrak forensiknya, masuk training data</span>
          </div>
          <div className="flex items-center gap-3 bg-dark-900/50 rounded-lg p-3.5 border border-dark-700">
            <span className="tag-gray">&lt; 50%</span>
            <span className="text-sm text-dark-300">NOT_GAMBLING — tidak ada action lanjutan</span>
          </div>
        </div>
      </Section>

      {/* Discovery */}
      <Section title="Discovery Sources">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {[
            { name: 'crt.sh', desc: 'Domain terkait dari sertifikat SSL/TLS' },
            { name: 'Keyword Gen', desc: 'Variasi kata kunci judi × prefix/suffix × TLD' },
            { name: 'SearXNG', desc: 'Self-hosted search engine — 18 keyword judi Indonesia' },
            { name: 'DNS Neighbor', desc: 'Domain satu IP (via DoH resolution)' },
          ].map((s) => (
            <div key={s.name} className="bg-dark-900/50 rounded-lg p-3.5 border border-dark-700">
              <div className="text-sm font-semibold text-dark-100">{s.name}</div>
              <div className="text-xs text-dark-400 mt-0.5">{s.desc}</div>
            </div>
          ))}
        </div>
      </Section>

      {/* CLI */}
      <Section title="CLI Commands">
        <div className="space-y-2">
          {cliCommands.map((c) => (
            <div key={c.cmd} className="flex items-start gap-3 bg-dark-900/50 rounded-lg p-3 border border-dark-700">
              <Terminal className="w-4 h-4 text-bebek-cyan flex-shrink-0 mt-0.5" />
              <div>
                <code className="text-sm font-mono text-bebek-cyan">{c.cmd}</code>
                <p className="text-xs text-dark-400 mt-0.5">{c.desc}</p>
              </div>
            </div>
          ))}
        </div>
      </Section>

      {/* API */}
      <Section title="API Endpoints">
        <div className="space-y-2">
          {[
            { method: 'GET', path: '/api/v1/stats', desc: 'Statistik agregat' },
            { method: 'GET', path: '/api/v1/domains', desc: 'Daftar domain (pagination, filter, search)' },
            { method: 'GET', path: '/api/v1/domains/{id}', desc: 'Detail domain + stages + bukti + forensik' },
            { method: 'GET', path: '/health', desc: 'Health check' },
          ].map((e) => (
            <div key={e.path} className="flex items-center gap-3 bg-dark-900/50 rounded-lg p-3 border border-dark-700 font-mono text-sm">
              <span className="tag text-bebek-green border-green-500/20 bg-green-500/10">{e.method}</span>
              <span className="text-bebek-cyan">{e.path}</span>
              <span className="text-dark-400 text-xs ml-auto hidden sm:inline">{e.desc}</span>
            </div>
          ))}
        </div>
      </Section>

      {/* Auto-Learning */}
      <Section title="Auto-Learning">
        <p className="text-dark-300 leading-relaxed text-sm">
          BEBEK terus belajar dari hasil scanning secara otomatis:
        </p>
        <ul className="mt-3 space-y-2 text-sm text-dark-400">
          {[
            'Setiap domain GAMBLING disimpan ke CSV training data',
            'Screenshot diklasifikasikan dan disimpan ke folder training',
            'Setelah 10 sampel baru → auto-retrain ML + Visual classifier',
            'Model disimpan di data/models/',
          ].map((item, i) => (
            <li key={i} className="flex items-start gap-2">
              <span className="text-bebek-green mt-0.5">▸</span>
              {item}
            </li>
          ))}
        </ul>
      </Section>
    </div>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="card p-5 sm:p-6">
      <h2 className="text-base font-semibold text-bebek-cyan mb-4">{title}</h2>
      {children}
    </div>
  )
}
