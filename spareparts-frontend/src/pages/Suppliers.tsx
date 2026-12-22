import { useEffect, useState } from 'react'
import { suppliersAPI } from '../api'
import { formatDateHuman, formatDays, formatExactMoney, formatFullDeliveryWords, formatLateRateWords } from '../utils/formatDisplay'

export default function Suppliers({ asOfDate }: { asOfDate: string }) {
  const [suppliers, setSuppliers] = useState<any[]>([])
  const [selectedId, setSelectedId] = useState<string>('')
  const [perf, setPerf] = useState<any>(null)
  const [supParts, setSupParts] = useState<any[]>([])
  const [supOrders, setSupOrders] = useState<any[]>([])
  const [showDetails, setShowDetails] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    suppliersAPI.list()
      .then(res => {
        setSuppliers(res.data)
        if (res.data.length > 0 && !selectedId) setSelectedId(res.data[0].supplier_id)
        setLoading(false)
      })
      .catch(err => {
        setError(err.response?.data?.detail || err.message)
        setLoading(false)
      })
  }, [])

  useEffect(() => {
    if (!selectedId) return
    Promise.all([
      suppliersAPI.performance(selectedId, asOfDate),
      suppliersAPI.parts(selectedId),
      suppliersAPI.orders(selectedId),
    ])
      .then(([p, sp, so]) => {
        setPerf(p.data)
        setSupParts(sp.data)
        setSupOrders(so.data)
      })
      .catch(err => setError(err.response?.data?.detail || err.message))
  }, [selectedId, asOfDate])

  const statusLabel = (status: string) => {
    const map: Record<string, string> = {
      pending_approval: 'Waiting for Approval',
      draft: 'Draft',
      open: 'On Order',
      received: 'Received',
      closed_short: 'Delivered Short',
      cancelled: 'Cancelled',
    }
    return map[status] || status
  }

  if (loading) return <div className="loading">Loading suppliers...</div>
  if (error) return <div className="error">Could not load suppliers: {error}</div>

  return (
    <div>
      <div className="card">
        <h2>Suppliers &amp; Delivery History</h2>
        <div className="nav" style={{ marginTop: '8px' }}>
          {suppliers.map(s => (
            <button
              key={s.supplier_id}
              onClick={() => setSelectedId(s.supplier_id)}
              className={selectedId === s.supplier_id ? 'active' : ''}
            >
              {s.supplier_id} — {s.name}
            </button>
          ))}
        </div>
      </div>

      {perf && (
        <>
          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '6px' }}>
              <h2 style={{ marginBottom: 0, border: 'none', paddingBottom: 0 }}>{perf.name}</h2>
              <button type="button" className="btn-outline" onClick={() => setShowDetails(v => !v)} style={{ fontSize: '12px', padding: '5px 10px' }}>
                {showDetails ? 'Hide details' : 'See details'}
              </button>
            </div>
            <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px' }}>
              Check how reliably this supplier delivers on time and in full before placing a new order. Email: {perf.email}
            </p>
            <div
              style={{
                backgroundColor: perf.terms_missing ? '#fef3cd' : '#d1ecf1',
                color: perf.terms_missing ? '#856404' : '#0c5460',
                padding: '10px 12px',
                borderRadius: '4px',
                fontSize: '13px',
                marginBottom: '12px',
              }}
            >
              <strong>Payment &amp; Return Rules:</strong> {perf.terms_note}
            </div>
            {perf.price_alerts?.length > 0 && (
              <div className="error">
                <strong>Big Price Increase Alert (over 25%):</strong>
                {perf.price_alerts.map((a: any) => (
                  <div key={a.part_code}>• {a.part_code}: ₹{a.previous_price_inr} → ₹{a.current_price_inr} (+{a.price_change_pct}%) — Purchase Manager review needed</div>
                ))}
              </div>
            )}
            <div className="grid">
              <div className="stat-box">
                <h3>Delivered in Full</h3>
                <div className="value" style={{ fontSize: '18px' }}>{formatFullDeliveryWords(perf.metrics.fulfilled_orders, perf.metrics.completed_orders)}</div>
                {showDetails && <small>{perf.metrics.fulfillment_rate}% ({perf.metrics.fulfilled_orders} of {perf.metrics.completed_orders} completed orders)</small>}
              </div>
              <div className="stat-box">
                <h3>Delivered On Time</h3>
                <div className="value" style={{ fontSize: '18px' }}>{formatLateRateWords(perf.metrics.overdue_open_orders, perf.metrics.completed_orders + perf.metrics.overdue_open_orders)}</div>
                {showDetails && <small>{perf.metrics.on_time_delivery_rate}% on-time · {perf.metrics.overdue_open_orders} open order(s) late</small>}
              </div>
              <div className="stat-box">
                <h3>Typical Delivery Time</h3>
                <div className="value" style={{ fontSize: '20px' }}>{formatDays(perf.metrics.avg_lead_time_days, 'No completed orders yet')}</div>
                {showDetails && <small>Promised: {formatDays(perf.metrics.avg_promised_lead_days, 'Not set')} · Variation: ±{perf.metrics.lead_time_variance_days ?? 0}d</small>}
              </div>
              <div className="stat-box">
                <h3>Average Delay</h3>
                <div className="value" style={{ fontSize: '20px' }}>{formatDays(perf.metrics.avg_delay_days ?? 0)}</div>
                {showDetails && <small>Average price change: {perf.metrics.price_increase_pct}%</small>}
              </div>
            </div>
          </div>

          <div className="card">
            <h2>Parts Supplied ({supParts.length})</h2>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Part Code</th><th>Supplier Part Code</th><th>Old Price</th><th>Current Price</th><th>Price Change</th><th>Delivery Time</th><th>Urgent Delivery</th></tr></thead>
                <tbody>
                  {supParts.map(sp => (
                    <tr key={`${sp.part_code}-${sp.supplier_part_code}`}>
                      <td><strong>{sp.part_code}</strong></td>
                      <td>{sp.supplier_part_code}</td>
                      <td>{formatExactMoney(sp.previous_price_inr, 'No old price recorded')}</td>
                      <td>{formatExactMoney(sp.current_price_inr, 'Price not listed')}</td>
                      <td>
                        <span className={`badge ${sp.price_alert ? 'badge-high' : 'badge-low'}`}>
                          {sp.price_alert ? 'Big price jump' : sp.price_change_pct > 0 ? 'Price rose slightly' : sp.price_change_pct < 0 ? 'Price dropped' : 'No price change'}
                          {showDetails ? ` (${sp.price_change_pct > 0 ? `+${sp.price_change_pct}%` : `${sp.price_change_pct}%`})` : ''}
                        </span>
                      </td>
                      <td>{formatDays(sp.quoted_lead_days, 'No delivery time listed')}</td>
                      <td>{sp.urgent_delivery_days ? `${formatDays(sp.urgent_delivery_days)} (+${formatExactMoney(sp.urgent_extra_cost_per_unit_inr)})` : 'Not offered'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
              Shows prices, price jumps over 25%, and normal or urgent delivery times for each part from this supplier.
            </p>
          </div>

          <div className="card">
            <h2>Past Purchase Orders ({supOrders.length})</h2>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Purchase Order</th><th>Part Code</th><th>Received / Ordered</th><th>Order Date</th><th>Promised Date</th><th>Delivered Date</th><th>Status</th><th>Delay</th></tr></thead>
                <tbody>
                  {supOrders.map(o => (
                    <tr key={o.po_id}>
                      <td><strong>{o.po_id}</strong></td>
                      <td>{o.part_code}</td>
                      <td>{o.qty_received} / {o.qty_ordered}</td>
                      <td>{formatDateHuman(o.order_date)}</td>
                      <td>{formatDateHuman(o.promised_date, 'No date promised')}</td>
                      <td>{formatDateHuman(o.actual_date, 'Not delivered yet')}</td>
                      <td><span className={`badge ${o.status === 'closed_short' ? 'badge-medium' : 'badge-low'}`}>{statusLabel(o.status)}</span></td>
                      <td>{o.days_late !== null ? (o.days_late > 0 ? `${formatDays(o.days_late)} late` : 'On time') : 'Not yet arrived'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
              Compares promised delivery dates against when orders actually arrived.
            </p>
          </div>
        </>
      )}
    </div>
  )
}
