import type { Metadata } from 'next'
import './globals.css'

export const metadata: Metadata = {
  title: 'BEBEK — Dashboard',
  description: 'Basmi Ekosistem Bandar Elektronik Kriminal',
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="id" className="dark">
      <body className="min-h-screen">
        <nav className="sticky top-0 z-50 bg-dark-900/80 backdrop-blur-xl border-b border-dark-700">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 h-14 flex items-center justify-between">
            <div className="flex items-center gap-8">
              <a href="/" className="text-lg font-extrabold gradient-text tracking-tight">
                🦆 BEBEK
              </a>
              <div className="hidden sm:flex items-center gap-6">
                <a href="/" className="nav-link">Dashboard</a>
                <a href="/docs" className="nav-link">Dokumentasi</a>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <span className="hidden sm:inline-flex items-center gap-1.5 text-xs text-dark-500">
                <span className="w-1.5 h-1.5 rounded-full bg-bebek-green animate-pulse" />
                Live
              </span>
            </div>
          </div>
        </nav>
        <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6">
          {children}
        </main>
      </body>
    </html>
  )
}
