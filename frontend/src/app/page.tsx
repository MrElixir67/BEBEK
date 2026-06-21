'use client'

import { useEffect, useState, useCallback } from 'react'
import { getStats, getDomains, type Stats, type DomainsResponse, type DomainItem } from '@/lib/api'
import { RefreshCw, Search, ChevronLeft, ChevronRight, ExternalLink } from 'lucide-react'

export default function Dashboard() {
  const [stats, setStats] = useState<Stats | null>(null)
  const [data, setData] = useState<DomainsResponse | null>(null)
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [filterStatus, setFilterStatus] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const [s, d] = await Promise.all([
        getStats(),
        getDomains({ page, per_page: 50, status: filterStatus, search }),
      ])
      setStats(s)
      setData(d)
      setError('')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }, [page, filterStatus, search])

  useEffect(() => { load() }, [load])

  // Auto-refresh every 5s
  useEffect(() => {
    const id = setInterval(load, 5000)
    return () => clearInterval(id)
  }, [load])

  const totalPages = data ? Math.ceil(data.total / data.per_page) : 1

  return (
    <div className="space-y-6">
      {/* Stats */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4">
        {[
          { label: 'Total', value: stats?.total ?? '–', color: 'from-bebek-cyan to-blue-500', icon: '📊' },
          { label: 'JUDOL', value: stats?.gambling ?? '–', color: 'from-bebek-green to-emerald-500', icon: '🎯' },
          { label: 'BUKAN', value: stats?.not_gambling ?? '–', color: 'from-dark-500 to-dark-400', icon: '✅' },
          { label: 'Pending', value: stats?.pending ?? '–', color: 'from-bebek-yellow to-amber-500', icon: '⏳' },
        ].map((s) => (
          <div key={s.label} className="card p-4 sm:p-5">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs text-dark-400 font-medium uppercase tracking-wider">{s.label}</span>
              <span className="text-lg">{s.icon}</span>
            </div>
            <div className={`text-2xl sm:text-3xl font-extrabold bg-gradient-to-br ${s.color} bg-clip-text text-transparent`}>
              {s.value}
            </div>
          </div>
        ))}
      </div>

      {/* Filters */}
      <div className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-dark-500" />
          <input
            className="input pl-10 w-full"
            placeholder="Cari URL..."
            value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1) }}
          />
        </div>
        <select
          className="select w-full sm:w-40"
          value={filterStatus}
          onChange={(e) => { setFilterStatus(e.target.value); setPage(1) }}
        >
          <option value="">Semua</option>
          <option value="gambling">JUDOL</option>
          <option value="not_gambling">BUKAN</option>
          <option value="pending">Pending</option>
        </select>
        <button className="btn-ghost px-3" onClick={load} title="Refresh">
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>

      {/* Table */}
      <div className="card overflow-hidden">
        {loading && !data ? (
          <div className="p-12 text-center text-dark-400">Memuat...</div>
        ) : error ? (
          <div className="p-12 text-center text-bebek-red">{error}</div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-dark-700 text-dark-400 text-xs uppercase tracking-wider">
                    <th className="text-left p-3 sm:p-4 font-medium">URL</th>
                    <th className="text-left p-3 sm:p-4 font-medium w-24">Status</th>
                    <th className="text-left p-3 sm:p-4 font-medium w-32">Confidence</th>
                    <th className="hidden md:table-cell text-left p-4 font-medium w-20">Priority</th>
                    <th className="hidden lg:table-cell text-left p-4 font-medium w-32">Scanned</th>
                    <th className="text-right p-3 sm:p-4 font-medium w-16">Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {data?.results.map((d) => (
                    <DomainRow key={d.id} domain={d} />
                  ))}
                  {data?.results.length === 0 && (
                    <tr><td colSpan={6} className="p-12 text-center text-dark-500">Belum ada data</td></tr>
                  )}
                </tbody>
              </table>
            </div>
            {/* Pagination */}
            <div className="flex items-center justify-between p-3 sm:p-4 border-t border-dark-700">
              <span className="text-xs text-dark-500">
                {data?.total ?? 0} total
              </span>
              <div className="flex items-center gap-1">
                <button className="btn-ghost p-1.5" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                  <ChevronLeft className="w-4 h-4" />
                </button>
                {Array.from({ length: Math.min(totalPages, 7) }, (_, i) => {
                  let p: number
                  if (totalPages <= 7) {
                    p = i + 1
                  } else if (page <= 4) {
                    p = i + 1
                  } else if (page >= totalPages - 3) {
                    p = totalPages - 6 + i
                  } else {
                    p = page - 3 + i
                  }
                  return (
                    <button
                      key={p}
                      className={`btn-ghost p-1.5 min-w-[32px] text-center text-sm ${p === page ? 'bg-bebek-cyan/10 text-bebek-cyan font-semibold' : ''}`}
                      onClick={() => setPage(p)}
                    >
                      {p}
                    </button>
                  )
                })}
                <button className="btn-ghost p-1.5" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

function DomainRow({ domain }: { domain: DomainItem }) {
  const pct = Math.round(domain.confidence_score * 100)
  const isGambling = domain.status === 'gambling'

  return (
    <tr className="border-b border-dark-800 hover:bg-dark-800/50 transition-colors">
      <td className="p-3 sm:p-4">
        <div className="flex items-center gap-2 max-w-md truncate">
          <span className={`w-2 h-2 rounded-full flex-shrink-0 ${isGambling ? 'bg-bebek-green' : domain.status === 'pending' ? 'bg-bebek-yellow' : 'bg-dark-500'}`} />
          <span className="font-mono text-xs sm:text-sm truncate">{domain.url}</span>
        </div>
      </td>
      <td className="p-3 sm:p-4">
        {isGambling ? (
          <span className="tag-green">JUDOL</span>
        ) : domain.status === 'not_gambling' ? (
          <span className="tag-gray">BUKAN</span>
        ) : (
          <span className="tag-yellow">Pending</span>
        )}
      </td>
      <td className="p-3 sm:p-4">
        <div className="flex items-center gap-2">
          <div className="flex-1 h-1.5 bg-dark-700 rounded-full overflow-hidden max-w-[80px]">
            <div
              className={`h-full rounded-full transition-all ${isGambling ? 'bg-bebek-green' : 'bg-dark-500'}`}
              style={{ width: `${pct}%` }}
            />
          </div>
          <span className={`font-mono text-xs font-bold ${isGambling ? 'text-bebek-green' : 'text-dark-400'}`}>
            {pct}%
          </span>
        </div>
      </td>
      <td className="hidden md:table-cell p-4">
        <span className="text-xs text-dark-400 capitalize">{domain.priority}</span>
      </td>
      <td className="hidden lg:table-cell p-4">
        <span className="text-xs text-dark-400">
          {domain.processed_at ? new Date(domain.processed_at).toLocaleDateString('id-ID', { day: 'numeric', month: 'short' }) : '–'}
        </span>
      </td>
      <td className="p-3 sm:p-4 text-right">
        <a
          href={`/domain/${domain.id}`}
          className="inline-flex items-center gap-1 text-xs text-bebek-cyan hover:text-cyan-300 transition-colors font-medium"
        >
          Detail <ExternalLink className="w-3 h-3" />
        </a>
      </td>
    </tr>
  )
}
