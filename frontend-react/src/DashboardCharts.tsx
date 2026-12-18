import {
  ArrowUpRight,
  BarChart3,
  CircleHelp,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { DashboardData } from './api'

const statusColors: Record<string, string> = {
  delivered: '#1f9d78',
  shipped: '#5797f7',
  processing: '#f4ad48',
  canceled: '#ef6b6b',
  unavailable: '#a3aab8',
}

const formatNumber = (value: number) => new Intl.NumberFormat('en-US').format(value)
const formatMoney = (value: number) =>
  new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL', maximumFractionDigits: 0 }).format(value)
const formatMonth = (value: string) =>
  new Intl.DateTimeFormat('en', { month: 'short', year: '2-digit' }).format(new Date(`${value}-01T00:00:00`))
const capitalize = (value: string) =>
  value ? value[0].toUpperCase() + value.slice(1).replaceAll('_', ' ') : value

export default function DashboardCharts({
  data,
  loading,
  onExplore,
}: {
  data: DashboardData | null
  loading: boolean
  onExplore: () => void
}) {
  return (
    <>
      <section className="chart-grid">
        <article className="panel sales-panel">
          <div className="panel-heading"><div><h2>Sales over time</h2><p>Monthly valid item sales, Brazilian reais</p></div><span className="chart-legend"><i /> Item sales</span></div>
          <div className="chart-area">
            {loading ? <ChartSkeleton /> : data?.monthly_sales.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data.monthly_sales} margin={{ top: 10, right: 12, bottom: 0, left: 0 }}>
                  <defs><linearGradient id="salesFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#6487f5" stopOpacity={0.22} /><stop offset="95%" stopColor="#6487f5" stopOpacity={0.015} /></linearGradient></defs>
                  <CartesianGrid vertical={false} stroke="#edf0f5" />
                  <XAxis dataKey="month" tickFormatter={formatMonth} tickLine={false} axisLine={false} minTickGap={30} tick={{ fill: '#9299a8', fontSize: 11 }} />
                  <YAxis tickFormatter={(value: number) => `${Math.round(value / 1000)}k`} tickLine={false} axisLine={false} width={42} tick={{ fill: '#9299a8', fontSize: 11 }} />
                  <Tooltip formatter={(value) => [formatMoney(Number(value)), 'Item sales']} labelFormatter={(label) => formatMonth(String(label))} contentStyle={{ borderRadius: 12, border: '1px solid #e8ebf2', boxShadow: '0 8px 24px #17203312' }} />
                  <Area type="monotone" dataKey="item_sales" stroke="#6487f5" strokeWidth={2.5} fill="url(#salesFill)" activeDot={{ r: 5, strokeWidth: 0 }} />
                </AreaChart>
              </ResponsiveContainer>
            ) : <EmptyChart message="No sales data is available for this period." />}
          </div>
        </article>
        <article className="panel status-panel">
          <div className="panel-heading"><div><h2>Order status</h2><p>Orders by current recorded status</p></div><button className="icon-button" aria-label="Status information" title="Historical dataset status breakdown"><CircleHelp size={17} /></button></div>
          <div className="status-chart">
            {loading ? <ChartSkeleton /> : data?.order_statuses.length ? (
              <>
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart><Pie data={data.order_statuses} dataKey="orders" nameKey="status" innerRadius={62} outerRadius={87} paddingAngle={3} stroke="none">{data.order_statuses.map((entry) => <Cell key={entry.status} fill={statusColors[entry.status] || '#8b94a7'} />)}</Pie><Tooltip formatter={(value) => [formatNumber(Number(value)), 'Orders']} /></PieChart>
                </ResponsiveContainer>
                <div className="donut-center"><strong>{formatNumber(data.summary.total_orders)}</strong><span>orders</span></div>
              </>
            ) : <EmptyChart message="No status data available." />}
          </div>
          <div className="status-legend">{data?.order_statuses.slice(0, 4).map((item) => <div className="status-row" key={item.status}><span className="status-name"><i style={{ background: statusColors[item.status] || '#8b94a7' }} />{capitalize(item.status)}</span><strong>{formatNumber(item.orders)}</strong></div>)}</div>
        </article>
      </section>

      <section className="lower-grid">
        <article className="panel categories-panel">
          <div className="panel-heading"><div><h2>Top product categories</h2><p>Ranked by valid item sales</p></div><button className="text-button" onClick={onExplore}>Explore <ArrowUpRight size={14} /></button></div>
          {loading ? <ChartSkeleton /> : data?.top_categories.length ? (
            <div className="category-chart">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.top_categories} layout="vertical" margin={{ top: 2, right: 10, bottom: 0, left: 10 }}>
                  <CartesianGrid horizontal={false} stroke="#edf0f5" />
                  <XAxis type="number" hide />
                  <YAxis type="category" dataKey="category" width={150} tickLine={false} axisLine={false} tick={{ fill: '#626b7e', fontSize: 11 }} tickFormatter={(value: string) => value.replaceAll('_', ' ')} />
                  <Tooltip formatter={(value) => [formatMoney(Number(value)), 'Item sales']} cursor={{ fill: '#f5f7fc' }} />
                  <Bar dataKey="item_sales" fill="#6d8bf4" radius={[0, 6, 6, 0]} barSize={15} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <EmptyChart message="No category data available." />}
        </article>
        <article className="insight-card">
          <div className="insight-icon"><Sparkles size={19} /></div>
          <div className="eyebrow">DATA EXPLORER</div>
          <h2>Have a question about your business?</h2>
          <p>Ask in plain language. Get a clear answer, the result table, and the read-only SQL behind it.</p>
          <button className="button button-dark" onClick={onExplore}>Ask a question <ArrowUpRight size={15} /></button>
          <div className="insight-foot"><ShieldCheck size={14} /> Your queries are read-only</div>
          <span className="insight-chart-icon"><BarChart3 size={34} /></span>
        </article>
      </section>
    </>
  )
}

function ChartSkeleton() {
  return <div className="chart-skeleton"><span /><span /><span /><span /><span /><span /></div>
}

function EmptyChart({ message }: { message: string }) {
  return <div className="empty-chart"><CircleHelp size={19} /><span>{message}</span></div>
}
