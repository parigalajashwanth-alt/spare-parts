import { useEffect, useState } from 'react'
import { overstockAPI } from '../api'
import { formatDays, formatOverstockRiskLabel } from '../utils/formatDisplay'

export default function Overstock({
  asOfDate,
  onSelectPart,
}: {
  asOfDate: string
  onSelectPart: (code: string) => void
}) {
  const [data, setData] = useState<any[]>([])
  const [showDetails, setShowDetails] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    setLoading(true)
    setError('')
    overstockAPI.all(asOfDate)
      .then(res => {
        setData(res.data)
        setLoading(false)
      })
      .catch(err => {
        setError(err.response?.data?.detail || err.message)
        setLoading(false)
      })
  }, [asOfDate])

  if (loading) return <div className="loading">Checking for Too Much Stock...</div>
  if (error) return <div className="error">Could not load stock levels: {error}</div>

  const highRisk = data.filter(d => d.overstock_risk === 'HIGH').length
  const mediumRisk = data.filter(d => d.overstock_risk === 'MEDIUM').length
  const lowRisk = data.filter(d => d.overstock_risk === 'LOW').length
  const policyVersion = data[0]?.policy_version || 'v2.0'

  return (
    <div>
      <div className="grid">
        <div className="stat-box">
          <h3>High Risk ({policyVersion})</h3>
          <div className="value" style={{ color: '#d9534f' }}>{highRisk}</div>
        </div>
        <div className="stat-box">
          <h3>Medium Risk</h3>
          <div className="value" style={{ color: '#f0ad4e' }}>{mediumRisk}</div>
        </div>
        <div className="stat-box">
          <h3>Low Risk</h3>
          <div className="value" style={{ color: '#5cb85c' }}>{lowRisk}</div>
        </div>
      </div>

      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '6px' }}>
          <h2 style={{ marginBottom: 0, border: 'none', paddingBottom: 0 }}>Too Much Stock Check (Rules {policyVersion})</h2>
          <button type="button" className="btn-outline" onClick={() => setShowDetails(v => !v)} style={{ fontSize: '12px', padding: '5px 10px' }}>
            {showDetails ? 'Hide details' : 'See details'}
          </button>
        </div>
        <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '12px' }}>
          Check which parts have more stock than needed, and click any row to review options.
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Part Code</th>
                <th>Part Name</th>
                <th>Available to Use / Incoming</th>
                <th>Days Stock Will Last</th>
                <th>Risk Level</th>
                <th>Reasons</th>
                <th>Suggested Next Steps</th>
              </tr>
            </thead>
            <tbody>
              {data.map((item) => (
                <tr key={item.part_code} style={{ cursor: 'pointer' }} onClick={() => onSelectPart(item.part_code)}>
                  <td>
                    <strong>{item.part_code}</strong>
                    {item.lifecycle_status === 'obsolete' && <div style={{ fontSize: '11px', color: '#c33' }}>No Longer Used</div>}
                    {item.requires_engineer_review && <div style={{ fontSize: '11px', color: '#856404' }}>Needs engineer review</div>}
                  </td>
                  <td>{item.description}</td>
                  <td>{item.usable_qty} / {item.confirmed_incoming_qty}</td>
                  <td>
                    {item.stock_cover_days !== null ? formatDays(item.stock_cover_days) : 'Not used recently'}
                    {showDetails && item.stock_cover_days !== null && <div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Exact: {item.stock_cover_days} days</div>}
                  </td>
                  <td><span className={`badge badge-${item.overstock_risk.toLowerCase()}`}>{formatOverstockRiskLabel(item.overstock_risk)}</span></td>
                  <td style={{ fontSize: '12px', color: '#555' }}>
                    {item.contributing_factors.map((f: string, i: number) => (
                      <div key={i}>• {f}</div>
                    ))}
                  </td>
                  <td style={{ fontSize: '12px', color: '#333' }}>
                    {item.suggested_controls.map((c: string, i: number) => (
                      <div key={i}>→ {c}</div>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '10px' }}>
          Shows parts that may sit on the shelf too long, are No Longer Used, or have too many open Purchase Orders. Click any row for full part details.
        </p>
      </div>
    </div>
  )
}
