import { useEffect, useState } from 'react'
import { dashboardAPI } from '../api'
import { IconAlert, IconBox, IconCart, IconChart, IconSparkle } from '../components/Icons'
import { formatDateHuman, formatDays, formatMoney } from '../utils/formatDisplay'
import { formatWholeParts } from '../utils/formatDemand'

interface AtRiskPart {
  part_code: string
  description: string
  criticality: string
  usable_qty: number
  reserved_qty: number
  reorder_level: number
  days_to_stockout: number | null
  estimated_stockout_date: string | null
  forecast_30d_demand: number
  suggested_reorder_qty: number
  supplier_lead_days: number
  open_incoming_qty: number
  confirmed_incoming_qty: number
  overdue_incoming_qty: number
  open_breakdown_qty: number
  avg_weekly_demand: number
  count_mismatch: boolean
  overstock_risk: string
  action_priority: string
  flags: string[]
}

export default function Dashboard({
  asOfDate,
  onSelectPart,
  onNavigate,
}: {
  asOfDate: string
  onSelectPart: (code: string) => void
  onNavigate: (page: string) => void
}) {
  const [data, setData] = useState<any>(null)
  const [showTableDetails, setShowTableDetails] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    setLoading(true)
    setError('')
    dashboardAPI.summary(asOfDate)
      .then(res => { setData(res.data); setLoading(false) })
      .catch(err => { setError(err.response?.data?.detail || err.message); setLoading(false) })
  }, [asOfDate])

  if (loading) return <div className="loading">Loading your dashboard...</div>
  if (error) return <div className="error">Could not load dashboard: {error}</div>
  if (!data) return <div className="error">No data found.</div>

  const trend: { week_start: string; qty_used: number }[] = data.usage_trend || []
  const maxTrend = Math.max(...trend.map(t => t.qty_used), 1)
  const pts = trend.map((t, i) => {
    const x = trend.length > 1 ? 8 + (i / (trend.length - 1)) * 284 : 150
    const y = 92 - (t.qty_used / maxTrend) * 72
    return { x, y, ...t }
  })
  const linePath = pts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ')
  const areaPath = pts.length > 0 ? `${linePath} L ${pts[pts.length - 1].x.toFixed(1)} 100 L ${pts[0].x.toFixed(1)} 100 Z` : ''

  const health = data.inventory_health || { healthy: 0, moderate: 0, critical: 0 }
  const hTotal = Math.max(health.healthy + health.moderate + health.critical, 1)
  const pctH = Math.round((health.healthy / hTotal) * 100)
  const pctM = Math.round((health.moderate / hTotal) * 100)
  const pctC = Math.max(0, 100 - pctH - pctM)
  const circ = 2 * Math.PI * 38
  const dashH = (pctH / 100) * circ
  const dashM = (pctM / 100) * circ
  const dashC = (pctC / 100) * circ

  const topAlert: AtRiskPart | undefined = data.parts_at_risk[0]
  const barParts: AtRiskPart[] = data.parts_at_risk.slice(0, 6)
  const maxBar = Math.max(...barParts.map(b => b.forecast_30d_demand || 0), 1)

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: '10px', marginBottom: '16px' }}>
        <div>
          <h1 style={{ fontSize: '24px', marginBottom: '2px' }}>Dashboard</h1>
          <p style={{ fontSize: '13.5px', color: 'var(--text-muted)' }}>Check parts running low first, then review pending orders and weekly usage.</p>
        </div>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
          <span className="badge badge-low">Active Rules: {data.policy.version}</span>
          <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>Date: {formatDateHuman(data.as_of_date)}</span>
        </div>
      </div>

      <div className="dash-hero-grid">
        {/* Largest primary card: Low Stock Items + Urgent Alert */}
        <div className="card" style={{ marginBottom: 0, borderTop: '4px solid #C8553D', display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '10px' }}>
              <span className="kpi-label" style={{ margin: 0, color: '#C8553D' }}>Low Stock Items</span>
              <span className={`badge ${data.low_stock_items > 0 ? 'badge-high' : 'badge-ok'}`}>
                {data.low_stock_items > 0 ? 'Needs Attention' : 'All healthy'}
              </span>
            </div>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: '12px', marginBottom: '16px' }}>
              <div className="kpi-value" style={{ fontSize: '40px', color: data.low_stock_items > 0 ? 'var(--danger)' : 'var(--ok)', lineHeight: 1 }}>
                {data.low_stock_items}
              </div>
              <span style={{ fontSize: '13px', color: 'var(--text-muted)' }}>parts below reorder or at risk</span>
            </div>
          </div>

          <div style={{ borderLeft: '4px solid #C8553D', backgroundColor: '#FAF6F0', padding: '14px 16px', borderRadius: '6px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
              <IconAlert size={17} color="#C8553D" />
              <strong style={{ fontSize: '14px', color: '#2B2B2B' }}>Urgent Alert</strong>
            </div>
            {topAlert ? (
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
                <p style={{ fontSize: '13px', lineHeight: 1.45, color: '#2B2B2B', margin: 0, flex: 1, minWidth: '200px' }}>
                  <strong>{topAlert.part_code}</strong> ({topAlert.description}){' '}
                  {topAlert.days_to_stockout === 0 && topAlert.usable_qty > 0
                    ? 'is already below reorder level'
                    : `may run out${topAlert.days_to_stockout !== null ? ` in ${Math.round(topAlert.days_to_stockout)} days` : ''}`}.
                  {topAlert.open_breakdown_qty > 0 ? ` ${topAlert.open_breakdown_qty} units are needed for an open breakdown.` : ''}
                </p>
                <button onClick={() => onSelectPart(topAlert.part_code)} style={{ fontSize: '12.5px', padding: '7px 12px' }}>
                  See Part Details →
                </button>
              </div>
            ) : (
              <p style={{ fontSize: '13px', color: 'var(--text-muted)', margin: 0 }}>No urgent shortages right now.</p>
            )}
          </div>
        </div>

        {/* Asymmetric right stack: Total Stock + pair (Waiting for Approval, Total Spend) */}
        <div className="dash-hero-side">
          <div className="kpi-card" style={{ borderLeft: '4px solid #8AA17A' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
              <span className="kpi-label" style={{ margin: 0, color: '#5A704B' }}>Total Stock</span>
              <span style={{ color: '#8AA17A', display: 'inline-flex' }}><IconBox size={18} /></span>
            </div>
            <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
              <div className="kpi-value" style={{ fontSize: '30px' }}>{Number(data.total_stock_units).toLocaleString('en-IN')}</div>
              <div style={{ fontSize: '12.5px', color: 'var(--text-muted)' }}>Across {data.total_parts} spare parts</div>
            </div>
          </div>

          <div className="dash-hero-pair">
            <div className="kpi-card" style={{ borderTop: '3px solid #E9B44C' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                <span className="kpi-label" style={{ margin: 0 }}>Waiting for Approval</span>
                <span style={{ color: '#B8841E', display: 'inline-flex' }}><IconCart size={16} /></span>
              </div>
              <div className="kpi-value">{data.pending_approval_orders}</div>
              <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '4px' }}>{data.open_orders} open · {data.overdue_orders} late</div>
            </div>

            <div className="kpi-card" style={{ borderTop: '3px solid #6D466B' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                <span className="kpi-label" style={{ margin: 0 }}>Total Spend</span>
                <span style={{ color: '#6D466B', fontWeight: 700, fontSize: '14px' }}>₹</span>
              </div>
              <div className="kpi-value" style={{ fontSize: '21px' }}>{formatMoney(data.spend_summary.confirmed_spend_inr)}</div>
              <div style={{ fontSize: '11.5px', color: 'var(--text-muted)', marginTop: '4px' }}>
                Confirmed · Draft: {formatMoney(data.spend_summary.draft_spend_inr)}
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="dash-mid-grid">
        <div className="card" style={{ marginBottom: 0, borderTop: '3px solid #155E63' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
            <h2 style={{ marginBottom: 0, border: 'none', paddingBottom: 0 }}>Weekly Parts Used</h2>
            <span className="badge badge-low">Last {trend.length} weeks</span>
          </div>
          {pts.length > 0 ? (
            <>
              <svg viewBox="0 0 300 112" style={{ width: '100%', height: '165px', display: 'block' }}>
                <line x1="0" y1="95" x2="300" y2="95" stroke="#E5DEC9" strokeWidth="1" />
                <path d={areaPath} fill="#155E63" fillOpacity="0.1" />
                <path d={linePath} fill="none" stroke="#155E63" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
                {pts.map((p) => (
                  <circle key={p.week_start} cx={p.x} cy={p.y} r="3" fill="#C8553D" />
                ))}
                <text x="4" y="108" fontSize="9" fill="#5C5852">{trend[0]?.week_start}</text>
                <text x="232" y="108" fontSize="9" fill="#5C5852">{trend[trend.length - 1]?.week_start}</text>
              </svg>
              <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '6px' }}>
                Total spare parts used each week over the last 12 weeks.
              </p>
            </>
          ) : (
            <p style={{ color: 'var(--text-muted)', fontSize: '13px' }}>No past usage recorded yet.</p>
          )}
        </div>

        <div className="card" style={{ marginBottom: 0, borderTop: '3px solid #8AA17A' }}>
          <h2 style={{ border: 'none', paddingBottom: 0 }}>Overall Stock Health</h2>
          <div style={{ display: 'flex', alignItems: 'center', gap: '20px', flexWrap: 'wrap', marginTop: '8px' }}>
            <svg width="118" height="118" viewBox="0 0 100 100">
              <circle cx="50" cy="50" r="38" fill="none" stroke="#EFEAE0" strokeWidth="12" />
              <circle cx="50" cy="50" r="38" fill="none" stroke="#1B6B46" strokeWidth="12" strokeDasharray={`${dashH} ${circ}`} transform="rotate(-90 50 50)" />
              <circle cx="50" cy="50" r="38" fill="none" stroke="#D97706" strokeWidth="12" strokeDasharray={`${dashM} ${circ}`} strokeDashoffset={-dashH} transform="rotate(-90 50 50)" />
              <circle cx="50" cy="50" r="38" fill="none" stroke="#B42318" strokeWidth="12" strokeDasharray={`${dashC} ${circ}`} strokeDashoffset={-(dashH + dashM)} transform="rotate(-90 50 50)" />
              <text x="50" y="54" textAnchor="middle" fontSize="17" fontWeight="700" fill="#2B2B2B">{pctH}%</text>
            </svg>
            <div style={{ fontSize: '13px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
              <div><span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: 2, background: '#1B6B46', marginRight: 8 }} />Healthy: <strong className="num">{pctH}%</strong> ({health.healthy})</div>
              <div><span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: 2, background: '#D97706', marginRight: 8 }} />Watch Closely: <strong className="num">{pctM}%</strong> ({health.moderate})</div>
              <div><span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: 2, background: '#B42318', marginRight: 8 }} />Urgent: <strong className="num">{pctC}%</strong> ({health.critical})</div>
              <div style={{ fontSize: '11.5px', color: 'var(--text-muted)' }}>Too Much Stock: High {data.overstock_summary.HIGH} · Medium {data.overstock_summary.MEDIUM} · Low {data.overstock_summary.LOW}</div>
            </div>
          </div>
          <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '10px' }}>
            Shows how many parts have healthy stock versus low or urgent stock.
          </p>
        </div>
      </div>

      <div className="dash-bot-grid">
        <div className="card" style={{ marginBottom: 0, borderTop: '3px solid #E9B44C' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '10px' }}>
            <IconSparkle size={16} color="#B8841E" />
            <h3 style={{ margin: 0, fontSize: '15px' }}>Expected Need (Next 30 Days)</h3>
          </div>
          <div style={{ display: 'flex', alignItems: 'flex-end', gap: '8px', height: '86px' }}>
            {barParts.map((b, idx) => {
              const h = Math.max(12, Math.round(((b.forecast_30d_demand || 0) / maxBar) * 68))
              return (
                <div key={b.part_code} style={{ flex: 1, textAlign: 'center' }} title={`${b.part_code}: ${b.forecast_30d_demand}`}>
                  <div style={{ height: `${h}px`, borderRadius: '4px 4px 2px 2px', background: idx === 0 ? '#C8553D' : '#E9B44C', margin: '0 auto' }} />
                  <div style={{ fontSize: '9.5px', marginTop: '4px', color: 'var(--text-muted)', overflow: 'hidden', textOverflow: 'ellipsis' }}>{b.part_code.split('-')[0]}</div>
                </div>
              )
            })}
          </div>
          <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
            Top low-stock parts and how many units are expected to be needed over 30 days.
          </p>
        </div>

        <div className="card" style={{ marginBottom: 0, borderTop: '3px solid #6D466B' }}>
          <h3 style={{ margin: '0 0 10px 0', fontSize: '15px', color: '#6D466B' }}>Quick Actions</h3>
          <div className="quick-actions-grid">
            <button type="button" className="quick-tile" onClick={() => onNavigate('procurement')}>
              <IconCart size={18} color="#155E63" />
              Create Order
            </button>
            <button type="button" className="quick-tile" onClick={() => onNavigate('inventory')}>
              <IconBox size={18} color="#8AA17A" />
              Check Stock
            </button>
            <button type="button" className="quick-tile" onClick={() => onNavigate('analytics')}>
              <IconChart size={18} color="#C8553D" />
              Check Risks
            </button>
            <button type="button" className="quick-tile" onClick={() => onNavigate('assistant')}>
              <IconSparkle size={18} color="#6D466B" />
              Ask AI Helper
            </button>
          </div>
        </div>
      </div>

      {data.parts_at_risk.length > 0 && (
        <div className="card" style={{ borderTop: '3px solid #C8553D' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }}>
            <h2 style={{ marginBottom: 0, border: 'none', paddingBottom: 0 }}>Parts Running Low</h2>
            <button type="button" className="btn-outline" onClick={() => setShowTableDetails(v => !v)} style={{ fontSize: '12px', padding: '5px 10px' }}>
              {showTableDetails ? 'Hide details' : 'See details'}
            </button>
          </div>
          <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '12px' }}>
            These parts are below their reorder point or may run out within 30 days. Open a part to create a draft order.
          </p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Urgency</th>
                  <th>Part Code</th>
                  <th>Part Name</th>
                  <th>Available to Use / Set Aside</th>
                  <th>Expected 30-Day Need</th>
                  <th>Confirmed / Late Incoming</th>
                  <th>Delivery Time</th>
                  <th>Expected Run-Out Date</th>
                  <th>Suggested Order Qty</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {data.parts_at_risk.map((part: AtRiskPart) => (
                  <tr key={part.part_code}>
                    <td>
                      <span className={`badge ${part.action_priority === 'URGENT' ? 'badge-high' : 'badge-low'}`}>
                        {part.action_priority === 'URGENT' ? 'Urgent' : 'Routine'}
                      </span>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <strong>{part.part_code}</strong>
                      {part.count_mismatch && <div style={{ fontSize: '11px', color: 'var(--danger)' }}>Physical count differs</div>}
                    </td>
                    <td>
                      {part.description}
                      {part.open_breakdown_qty > 0 && (
                        <div style={{ fontSize: '11px', color: 'var(--danger)' }}>+{part.open_breakdown_qty} for breakdown</div>
                      )}
                    </td>
                    <td className="num">{part.usable_qty} / {part.reserved_qty}</td>
                    <td>
                      {formatWholeParts(part.forecast_30d_demand)}
                      {showTableDetails && <div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Exact: {part.forecast_30d_demand}</div>}
                    </td>
                    <td className="num">
                      {part.confirmed_incoming_qty}
                      {part.overdue_incoming_qty > 0 && (
                        <span style={{ color: 'var(--danger)', fontSize: '11px' }}> (+{part.overdue_incoming_qty} late)</span>
                      )}
                    </td>
                    <td>{formatDays(part.supplier_lead_days, 'No delivery time listed')}</td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      {formatDateHuman(part.estimated_stockout_date, 'Not enough past use to estimate')}
                      {part.days_to_stockout !== null && (
                        <div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                          {part.days_to_stockout === 0 && part.usable_qty > 0
                            ? 'Already below reorder level'
                            : `${formatDays(part.days_to_stockout)} left`}{showTableDetails ? ` (${part.days_to_stockout}d)` : ''}
                        </div>
                      )}
                    </td>
                    <td><strong>{formatWholeParts(part.suggested_reorder_qty)}</strong></td>
                    <td><button onClick={() => onSelectPart(part.part_code)}>View</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '10px' }}>
            Parts that are below their reorder point or may run out within 30 days. Late orders are not counted as confirmed stock.
          </p>
        </div>
      )}
    </div>
  )
}
