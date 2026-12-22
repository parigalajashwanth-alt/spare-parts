import { useEffect, useRef, useState } from 'react'
import './App.css'
import { authAPI, getStoredToken, notificationsAPI, partsAPI, setStoredToken } from './api'
import PartSuggestList, { PartSuggestion } from './components/PartSuggestList'
import {
  IconBell,
  IconBox,
  IconCart,
  IconChart,
  IconHome,
  IconSearch,
  IconSettings,
  IconSparkle,
  IconTrend,
  IconUsers,
  SpareFlowLogo,
} from './components/Icons'
import Dashboard from './pages/Dashboard'
import Inventory from './pages/Inventory'
import PartDetails from './pages/PartDetails'
import Forecast from './pages/Forecast'
import Procurement from './pages/Procurement'
import PartSearch from './pages/PartSearch'
import Suppliers from './pages/Suppliers'
import Analytics from './pages/Analytics'
import Settings from './pages/Settings'
import AIAssistant from './pages/AIAssistant'
import Login from './pages/Login'
import ManageUsers from './pages/ManageUsers'

type Page =
  | 'dashboard'
  | 'inventory'
  | 'parts'
  | 'forecast'
  | 'procurement'
  | 'search'
  | 'suppliers'
  | 'analytics'
  | 'settings'
  | 'users'
  | 'assistant'
  | 'login'

const VALID_PAGES = new Set<Page>([
  'dashboard', 'inventory', 'parts', 'forecast', 'procurement',
  'search', 'suppliers', 'analytics', 'settings', 'users', 'assistant', 'login',
])

function parseHash(): { page: Page; part: string | null } {
  const h = window.location.hash.replace(/^#\/?/, '')
  const [seg, arg] = h.split('/')
  if (seg === 'parts' && arg) return { page: 'parts', part: decodeURIComponent(arg) }
  if (VALID_PAGES.has(seg as Page)) return { page: seg as Page, part: null }
  return { page: 'dashboard', part: null }
}

export default function App() {
  const initial = parseHash()
  const [page, setPage] = useState<Page>(initial.page)
  const [selectedPart, setSelectedPart] = useState<string | null>(initial.part)
  const [asOfDate, setAsOfDate] = useState<string>('2026-12-22')
  const [user, setUser] = useState<any>(null)
  const [authChecking, setAuthChecking] = useState<boolean>(() => Boolean(getStoredToken()))
  const [notifData, setNotifData] = useState<{ count: number; alerts: any[] }>({ count: 0, alerts: [] })
  const [showNotifs, setShowNotifs] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [globalSearch, setGlobalSearch] = useState('')
  const [topSuggests, setTopSuggests] = useState<PartSuggestion[]>([])
  const topSuggestSeq = useRef(0)

  const handleTopSearchChange = (val: string) => {
    setGlobalSearch(val)
    const seq = ++topSuggestSeq.current
    if (!val.trim()) {
      setTopSuggests([])
      return
    }
    partsAPI.suggest(val.trim())
      .then((res) => {
        if (seq === topSuggestSeq.current) setTopSuggests(res.data || [])
      })
      .catch(() => {
        if (seq === topSuggestSeq.current) setTopSuggests([])
      })
  }

  useEffect(() => {
    if (getStoredToken()) {
      authAPI.me()
        .then(res => setUser(res.data))
        .catch(() => setStoredToken(null))
        .finally(() => setAuthChecking(false))
    } else {
      setAuthChecking(false)
    }
  }, [])

  useEffect(() => {
    const onHash = () => {
      const next = parseHash()
      setPage(next.page)
      setSelectedPart(next.part)
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    if (!user || user.account_status !== 'Approved' || user.role === 'Requester') return
    notificationsAPI.list(asOfDate)
      .then(res => setNotifData({ count: res.data.count, alerts: res.data.alerts || [] }))
      .catch(() => {})
  }, [asOfDate, page, user])

  const navigate = (nextPage: Page | string, partCode?: string | null) => {
    const target = (VALID_PAGES.has(nextPage as Page) ? nextPage : 'dashboard') as Page
    const hash = target === 'parts' && partCode ? `#/parts/${encodeURIComponent(partCode)}` : `#/${target}`
    if (window.location.hash !== hash) {
      window.location.hash = hash
    } else {
      setPage(target)
      if (partCode !== undefined) setSelectedPart(partCode)
    }
    setSidebarOpen(false)
    setShowNotifs(false)
  }

  const handleSelectPart = (code: string) => {
    setSelectedPart(code)
    navigate('parts', code)
  }

  const isRequester = user?.role === 'Requester'
  const menuItems: { id: Page; label: string; icon: JSX.Element }[] = isRequester
    ? [
        { id: 'search', label: 'Part Search', icon: <IconSearch /> },
        { id: 'inventory', label: 'Parts & Stock', icon: <IconBox /> },
        { id: 'procurement', label: 'My Requests', icon: <IconCart /> },
      ]
    : [
        { id: 'dashboard', label: 'Dashboard', icon: <IconHome /> },
        { id: 'inventory', label: 'Parts & Stock', icon: <IconBox /> },
        { id: 'forecast', label: 'Expected Demand', icon: <IconTrend /> },
        { id: 'procurement', label: 'Orders & Urgent Requests', icon: <IconCart /> },
        { id: 'search', label: 'Part Search', icon: <IconSearch /> },
        { id: 'suppliers', label: 'Suppliers', icon: <IconUsers /> },
        { id: 'analytics', label: 'Too Much Stock & Checks', icon: <IconChart /> },
        ...(user?.role === 'Admin' ? [{ id: 'users' as Page, label: 'Manage Users', icon: <IconUsers /> }] : []),
        { id: 'settings', label: 'Data & Rules', icon: <IconSettings /> },
      ]

  if (authChecking) {
    return (
      <div className="sf-shell" style={{ alignItems: 'center', justifyContent: 'center' }}>
        <div className="loading">Checking session...</div>
      </div>
    )
  }

  if (!user || page === 'login') {
    return (
      <div className="sf-shell" style={{ flexDirection: 'column', justifyContent: 'center' }}>
        <Login
          onAuth={(u) => { setUser(u); navigate(u.role === 'Requester' ? 'search' : 'dashboard') }}
        />
        <footer className="sf-footer" style={{ justifyContent: 'center' }}>
          <span>SpareFlow · Predict · Procure · Perform · support@spareflow.example</span>
        </footer>
      </div>
    )
  }

  if (user.account_status && user.account_status !== 'Approved') {
    return (
      <div className="sf-shell" style={{ flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '24px' }}>
        <div className="card" style={{ maxWidth: '460px', width: '100%', textAlign: 'center' }}>
          <SpareFlowLogo size={40} />
          <h2 style={{ marginTop: '12px' }}>
            {user.account_status === 'Rejected' ? 'Account Rejected' : 'Waiting for Approval'}
          </h2>
          <p style={{ fontSize: '14px', color: 'var(--text-muted)', marginBottom: '16px' }}>
            {user.account_status === 'Rejected'
              ? 'Your account request was rejected by the Admin.'
              : 'Your account is waiting for Admin approval.'}
          </p>
          <button
            type="button"
            className="btn-outline"
            onClick={() => { setStoredToken(null); setUser(null); navigate('login') }}
          >
            Sign Out
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="sf-shell">
      <div className={`sf-backdrop ${sidebarOpen ? 'open' : ''}`} onClick={() => setSidebarOpen(false)} />

      <aside className={`sf-sidebar ${sidebarOpen ? 'open' : ''}`} aria-label="Primary navigation">
        <div className="sf-brand">
          <SpareFlowLogo size={34} />
          <div>
            <div className="sf-brand-name">SpareFlow</div>
            <div className="sf-brand-tag">Predict · Procure · Perform</div>
          </div>
        </div>

        <nav className="sf-nav-list">
          {menuItems.map(item => {
            const isActive = page === item.id || (item.id === 'inventory' && page === 'parts')
            return (
              <button
                key={item.id}
                onClick={() => navigate(item.id)}
                className={`sf-nav-item ${isActive ? 'active' : ''}`}
              >
                {item.icon}
                <span>{item.label}</span>
              </button>
            )
          })}
        </nav>

        <button
          onClick={() => navigate('assistant')}
          className={`sf-ai-pin ${page === 'assistant' ? 'active' : ''}`}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <IconSparkle size={18} />
            <div>
              <div style={{ fontWeight: 700, fontSize: '13.5px' }}>AI Helper</div>
              <div style={{ fontSize: '11px', opacity: 0.8 }}>Ask a question...</div>
            </div>
          </div>
          <span>›</span>
        </button>
      </aside>

      <div className="sf-content-wrap">
        <header className="sf-topbar">
          <div className="sf-topbar-left">
            <button type="button" className="sf-menu-btn" onClick={() => setSidebarOpen(!sidebarOpen)} aria-label="Toggle menu">
              ☰
            </button>
            <div className="sf-search-box" style={{ position: 'relative' }}>
              <IconSearch size={15} color="#64748B" />
              <input
                value={globalSearch}
                onChange={(e) => handleTopSearchChange(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') {
                    setTopSuggests([])
                  } else if (e.key === 'Enter' && globalSearch.trim()) {
                    setTopSuggests([])
                    navigate('search')
                  }
                }}
                onBlur={() => setTimeout(() => setTopSuggests([]), 120)}
                placeholder="Search parts or suppliers..."
                aria-label="Global search"
              />
              <PartSuggestList
                suggestions={topSuggests}
                onSelect={(item) => {
                  setGlobalSearch('')
                  setTopSuggests([])
                  handleSelectPart(item.part_code)
                }}
              />
            </div>
          </div>

          <div className="sf-topbar-right">
            <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--text-muted)', fontWeight: 600 }}>
              <span>View data as of</span>
              <input
                type="date"
                value={asOfDate}
                onChange={(e) => setAsOfDate(e.target.value || '2026-12-22')}
                aria-label="View data as of"
                style={{ padding: '6px 10px', fontSize: '12.5px' }}
              />
            </label>

            {!isRequester && (
            <div style={{ position: 'relative' }}>
              <button
                type="button"
                className="sf-icon-btn"
                onClick={() => setShowNotifs(!showNotifs)}
                aria-label="Notifications"
              >
                <IconBell size={16} />
                {notifData.count > 0 && <span className="sf-notif-dot">{notifData.count}</span>}
              </button>

              {showNotifs && (
                <div className="sf-notif-popover">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                    <strong style={{ fontSize: '13px', color: 'var(--cocoa-brown)' }}>Alerts &amp; Reminders ({notifData.count})</strong>
                    <button type="button" className="btn-outline" onClick={() => setShowNotifs(false)} style={{ padding: '2px 8px', fontSize: '11px' }}>Close</button>
                  </div>
                  <p style={{ fontSize: '11.5px', color: 'var(--text-muted)', marginBottom: '8px' }}>
                    Click an alert below to open the part details and take action.
                  </p>
                  {notifData.alerts.length === 0 ? (
                    <p style={{ fontSize: '12px', color: 'var(--text-muted)' }}>No alerts right now.</p>
                  ) : (
                    notifData.alerts.slice(0, 8).map(al => (
                      <div
                        key={al.id}
                        style={{ padding: '8px', borderBottom: '1px solid #EEF3F8', fontSize: '12px', cursor: 'pointer' }}
                        onClick={() => al.part_code && !al.part_code.includes(',') && handleSelectPart(al.part_code)}
                      >
                        <div style={{ fontWeight: 600, color: al.severity === 'HIGH' ? 'var(--danger)' : 'var(--warn)' }}>{al.title}</div>
                        <div style={{ color: 'var(--text-muted)' }}>{al.message}</div>
                      </div>
                    ))
                  )}
                </div>
              )}
            </div>
            )}

            {user ? (
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <span style={{ fontSize: '12.5px', fontWeight: 600, color: 'var(--cocoa-brown)' }}>
                  {user.full_name} <span className="badge badge-low">{user.role}</span>
                </span>
                <button
                  type="button"
                  className="btn-outline"
                  onClick={() => {
                    authAPI.logout().catch(() => {})
                    setStoredToken(null)
                    setUser(null)
                    navigate('login')
                  }}
                  style={{ padding: '6px 10px', fontSize: '12px' }}
                >
                  Logout
                </button>
              </div>
            ) : (
              <button type="button" onClick={() => navigate('login')} style={{ padding: '7px 14px', fontSize: '12.5px' }}>
                Sign In
              </button>
            )}
          </div>
        </header>

        <main className="sf-main">
          {isRequester && ['dashboard', 'forecast', 'suppliers', 'analytics', 'settings', 'users'].includes(page) ? (
            <div className="card">
              <h2>Access Restricted</h2>
              <p style={{ fontSize: '13.5px', color: 'var(--text-muted)', marginBottom: '12px' }}>
                Requester accounts can only view Part Search, Parts &amp; Stock availability, My Requests, and AI Helper.
              </p>
              <button onClick={() => navigate('search')}>Go to Part Search →</button>
            </div>
          ) : (
            <>
              {page === 'dashboard' && <Dashboard asOfDate={asOfDate} onSelectPart={handleSelectPart} onNavigate={navigate} />}
              {page === 'inventory' && <Inventory onSelectPart={handleSelectPart} />}
              {page === 'parts' && <PartDetails partCode={selectedPart} asOfDate={asOfDate} user={user} onSelectPart={handleSelectPart} onBack={() => navigate('inventory')} />}
              {page === 'forecast' && <Forecast asOfDate={asOfDate} />}
              {page === 'procurement' && <Procurement asOfDate={asOfDate} user={user} />}
              {page === 'search' && <PartSearch onSelectPart={handleSelectPart} />}
              {page === 'suppliers' && <Suppliers asOfDate={asOfDate} />}
              {page === 'analytics' && <Analytics asOfDate={asOfDate} onSelectPart={handleSelectPart} />}
              {page === 'settings' && <Settings asOfDate={asOfDate} onChangeAsOfDate={setAsOfDate} user={user} />}
              {page === 'users' && <ManageUsers user={user} />}
              {page === 'assistant' && <AIAssistant asOfDate={asOfDate} user={user} />}
            </>
          )}
        </main>

        <footer className="sf-footer">
          <span><strong>SpareFlow</strong> · Predict · Procure · Perform</span>
          <span>Help: support@spareflow.example · Practice data only (no real orders are placed)</span>
        </footer>
      </div>
    </div>
  )
}
