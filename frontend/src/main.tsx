import '@fontsource-variable/archivo/wdth.css'
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { StrictMode, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './api'
import { DashboardPage } from './pages/DashboardPage'
import { DetailPage } from './pages/DetailPage'
import { ReferencePage } from './pages/ReferencePage'
import { RunPage } from './pages/RunPage'
import './styles.css'
import { Empty } from './ui'

const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 5_000, retry: 1, refetchOnWindowFocus: true } } })

function ReaderBadge() {
  const health = useQuery({ queryKey: ['health'], queryFn: api.health, refetchInterval: 20_000 })
  if (health.isError) return <span className="chip" data-tone="reject">Server not reachable</span>
  const x = health.data?.extraction
  if (!x) return null
  if (x.model_in_use) return <span className="small muted" title={`${x.provider}: ${x.model_id}`}>Invoices are read by <b className="text-ink">{x.model_id}</b>, checked by fixed rules</span>
  const why = x.model_paused ? 'the AI model is paused after two failures' : x.api_key_present ? 'the AI model is switched off' : 'no AI model key is set'
  return <span className="small muted">Invoices are read by <b className="text-ink">the local reader</b> ({why})</span>
}

function Shell() {
  const { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  return (
    <>
      <header className="topbar">
        <div className="max-w-[86rem] mx-auto px-4 sm:px-6 flex items-center gap-x-6 flex-wrap">
          <Link to="/" className="brand">AP Invoice Desk</Link>
          <nav className="nav flex overflow-x-auto max-w-full" aria-label="Main">
            <NavLink to="/" end>Process an invoice</NavLink>
            <NavLink to="/invoices">All invoices</NavLink>
            <NavLink to="/reference">POs, vendors and rules</NavLink>
          </nav>
          <div className="ml-auto hidden lg:block"><ReaderBadge /></div>
        </div>
      </header>
      <main className="page">
        <Routes>
          <Route path="/" element={<RunPage />} />
          <Route path="/invoices" element={<DashboardPage />} />
          <Route path="/invoices/:id" element={<DetailPage />} />
          <Route path="/reference" element={<ReferencePage />} />
          <Route path="*" element={<div className="sheet"><Empty>There is no page here. <Link to="/">Go to the desk.</Link></Empty></div>} />
        </Routes>
      </main>
    </>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter><Shell /></BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
