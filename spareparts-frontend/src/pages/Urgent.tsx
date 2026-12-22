import { useEffect, useState } from 'react'
import { partsAPI, urgentAPI } from '../api'
import { formatWholeParts } from '../utils/formatDemand'
import { formatDays, formatExactMoney } from '../utils/formatDisplay'

export default function Urgent({ asOfDate, user }: { asOfDate: string; user?: any }) {
  const [parts, setParts] = useState<any[]>([])
  const [machineId, setMachineId] = useState('M01')
  const [partCode, setPartCode] = useState('BRG-204')
  const [qtyNeeded, setQtyNeeded] = useState('3')
  const [hours, setHours] = useState('24')
  const [result, setResult] = useState<any>(null)
  const [scenario, setScenario] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    partsAPI.list().then(res => setParts(res.data)).catch(() => {})
  }, [])

  const evaluate = async () => {
    setError('')
    setResult(null)
    setScenario(null)
    const qty = parseInt(qtyNeeded, 10)
    const hrs = parseInt(hours, 10)
    if (!Number.isInteger(qty) || qty < 1 || !Number.isInteger(hrs) || hrs < 1) {
      setError('Quantity and hours needed must be whole numbers of 1 or more.')
      return
    }
    setLoading(true)
    try {
      const res = await urgentAPI.evaluate({
        machine_id: machineId,
        part_code: partCode,
        qty_needed: qty,
        required_within_hours: hrs,
        as_of: asOfDate,
      })
      setResult(res.data)
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setLoading(false)
  }

  const loadScenario = async () => {
    setError('')
    setResult(null)
    setScenario(null)
    setLoading(true)
    try {
      const res = await urgentAPI.problemStatementScenario()
      setScenario(res.data)
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setLoading(false)
  }

  const compatText = (status: string) => {
    if (status === 'CONFIRMED') return 'Confirmed Fit'
    if (status === 'UNCONFIRMED') return 'Compatibility not confirmed'
    if (status === 'INCOMPATIBLE') return 'Does Not Fit'
    return 'Not Listed for This Machine'
  }

  return (
    <div>
      <div className="card">
        <h2>Urgent Breakdown Check</h2>
        <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '14px' }}>
          Checks stock on hand, shortages, and supplier delivery options for a breakdown. Never assumes an unconfirmed substitute will fit.
        </p>
        <div className="grid">
          <div className="form-group">
            <label>Machine:</label>
            <select value={machineId} onChange={(e) => setMachineId(e.target.value)}>
              <option value="M01">M01 — CNV-500 Conveyor</option>
              <option value="M02">M02 — PKG-200 Packer</option>
              <option value="M03">M03 — HYD-80 Press</option>
              <option value="M04">M04 — CNC-350 Lathe</option>
              <option value="M05">M05 — AC-75 Compressor</option>
            </select>
          </div>
          <div className="form-group">
            <label>Part Needed:</label>
            <select value={partCode} onChange={(e) => setPartCode(e.target.value)}>
              {parts.map(p => <option key={p.part_code} value={p.part_code}>{p.part_code} — {p.description}</option>)}
            </select>
          </div>
          <div className="form-group">
            <label>How Many Needed:</label>
            <input type="number" min="1" value={qtyNeeded} onChange={(e) => setQtyNeeded(e.target.value)} />
          </div>
          <div className="form-group">
            <label>Needed Within (hours):</label>
            <input type="number" min="1" value={hours} onChange={(e) => setHours(e.target.value)} />
          </div>
        </div>
        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
          <button onClick={evaluate} disabled={loading}>{loading ? 'Checking...' : 'Check Urgent Options'}</button>
          <button type="button" className="btn-outline" onClick={loadScenario} disabled={loading}>
            Load Problem statement scenario
          </button>
        </div>
      </div>

      {error && <div className="error">Could not check urgent request: {error}</div>}

      {scenario && (
        <div>
          <div className="card" style={{ borderLeft: '4px solid var(--denim-blue)' }}>
            <h2>
              <span className="badge badge-medium" style={{ marginRight: '8px' }}>{scenario.scenario_label}</span>
              {scenario.part_code} on {scenario.machine_id} ({scenario.stock_snapshot.urgent_qty_needed} needed within {scenario.stock_snapshot.required_within_hours}h)
            </h2>
            <p style={{ fontSize: '12.5px', color: 'var(--text-muted)', marginBottom: '12px' }}>
              {scenario.no_auto_order_note}
            </p>
            <div className="grid">
              <div className="stat-box"><h3>Total / Set Aside</h3><div className="value">{scenario.stock_snapshot.system_qty} / {scenario.stock_snapshot.reserved_qty}</div></div>
              <div className="stat-box"><h3>Available to Use</h3><div className="value" style={{ color: '#28a745' }}>{scenario.stock_snapshot.usable_qty}</div></div>
              <div className="stat-box"><h3>Immediate 24h Shortage</h3><div className="value" style={{ color: '#28a745' }}>{scenario.stock_snapshot.immediate_shortage}</div></div>
              <div className="stat-box"><h3>Open Order (12d) / 30d Forecast</h3><div className="value" style={{ fontSize: '20px' }}>{scenario.stock_snapshot.open_order_qty} / {scenario.stock_snapshot.forecast_30d}</div></div>
            </div>

            <h3 style={{ fontSize: '14px', marginTop: '10px', marginBottom: '6px' }}>30-Day Shortage Under Both Assumptions</h3>
            <div className="grid">
              {scenario.shortage_scenarios.map((s: any, i: number) => (
                <div key={i} style={{ backgroundColor: '#F3FAFF', border: '1px solid #D8E8F8', padding: '12px', borderRadius: '8px', fontSize: '13px' }}>
                  <strong>{s.assumption}</strong>
                  <div style={{ marginTop: '6px', fontSize: '16px', fontWeight: 700, color: '#92400E' }}>
                    30-Day Shortage: {s.shortage_30d} unit(s)
                  </div>
                  <div style={{ marginTop: '4px', color: 'var(--text-muted)', fontSize: '12px' }}>{s.explanation}</div>
                </div>
              ))}
            </div>

            <h3 style={{ fontSize: '14px', marginTop: '14px', marginBottom: '6px' }}>Options</h3>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Option</th><th>Arrives in 24h?</th><th>Fit Status</th><th>Details</th></tr></thead>
                <tbody>
                  {scenario.options.map((o: any, i: number) => (
                    <tr key={i}>
                      <td><strong>{o.option}</strong></td>
                      <td><span className={`badge ${o.meets_24h ? 'badge-low' : 'badge-high'}`}>{o.meets_24h ? 'Yes' : 'No'}</span></td>
                      <td><span className={`badge ${o.status === 'CONFIRMED' ? 'badge-low' : 'badge-high'}`}>{o.status === 'CONFIRMED' ? 'Confirmed Fit' : 'Compatibility not confirmed'}</span></td>
                      <td style={{ fontSize: '12.5px' }}>{o.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div style={{ marginTop: '12px', fontSize: '13px' }}>
              <strong>Approvals Needed:</strong>
              {scenario.approvals_needed.map((a: string, i: number) => (
                <div key={i} style={{ marginTop: '3px' }}>• {a}</div>
              ))}
            </div>
          </div>
        </div>
      )}

      {result && (
        <div>
          <div className="card" style={{ borderLeft: '4px solid #c33' }}>
            <h2>
              <span className="badge badge-high" style={{ marginRight: '8px' }}>Urgent</span>
              {result.request.machine_label} — {result.request.qty_needed} × {result.request.part_code} within {result.request.required_within_hours} hours
            </h2>
            <div className="grid">
              <div className="stat-box"><h3>Available to Use / Set Aside</h3><div className="value">{result.stock_snapshot.usable_qty} / {result.stock_snapshot.reserved_qty}</div></div>
              <div className="stat-box"><h3>Immediate Shortage</h3><div className="value" style={{ color: result.stock_snapshot.immediate_shortage > 0 ? '#c33' : '#28a745' }}>{result.stock_snapshot.immediate_shortage}</div></div>
              <div className="stat-box"><h3>30-Day Shortfall</h3><div className="value" style={{ fontSize: result.stock_snapshot.projected_30d_shortage !== null ? '20px' : '15px' }}>{result.stock_snapshot.projected_30d_shortage !== null ? formatWholeParts(result.stock_snapshot.projected_30d_shortage) : 'Not enough past use to estimate'}</div></div>
              <div className="stat-box"><h3>Confirmed / Late Purchase Orders</h3><div className="value" style={{ fontSize: '20px' }}>{result.stock_snapshot.confirmed_incoming_qty} / {result.stock_snapshot.overdue_incoming_qty}</div></div>
            </div>
            <div className="grid">
              <div style={{ backgroundColor: '#d1ecf1', padding: '12px', borderRadius: '6px', fontSize: '13px' }}>
                <strong>Confirmed Facts</strong>
                {result.confirmed_facts.map((f: string, i: number) => <div key={i} style={{ marginTop: '4px' }}>• {f}</div>)}
              </div>
              <div style={{ backgroundColor: '#fef3cd', padding: '12px', borderRadius: '6px', fontSize: '13px' }}>
                <strong>Suggested Next Steps (Person must approve)</strong>
                {result.ai_suggestions.map((s: string, i: number) => <div key={i} style={{ marginTop: '4px' }}>• {s}</div>)}
              </div>
            </div>
            <div style={{ marginTop: '12px', fontSize: '13px' }}>
              <strong>Who Must Approve:</strong> {result.approvals_needed.join(' · ')}
            </div>
            {result.assumptions?.length > 0 && (
              <div style={{ marginTop: '10px', backgroundColor: '#F8FAFC', padding: '10px 12px', borderRadius: '6px', fontSize: '12.5px', color: '#475569' }}>
                <strong>Assumptions Used:</strong>
                {result.assumptions.map((a: string, i: number) => <div key={i}>• {a}</div>)}
              </div>
            )}
          </div>

          {user?.role !== 'Requester' && (
          <div className="card">
            <h2>Suppliers for {result.request.part_code} ({compatText(result.direct_compatibility)})</h2>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Supplier</th><th>Delivery Time</th><th>Arrives on Time?</th><th>Regular Cost</th><th>Urgent Cost</th><th>Extra Urgent Fee</th><th>Approval Needed From</th></tr></thead>
                <tbody>
                  {result.direct_supplier_options.map((o: any) => (
                    <tr key={`${o.supplier_id}-${o.supplier_part_code}`}>
                      <td>{o.supplier_name}{o.terms_warning && <div style={{ fontSize: '11px', color: '#856404' }}>{o.terms_warning}</div>}</td>
                      <td>{formatDays(o.effective_delivery_days)} (regular {formatDays(o.quoted_lead_days)})</td>
                      <td><span className={`badge ${o.meets_deadline ? 'badge-low' : 'badge-high'}`}>{o.meets_deadline ? 'Yes' : 'Too Late'}</span></td>
                      <td>{formatExactMoney(o.total_normal_cost_inr)}</td>
                      <td>{formatExactMoney(o.total_urgent_cost_inr)}</td>
                      <td>{formatExactMoney(o.extra_cost_total_inr)}</td>
                      <td style={{ fontSize: '12px' }}>{o.required_approvers.join(', ')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
              Compares delivery times and costs from suppliers that carry the exact requested part.
            </p>
          </div>
          )}

          {result.alternatives.length > 0 && (
            <div className="card">
              <h2>Possible Substitutes (Separate Check)</h2>
              {result.alternatives.map((alt: any) => (
                <div key={alt.part_code} style={{ borderLeft: `4px solid ${alt.compatibility_status === 'CONFIRMED' ? '#28a745' : alt.compatibility_status === 'UNCONFIRMED' ? '#f0ad4e' : '#c33'}`, paddingLeft: '12px', marginBottom: '16px' }}>
                  <h3>
                    {alt.part_code} — {alt.description}{' '}
                    <span className={`badge ${alt.compatibility_status === 'CONFIRMED' ? 'badge-low' : alt.compatibility_status === 'UNCONFIRMED' ? 'badge-medium' : 'badge-high'}`}>
                      {compatText(alt.compatibility_status)}
                    </span>
                  </h3>
                  <p style={{ fontSize: '13px', color: '#856404', margin: '6px 0' }}>{alt.warning}</p>
                  {alt.supplier_options.length > 0 && (
                    <div className="table-wrap">
                      <table>
                        <thead><tr><th>Supplier</th><th>Delivery Time</th><th>Arrives on Time?</th><th>Urgent Cost</th><th>Extra Urgent Fee</th><th>Approval Needed From</th></tr></thead>
                        <tbody>
                          {alt.supplier_options.map((o: any) => (
                            <tr key={`${alt.part_code}-${o.supplier_id}`}>
                              <td>{o.supplier_name}{o.terms_warning && <div style={{ fontSize: '11px', color: '#856404' }}>{o.terms_warning}</div>}</td>
                              <td>{o.effective_delivery_days} days</td>
                              <td><span className={`badge ${o.meets_deadline ? 'badge-low' : 'badge-high'}`}>{o.meets_deadline ? 'Yes' : 'Too Late'}</span></td>
                              <td>₹{o.total_urgent_cost_inr}</td>
                              <td>₹{o.extra_cost_total_inr}</td>
                              <td style={{ fontSize: '12px' }}>{o.required_approvers.join(', ')}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              ))}
              <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '6px' }}>
                Shows substitute parts separately with safety warnings. Do not order or fit an unconfirmed substitute without engineer approval.
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
