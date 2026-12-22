import { useEffect, useState } from 'react'
import { partsAPI, forecastAPI, stockoutAPI, overstockAPI } from '../api'
import { format30DaySummary, formatWholeParts, formatWholeRange } from '../utils/formatDemand'
import { formatDateHuman, formatDays, formatExactMoney, formatOverstockRiskLabel } from '../utils/formatDisplay'

export default function PartDetails({
  partCode,
  asOfDate,
  user,
  onSelectPart,
  onBack,
}: {
  partCode: string | null
  asOfDate: string
  user?: any
  onSelectPart?: (code: string) => void
  onBack?: () => void
}) {
  const [allParts, setAllParts] = useState<any[]>([])
  const [part, setPart] = useState<any>(null)
  const [forecast, setForecast] = useState<any>(null)
  const [stockout, setStockout] = useState<any>(null)
  const [overstock, setOverstock] = useState<any>(null)
  const [suppliers, setSuppliers] = useState<any[]>([])
  const [compat, setCompat] = useState<any[]>([])
  const [loading, setLoading] = useState(false)
  const [showForecastDetails, setShowForecastDetails] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    partsAPI.list().then(res => setAllParts(res.data)).catch(() => {})
  }, [])

  useEffect(() => {
    if (!partCode) return
    setLoading(true)
    setError('')
    setPart(null)
    setForecast(null)
    setStockout(null)
    setOverstock(null)
    setSuppliers([])
    setCompat([])

    const isRequester = user?.role === 'Requester'
    partsAPI.get(partCode)
      .then(async (p) => {
        setPart(p.data)
        const [fRes, sRes, oRes, supRes, cRes] = await Promise.allSettled([
          isRequester ? Promise.reject('hidden') : forecastAPI.get(partCode, asOfDate),
          isRequester ? Promise.reject('hidden') : stockoutAPI.get(partCode, asOfDate),
          isRequester ? Promise.reject('hidden') : overstockAPI.get(partCode, asOfDate),
          isRequester ? Promise.reject('hidden') : partsAPI.suppliers(partCode),
          partsAPI.compatibility(partCode),
        ])
        if (fRes.status === 'fulfilled') setForecast(fRes.value.data)
        if (sRes.status === 'fulfilled') setStockout(sRes.value.data)
        if (oRes.status === 'fulfilled') setOverstock(oRes.value.data)
        if (supRes.status === 'fulfilled') setSuppliers(supRes.value.data)
        if (cRes.status === 'fulfilled') setCompat(cRes.value.data)
        setLoading(false)
      })
      .catch(err => {
        setError(err.response?.data?.detail || err.message)
        setLoading(false)
      })
  }, [partCode, asOfDate])

  const compatLabel = (status: string) => {
    if (status === 'CONFIRMED') return 'Confirmed Fit'
    if (status === 'UNCONFIRMED') return 'Compatibility not confirmed'
    if (status === 'INCOMPATIBLE') return 'Does Not Fit'
    return status
  }

  if (!partCode) {
    return (
      <div className="card">
        <h2>Part Details</h2>
        <p style={{ marginBottom: '12px' }}>Choose a part to view its stock, suppliers, and expected need:</p>
        <select value="" onChange={(e) => onSelectPart && e.target.value && onSelectPart(e.target.value)}>
          <option value="">-- Choose a part --</option>
          {allParts.map(p => <option key={p.part_code} value={p.part_code}>{p.part_code} - {p.description}</option>)}
        </select>
      </div>
    )
  }
  if (loading) return <div className="loading">Loading part details...</div>
  if (error) {
    return (
      <div className="card">
        {onBack && <button onClick={onBack} style={{ marginBottom: '12px', backgroundColor: '#6c757d' }}>← Back to Parts &amp; Stock</button>}
        <div className="error">Could not load part: {error}</div>
      </div>
    )
  }
  if (!part) return <div className="error">Part not found.</div>

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', marginBottom: '12px' }}>
        {onBack && <button onClick={onBack} className="btn-outline">← Back to Parts &amp; Stock</button>}
        {onSelectPart && (
          <select value={partCode} onChange={(e) => onSelectPart(e.target.value)} style={{ maxWidth: '320px' }}>
            {allParts.map(p => <option key={p.part_code} value={p.part_code}>{p.part_code} - {p.description}</option>)}
          </select>
        )}
      </div>

      <div className="card">
        <h2>
          {part.part_code} - {part.description}
          {part.lifecycle_status === 'obsolete' && <span className="badge badge-high" style={{ marginLeft: '10px' }}>No Longer Used</span>}
        </h2>
        {stockout?.flags?.length > 0 && (
          <div style={{ backgroundColor: '#fef3cd', borderLeft: '4px solid #f0ad4e', padding: '10px', borderRadius: '4px', marginBottom: '14px', fontSize: '13px', color: '#856404' }}>
            {stockout.flags.map((fl: string, i: number) => <div key={i}>• {fl}</div>)}
          </div>
        )}
        <div className="grid">
          <div className="stat-box"><h3>Recorded / Counted</h3><div className="value">{part.system_qty} / {part.physical_qty}</div></div>
          <div className="stat-box"><h3>Set Aside</h3><div className="value">{part.reserved_qty}</div></div>
          <div className="stat-box"><h3>Available to Use</h3><div className="value">{part.usable_qty}</div></div>
          <div className="stat-box"><h3>Order Again When Stock Reaches</h3><div className="value">{part.reorder_level}</div></div>
          {user?.role !== 'Requester' && (
            <div className="stat-box"><h3>Unit Price (₹)</h3><div className="value">{formatExactMoney(part.unit_price_inr)}</div></div>
          )}
          <div className="stat-box"><h3>Importance</h3><div className="value">{part.criticality}</div></div>
        </div>
      </div>

      {compat.length > 0 && (
        <div className="card">
          <h2>Which Machines This Fits</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Machine</th><th>Fit Status</th><th>Substitute For</th></tr>
              </thead>
              <tbody>
                {compat.map(c => (
                  <tr key={c.id}>
                    <td>{c.machine_id} — {c.machine_model}</td>
                    <td>
                      <span className={`badge ${c.status === 'CONFIRMED' ? 'badge-low' : c.status === 'UNCONFIRMED' ? 'badge-medium' : 'badge-high'}`}>
                        {compatLabel(c.status)}
                      </span>
                    </td>
                    <td>{c.substitute_for || 'Not a substitute'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
            Only fit parts marked Confirmed Fit. Parts marked Compatibility not confirmed require engineer approval.
          </p>
        </div>
      )}

      {suppliers.length > 0 && (
        <div className="card">
          <h2>Suppliers for This Part</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Supplier</th><th>Supplier Part Code</th><th>Price (₹)</th><th>Delivery Time</th><th>Urgent Delivery</th></tr>
              </thead>
              <tbody>
                {suppliers.map(s => (
                  <tr key={`${s.supplier_id}-${s.supplier_part_code}`}>
                    <td>{s.supplier_id} — {s.supplier_name}</td>
                    <td>{s.supplier_part_code}</td>
                    <td>
                      ₹{s.current_price_inr}
                      {s.previous_price_inr && s.current_price_inr > s.previous_price_inr * 1.25 && (
                        <span className="badge badge-high" style={{ marginLeft: '6px' }}>Big Price Jump</span>
                      )}
                    </td>
                    <td>{s.quoted_lead_days} days</td>
                    <td>{s.urgent_delivery_days ? `${s.urgent_delivery_days} days (+₹${s.urgent_extra_cost_per_unit_inr}/unit)` : 'Not offered'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
            Compares normal and urgent delivery times and prices from each supplier.
          </p>
        </div>
      )}

      {forecast && (
        <div className="card">
          <h2>Expected Demand (Rules {forecast.policy_version})</h2>
          {!forecast.has_history ? (
            <p style={{ color: '#856404', backgroundColor: '#fef3cd', padding: '12px', borderRadius: '4px' }}>
              No past usage recorded for this part — a person must review before ordering.
            </p>
          ) : (
            <>
              <p style={{ fontSize: '14px', fontWeight: 600, color: 'var(--charcoal)', backgroundColor: 'var(--bg-cream)', padding: '10px 12px', borderRadius: '6px', borderLeft: '4px solid var(--teal)', marginBottom: '12px' }}>
                {format30DaySummary(forecast.forecast['30d'])}
              </p>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Time Period</th><th>Expected Need</th><th>Based on Recent Use</th><th>Likely Range</th></tr>
                  </thead>
                  <tbody>
                    {(['7d', '30d', '90d'] as const).map(h => (
                      <tr key={h}>
                        <td>{h === '7d' ? 'Next 7 Days' : h === '30d' ? 'Next 30 Days' : 'Next 90 Days'}</td>
                        <td><strong>{formatWholeParts(forecast.forecast[h])}</strong></td>
                        <td>{formatWholeParts(forecast.baseline[h])}</td>
                        <td>{formatWholeRange(forecast.uncertainty[h].low, forecast.uncertainty[h].high)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
                Estimated units needed based on past usage and parts needed for repairs, with the likely low-to-high range.
              </p>
              <div style={{ marginTop: '8px' }}>
                <button
                  type="button"
                  className="btn-outline"
                  onClick={() => setShowForecastDetails((v) => !v)}
                  style={{ fontSize: '12px', padding: '5px 10px' }}
                >
                  {showForecastDetails ? 'Hide calculation details' : 'See calculation details'}
                </button>
              </div>
              {showForecastDetails && (
                <div style={{ marginTop: '10px', padding: '10px 12px', backgroundColor: 'var(--bg-cream)', borderRadius: '6px', border: '1px solid var(--border)', fontSize: '12px' }}>
                  {(['7d', '30d', '90d'] as const).map(h => (
                    <div key={h}>
                      <strong>{h}:</strong> Expected {forecast.forecast[h]} · Based on Recent Use {forecast.baseline[h]} · Range {forecast.uncertainty[h].low} – {forecast.uncertainty[h].high}
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      )}

      {stockout && (
        <div className="card">
          <h2>Stock-Out &amp; Reorder Check (Rules {stockout.policy_version})</h2>
          <div className="grid">
            <div className="stat-box">
              <h3>Days Stock Will Last</h3>
              <div className="value" style={{ fontSize: stockout.days_to_stockout !== null ? (stockout.days_to_stockout === 0 && stockout.usable_qty > 0 ? '18px' : '26px') : '16px', color: (stockout.days_to_stockout ?? 999) <= 30 ? '#d9534f' : '#5cb85c' }}>
                {stockout.days_to_stockout === 0 && stockout.usable_qty > 0
                  ? 'Already below reorder level'
                  : formatDays(stockout.days_to_stockout)}
              </div>
            </div>
            <div className="stat-box">
              <h3>Expected Run-Out Date</h3>
              <div className="value" style={{ fontSize: '18px' }}>{formatDateHuman(stockout.estimated_stockout_date, 'Not enough past use to estimate')}</div>
            </div>
            <div className="stat-box">
              <h3>Confirmed / Late Purchase Orders</h3>
              <div className="value" style={{ fontSize: '22px' }}>{stockout.confirmed_incoming_qty} / {stockout.overdue_incoming_qty}</div>
            </div>
            <div className="stat-box">
              <h3>Suggested Order Qty</h3>
              <div className="value" style={{ fontSize: '20px' }}>{formatWholeParts(stockout.suggested_reorder_qty)}</div>
            </div>
          </div>
        </div>
      )}

      {overstock && (
        <div className="card">
          <h2>
            Too Much Stock Risk: <span className={`badge badge-${overstock.overstock_risk.toLowerCase()}`}>{formatOverstockRiskLabel(overstock.overstock_risk)}</span>
          </h2>
          <div style={{ fontSize: '13px', marginBottom: '8px' }}>
            {overstock.contributing_factors.map((f: string, i: number) => <div key={i}>• {f}</div>)}
          </div>
          <div style={{ fontSize: '13px', color: '#0c5460' }}>
            {overstock.suggested_controls.map((c: string, i: number) => <div key={i}>→ {c}</div>)}
          </div>
        </div>
      )}
    </div>
  )
}
