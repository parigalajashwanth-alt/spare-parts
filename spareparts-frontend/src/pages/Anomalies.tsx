import { useEffect, useState } from 'react'
import { anomaliesAPI } from '../api'
import { formatDateHuman } from '../utils/formatDisplay'

const CATEGORY_LABELS: Record<string, string> = {
  DUPLICATE_PART: 'Duplicate Part',
  COUNT_MISMATCH: 'Count Mismatch',
  UNUSUAL_STOCK_CHANGE: 'Unusual Stock Change',
  ABNORMAL_PRICE: 'Big Price Jump',
  REPEATED_EMERGENCY_PO: 'Repeated Urgent Orders',
  OVERDUE_PO: 'Late Purchase Order',
  USAGE_SPIKE: 'Sudden Usage Spike',
}

export default function Anomalies({
  asOfDate,
  onSelectPart,
}: {
  asOfDate: string
  onSelectPart: (code: string) => void
}) {
  const [data, setData] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    setLoading(true)
    anomaliesAPI.list(asOfDate)
      .then(res => { setData(res.data); setLoading(false) })
      .catch(err => { setError(err.response?.data?.detail || err.message); setLoading(false) })
  }, [asOfDate])

  if (loading) return <div className="loading">Checking for Unusual Activity...</div>
  if (error) return <div className="error">Could not load Unusual Activity: {error}</div>
  if (!data) return null

  return (
    <div>
      <div className="grid">
        <div className="stat-box"><h3>Total Unusual Items</h3><div className="value">{data.total}</div></div>
        <div className="stat-box"><h3>High Priority</h3><div className="value" style={{ color: '#c33' }}>{data.high_severity}</div></div>
        <div className="stat-box"><h3>Types Found</h3><div className="value">{Object.keys(data.by_category).length}</div></div>
      </div>

      <div className="card">
        <h2>Unusual Activity Found (Date: {formatDateHuman(data.as_of_date)})</h2>
        <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '12px' }}>
          Review unusual changes flagged from your data, starting with High Priority items.
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Priority</th><th>Type</th><th>Part Code</th><th>What Happened (Confirmed Fact)</th><th>Details</th><th>Suggested Action</th></tr>
            </thead>
            <tbody>
              {data.anomalies.map((a: any) => (
                <tr key={a.id}>
                  <td><span className={`badge badge-${a.severity.toLowerCase()}`}>{a.severity}</span></td>
                  <td style={{ fontSize: '12px' }}>{CATEGORY_LABELS[a.category] || a.category}</td>
                  <td>
                    {a.part_code.includes(',') ? (
                      <strong>{a.part_code}</strong>
                    ) : (
                      <button onClick={() => onSelectPart(a.part_code)} style={{ padding: '3px 8px', fontSize: '12px' }}>
                        {a.part_code}
                      </button>
                    )}
                  </td>
                  <td>{a.summary}</td>
                  <td style={{ fontSize: '12px', color: '#555' }}>{a.evidence}</td>
                  <td style={{ fontSize: '12px' }}>{a.recommended_action}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '10px' }}>
          Automatically flags sudden usage spikes, duplicate parts, count mismatches, price jumps over 25%, repeated urgent orders, and late Purchase Orders.
        </p>
      </div>
    </div>
  )
}
