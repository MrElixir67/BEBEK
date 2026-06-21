'use client'

import { useEffect, useState } from 'react'
import { useParams } from 'next/navigation'
import { getDomain, type DomainDetail, type StageData, type ForensicEvidenceItem, type EvidenceItem } from '@/lib/api'
import { ArrowLeft, ExternalLink, Shield, Image as ImageIcon, Banknote, Phone, Mail, MessageCircle, Send } from 'lucide-react'

export default function DetailPage() {
  const { id } = useParams<{ id: string }>()
  const [data, setData] = useState<DomainDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    getDomain(Number(id))
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false))
  }, [id])

  if (loading) return <LoadingSkeleton />
  if (error) return <ErrorState message={error} />
  if (!data) return <ErrorState message="Domain tidak ditemukan" />

  const pct = Math.round(data.confidence_score * 100)
  const isGambling = data.status === 'gambling'

  return (
    <div className="space-y-6">
      {/* Back */}
      <a href="/" className="inline-flex items-center gap-1.5 text-sm text-dark-400 hover:text-dark-200 transition-colors">
        <ArrowLeft className="w-4 h-4" /> Kembali
      </a>

      {/* Header */}
      <div className="card p-5 sm:p-6">
        <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
          <div className="space-y-2 min-w-0">
            <div className="flex items-center gap-3">
              <span className={`inline-flex items-center gap-1.5 tag ${isGambling ? 'tag-green' : data.status === 'pending' ? 'tag-yellow' : 'tag-gray'}`}>
                <Shield className="w-3 h-3" />
                {isGambling ? 'JUDOL' : data.status === 'not_gambling' ? 'BUKAN' : 'Pending'}
              </span>
              <span className="text-xs text-dark-400 font-mono">#{data.id}</span>
            </div>
            <h1 className="text-lg sm:text-xl font-bold text-dark-100 break-all font-mono">{data.url}</h1>
            <div className="flex flex-wrap gap-4 text-xs text-dark-400">
              <span>Priority: <strong className="text-dark-200 capitalize">{data.priority}</strong></span>
              <span>Scanned: <strong className="text-dark-200">{data.processed_at ? new Date(data.processed_at).toLocaleString('id-ID') : '–'}</strong></span>
              {data.last_active && <span>Last active: <strong className="text-dark-200">{new Date(data.last_active).toLocaleDateString('id-ID')}</strong></span>}
            </div>
          </div>
          {/* Confidence ring */}
          <div className="flex-shrink-0 flex items-center gap-3">
            <div className="relative w-16 h-16">
              <svg className="w-16 h-16 -rotate-90" viewBox="0 0 64 64">
                <circle cx="32" cy="32" r="28" fill="none" stroke="#1e293b" strokeWidth="6" />
                <circle
                  cx="32" cy="32" r="28" fill="none"
                  stroke={isGambling ? '#22c55e' : '#64748b'} strokeWidth="6"
                  strokeLinecap="round"
                  strokeDasharray={`${pct * 1.76} 176`}
                />
              </svg>
              <span className="absolute inset-0 flex items-center justify-center font-bold text-sm">{pct}%</span>
            </div>
          </div>
        </div>
      </div>

      {/* Explanation */}
      {data.explanation && (data.explanation as Record<string, string>).summary && (
        <div className="card p-5">
          <h2 className="text-sm font-semibold text-bebek-cyan mb-3">📋 Ringkasan</h2>
          <p className="text-sm text-dark-300 leading-relaxed">{(data.explanation as Record<string, string>).summary}</p>
        </div>
      )}

      {/* Stages */}
      <div className="card p-5">
        <h2 className="text-sm font-semibold text-bebek-cyan mb-4">🎯 Stages</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
          {data.stages.map((s) => (
            <StageCard key={s.stage} stage={s} />
          ))}
        </div>
      </div>

      {/* Screenshots */}
      {data.evidences.length > 0 && (
        <div className="card p-5">
          <h2 className="text-sm font-semibold text-bebek-cyan mb-4">📸 Bukti</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {data.evidences.map((e) => (
              <EvidenceCard key={e.id} evidence={e} />
            ))}
          </div>
        </div>
      )}

      {/* Forensic Evidence */}
      {data.forensic_evidences.length > 0 && (
        <div className="card p-5">
          <h2 className="text-sm font-semibold text-bebek-cyan mb-4">🔍 Forensik</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {data.forensic_evidences.map((f) => (
              <ForensicCard key={f.id} item={f} />
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function StageCard({ stage }: { stage: StageData }) {
  const scorePct = Math.round((stage.score || 0) * 100)
  const isPass = stage.result === 'PASS'
  const isSkip = stage.result === 'SKIP'

  return (
    <div className={`bg-dark-900/50 rounded-lg p-4 border ${isPass ? 'border-green-500/20' : isSkip ? 'border-dark-700' : 'border-red-500/20'}`}>
      <div className="flex items-center justify-between mb-2">
        <span className="text-xs text-dark-400 font-mono">Stage {stage.stage}</span>
        <span className={`text-[10px] font-semibold uppercase ${isPass ? 'text-bebek-green' : isSkip ? 'text-dark-500' : 'text-bebek-red'}`}>
          {stage.result}
        </span>
      </div>
      <div className="text-sm font-semibold text-dark-100 mb-2">{stage.name}</div>
      <div className={`text-lg font-bold ${isPass ? 'text-bebek-green' : isSkip ? 'text-dark-500' : 'text-bebek-red'}`}>
        {scorePct}%
      </div>
      {stage.details && (
        <div className="mt-2 text-[11px] text-dark-400 line-clamp-3 leading-relaxed">
          {stage.details}
        </div>
      )}
    </div>
  )
}

function EvidenceCard({ evidence }: { evidence: EvidenceItem }) {
  const isImage = ['screenshot', 'image', 'jpg', 'jpeg', 'png'].some(
    (t) => evidence.type.includes(t) || evidence.path.includes(t)
  )

  if (isImage) {
    const imgPath = `${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'}/static/${evidence.path.replace(/\\/g, '/')}`
    return (
      <div className="bg-dark-900/50 rounded-lg border border-dark-700 overflow-hidden">
        <a href={imgPath} target="_blank" rel="noopener noreferrer" className="block">
          <img src={imgPath} alt="screenshot" className="w-full h-48 object-cover hover:opacity-80 transition-opacity" loading="lazy" />
        </a>
        <div className="p-3">
          <div className="flex items-center gap-1 text-[11px] text-dark-500 font-mono truncate">
            <ImageIcon className="w-3 h-3 flex-shrink-0" />
            {evidence.type}
          </div>
          <div className="text-[10px] text-dark-600 font-mono mt-1 truncate">{evidence.sha256.substring(0, 20)}…</div>
        </div>
      </div>
    )
  }

  return (
    <div className="bg-dark-900/50 rounded-lg p-3 border border-dark-700">
      <div className="text-xs text-dark-400 mb-1">{evidence.type}</div>
      <div className="text-xs font-mono text-dark-300 truncate">{evidence.path}</div>
    </div>
  )
}

function ForensicCard({ item }: { item: ForensicEvidenceItem }) {
  const iconMap: Record<string, React.ReactNode> = {
    bank_account: <Banknote className="w-3.5 h-3.5 text-bebek-green" />,
    whatsapp: <Phone className="w-3.5 h-3.5 text-bebek-green" />,
    telegram: <Send className="w-3.5 h-3.5 text-bebek-cyan" />,
    email: <Mail className="w-3.5 h-3.5 text-bebek-yellow" />,
    ewallet: <MessageCircle className="w-3.5 h-3.5 text-purple-400" />,
  }
  const icon = iconMap[item.evidence_type] || <ExternalLink className="w-3.5 h-3.5 text-dark-400" />

  return (
    <div className="bg-dark-900/50 rounded-lg p-3 border border-dark-700 flex items-start gap-3">
      <div className="flex-shrink-0 mt-0.5">{icon}</div>
      <div className="min-w-0 flex-1">
        <div className="text-xs text-dark-400 font-medium uppercase tracking-wider">{item.label || item.evidence_type}</div>
        <div className="text-sm font-mono text-dark-100 font-medium mt-0.5 break-all">{item.value}</div>
        <div className="flex items-center gap-2 mt-1">
          <span className="text-[10px] text-dark-500">conf: {Math.round(item.confidence * 100)}%</span>
          <span className="text-[10px] text-dark-600">•</span>
          <span className="text-[10px] text-dark-500">{item.source}</span>
        </div>
      </div>
    </div>
  )
}

function LoadingSkeleton() {
  return (
    <div className="space-y-6 animate-pulse">
      <div className="h-4 w-20 bg-dark-700 rounded" />
      <div className="card p-6 space-y-4">
        <div className="h-4 w-16 bg-dark-700 rounded" />
        <div className="h-6 w-96 bg-dark-700 rounded" />
        <div className="h-3 w-64 bg-dark-700 rounded" />
      </div>
      <div className="card p-6 space-y-4">
        <div className="h-4 w-24 bg-dark-700 rounded" />
        <div className="grid grid-cols-4 gap-3">
          {[1, 2, 3, 4].map((i) => <div key={i} className="h-24 bg-dark-700 rounded-lg" />)}
        </div>
      </div>
    </div>
  )
}

function ErrorState({ message }: { message: string }) {
  return (
    <div className="flex flex-col items-center justify-center py-24 gap-4">
      <span className="text-4xl">😢</span>
      <p className="text-dark-400 text-sm">{message}</p>
      <a href="/" className="btn-primary">Kembali</a>
    </div>
  )
}
