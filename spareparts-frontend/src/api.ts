import axios from 'axios'

const API_BASE =
  import.meta.env.VITE_API_BASE ??
  (import.meta.env.DEV || (typeof window !== 'undefined' && window.location.port === '3000') ? '/api' : '')
const TOKEN_KEY = 'sf_token'

export const getStoredToken = (): string | null => {
  try {
    return localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export const setStoredToken = (token: string | null, remember = true) => {
  try {
    localStorage.removeItem(TOKEN_KEY)
    sessionStorage.removeItem(TOKEN_KEY)
    if (token) {
      if (remember) localStorage.setItem(TOKEN_KEY, token)
      else sessionStorage.setItem(TOKEN_KEY, token)
    }
  } catch {
    // ignore storage errors
  }
}

const api = axios.create({
  baseURL: API_BASE,
  headers: { 'Content-Type': 'application/json' },
})

api.interceptors.request.use((config) => {
  const token = getStoredToken()
  if (token) {
    config.headers = config.headers || {}
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

const qs = (params: Record<string, string | undefined | null>) => {
  const sp = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') sp.set(k, v)
  })
  const s = sp.toString()
  return s ? `?${s}` : ''
}

export const authAPI = {
  status: () => api.get('/auth/status'),
  login: (email: string, password: string) => api.post('/auth/login', { email, password }),
  logout: () => api.post('/auth/logout'),
  register: (email: string, full_name: string, password: string, confirm_password?: string) =>
    api.post('/auth/register', { email, full_name, password, confirm_password }),
  me: () => api.get('/auth/me'),
  google: (credential?: string) => api.post('/auth/google', credential ? { credential } : {}),
  forgotPassword: () => api.post('/auth/forgot-password'),
}

export const partsAPI = {
  list: () => api.get('/parts/'),
  get: (code: string) => api.get(`/parts/${encodeURIComponent(code)}`),
  suggest: (q: string) => api.get(`/parts/suggest${qs({ q })}`),
  search: (q: string, machineId?: string) => api.get(`/parts/search/query${qs({ q, machine_id: machineId })}`),
  suppliers: (code: string) => api.get(`/parts/${encodeURIComponent(code)}/suppliers`),
  compatibility: (code: string) => api.get(`/parts/${encodeURIComponent(code)}/compatibility`),
}

export const forecastAPI = {
  get: (code: string, asOf?: string) => api.get(`/forecast/${encodeURIComponent(code)}${qs({ as_of: asOf })}`),
}

export const stockoutAPI = {
  get: (code: string, asOf?: string) => api.get(`/stockout/${encodeURIComponent(code)}${qs({ as_of: asOf })}`),
}

export const overstockAPI = {
  all: (asOf?: string) => api.get(`/overstock/${qs({ as_of: asOf })}`),
  get: (code: string, asOf?: string) => api.get(`/overstock/${encodeURIComponent(code)}${qs({ as_of: asOf })}`),
}

export const ordersAPI = {
  list: () => api.get('/orders/'),
  draft: (data: any) => api.post('/orders/draft', data),
  edit: (poId: string, data: { qty?: number; supplier_id?: string; notes?: string }) =>
    api.patch(`/orders/${encodeURIComponent(poId)}`, data),
  approve: (poId: string, data: any) => api.post(`/orders/${encodeURIComponent(poId)}/approve`, data),
  audit: (poId: string) => api.get(`/orders/${encodeURIComponent(poId)}/audit`),
}

export const partRequestsAPI = {
  list: () => api.get('/part-requests/'),
  create: (data: { part_code: string; machine_id: string; qty: number; needed_by_date: string; reason: string }) =>
    api.post('/part-requests/', data),
  createDraft: (requestId: string, data: { supplier_id: string; qty?: number; order_type?: string; notes?: string }) =>
    api.post(`/part-requests/${encodeURIComponent(requestId)}/create-draft`, data),
  reject: (requestId: string, data: { notes?: string }) =>
    api.post(`/part-requests/${encodeURIComponent(requestId)}/reject`, data),
}

export const whatifAPI = {
  analyze: (code: string, data: any, asOf?: string) => api.post(`/whatif/${encodeURIComponent(code)}${qs({ as_of: asOf })}`, data),
}

export const suppliersAPI = {
  list: () => api.get('/suppliers/'),
  performance: (id: string, asOf?: string) => api.get(`/suppliers/${encodeURIComponent(id)}/performance${qs({ as_of: asOf })}`),
  parts: (id: string) => api.get(`/suppliers/${encodeURIComponent(id)}/parts`),
  orders: (id: string) => api.get(`/suppliers/${encodeURIComponent(id)}/orders`),
  compare: (code: string) => api.get(`/suppliers/compare${qs({ part_code: code })}`),
}

export const dashboardAPI = {
  summary: (asOf?: string) => api.get(`/dashboard/${qs({ as_of: asOf })}`),
}

export const anomaliesAPI = {
  list: (asOf?: string) => api.get(`/anomalies/${qs({ as_of: asOf })}`),
}

export const urgentAPI = {
  evaluate: (data: any) => api.post('/urgent/evaluate', data),
  problemStatementScenario: () => api.get('/urgent/problem-statement-scenario'),
}

export const docsAPI = {
  list: (asOf?: string) => api.get(`/docs-rag/${qs({ as_of: asOf })}`),
  query: (query: string, asOf?: string, includeSuperseded = false) =>
    api.post('/docs-rag/query', { query, as_of: asOf, include_superseded: includeSuperseded }),
}

export const assistantAPI = {
  mode: () => api.get('/assistant/mode'),
  coordinate: (data: { query: string; as_of?: string; part_code?: string; machine_id?: string }) =>
    api.post('/assistant/coordinate', data),
  parseMessage: (message: string, message_type: 'maintenance' | 'supplier', as_of?: string) =>
    api.post('/assistant/parse-message', { message, message_type, as_of }),
}

export const notificationsAPI = {
  list: (asOf?: string) => api.get(`/notifications/${qs({ as_of: asOf })}`),
}

export const importAPI = {
  tables: () => api.get('/import/tables'),
  uploadCsv: (table: string, file: File) => {
    const fd = new FormData()
    fd.append('table', table)
    fd.append('file', file)
    return api.post('/import/csv', fd, { headers: { 'Content-Type': 'multipart/form-data' } })
  },
}

export const usersAPI = {
  list: () => api.get('/users/'),
  updateRole: (userId: number, role: string) => api.patch(`/users/${userId}/role`, { role }),
  updateStatus: (userId: number, account_status: 'Approved' | 'Rejected', role?: string) =>
    api.patch(`/users/${userId}/status`, { account_status, role }),
  audit: () => api.get('/users/audit'),
}
