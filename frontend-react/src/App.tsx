import { lazy, Suspense, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import {
  Activity,
  ArrowUpRight,
  BarChart3,
  Check,
  ChevronDown,
  CircleHelp,
  ClipboardList,
  Database,
  Headphones,
  LayoutDashboard,
  LoaderCircle,
  MessageSquareText,
  Search,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Truck,
} from 'lucide-react'
import {
  askBusinessQuestion,
  askSupportQuestion,
  fetchDashboard,
  fetchHealth,
  type AssistantResult,
  type DashboardData,
} from './api'

const DashboardCharts = lazy(() => import('./DashboardCharts'))

type Page = 'overview' | 'analytics' | 'support'

const formatNumber = (value: number) => new Intl.NumberFormat('en-US').format(value)
const formatMoney = (value: number) =>
  new Intl.NumberFormat('pt-BR', {
    style: 'currency',
    currency: 'BRL',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value)

function App() {
  const [page, setPage] = useState<Page>('overview')
  const [year, setYear] = useState('all')
  const [dashboard, setDashboard] = useState<DashboardData | null>(null)
  const [dashboardLoading, setDashboardLoading] = useState(true)
  const [dashboardError, setDashboardError] = useState('')
  const [apiOnline, setApiOnline] = useState<boolean | null>(null)
  const [dashboardRefresh, setDashboardRefresh] = useState(0)

  useEffect(() => {
    fetchHealth().then(() => setApiOnline(true)).catch(() => setApiOnline(false))
  }, [])

  useEffect(() => {
    let active = true
    setDashboardLoading(true)
    setDashboardError('')
    fetchDashboard(year)
      .then((data) => {
        if (active) setDashboard(data)
      })
      .catch((error: Error) => {
        if (active) setDashboardError(error.message)
      })
      .finally(() => {
        if (active) setDashboardLoading(false)
      })
    return () => {
      active = false
    }
  }, [year, dashboardRefresh])

  const pageTitle = page === 'overview' ? 'Overview' : page === 'analytics' ? 'Business intelligence' : 'Customer support'

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#" onClick={(event) => { event.preventDefault(); setPage('overview') }}>
          <span className="brand-mark"><ShoppingBag size={21} strokeWidth={2.2} /></span>
          <span className="brand-copy"><strong>Commerce</strong><small>INTELLIGENCE</small></span>
        </a>

        <div className="workspace-label">WORKSPACE</div>
        <nav className="main-nav" aria-label="Main navigation">
          <NavButton active={page === 'overview'} icon={<LayoutDashboard size={18} />} onClick={() => setPage('overview')}>Overview</NavButton>
          <NavButton active={page === 'analytics'} icon={<BarChart3 size={18} />} onClick={() => setPage('analytics')}>Business intelligence</NavButton>
          <NavButton active={page === 'support'} icon={<Headphones size={18} />} onClick={() => setPage('support')}>Customer support</NavButton>
        </nav>

        <div className="sidebar-spacer" />
        <div className="data-note">
          <span className="note-icon"><Database size={16} /></span>
          <strong>Historical dataset</strong>
          <p>Olist Brazil · 2016–2018</p>
          <span className="readonly-tag"><ShieldCheck size={13} /> Read-only access</span>
        </div>
        <div className="profile">
          <div className="avatar">EC</div>
          <div className="profile-copy"><strong>Analytics workspace</strong><small>Local environment</small></div>
          <ChevronDown size={16} className="muted" />
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><strong>{pageTitle}</strong></div>
          <div className="topbar-actions">
            <span className={`connection ${apiOnline ? 'online' : apiOnline === false ? 'offline' : ''}`}>
              <span className="connection-dot" />{apiOnline ? 'API connected' : apiOnline === false ? 'API offline' : 'Connecting'}
            </span>
            <span className="topbar-divider" />
            <span className="avatar avatar-small">AZ</span>
          </div>
        </header>

        {page === 'overview' && (
          <DashboardPage
            data={dashboard}
            loading={dashboardLoading}
            error={dashboardError}
            year={year}
            onYearChange={setYear}
            onRetry={() => setDashboardRefresh((current) => current + 1)}
            onOpenAnalytics={() => setPage('analytics')}
          />
        )}
        {page === 'analytics' && <AnalyticsPage />}
        {page === 'support' && <SupportPage />}
      </main>
    </div>
  )
}

function NavButton({ active, icon, onClick, children }: { active: boolean; icon: ReactNode; onClick: () => void; children: ReactNode }) {
  return (
    <button className={`nav-item ${active ? 'active' : ''}`} onClick={onClick}>
      {icon}<span>{children}</span>{active && <span className="nav-active-mark" />}
    </button>
  )
}

function PageHeading({ eyebrow, title, description, children }: { eyebrow: string; title: string; description: string; children?: ReactNode }) {
  return (
    <div className="page-heading">
      <div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>
      {children && <div className="heading-actions">{children}</div>}
    </div>
  )
}

function DashboardPage({
  data, loading, error, year, onYearChange, onRetry, onOpenAnalytics,
}: {
  data: DashboardData | null
  loading: boolean
  error: string
  year: string
  onYearChange: (year: string) => void
  onRetry: () => void
  onOpenAnalytics: () => void
}) {
  return (
    <div className="page-content">
      <PageHeading eyebrow="YOUR BUSINESS AT A GLANCE" title="Good morning, Aziz" description="Here’s what’s happening across your historical commerce data.">
        <label className="filter-select"><span>Period</span><select value={year} onChange={(event) => onYearChange(event.target.value)}><option value="all">All years</option><option value="2016">2016</option><option value="2017">2017</option><option value="2018">2018</option></select><ChevronDown size={15} /></label>
        <button className="button button-primary" onClick={onOpenAnalytics}><Sparkles size={16} /> Ask your data</button>
      </PageHeading>

      {error && <ErrorBanner message={error} onRetry={onRetry} />}
      <section className="metrics-grid" aria-label="Business metrics">
        <MetricCard title="Total orders" value={data ? formatNumber(data.summary.total_orders) : '--'} detail="All recorded order statuses" icon={<ShoppingBag size={19} />} tone="blue" loading={loading} />
        <MetricCard title="Delivered orders" value={data ? formatNumber(data.summary.delivered_orders) : '--'} detail={data ? `${((data.summary.delivered_orders / Math.max(data.summary.total_orders, 1)) * 100).toFixed(1)}% of total orders` : 'Historical order volume'} icon={<Truck size={19} />} tone="green" loading={loading} />
        <MetricCard title="Valid item sales" value={data ? formatMoney(data.summary.item_sales) : '--'} detail="BRL · excludes canceled/unavailable" icon={<BarChart3 size={19} />} tone="purple" loading={loading} />
        <MetricCard title="Cancellation rate" value={data ? `${Number(data.summary.cancellation_rate).toFixed(2)}%` : '--'} detail="Share of all recorded orders" icon={<Activity size={19} />} tone="orange" loading={loading} />
      </section>

      <Suspense fallback={<div className="chart-grid"><article className="panel sales-panel"><ChartSkeleton /></article><article className="panel status-panel"><ChartSkeleton /></article></div>}>
        <DashboardCharts data={data} loading={loading} onExplore={onOpenAnalytics} />
      </Suspense>
      <p className="data-disclaimer">Historical Olist public dataset · 2016–2018 · Simulated policy documents are for this capstone project only.</p>
    </div>
  )
}

function MetricCard({ title, value, detail, icon, tone, loading }: { title: string; value: string; detail: string; icon: ReactNode; tone: string; loading: boolean }) {
  return (
    <article className="metric-card">
      <div className="metric-top"><span>{title}</span><span className={`metric-icon ${tone}`}>{icon}</span></div>
      <strong className={`metric-value ${loading ? 'skeleton-text' : ''}`}>{value}</strong>
      <div className="metric-detail">{detail}</div>
      <div className={`metric-accent ${tone}`} />
    </article>
  )
}

function AnalyticsPage() {
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState<AssistantResult | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!question.trim()) return
    setLoading(true)
    setError('')
    setResult(null)
    try {
      setResult(await askBusinessQuestion(question.trim()))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The query could not be completed.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="page-content">
      <PageHeading eyebrow="ASK YOUR DATA" title="Business intelligence" description="Explore historical business performance with natural-language, read-only queries." />
      <div className="query-layout">
        <section className="panel query-panel">
          <div className="panel-heading"><div><h2>Ask a business question</h2><p>Be specific about the metric, group, and time period you want.</p></div><span className="safe-label"><ShieldCheck size={14} /> Read-only</span></div>
          <form onSubmit={submit}>
            <label className="field-label" htmlFor="bi-question">Your question</label>
            <textarea id="bi-question" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="e.g. What were the top 10 product categories by sales?" rows={4} maxLength={2000} />
            <div className="query-form-footer"><span>{question.length}/2000 characters</span><button className="button button-primary" disabled={loading || question.trim().length < 3}>{loading ? <LoaderCircle className="spin" size={16} /> : <Search size={16} />}{loading ? 'Analyzing…' : 'Run analysis'}</button></div>
          </form>
          <div className="suggestions"><span>Try asking</span>{['How many orders are recorded?', 'What are the top 10 product categories by sales?', 'What percentage of orders were canceled?'].map((sample) => <button key={sample} onClick={() => setQuestion(sample)}>{sample}<ArrowUpRight size={13} /></button>)}</div>
        </section>
        <aside className="query-aside">
          <div className="aside-icon"><Database size={18} /></div>
          <h3>Grounded in your data</h3>
          <p>Answers come from the historical Olist database (2016–2018), not live store data.</p>
          <div className="aside-rule" />
          <div className="aside-bullet"><Check size={15} /> Read-only SQL validation</div>
          <div className="aside-bullet"><Check size={15} /> Approved tables and views</div>
          <div className="aside-bullet"><Check size={15} /> Results shown with SQL</div>
        </aside>
      </div>
      {error && <ErrorBanner message={error} />}
      {loading && <LoadingPanel label="Building and checking a read-only query…" />}
      {result && <ResultPanel result={result} />}
    </div>
  )
}

function SupportPage() {
  const [question, setQuestion] = useState('')
  const [orderId, setOrderId] = useState('')
  const [result, setResult] = useState<AssistantResult | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!question.trim()) {
      setError('Enter the customer question first.')
      return
    }
    if (orderId && !/^[0-9a-f]{32}$/i.test(orderId.trim())) {
      setError('An order ID must contain exactly 32 hexadecimal characters.')
      return
    }
    setLoading(true)
    setError('')
    setResult(null)
    try {
      setResult(await askSupportQuestion(question.trim(), orderId.trim() || undefined))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The support answer could not be completed.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="page-content">
      <PageHeading eyebrow="CUSTOMER CARE" title="Customer support" description="Answer policy questions with citations, or check an order against the applicable policy." />
      <div className="support-layout">
        <section className="panel support-panel">
          <div className="support-intro"><div className="support-large-icon"><Headphones size={23} /></div><div><h2>How can we help?</h2><p>Ask about delivery, refunds, returns, cancellations, or payments.</p></div></div>
          <form onSubmit={submit}>
            <label className="field-label" htmlFor="support-order">Order ID <span className="optional">(optional)</span></label>
            <input id="support-order" value={orderId} onChange={(event) => setOrderId(event.target.value)} placeholder="32-character order ID" maxLength={32} />
            <label className="field-label question-label" htmlFor="support-question">Customer question</label>
            <textarea id="support-question" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="e.g. Is the freight refundable because the delivery was late?" rows={4} maxLength={2000} />
            {error && <div className="inline-error">{error}</div>}
            <div className="query-form-footer"><span>Order facts are retrieved from historical data</span><button className="button button-primary" disabled={loading || !question.trim()}>{loading ? <LoaderCircle className="spin" size={16} /> : <MessageSquareText size={16} />}{loading ? 'Checking…' : 'Get support answer'}</button></div>
          </form>
          <div className="suggestions"><span>Example questions</span>{['When is the freight value refunded?', 'How long does a refund take for boleto?', 'Can I cancel an order that is already shipped?'].map((sample) => <button key={sample} onClick={() => setQuestion(sample)}>{sample}<ArrowUpRight size={13} /></button>)}</div>
        </section>
        <aside className="support-note">
          <div className="note-icon-large"><ClipboardList size={20} /></div>
          <h3>Evidence-led answers</h3>
          <p>When available, answers include policy document citations and order facts so you can review the evidence.</p>
          <div className="support-note-divider" />
          <span><ShieldCheck size={15} /> This assistant cannot change orders or payments.</span>
          <span><CircleHelp size={15} /> Policies are simulated capstone material.</span>
        </aside>
      </div>
      {loading && <LoadingPanel label="Checking order facts and policy evidence…" />}
      {result && <ResultPanel result={result} />}
    </div>
  )
}

function ResultPanel({ result }: { result: AssistantResult }) {
  const [showSql, setShowSql] = useState(false)
  return (
    <section className="panel result-panel">
      <div className="panel-heading"><div><div className="eyebrow">ASSISTANT RESPONSE</div><h2>Answer</h2></div><span className={`result-status ${result.status === 'ok' ? 'success' : 'neutral'}`}><span />{capitalize(result.status)}</span></div>
      <p className="result-answer">{result.answer || 'No answer was returned.'}</p>
      {result.rows?.length && result.columns?.length ? <div className="result-table-wrap"><table><thead><tr>{result.columns.map((column) => <th key={column}>{column.replaceAll('_', ' ')}</th>)}</tr></thead><tbody>{result.rows.map((row, rowIndex) => <tr key={rowIndex}>{row.map((value, cellIndex) => <td key={cellIndex}>{value === null ? '—' : String(value)}</td>)}</tr>)}</tbody></table></div> : null}
      {result.order && <details className="facts-details"><summary><Truck size={15} /> Retrieved order facts</summary><pre>{JSON.stringify(result.order, null, 2)}</pre></details>}
      {result.citations?.length ? <div className="citation-list"><strong><ClipboardList size={15} /> Policy sources</strong>{result.citations.map((citation, index) => <span key={`${citation.chunk_id || citation.label}-${index}`}>{citation.label || citation.chunk_id || 'Policy source'}</span>)}</div> : null}
      {result.sql && <div className="sql-details"><button className="text-button" onClick={() => setShowSql((current) => !current)}>{showSql ? 'Hide SQL' : 'View SQL used'}<ChevronDown size={14} className={showSql ? 'rotate' : ''} /></button>{showSql && <pre>{result.sql}</pre>}</div>}
    </section>
  )
}

function ErrorBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return <div className="error-banner"><CircleHelp size={17} /><div><strong>Couldn’t load this data</strong><span>{message}</span></div>{onRetry && <button onClick={onRetry}>Retry</button>}</div>
}

function LoadingPanel({ label }: { label: string }) {
  return <div className="loading-panel"><LoaderCircle className="spin" size={19} />{label}</div>
}

function ChartSkeleton() {
  return <div className="chart-skeleton"><span /><span /><span /><span /><span /><span /></div>
}

function capitalize(value: string) {
  return value ? value[0].toUpperCase() + value.slice(1).replaceAll('_', ' ') : value
}

export default App
