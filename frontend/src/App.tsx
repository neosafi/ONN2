import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity, AlertCircle, ArrowDownToLine, ArrowRight, BadgeCheck, BarChart3, BriefcaseBusiness,
  Check, CheckCircle2, ChevronDown, CircleHelp, Clock3, Command, Compass, Database, Download,
  ExternalLink, FileJson2, FileSpreadsheet, FileText, Fingerprint, Globe2, Hash, LayoutDashboard,
  LockKeyhole, Menu, Network, Plus, Radar, RefreshCw, Search, Settings2, Shield, ShieldAlert,
  Sparkles, Trash2, X,
} from 'lucide-react'

type Page = 'overview' | 'smart-search' | 'accounts' | 'hashtags' | 'posts' | 'investigations' | 'investigation-detail' | 'relationships' | 'analytics' | 'exports' | 'providers' | 'settings'
type ProviderStatus = { name: string; status: string; capabilities: string[]; message?: string | null; checked_at?: string }
type Investigation = { id: string; name: string; description?: string | null; status: string; created_at: string; updated_at: string }
type SearchResult = { id: string; platform: string; result_type: string; username?: string | null; title?: string | null; content?: string | null; canonical_url?: string | null; published_at?: string | null; collected_at: string; match_type: string; relevance_score: number; evidence_explanation: string; provider: string; source_status: string }
type SearchOutcome = { job: { id: string; status: string; result_count: number; provider_statuses: ProviderStatus[]; error_summary?: string | null }; plan: { inferred_type: string; normalized_query: string; variations: string[]; platform_queries: Record<string, string[]>; providers: string[]; limitations: string[] }; results: SearchResult[] }
type AssistantPlan = { request: { query: string; search_type: string; platforms: string[]; limit?: number }; plan: SearchOutcome['plan']; limitations: string[]; requires_approval: boolean }
type ApiErrorShape = { detail?: string; error?: string }
type OverviewData = { counts: { investigations: number; results: number; search_jobs: number; active_searches: number; configured_providers: number }; results_by_platform: { platform: string; count: number }[]; match_distribution: { match_type: string; count: number }[]; recent_investigations: Investigation[]; search_timeline: { id: string; query: string; status: string; started_at: string; result_count: number }[]; providers: ProviderStatus[] }
type InvestigationDetails = { investigation: Investigation; searches: { id: string; query: string; search_type: string; status: string; started_at: string; result_count: number; error_summary?: string | null }[]; results: SearchResult[]; evidence: { id: string; result_id: string; evidence_type: string; source_url?: string | null; captured_at: string; notes?: string | null }[]; audit_history: { id: string; action: string; created_at: string; metadata: Record<string, unknown> }[] }

const nav: { group: string; items: { id: Page; label: string; icon: typeof Search }[] }[] = [
  { group: 'Workspace', items: [{ id: 'overview', label: 'Overview', icon: LayoutDashboard }, { id: 'smart-search', label: 'Smart Search', icon: Search }] },
  { group: 'Find', items: [{ id: 'accounts', label: 'Account Finder', icon: Fingerprint }, { id: 'hashtags', label: 'Hashtag Finder', icon: Hash }, { id: 'posts', label: 'Post Finder', icon: Activity }] },
  { group: 'Research', items: [{ id: 'investigations', label: 'Investigations', icon: BriefcaseBusiness }, { id: 'investigation-detail', label: 'Case details', icon: FileText }, { id: 'relationships', label: 'Relationships', icon: Network }, { id: 'analytics', label: 'Analytics', icon: BarChart3 }] },
  { group: 'System', items: [{ id: 'exports', label: 'Export center', icon: ArrowDownToLine }, { id: 'providers', label: 'Providers', icon: Globe2 }, { id: 'settings', label: 'Settings', icon: Settings2 }] },
]
const platformOptions = ['facebook', 'instagram', 'tiktok', 'x', 'web']
const labels: Record<Page, string> = { overview: 'Overview', 'smart-search': 'Smart Search', accounts: 'Account Finder', hashtags: 'Hashtag Finder', posts: 'Post Finder', investigations: 'Investigations', 'investigation-detail': 'Investigation Details', relationships: 'Relationship Explorer', analytics: 'Analytics', exports: 'Export Center', providers: 'Provider Management', settings: 'Settings' }

function App() {
  const [page, setPage] = useState<Page>('overview')
  const [token, setToken] = useState(() => sessionStorage.getItem('cf-api-token') ?? '')
  const [apiBase, setApiBase] = useState(() => sessionStorage.getItem('cf-api-base') ?? 'http://127.0.0.1:8765')
  const [providers, setProviders] = useState<ProviderStatus[]>([])
  const [investigations, setInvestigations] = useState<Investigation[]>([])
  const [overview, setOverview] = useState<OverviewData | null>(null)
  const [analytics, setAnalytics] = useState<Pick<OverviewData, 'results_by_platform' | 'match_distribution' | 'search_timeline'> | null>(null)
  const [caseDetails, setCaseDetails] = useState<InvestigationDetails | null>(null)
  const [selectedCase, setSelectedCase] = useState('')
  const [outcome, setOutcome] = useState<SearchOutcome | null>(null)
  const [assistantPlan, setAssistantPlan] = useState<AssistantPlan | null>(null)
  const [query, setQuery] = useState('')
  const [searchType, setSearchType] = useState('auto')
  const [exactMatch, setExactMatch] = useState(false)
  const [language, setLanguage] = useState('')
  const [dateAfter, setDateAfter] = useState('')
  const [platforms, setPlatforms] = useState<string[]>(['all'])
  const [limit, setLimit] = useState('25')
  const [demo, setDemo] = useState(false)
  const [instruction, setInstruction] = useState('Find public posts mentioning football predictions across all available platforms during the past seven days.')
  const [newCaseName, setNewCaseName] = useState('')
  const [newCaseDescription, setNewCaseDescription] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [showToken, setShowToken] = useState(false)
  const [resultPlatform, setResultPlatform] = useState('all')
  const [resultType, setResultType] = useState('all')
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const searchAbortController = useRef<AbortController | null>(null)

  const configured = token.trim().length > 0
  const activeProviderCount = providers.filter(p => p.status === 'READY' && p.name !== 'demo_synthetic').length
  const filteredResults = useMemo(() => (outcome?.results ?? []).filter(item => (resultPlatform === 'all' || item.platform === resultPlatform) && (resultType === 'all' || item.result_type === resultType)), [outcome, resultPlatform, resultType])
  const selectedInvestigation = investigations.find(item => item.id === selectedCase)

  async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
    if (!token.trim()) throw new Error('Add the local API token in Settings to connect.')
    let response: Response
    try {
      response = await fetch(`${apiBase.replace(/\/$/, '')}${path}`, {
        ...init,
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token.trim()}`, ...init.headers },
      })
    } catch (cause) {
      if (cause instanceof DOMException && cause.name === 'AbortError') throw cause
      throw new Error('Cannot reach the local API. Start it with `cf dashboard` and check the API address.')
    }
    if (!response.ok) {
      let message = `API request failed (${response.status}).`
      try {
        const body = await response.json() as ApiErrorShape
        message = body.detail ?? body.error ?? message
      } catch { /* use status message */ }
      throw new Error(message)
    }
    if (response.status === 204) return undefined as T
    return response.json() as Promise<T>
  }

  async function refreshData() {
    if (!configured) return
    setBusy('refresh')
    setError('')
    try {
      const [providerRows, caseRows] = await Promise.all([
        api<ProviderStatus[]>('/api/v1/providers'),
        api<Investigation[]>('/api/v1/investigations'),
      ])
      setProviders(providerRows)
      setInvestigations(caseRows)
      const summary = await api<OverviewData>('/api/v1/overview')
      const analyticRows = await api<Pick<OverviewData, 'results_by_platform' | 'match_distribution' | 'search_timeline'>>('/api/v1/analytics')
      setOverview(summary)
      setAnalytics(analyticRows)
      if (!outcome && summary.search_timeline[0]) {
        const latest = summary.search_timeline[0]
        const job = await api<SearchOutcome['job'] & { query: string; normalized_query: string; search_type: string; started_at: string; finished_at?: string | null }>(`/api/v1/searches/${latest.id}`)
        const saved = await api<{ results: SearchResult[] }>(`/api/v1/searches/${latest.id}/results`)
        setOutcome({
          job: { ...job, provider_statuses: providerRows },
          plan: { inferred_type: job.search_type, normalized_query: job.normalized_query, variations: [job.query], platform_queries: {}, providers: providerRows.filter(p => p.status === 'READY').map(p => p.name), limitations: ['Loaded from persisted search history. Provider states show the latest health check.'] },
          results: saved.results,
        })
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Refresh failed.')
    } finally { setBusy('') }
  }

  useEffect(() => { void refreshData() }, [token, apiBase])
  useEffect(() => {
    if (!configured || page !== 'investigation-detail' || !selectedCase) return
    let live = true
    setCaseDetails(null)
    void api<InvestigationDetails>(`/api/v1/investigations/${selectedCase}/details`).then(data => { if (live) setCaseDetails(data) }).catch(cause => { if (live) setError(cause instanceof Error ? cause.message : 'Could not load investigation details.') })
    return () => { live = false }
  }, [configured, page, selectedCase, apiBase, token])

  function persistToken(value: string) {
    setToken(value)
    if (value.trim()) sessionStorage.setItem('cf-api-token', value.trim())
    else sessionStorage.removeItem('cf-api-token')
  }
  function persistBase(value: string) {
    setApiBase(value)
    if (value.trim()) sessionStorage.setItem('cf-api-base', value.trim())
  }
  function setView(next: Page) {
    setPage(next)
    setMobileNavOpen(false)
    setError('')
    if (next === 'investigation-detail' && !selectedCase && investigations[0]) setSelectedCase(investigations[0].id)
  }
  function notify(message: string) {
    setNotice(message)
    window.setTimeout(() => setNotice(''), 3300)
  }

  async function runSearch(formQuery = query, type = searchType, selectedPlatforms = platforms, isDemo = demo) {
    if (!formQuery.trim()) { setError('Enter a search query first.'); return }
    setBusy('search')
    setError('')
    setAssistantPlan(null)
    const controller = new AbortController()
    searchAbortController.current = controller
    try {
      const result = await api<SearchOutcome>(`/api/v1/searches${isDemo ? '?demo=true' : ''}`, {
        method: 'POST',
        signal: controller.signal,
        body: JSON.stringify({ query: formQuery.trim(), search_type: type, platforms: selectedPlatforms, limit: Number(limit), exact_match: exactMatch, language: language.trim() || null, published_after: dateAfter ? new Date(`${dateAfter}T00:00:00`).toISOString() : null, investigation_id: selectedCase || null }),
      })
      setOutcome(result)
      setPage('smart-search')
      notify(`Search ${result.job.status} · ${result.results.length} result${result.results.length === 1 ? '' : 's'}`)
      void refreshData()
    } catch (cause) {
      if (cause instanceof DOMException && cause.name === 'AbortError') notify('Search cancelled.')
      else setError(cause instanceof Error ? cause.message : 'Search failed.')
    } finally {
      if (searchAbortController.current === controller) searchAbortController.current = null
      setBusy('')
    }
  }

  function cancelSearch() { searchAbortController.current?.abort() }

  async function createCase() {
    if (!newCaseName.trim()) { setError('Name the investigation before creating it.'); return }
    setBusy('case')
    setError('')
    try {
      const item = await api<Investigation>('/api/v1/investigations', { method: 'POST', body: JSON.stringify({ name: newCaseName.trim(), description: newCaseDescription.trim() || null }) })
      setNewCaseName('')
      setNewCaseDescription('')
      setSelectedCase(item.id)
      setPage('investigation-detail')
      notify('Investigation created.')
      await refreshData()
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not create investigation.') }
    finally { setBusy('') }
  }

  async function planSearch() {
    setBusy('plan')
    setError('')
    try {
      const plan = await api<AssistantPlan>('/api/v1/assistant/plan', { method: 'POST', body: JSON.stringify({ instruction }) })
      setAssistantPlan(plan)
      notify('Plan ready for review.')
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not create a plan.') }
    finally { setBusy('') }
  }

  async function saveEvidence(result: SearchResult) {
    if (result.source_status === 'DEMO') { setError('Synthetic demo records cannot be saved as evidence.'); return }
    if (!selectedCase) { setError('Select an investigation before saving evidence.'); setPage('investigations'); return }
    setBusy(`evidence-${result.id}`)
    setError('')
    try {
      await api(`/api/v1/investigations/${selectedCase}/evidence`, { method: 'POST', body: JSON.stringify({ investigation_id: selectedCase, result_id: result.id, evidence_type: 'saved_result', source_url: result.canonical_url ?? null, notes: null }) })
      notify('Finding saved to the investigation.')
      if (page === 'investigation-detail') setCaseDetails(await api<InvestigationDetails>(`/api/v1/investigations/${selectedCase}/details`))
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not save evidence.') }
    finally { setBusy('') }
  }

  async function deleteCase(id: string) {
    const item = investigations.find(row => row.id === id)
    if (!item || !window.confirm(`Delete “${item.name}” and its saved evidence?`)) return
    setBusy('delete-case')
    setError('')
    try {
      await api<void>(`/api/v1/investigations/${id}`, { method: 'DELETE' })
      if (selectedCase === id) setSelectedCase('')
      setCaseDetails(null)
      setPage('investigations')
      await refreshData()
      notify('Investigation and saved evidence deleted.')
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not delete investigation.') }
    finally { setBusy('') }
  }

  async function exportFile(format: 'csv' | 'json' | 'pdf', kind: 'case' | 'search') {
    const searchId = outcome?.job.id
    if (kind === 'case' && !selectedCase) { setError('Select an investigation before exporting a case.'); return }
    if (kind === 'search' && !searchId) { setError('Run a search before exporting search results.'); return }
    setBusy(`export-${format}`)
    setError('')
    try {
      const result = await api<{ path: string; result_count: number; sha256: string }>('/api/v1/exports', { method: 'POST', body: JSON.stringify({ format, investigation_id: kind === 'case' ? selectedCase : null, search_job_id: kind === 'search' ? searchId : null }) })
      notify(`Export saved · ${result.result_count} records · ${result.path}`)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Export failed.') }
    finally { setBusy('') }
  }

  function useAssistantPlan() {
    if (!assistantPlan) return
    setQuery(assistantPlan.request.query)
    setSearchType(assistantPlan.request.search_type)
    setPlatforms(assistantPlan.request.platforms)
    void runSearch(assistantPlan.request.query, assistantPlan.request.search_type, assistantPlan.request.platforms, false)
  }

  return (
    <div className={`shell ${mobileNavOpen ? 'mobile-nav-open' : ''}`}>
      <aside className="sidebar">
        <div className="brand-lockup">
          <div className="brand-mark"><Radar size={21} strokeWidth={2.1} /><span /></div>
          <div><div className="brand-name">CONSOLE<span>FINDER</span></div><div className="brand-caption">PUBLIC SOURCE INTELLIGENCE</div></div>
        </div>
        <div className="workspace-switch"><div className="workspace-badge">L</div><div className="workspace-copy"><span>Local workspace</span><small>Investigation desk</small></div><ChevronDown size={14} /></div>
        <nav aria-label="Main navigation" className="nav-scroll">
          {nav.map(section => <div className="nav-group" key={section.group}>
            <div className="nav-label">{section.group}</div>
            {section.items.map(item => {
              const Icon = item.icon
              return <button key={item.id} className={`nav-item ${page === item.id ? 'active' : ''}`} onClick={() => setView(item.id)} aria-current={page === item.id ? 'page' : undefined}><Icon size={16} strokeWidth={1.8} /><span>{item.label}</span>{item.id === 'investigations' && investigations.length > 0 && <b>{investigations.length}</b>}</button>
            })}
          </div>)}
        </nav>
        <div className="sidebar-bottom">
          <div className="local-safety"><Shield size={16} /><div><strong>Local by design</strong><span>Search only authorized sources</span></div><span className="green-dot" /></div>
          <button className="profile-button" onClick={() => setView('settings')}><div className="avatar">CF</div><div className="profile-meta"><strong>Investigator</strong><span>{configured ? 'Token configured' : 'Connect local API'}</span></div><Settings2 size={15} /></button>
        </div>
      </aside>

      <main className="main-shell">
        <header className="topbar">
          <div className="breadcrumb"><span>CONSOLE FINDER</span><span className="crumb-slash">/</span><strong>{labels[page]}</strong></div>
          <div className="topbar-actions"><div className={`api-indicator ${configured && !error ? 'connected' : ''}`}><span />{configured ? (error ? 'API attention' : 'Local API') : 'Not connected'}</div><button className="icon-button" title="Refresh provider and investigation data" onClick={() => void refreshData()} disabled={busy === 'refresh'}><RefreshCw size={16} className={busy === 'refresh' ? 'spin' : ''} /></button><button className="avatar avatar-top" title="Settings" onClick={() => setView('settings')}>CF</button></div>
        </header>
        <div className="page-wrap">
          {(error || notice) && <div className={`notice ${error ? 'notice-error' : 'notice-success'}`} role={error ? 'alert' : 'status'}>{error ? <AlertCircle size={16} /> : <CheckCircle2 size={16} />}<span>{error || notice}</span>{error && <button className="notice-close" onClick={() => setError('')} aria-label="Dismiss"><X size={15} /></button>}</div>}
          {page === 'overview' && <Overview providers={providers} investigations={investigations} activeProviderCount={overview?.counts.configured_providers ?? activeProviderCount} outcome={outcome} configured={configured} overview={overview} onSearch={() => setView('smart-search')} onInvestigations={() => setView('investigations')} onSettings={() => setView('settings')} />}
          {(page === 'smart-search' || page === 'accounts' || page === 'hashtags' || page === 'posts') && <SearchWorkspace page={page} query={query} setQuery={setQuery} searchType={searchType} setSearchType={setSearchType} exactMatch={exactMatch} setExactMatch={setExactMatch} language={language} setLanguage={setLanguage} dateAfter={dateAfter} setDateAfter={setDateAfter} platforms={platforms} setPlatforms={setPlatforms} limit={limit} setLimit={setLimit} demo={demo} setDemo={setDemo} busy={busy} runSearch={runSearch} cancelSearch={cancelSearch} outcome={outcome} results={filteredResults} selectedCase={selectedCase} setSelectedCase={setSelectedCase} investigations={investigations} resultPlatform={resultPlatform} setResultPlatform={setResultPlatform} resultType={resultType} setResultType={setResultType} saveEvidence={saveEvidence} instruction={instruction} setInstruction={setInstruction} assistantPlan={assistantPlan} planSearch={planSearch} useAssistantPlan={useAssistantPlan} />}
          {page === 'investigations' && <InvestigationsPage investigations={investigations} selectedCase={selectedCase} setSelectedCase={setSelectedCase} name={newCaseName} setName={setNewCaseName} description={newCaseDescription} setDescription={setNewCaseDescription} createCase={createCase} deleteCase={deleteCase} busy={busy} openCase={() => setPage('investigation-detail')} />}
          {page === 'investigation-detail' && <InvestigationDetail item={selectedInvestigation} details={caseDetails} outcome={outcome} setPage={setView} exportFile={exportFile} deleteCase={deleteCase} busy={busy} />}
          {page === 'relationships' && <RelationshipsPage outcome={outcome} />}
          {page === 'analytics' && <AnalyticsPage outcome={outcome} providers={providers} investigations={investigations} analytics={analytics} overview={overview} />}
          {page === 'exports' && <ExportsPage outcome={outcome} selectedCase={selectedCase} setSelectedCase={setSelectedCase} investigations={investigations} exportFile={exportFile} busy={busy} />}
          {page === 'providers' && <ProvidersPage providers={providers} onRefresh={() => void refreshData()} busy={busy} />}
          {page === 'settings' && <SettingsPage token={token} persistToken={persistToken} apiBase={apiBase} persistBase={persistBase} showToken={showToken} setShowToken={setShowToken} onRefresh={() => void refreshData()} busy={busy} />}
          <footer className="page-footer"><span>CONSOLE FINDER <i>0.1</i></span><span>Publicly accessible sources · Provider coverage is reported per search</span></footer>
        </div>
      </main>
      {mobileNavOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileNavOpen(false)} />}
      <button className="mobile-menu" onClick={() => setMobileNavOpen(!mobileNavOpen)} aria-label={mobileNavOpen ? 'Close navigation' : 'Open navigation'}><Menu size={19} /></button>
    </div>
  )
}

function Overview({ providers, investigations, activeProviderCount, outcome, configured, overview, onSearch, onInvestigations, onSettings }: { providers: ProviderStatus[]; investigations: Investigation[]; activeProviderCount: number; outcome: SearchOutcome | null; configured: boolean; overview: OverviewData | null; onSearch: () => void; onInvestigations: () => void; onSettings: () => void }) {
  const platformCounts = useMemo(() => {
    const counts: Record<string, number> = {}
    if (overview) for (const result of overview.results_by_platform) counts[result.platform] = result.count
    else for (const result of outcome?.results ?? []) counts[result.platform] = (counts[result.platform] ?? 0) + 1
    return counts
  }, [outcome, overview])
  return <>
    <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-mark" /> INVESTIGATION WORKSPACE</div><h1>Good research starts <em>with a clear query.</em></h1><p>Search authorized public sources, keep provenance attached, and make provider limits visible.</p></div><button className="button-primary" onClick={onSearch}><Search size={16} /> New search <span className="shortcut">⌘ K</span></button></div>
    {!configured && <div className="connect-banner"><div className="connect-icon"><LockKeyhole size={19} /></div><div><strong>Connect to your local API</strong><p>Add the token from <code>cf init</code> in Settings to load providers and investigations.</p></div><button onClick={onSettings}>Token setup <ArrowRight size={14} /></button></div>}
    <div className="metric-row">
      <Metric icon={<BriefcaseBusiness size={16} />} label="Investigations" value={String(overview?.counts.investigations ?? investigations.length)} note="Saved locally" tone="violet" />
      <Metric icon={<Database size={16} />} label="Results in database" value={String(overview?.counts.results ?? outcome?.results.length ?? 0)} note={outcome ? `Latest · ${outcome.job.id.slice(0, 8)}` : 'Persisted result records'} tone="blue" />
      <Metric icon={<Activity size={16} />} label="Active searches" value={String(overview?.counts.active_searches ?? 0)} note={`${overview?.counts.search_jobs ?? 0} saved jobs`} tone="green" />
      <Metric icon={<Globe2 size={16} />} label="Ready providers" value={`${activeProviderCount} / ${providers.length || 4}`} note="Access can vary by account" tone="amber" />
    </div>
    <div className="overview-grid">
      <section className="panel launch-panel">
        <div className="panel-heading"><div><span className="panel-kicker">START HERE</span><h2>Search workspace</h2></div><span className="panel-icon"><Command size={16} /></span></div>
        <p className="panel-copy">A query is planned against providers enabled for your selected platforms. Review actual coverage after each run.</p>
        <button className="launch-bar" onClick={onSearch}><Search size={16} /><span>Search accounts, posts, hashtags…</span><kbd>↵</kbd></button>
        <div className="launch-foot"><span><span className="green-dot" /> Deterministic query planning</span><span>Provider-specific access</span></div>
      </section>
      <section className="panel coverage-panel">
        <div className="panel-heading"><div><span className="panel-kicker">SOURCE COVERAGE</span><h2>Provider status</h2></div><span className="coverage-count">{activeProviderCount} READY</span></div>
        <div className="coverage-list">
          {(providers.length ? providers : defaultProviderRows).slice(0, 4).map(item => <ProviderLine key={item.name} item={item} compact />)}
        </div>
        <div className="panel-footer-text"><ShieldAlert size={14} /> Search availability depends on credentials and approved access.</div>
      </section>
      <section className="panel recent-panel">
        <div className="panel-heading"><div><span className="panel-kicker">YOUR WORK</span><h2>Recent investigations</h2></div><button className="text-action" onClick={onInvestigations}>View all <ArrowRight size={14} /></button></div>
        {investigations.length ? <div className="case-list">{investigations.slice(0, 4).map(item => <div className="case-row" key={item.id}><div className="case-symbol"><BriefcaseBusiness size={15} /></div><div className="case-info"><strong>{item.name}</strong><span>{item.description || 'No description'} · {new Date(item.updated_at).toLocaleDateString()}</span></div><span className="case-state">{item.status}</span></div>)}</div> : <EmptyMini icon={<BriefcaseBusiness size={17} />} title="No investigations yet" detail="Create a case to keep related searches together." action="Create investigation" onAction={onInvestigations} />}
      </section>
      <section className="panel platform-panel">
        <div className="panel-heading"><div><span className="panel-kicker">LATEST SEARCH</span><h2>Results by platform</h2></div><span className="panel-icon"><BarChart3 size={16} /></span></div>
        {Object.keys(platformCounts).length ? <PlatformBars counts={platformCounts} /> : <div className="chart-empty"><div className="chart-axis"><span>01</span><span>00</span></div><div className="empty-chart">{platformOptions.slice(0, 4).map((name, i) => <div className="empty-chart-col" key={name}><span style={{ height: `${22 + i * 7}px` }} /><small>{name === 'x' ? 'X' : name.slice(0, 3)}</small></div>)}</div><p>Run a search to see returned source distribution.</p></div>}
      </section>
    </div>
  </>
}

const defaultProviderRows: ProviderStatus[] = [
  { name: 'brave', status: 'NOT_CONFIGURED', capabilities: ['web search'] }, { name: 'x_api_v2', status: 'NOT_CONFIGURED', capabilities: ['posts', 'hashtags'] }, { name: 'meta_content_library', status: 'ACCESS_RESTRICTED', capabilities: ['approved research access'] }, { name: 'tiktok_research_api', status: 'ACCESS_RESTRICTED', capabilities: ['approved research access'] },
]

function Metric({ icon, label, value, note, tone }: { icon: React.ReactNode; label: string; value: string; note: string; tone: string }) {
  return <article className="metric-card"><div className={`metric-icon ${tone}`}>{icon}</div><div className="metric-label">{label}</div><div className="metric-value">{value}</div><div className="metric-note">{note}</div></article>
}

type SearchWorkspaceProps = {
  page: Page
  query: string
  setQuery: (value: string) => void
  searchType: string
  setSearchType: (value: string) => void
  exactMatch: boolean
  setExactMatch: (value: boolean) => void
  language: string
  setLanguage: (value: string) => void
  dateAfter: string
  setDateAfter: (value: string) => void
  platforms: string[]
  setPlatforms: (value: string[]) => void
  limit: string
  setLimit: (value: string) => void
  demo: boolean
  setDemo: (value: boolean) => void
  busy: string
  runSearch: (q?: string, t?: string, p?: string[], d?: boolean) => void
  cancelSearch: () => void
  outcome: SearchOutcome | null
  results: SearchResult[]
  selectedCase: string
  setSelectedCase: (value: string) => void
  investigations: Investigation[]
  resultPlatform: string
  setResultPlatform: (value: string) => void
  resultType: string
  setResultType: (value: string) => void
  saveEvidence: (result: SearchResult) => void
  instruction: string
  setInstruction: (value: string) => void
  assistantPlan: AssistantPlan | null
  planSearch: () => void
  useAssistantPlan: () => void
}

function SearchWorkspace(props: SearchWorkspaceProps) {
  const { page, query, setQuery, searchType, setSearchType, exactMatch, setExactMatch, language, setLanguage, dateAfter, setDateAfter, platforms, setPlatforms, limit, setLimit, demo, setDemo, busy, runSearch, cancelSearch, outcome, results, selectedCase, setSelectedCase, investigations, resultPlatform, setResultPlatform, resultType, setResultType, saveEvidence, instruction, setInstruction, assistantPlan, planSearch, useAssistantPlan } = props
  const selectedInvestigation = investigations.find(item => item.id === selectedCase)
  const presetType = page === 'accounts' ? 'account' : page === 'hashtags' ? 'hashtag' : page === 'posts' ? 'post' : searchType
  const pageTitle = page === 'accounts' ? 'Account Finder' : page === 'hashtags' ? 'Hashtag Finder' : page === 'posts' ? 'Post Finder' : 'Smart Search'
  const placeholder = presetType === 'account' ? '@username or public profile URL' : presetType === 'hashtag' ? '#topic' : presetType === 'post' ? 'Exact phrase or words in a public post' : 'A public account, post, hashtag, mention, or keyword'
  useEffect(() => { if (page !== 'smart-search') setSearchType(presetType) }, [page])
  function togglePlatform(value: string) {
    if (value === 'all') { setPlatforms(['all']); return }
    const current = platforms.filter(item => item !== 'all')
    const next = current.includes(value) ? current.filter(item => item !== value) : [...current, value]
    setPlatforms(next.length ? next : ['all'])
  }
  return <>
    <div className="page-heading workspace-heading"><div><div className="eyebrow"><span className="eyebrow-mark" /> SEARCH WORKSPACE</div><h1>{pageTitle}</h1><p>Search public, indexed material through configured providers. Each connector reports its own access status.</p></div><span className="session-label"><span className="green-dot" /> LOCAL SESSION</span></div>
    <div className="search-layout">
      <section className="search-main">
        <div className="panel search-form-panel">
          <div className="form-header"><div><span className="panel-kicker">QUERY BUILDER</span><h2>What are you looking for?</h2></div><span className="hotkey-hint"><Command size={13} /> SEARCH</span></div>
          <label className="field-label" htmlFor="main-query">Search query</label>
          <div className="query-input-wrap"><Search size={18} /><input id="main-query" autoComplete="off" value={query} onChange={e => setQuery(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') void runSearch(query, presetType) }} placeholder={placeholder} /><span className="query-input-hint">↵</span></div>
          <div className="form-row-two">
            <label className="form-control"><span className="field-label">Search type</span><select value={presetType} onChange={e => setSearchType(e.target.value)} disabled={page !== 'smart-search'}><option value="auto">Auto classify</option><option value="account">Account</option><option value="post">Public post</option><option value="hashtag">Hashtag</option><option value="keyword">Keyword</option><option value="mention">Mention</option></select></label>
            <label className="form-control"><span className="field-label">Result limit</span><select value={limit} onChange={e => setLimit(e.target.value)}>{[10, 25, 50, 100].map(value => <option key={value} value={value}>{value} results max</option>)}</select></label>
          </div>
          <details className="advanced-filters"><summary>Advanced filters <span>Language · date · exact match</span></summary><div className="advanced-filter-grid"><label className="form-control"><span className="field-label">Language code</span><input value={language} onChange={e => setLanguage(e.target.value)} maxLength={12} placeholder="en" /></label><label className="form-control"><span className="field-label">Published after</span><input type="date" value={dateAfter} onChange={e => setDateAfter(e.target.value)} /></label><label className="exact-control"><input type="checkbox" checked={exactMatch} onChange={e => setExactMatch(e.target.checked)} /><span><strong>Exact match</strong><small>Quote keyword and post searches where supported</small></span></label></div></details>
          <div className="field-label platform-title">Platforms</div>
          <div className="platform-select">{['all', ...platformOptions].map(value => <button key={value} className={`platform-chip ${platforms.includes(value) ? 'selected' : ''}`} onClick={() => togglePlatform(value)}><PlatformMark platform={value} /><span>{value === 'all' ? 'All available' : value.toUpperCase()}</span>{platforms.includes(value) && <Check size={12} />}</button>)}</div>
          <div className="form-row-two case-attach-row"><label className="form-control"><span className="field-label">Attach to investigation</span><select value={selectedCase} onChange={e => setSelectedCase(e.target.value)}><option value="">No investigation selected</option>{investigations.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><div className="demo-toggle-wrap"><span className="field-label">Offline demo</span><button className={`toggle ${demo ? 'on' : ''}`} onClick={() => setDemo(!demo)} role="switch" aria-checked={demo}><span /></button><span className="toggle-note">{demo ? 'Synthetic results' : 'Off'}</span></div></div>
          {demo && <div className="demo-warning"><AlertCircle size={15} /><span>Demo mode returns synthetic examples only. They are not live platform findings and must not be saved as real evidence.</span></div>}
          <div className="search-actions"><button className="button-primary search-submit" onClick={() => void runSearch(query, presetType)} disabled={busy === 'search'}>{busy === 'search' ? <span className="loader" /> : <Search size={16} />}{busy === 'search' ? 'Searching providers' : 'Run search'}<span className="submit-arrow"><ArrowRight size={15} /></span></button>{busy === 'search' && <button className="button-secondary cancel-search" onClick={cancelSearch}><X size={14} /> Cancel search</button>}<span>Runs independently · {limit} max</span></div>
        </div>
        <div className="assistant-panel">
          <div className="assistant-title"><div className="assistant-icon"><Sparkles size={16} /></div><div><strong>Search assistant</strong><span>Deterministic planning · approval before execution</span></div><span className="assistant-free">NO AI KEY</span></div>
          <div className="assistant-input-row"><input aria-label="Natural language search instruction" value={instruction} onChange={e => setInstruction(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') void planSearch() }} /><button className="button-secondary" onClick={() => void planSearch()} disabled={busy === 'plan'}>{busy === 'plan' ? 'Planning…' : 'Preview plan'} <ArrowRight size={14} /></button></div>
          {assistantPlan && <div className="plan-preview"><div className="plan-preview-head"><span><CheckCircle2 size={15} /> Plan ready for review</span><span className="mono">{assistantPlan.plan.inferred_type}</span></div><div className="plan-preview-body"><div><small>Normalized query</small><code>{assistantPlan.plan.normalized_query}</code></div><div><small>Providers considered</small><div className="provider-pills">{assistantPlan.plan.providers.length ? assistantPlan.plan.providers.map(name => <span key={name}>{name}</span>) : <span>None configured</span>}</div></div></div><div className="plan-limitations">{assistantPlan.limitations.map(note => <span key={note}><AlertCircle size={13} />{note}</span>)}</div><button className="button-primary approve-plan" onClick={useAssistantPlan}>Approve and run plan <ArrowRight size={15} /></button></div>}
        </div>
        {outcome && <ResultsPanel outcome={outcome} results={results} resultPlatform={resultPlatform} setResultPlatform={setResultPlatform} resultType={resultType} setResultType={setResultType} saveEvidence={saveEvidence} busy={busy} />}
      </section>
      <aside className="search-rail">
        <section className="panel rail-panel">
          <div className="rail-heading"><span className="panel-kicker">PLAN SNAPSHOT</span><span className={`status-pill ${outcome ? 'status-ready' : 'status-idle'}`}>{outcome ? outcome.job.status : 'READY'}</span></div>
          <h3>{outcome?.plan.normalized_query || (query ? query.toLocaleLowerCase() : 'Waiting for a query')}</h3>
          <div className="rail-rule" />
          <div className="rail-detail"><span>Query type</span><strong>{outcome?.plan.inferred_type || (presetType === 'auto' ? 'Automatic' : presetType)}</strong></div>
          <div className="rail-detail"><span>Platform scope</span><strong>{platforms.includes('all') ? 'All available' : platforms.map(p => p.toUpperCase()).join(', ')}</strong></div>
          <div className="rail-detail"><span>Configured limit</span><strong>{limit} results</strong></div>
          <div className="rail-detail"><span>Investigation</span><strong>{selectedInvestigation?.name || 'Unattached'}</strong></div>
          <div className="rail-rule" />
          <div className="rail-subhead">PROVIDER COVERAGE <span>{outcome ? outcome.job.provider_statuses.length : '—'}</span></div>
          {outcome ? <div className="rail-provider-list">{outcome.job.provider_statuses.map(item => <ProviderLine item={item} compact key={item.name} />)}</div> : <div className="rail-provider-list">{defaultProviderRows.map(item => <ProviderLine item={item} compact key={item.name} />)}</div>}
          {outcome?.plan.limitations.map(note => <p className="rail-note" key={note}><CircleHelp size={13} />{note}</p>)}
        </section>
        <div className="trust-note"><Shield size={15} /><p>Relevance scores rank returned matches. They are separate from identity confidence and do not establish who controls an account.</p></div>
      </aside>
    </div>
  </>
}

function ResultsPanel({ outcome, results, resultPlatform, setResultPlatform, resultType, setResultType, saveEvidence, busy }: { outcome: SearchOutcome; results: SearchResult[]; resultPlatform: string; setResultPlatform: (v: string) => void; resultType: string; setResultType: (v: string) => void; saveEvidence: (r: SearchResult) => void; busy: string }) {
  return <section className="panel results-panel">
    <div className="results-heading"><div><span className="panel-kicker">SEARCH OUTPUT <span className="mono">{outcome.job.id.slice(0, 8)}</span></span><h2>Results <span>{outcome.results.length}</span></h2></div><div className="result-filter-row"><label><span className="sr-only">Filter by platform</span><select value={resultPlatform} onChange={e => setResultPlatform(e.target.value)}><option value="all">All platforms</option>{[...new Set(outcome.results.map(item => item.platform))].map(value => <option key={value} value={value}>{value.toUpperCase()}</option>)}</select></label><label><span className="sr-only">Filter by result type</span><select value={resultType} onChange={e => setResultType(e.target.value)}><option value="all">All result types</option>{[...new Set(outcome.results.map(item => item.result_type))].map(value => <option key={value} value={value}>{value}</option>)}</select></label></div></div>
    {outcome.job.error_summary && <div className="result-warning"><AlertCircle size={14} /> Provider notes: {outcome.job.error_summary}</div>}
    {results.length ? <div className="table-scroll"><table className="results-table"><thead><tr><th>Source</th><th>Public content</th><th>Match</th><th>Score</th><th>Published</th><th>Collected</th><th aria-label="Actions" /></tr></thead><tbody>{results.map(result => <tr key={result.id}>
      <td><div className="source-cell"><PlatformMark platform={result.platform} /><div><strong>{result.platform.toUpperCase()}</strong><span>{result.result_type}</span></div></div></td>
      <td><div className="result-content"><strong>{result.username ? `@${result.username}` : result.title || 'Public result'}</strong><p>{result.content || result.title || 'No snippet returned by provider.'}</p>{result.canonical_url && <a href={result.canonical_url} target="_blank" rel="noreferrer" className="source-link">Open source <ExternalLink size={11} /></a>}</div>{result.source_status === 'DEMO' && <span className="demo-tag">SYNTHETIC DEMO</span>}</td>
      <td><span className={`match-tag ${result.match_type.includes('exact') ? 'match-exact' : ''}`}>{result.match_type.replaceAll('_', ' ')}</span><small className="explain-text">{result.evidence_explanation}</small></td>
      <td><div className="score-cell"><span className="score-track"><span style={{ width: `${Math.round(result.relevance_score * 100)}%` }} /></span><b>{result.relevance_score.toFixed(2)}</b></div></td>
      <td className="date-cell">{result.published_at ? new Date(result.published_at).toLocaleDateString() : 'Unknown'}</td><td className="date-cell">{new Date(result.collected_at).toLocaleString()}</td>
      <td><button className="save-result" title="Save as evidence" onClick={() => saveEvidence(result)} disabled={result.source_status === 'DEMO' || busy === `evidence-${result.id}`}>{busy === `evidence-${result.id}` ? <span className="loader tiny" /> : <Plus size={15} />}</button></td>
    </tr>)}</tbody></table></div> : <EmptyMini icon={<Search size={17} />} title="No results returned" detail="The selected providers did not return a result. Review provider coverage and access notes above." />}
  </section>
}

function InvestigationsPage({ investigations, selectedCase, setSelectedCase, name, setName, description, setDescription, createCase, deleteCase, busy, openCase }: { investigations: Investigation[]; selectedCase: string; setSelectedCase: (v: string) => void; name: string; setName: (v: string) => void; description: string; setDescription: (v: string) => void; createCase: () => void; deleteCase: (id: string) => void; busy: string; openCase: () => void }) {
  return <>
    <div className="page-heading workspace-heading"><div><div className="eyebrow"><span className="eyebrow-mark" /> CASE MANAGEMENT</div><h1>Investigations</h1><p>Keep searches and saved findings organized with local case records.</p></div><span className="count-badge"><BriefcaseBusiness size={14} /> {investigations.length} SAVED</span></div>
    <div className="investigation-layout">
      <section className="panel case-create-panel"><div className="panel-heading"><div><span className="panel-kicker">NEW CASE</span><h2>Create investigation</h2></div><span className="panel-icon"><Plus size={17} /></span></div><label className="form-control"><span className="field-label">Investigation name</span><input value={name} onChange={e => setName(e.target.value)} placeholder="e.g. Public campaign monitoring" maxLength={200} /></label><label className="form-control"><span className="field-label">Description <small>OPTIONAL</small></span><textarea value={description} onChange={e => setDescription(e.target.value)} rows={4} maxLength={5000} placeholder="Research scope, context, or collection notes" /></label><button className="button-primary full-button" onClick={createCase} disabled={busy === 'case'}>{busy === 'case' ? <span className="loader" /> : <Plus size={15} />} Create investigation <ArrowRight size={14} /></button><p className="quiet-note"><LockKeyhole size={13} /> Stored in your local SQLite database.</p></section>
      <section className="panel case-table-panel"><div className="panel-heading"><div><span className="panel-kicker">LOCAL RECORDS</span><h2>Saved investigations</h2></div><span className="panel-count">{investigations.length} TOTAL</span></div>
        {investigations.length ? <div className="case-table">{investigations.map(item => <div className={`case-card ${selectedCase === item.id ? 'selected' : ''}`} key={item.id} onClick={() => setSelectedCase(item.id)} role="button" tabIndex={0} onKeyDown={e => { if (e.key === 'Enter') setSelectedCase(item.id) }}><div className="case-symbol large"><BriefcaseBusiness size={16} /></div><div className="case-card-main"><div><strong>{item.name}</strong><span className="status-pill status-ready">{item.status}</span></div><p>{item.description || 'No description provided.'}</p><small><span className="mono">{item.id.slice(0, 8)}</span> · Updated {new Date(item.updated_at).toLocaleString()}</small></div><button className="case-open" onClick={e => { e.stopPropagation(); setSelectedCase(item.id); openCase() }}>Open <ArrowRight size={14} /></button><button className="case-delete" title={`Delete ${item.name}`} aria-label={`Delete ${item.name}`} disabled={busy === 'delete-case'} onClick={e => { e.stopPropagation(); deleteCase(item.id) }}><Trash2 size={14} /></button></div>)}</div> : <EmptyMini icon={<BriefcaseBusiness size={17} />} title="No saved investigations" detail="Create a case to attach searches and preserve evidence references." />}
      </section>
    </div>
  </>
}

function InvestigationDetail({ item, details, outcome, setPage, exportFile, deleteCase, busy }: { item?: Investigation; details: InvestigationDetails | null; outcome: SearchOutcome | null; setPage: (p: Page) => void; exportFile: (format: 'csv' | 'json' | 'pdf', kind: 'case' | 'search') => void; deleteCase: (id: string) => void; busy: string }) {
  if (!item) return <section className="panel detail-empty"><EmptyMini icon={<BriefcaseBusiness size={17} />} title="Choose an investigation" detail="Select a case from Investigations to open its local record." action="Browse investigations" onAction={() => setPage('investigations')} /></section>
  return <>
    <div className="page-heading workspace-heading"><div><div className="eyebrow"><span className="eyebrow-mark" /> INVESTIGATION RECORD</div><h1>{item.name}</h1><p>{item.description || 'No description provided.'}</p></div><div className="detail-actions"><span className="status-pill status-ready">{item.status}</span><button className="danger-button" disabled={busy === 'delete-case'} onClick={() => deleteCase(item.id)}><Trash2 size={14} /> Delete investigation</button></div></div>
    <div className="detail-metrics"><Metric icon={<Fingerprint size={16} />} label="Case identifier" value={item.id.slice(0, 8)} note="UUID · local database" tone="violet" /><Metric icon={<Clock3 size={16} />} label="Created" value={new Date(item.created_at).toLocaleDateString()} note={new Date(item.created_at).toLocaleTimeString()} tone="blue" /><Metric icon={<Database size={16} />} label="Findings in latest run" value={String(outcome?.results.length ?? 0)} note="Session visible results" tone="green" /></div>
    <section className="panel detail-section"><div className="panel-heading"><div><span className="panel-kicker">CASE ACTIONS</span><h2>Export this investigation</h2></div><span className="panel-icon"><Download size={16} /></span></div><p className="panel-copy">Export saved search results and provider coverage as a portable report. The API includes results attached to this case.</p><div className="export-button-row"><button className="format-button" onClick={() => exportFile('csv', 'case')} disabled={busy === 'export-csv'}><FileSpreadsheet size={17} /><span><strong>CSV records</strong><small>Spreadsheet compatible</small></span><ArrowDownToLine size={15} /></button><button className="format-button" onClick={() => exportFile('json', 'case')} disabled={busy === 'export-json'}><FileJson2 size={17} /><span><strong>JSON bundle</strong><small>Normalized source data</small></span><ArrowDownToLine size={15} /></button><button className="format-button" onClick={() => exportFile('pdf', 'case')} disabled={busy === 'export-pdf'}><FileText size={17} /><span><strong>PDF report</strong><small>Summary and provenance</small></span><ArrowDownToLine size={15} /></button></div></section>
    <section className="panel detail-section"><div className="panel-heading"><div><span className="panel-kicker">SEARCH HISTORY</span><h2>Recorded searches</h2></div><span className="panel-count">{details?.searches.length ?? '—'} JOBS</span></div>{details?.searches.length ? <div className="history-list">{details.searches.map(search => <div className="history-row" key={search.id}><div className="history-status"><span className={`tiny-dot ${search.status === 'completed' ? 'ready' : 'off'}`} /></div><div className="history-main"><strong>{search.query}</strong><span>{search.id.slice(0, 8)} · {search.status} · {search.result_count} results · {new Date(search.started_at).toLocaleString()}</span>{search.error_summary && <small>{search.error_summary}</small>}</div><span className="history-type">{search.search_type}</span></div>)}</div> : <EmptyMini icon={<Activity size={17} />} title={details ? 'No searches attached yet' : 'Loading case history'} detail="Run a search with this investigation selected to attach future searches." action="Start a search" onAction={() => setPage('smart-search')} />}</section>
    <div className="detail-bottom-grid"><section className="panel detail-section"><div className="panel-heading"><div><span className="panel-kicker">SAVED FINDINGS</span><h2>Evidence records</h2></div><span className="panel-count">{details?.evidence.length ?? '—'} SAVED</span></div>{details?.evidence.length ? <div className="evidence-list">{details.evidence.map(item => { const result = details.results.find(row => row.id === item.result_id); return <div className="evidence-row" key={item.id}><CheckCircle2 size={14} /><div><strong>{result?.title || result?.username || item.evidence_type}</strong><span>{item.source_url || 'No source URL'} · {new Date(item.captured_at).toLocaleString()}</span>{item.notes && <small>{item.notes}</small>}</div></div> })}</div> : <p className="empty-text">No evidence records have been saved to this investigation.</p>}</section>
      <section className="panel detail-section"><div className="panel-heading"><div><span className="panel-kicker">AUDIT HISTORY</span><h2>Case activity</h2></div><span className="panel-count">{details?.audit_history.length ?? '—'} EVENTS</span></div>{details?.audit_history.length ? <div className="audit-list">{details.audit_history.slice(0, 8).map(item => <div className="audit-row" key={item.id}><span className="audit-dot" /><div><strong>{item.action.replaceAll('.', ' ')}</strong><small>{new Date(item.created_at).toLocaleString()}</small></div></div>)}</div> : <p className="empty-text">No audit events available.</p>}<div className="export-history-note"><Download size={13} /> Completed investigation exports appear in this audit history.</div></section></div>
  </>
}

function RelationshipsPage({ outcome }: { outcome: SearchOutcome | null }) {
  const nodes = outcome?.results.filter(item => item.username || item.canonical_url) ?? []
  return <>
    <div className="page-heading workspace-heading"><div><div className="eyebrow"><span className="eyebrow-mark" /> CORROBORATION VIEW</div><h1>Relationship Explorer</h1><p>Inspect source references from a single search. Similar names do not establish account ownership.</p></div><span className="session-label"><Network size={14} /> READ ONLY</span></div>
    <section className="panel relationship-panel">{nodes.length ? <><div className="relationship-intro"><div><span className="panel-kicker">CURRENT RESULT SET</span><h2>Source references</h2></div><p>Lines represent shared search context only. They do not indicate identity or affiliation.</p></div><div className="source-map"><div className="map-center"><Compass size={18} /><span>{outcome?.plan.normalized_query}</span><small>SEARCH QUERY</small></div>{nodes.slice(0, 8).map((item, index) => <div className={`map-node node-${index % 8}`} key={item.id}><span className="node-dot" /><strong>{item.username ? `@${item.username}` : item.platform.toUpperCase()}</strong><small>{item.platform} · {item.result_type}</small></div>)}</div></> : <EmptyMini icon={<Network size={18} />} title="No source graph to display" detail="Run a search to view its returned sources. The API currently provides no cross-result relationship evidence, so no account links are inferred." />}</section>
    <div className="method-note"><Shield size={15} /><span>Console Finder keeps relevance scores separate from identity confidence. A username, display name, or hashtag match alone is not a basis for linking people.</span></div>
  </>
}

function AnalyticsPage({ outcome, providers, investigations, analytics, overview }: { outcome: SearchOutcome | null; providers: ProviderStatus[]; investigations: Investigation[]; analytics: Pick<OverviewData, 'results_by_platform' | 'match_distribution' | 'search_timeline'> | null; overview: OverviewData | null }) {
  const counts = useMemo(() => { const result: Record<string, number> = {}; for (const item of outcome?.results ?? []) result[item.platform] = (result[item.platform] ?? 0) + 1; return result }, [outcome])
  const matches = useMemo(() => { const result: Record<string, number> = {}; for (const item of outcome?.results ?? []) result[item.match_type] = (result[item.match_type] ?? 0) + 1; return result }, [outcome])
  const globalCounts = useMemo(() => Object.fromEntries((analytics?.results_by_platform ?? []).map(item => [item.platform, item.count])), [analytics])
  const globalMatches = useMemo(() => Object.fromEntries((analytics?.match_distribution ?? []).map(item => [item.match_type, item.count])), [analytics])
  return <>
    <div className="page-heading workspace-heading"><div><div className="eyebrow"><span className="eyebrow-mark" /> COLLECTION METRICS</div><h1>Analytics</h1><p>Transparent counts from the latest search and current provider health check.</p></div><span className="session-label"><BarChart3 size={14} /> SESSION SCOPE</span></div>
    <div className="metric-row"><Metric icon={<Database size={16} />} label="Persisted results" value={String(overview?.counts.results ?? outcome?.results.length ?? 0)} note="Normalized and deduplicated" tone="violet" /><Metric icon={<Globe2 size={16} />} label="Platforms returned" value={String(Object.keys(globalCounts).length || Object.keys(counts).length)} note="Provider-derived" tone="blue" /><Metric icon={<BadgeCheck size={16} />} label="Ready connectors" value={String(providers.filter(p => p.status === 'READY').length)} note="Latest health check" tone="green" /><Metric icon={<BriefcaseBusiness size={16} />} label="Investigations" value={String(overview?.counts.investigations ?? investigations.length)} note="SQLite records" tone="amber" /></div>
    <div className="analytics-grid"><section className="panel analytics-chart"><div className="panel-heading"><div><span className="panel-kicker">PLATFORM BREAKDOWN</span><h2>Returned results</h2></div><span className="panel-count">DATABASE TOTALS</span></div>{Object.keys(globalCounts).length ? <PlatformBars counts={globalCounts} /> : Object.keys(counts).length ? <PlatformBars counts={counts} /> : <EmptyMini icon={<BarChart3 size={17} />} title="Nothing to chart yet" detail="Run a search to show actual returned results by platform." />}</section><section className="panel analytics-chart"><div className="panel-heading"><div><span className="panel-kicker">MATCH DISTRIBUTION</span><h2>Match categories</h2></div><span className="panel-icon"><Activity size={15} /></span></div>{Object.keys(globalMatches).length ? <div className="match-distribution">{Object.entries(globalMatches).map(([key, value]) => <div className="distribution-row" key={key}><span>{key.replaceAll('_', ' ')}</span><div><i style={{ width: `${Math.max(3, value / Math.max(1, overview?.counts.results ?? value) * 100)}%` }} /></div><strong>{value}</strong></div>)}</div> : Object.keys(matches).length ? <div className="match-distribution">{Object.entries(matches).map(([key, value]) => <div className="distribution-row" key={key}><span>{key.replaceAll('_', ' ')}</span><div><i style={{ width: `${outcome ? Math.max(3, value / outcome.results.length * 100) : 0}%` }} /></div><strong>{value}</strong></div>)}</div> : <EmptyMini icon={<Activity size={17} />} title="No match data yet" detail="No synthetic or live results are preloaded." />}</section></div>
    {analytics?.search_timeline.length ? <section className="panel detail-section"><div className="panel-heading"><div><span className="panel-kicker">COLLECTION TIMELINE</span><h2>Recent search jobs</h2></div><span className="panel-count">{analytics.search_timeline.length} SHOWN</span></div><div className="timeline-list">{analytics.search_timeline.slice(0, 8).map(job => <div className="timeline-row" key={job.id}><span className={`tiny-dot ${job.status === 'completed' ? 'ready' : 'off'}`} /><span className="timeline-query">{job.query}</span><span className="timeline-count">{job.result_count} results</span><time>{new Date(job.started_at).toLocaleString()}</time></div>)}</div></section> : null}
    <div className="analytics-footnote"><CircleHelp size={14} /> Totals are computed from persisted local records. Provider readiness reflects the latest health check, not guaranteed access for every query.</div>
  </>
}

function ExportsPage({ outcome, selectedCase, setSelectedCase, investigations, exportFile, busy }: { outcome: SearchOutcome | null; selectedCase: string; setSelectedCase: (v: string) => void; investigations: Investigation[]; exportFile: (format: 'csv' | 'json' | 'pdf', kind: 'case' | 'search') => void; busy: string }) {
  return <>
    <div className="page-heading workspace-heading"><div><div className="eyebrow"><span className="eyebrow-mark" /> REPORTING</div><h1>Export center</h1><p>Create a local export with provider coverage, search configuration, and result provenance.</p></div><span className="session-label"><LockKeyhole size={14} /> SAVED LOCALLY</span></div>
    <section className="panel export-scope"><div className="export-scope-copy"><span className="panel-kicker">SELECT EXPORT SCOPE</span><h2>Choose a case or recent search</h2><p>Exports are written by the local API into its configured data directory.</p></div><div className="scope-controls"><label className="form-control"><span className="field-label">Investigation</span><select value={selectedCase} onChange={e => setSelectedCase(e.target.value)}><option value="">Choose an investigation</option>{investigations.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><span className="scope-or">OR</span><div className="last-search-box"><span className="field-label">Latest search</span><strong>{outcome ? outcome.plan.normalized_query : 'No search in this session'}</strong><small>{outcome ? `${outcome.results.length} results · ${outcome.job.id.slice(0, 8)}` : 'Run a search to enable search exports'}</small></div></div></section>
    <div className="export-grid">{(['csv', 'json', 'pdf'] as const).map(format => { const Icon = format === 'csv' ? FileSpreadsheet : format === 'json' ? FileJson2 : FileText; const content = format === 'csv' ? 'Spreadsheet-compatible records with formula injection protection.' : format === 'json' ? 'Complete normalized records, metadata, configuration, and provider states.' : 'Investigation cover, methods, source coverage, evidence references, and a data integrity hash.'; return <section className="panel export-card" key={format}><div className={`export-type-icon ${format}`}><Icon size={19} /></div><div className="export-card-copy"><span className="panel-kicker">.{format.toUpperCase()}</span><h2>{format === 'csv' ? 'CSV records' : format === 'json' ? 'JSON bundle' : 'PDF report'}</h2><p>{content}</p></div><div className="export-card-actions"><button className="button-secondary" onClick={() => void exportFile(format, selectedCase ? 'case' : 'search')} disabled={busy === `export-${format}` || (!selectedCase && !outcome)}>{busy === `export-${format}` ? <span className="loader" /> : <Download size={15} />} Export {format.toUpperCase()} <ArrowRight size={14} /></button></div></section> })}</div>
    <div className="method-note"><Shield size={15} /><span>Every generated report includes provider access limits and failed connector status when available. Export file paths and SHA-256 hashes appear in the completion notice.</span></div>
  </>
}

function ProvidersPage({ providers, onRefresh, busy }: { providers: ProviderStatus[]; onRefresh: () => void; busy: string }) {
  return <>
    <div className="page-heading workspace-heading"><div><div className="eyebrow"><span className="eyebrow-mark" /> CONNECTOR HEALTH</div><h1>Provider management</h1><p>Review access and capability status. Credentials are configured through environment variables.</p></div><button className="button-secondary" onClick={onRefresh} disabled={busy === 'refresh'}><RefreshCw size={15} className={busy === 'refresh' ? 'spin' : ''} /> Refresh status</button></div>
    <div className="provider-grid">{(providers.length ? providers : defaultProviderRows).map(item => <ProviderCard item={item} key={item.name} />)}</div>
    <div className="provider-config-note"><div className="provider-note-icon"><LockKeyhole size={16} /></div><div><strong>Credential configuration</strong><p>Set <code>BRAVE_API_KEY</code> or <code>X_BEARER_TOKEN</code> in the environment before starting the local API. Meta Content Library and TikTok Research API require eligible, approved access. No scraping fallback is used.</p></div></div>
  </>
}

function SettingsPage({ token, persistToken, apiBase, persistBase, showToken, setShowToken, onRefresh, busy }: { token: string; persistToken: (v: string) => void; apiBase: string; persistBase: (v: string) => void; showToken: boolean; setShowToken: (v: boolean) => void; onRefresh: () => void; busy: string }) {
  const [saved, setSaved] = useState(false)
  return <>
    <div className="page-heading workspace-heading"><div><div className="eyebrow"><span className="eyebrow-mark" /> LOCAL CONFIGURATION</div><h1>Settings</h1><p>Connect this browser tab to the local Console Finder API.</p></div><span className="session-label"><LockKeyhole size={14} /> SESSION STORAGE</span></div>
    <div className="settings-layout"><section className="panel settings-panel"><div className="panel-heading"><div><span className="panel-kicker">API CONNECTION</span><h2>Local service</h2></div><span className="panel-icon"><Globe2 size={16} /></span></div><label className="form-control"><span className="field-label">API address</span><input value={apiBase} onChange={e => { persistBase(e.target.value); setSaved(false) }} placeholder="http://127.0.0.1:8765" /></label><label className="form-control"><span className="field-label">Bearer token</span><div className="token-input-wrap"><input type={showToken ? 'text' : 'password'} autoComplete="off" value={token} onChange={e => { persistToken(e.target.value); setSaved(false) }} placeholder="Paste token from cf init" /><button type="button" onClick={() => setShowToken(!showToken)}>{showToken ? 'Hide' : 'Show'}</button></div></label><div className="settings-actions"><button className="button-primary" onClick={() => { persistToken(token); persistBase(apiBase); setSaved(true); onRefresh() }} disabled={busy === 'refresh'}><Check size={15} /> Save and connect</button>{saved && <span className="saved-label"><CheckCircle2 size={14} /> Saved for this tab session</span>}</div><div className="settings-security"><Shield size={15} /><p>The token is stored only in this browser tab's <code>sessionStorage</code>. It is cleared when the session ends. The API must bind to loopback.</p></div></section><section className="panel settings-guide"><span className="panel-kicker">FIRST RUN</span><h2>Start the local service</h2><div className="terminal-steps"><div><span>01</span><code>cf init</code></div><div><span>02</span><code>cf dashboard</code></div><div><span>03</span><p>Paste the token from the printed local token file above.</p></div></div><div className="settings-alert"><AlertCircle size={15} /><span>Do not paste this token into a public page or share it. The dashboard is intended for the same machine as the API.</span></div></section></div>
  </>
}

function ProviderCard({ item }: { item: ProviderStatus }) {
  const statusKey = item.status.toLowerCase().replaceAll('_', '-')
  const isReady = item.status === 'READY'
  const isRestricted = item.status === 'ACCESS_RESTRICTED'
  return <article className="panel provider-card"><div className="provider-card-top"><ProviderLogo name={item.name} /><span className={`status-pill status-${statusKey}`}>{isReady ? <CheckCircle2 size={12} /> : isRestricted ? <LockKeyhole size={12} /> : <AlertCircle size={12} />}{item.status.replaceAll('_', ' ')}</span></div><div className="provider-name-row"><h2>{providerLabel(item.name)}</h2><span className="provider-id">{item.name}</span></div><div className="capability-list">{item.capabilities.map(cap => <span key={cap}>{cap.replaceAll('_', ' ')}</span>)}</div><p className="provider-message">{item.message || (isReady ? 'Provider responded to the most recent health check.' : 'No additional provider message.')}</p><div className="provider-card-foot"><span><span className={`tiny-dot ${isReady ? 'ready' : isRestricted ? 'restricted' : 'off'}`} />{isReady ? 'Available' : isRestricted ? 'Approval required' : 'Not configured'}</span><span>{item.checked_at ? new Date(item.checked_at).toLocaleTimeString() : 'No check time'}</span></div></article>
}

function ProviderLine({ item, compact = false }: { item: ProviderStatus; compact?: boolean }) {
  return <div className={`provider-line ${compact ? 'compact' : ''}`}><ProviderLogo name={item.name} mini /><div className="provider-line-main"><strong>{providerLabel(item.name)}</strong>{!compact && <span>{item.message || item.capabilities.join(', ')}</span>}</div><span className={`status-pill status-${item.status.toLowerCase().replaceAll('_', '-')}`}>{item.status.replaceAll('_', ' ')}</span></div>
}

function ProviderLogo({ name, mini = false }: { name: string; mini?: boolean }) {
  const letter = name === 'brave' ? 'B' : name === 'x_api_v2' ? 'X' : name === 'meta_content_library' ? 'M' : name === 'tiktok_research_api' ? 'T' : 'D'
  return <div className={`provider-logo ${mini ? 'mini' : ''} provider-${letter.toLowerCase()}`}>{letter}</div>
}
function providerLabel(name: string) { return name === 'brave' ? 'Brave Search' : name === 'x_api_v2' ? 'X API v2' : name === 'meta_content_library' ? 'Meta Content Library' : name === 'tiktok_research_api' ? 'TikTok Research API' : name }
function PlatformMark({ platform }: { platform: string }) {
  const label = platform === 'all' ? <Globe2 size={14} /> : platform === 'web' ? <Globe2 size={14} /> : platform === 'instagram' ? '◎' : platform === 'facebook' ? 'f' : platform === 'tiktok' ? '♪' : platform.toUpperCase() === 'X' ? '𝕏' : <Hash size={13} />
  return <span className={`platform-mark pm-${platform}`}>{label}</span>
}
function PlatformBars({ counts }: { counts: Record<string, number> }) {
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1])
  const max = Math.max(1, ...entries.map(([, value]) => value))
  return <div className="bars-chart"><div className="bars-y-axis"><span>{max}</span><span>{Math.ceil(max / 2)}</span><span>0</span></div><div className="bars-area">{entries.map(([name, value]) => <div className="bar-group" key={name}><div className="bar-stack"><span style={{ height: `${Math.max(value / max * 100, 4)}%` }}><b>{value}</b></span></div><small>{name === 'x' ? 'X' : name.toUpperCase()}</small></div>)}</div></div>
}
function EmptyMini({ icon, title, detail, action, onAction }: { icon: React.ReactNode; title: string; detail: string; action?: string; onAction?: () => void }) {
  return <div className="empty-mini"><div className="empty-icon">{icon}</div><div><strong>{title}</strong><p>{detail}</p>{action && <button className="text-action" onClick={onAction}>{action} <ArrowRight size={14} /></button>}</div></div>
}

export default App
