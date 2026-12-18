export type DashboardData = {
  year: string
  summary: {
    total_orders: number
    delivered_orders: number
    item_sales: number
    cancellation_rate: number
  }
  monthly_sales: Array<{ month: string; item_sales: number }>
  top_categories: Array<{ category: string; item_sales: number }>
  order_statuses: Array<{ status: string; orders: number }>
}

export type AssistantResult = {
  status: string
  route: string
  answer: string
  columns?: string[]
  rows?: unknown[][]
  sql?: string
  attempts?: number
  citations?: Array<{ label?: string; chunk_id?: string }>
  order?: Record<string, unknown> | null
}

const api = async <T,>(path: string, options?: RequestInit): Promise<T> => {
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options?.headers },
  })
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = body?.detail
    throw new Error(typeof detail === 'string' ? detail : `Request failed (${response.status})`)
  }
  return body as T
}

export const fetchHealth = () => api<{ status: string; model: string }>('/health')
export const fetchDashboard = (year: string) =>
  api<DashboardData>(`/dashboard?year=${encodeURIComponent(year)}`)
export const askBusinessQuestion = (question: string) =>
  api<AssistantResult>('/bi/ask', {
    method: 'POST',
    body: JSON.stringify({ question }),
  })
export const askSupportQuestion = (question: string, orderId?: string) =>
  api<AssistantResult>('/support/ask', {
    method: 'POST',
    body: JSON.stringify({ question, order_id: orderId || null }),
  })
