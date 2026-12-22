import { useEffect, useState } from 'react'
import { partsAPI, forecastAPI } from '../api'
import { format30DaySummary, formatWholeParts, formatWholeRange } from '../utils/formatDemand'

export default function Forecast({ asOfDate }: { asOfDate: string }) {
  const [parts, setParts] = useState<any[]>([])
  const [selectedPart, setSelectedPart] = useState('')
  const [forecast, setForecast] = useState<any>(null)
  const [showDetails, setShowDetails] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    partsAPI.list()
      .then(res => setParts(res.data))
      .catch(err => setError(err.response?.data?.detail || err.message))
  }, [])

  const handleForecast = () => {
    if (!selectedPart) return
    setLoading(true)
    setError('')
    setForecast(null)
    forecastAPI.get(selectedPart, asOfDate)
      .then(res => {
        setForecast(res.data)
        setLoading(false)
      })
      .catch(err => {
        setError(err.response?.data?.detail || err.message)
        setLoading(false)
      })
  }

  return (
    <div>
      <div className="card">
        <h2>Expected Demand (Next 7, 30, and 90 Days)</h2>
        <div className="form-group">
          <label>Choose a Part:</label>
          <select
            value={selectedPart}
            onChange={(e) => {
              setSelectedPart(e.target.value)
              setError('')
              setForecast(null)
            }}
          >
            <option value="">-- Choose a part --</option>
            {parts.map(p => (
              <option key={p.part_code} value={p.part_code}>
                {p.part_code} - {p.description}
              </option>
            ))}
          </select>
        </div>
        <button onClick={handleForecast} disabled={!selectedPart || loading}>
          {loading ? 'Calculating...' : 'See Expected Need'}
        </button>
      </div>

      {error && <div className="error">Could not load expected demand: {error}</div>}

      {forecast && (
        <div className="card">
          <h2>
            Expected Demand for {forecast.part_code}
            <span className="badge badge-low" style={{ marginLeft: '10px' }}>Rules {forecast.policy_version}</span>
          </h2>
          {!forecast.has_history ? (
            <div style={{ backgroundColor: '#fef3cd', borderLeft: '4px solid #f0ad4e', padding: '12px', borderRadius: '4px', color: '#856404' }}>
              No past usage recorded for this part. A person must review before ordering.
            </div>
          ) : (
            <>
              {forecast.low_history_warning && (
                <div style={{ backgroundColor: '#fef3cd', borderLeft: '4px solid #f0ad4e', padding: '10px', borderRadius: '4px', color: '#856404', marginBottom: '12px' }}>
                  Short history: only {forecast.data_points_weeks} weeks of past usage exist, so the Likely Range is wider.
                </div>
              )}
              {forecast.machine_condition_alerts?.length > 0 && (
                <div style={{ backgroundColor: '#eef6fd', borderLeft: '4px solid #426B8F', padding: '10px', borderRadius: '4px', color: '#1E293B', marginBottom: '12px', fontSize: '13px' }}>
                  <strong>Machine Condition Check (+{forecast.condition_uplift_pct}% risk added):</strong>
                  {forecast.machine_condition_alerts.map((a: any) => (
                    <div key={a.machine_id}>
                      • {a.machine_id} ({a.machine_model}): vibration {a.vibration_mm_s} mm/s, temp {a.temperature_c}°C — {a.note}
                    </div>
                  ))}
                </div>
              )}
              <p style={{ fontSize: '14.5px', fontWeight: 600, color: 'var(--charcoal)', backgroundColor: 'var(--bg-cream)', padding: '10px 12px', borderRadius: '6px', borderLeft: '4px solid var(--teal)', marginBottom: '12px' }}>
                {format30DaySummary(forecast.forecast['30d'])}
              </p>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Time Period</th>
                      <th>Regular Need</th>
                      <th>Needed for Repairs</th>
                      <th>Total Expected Need</th>
                      <th>Based on Recent Use</th>
                      <th>Likely Range</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(['7d', '30d', '90d'] as const).map(h => {
                      const repairQty = forecast.open_breakdown_included ? forecast.open_breakdown_jobs.qty : 0
                      return (
                        <tr key={h}>
                          <td><strong>{h === '7d' ? 'Next 7 Days' : h === '30d' ? 'Next 30 Days' : 'Next 90 Days'}</strong></td>
                          <td>{formatWholeParts(forecast.routine_forecast[h])}</td>
                          <td>{repairQty === 1 ? '1 part' : `${repairQty} parts`}</td>
                          <td><strong>{formatWholeParts(forecast.forecast[h])}</strong></td>
                          <td>{formatWholeParts(forecast.baseline[h])}</td>
                          <td>{formatWholeRange(forecast.uncertainty[h].low, forecast.uncertainty[h].high)}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              <p style={{ marginTop: '10px', fontSize: '12px', color: 'var(--text-muted)' }}>
                Compares expected regular need plus parts needed for repairs against recent use, with the Likely Range of outcomes.
              </p>
              <div style={{ marginTop: '10px' }}>
                <button
                  type="button"
                  className="btn-outline"
                  onClick={() => setShowDetails((v) => !v)}
                  style={{ fontSize: '12.5px', padding: '6px 12px' }}
                >
                  {showDetails ? 'Hide calculation details' : 'See calculation details'}
                </button>
              </div>
              {showDetails && (
                <div style={{ marginTop: '12px', padding: '12px', backgroundColor: 'var(--bg-cream)', borderRadius: '6px', border: '1px solid var(--border)', fontSize: '12.5px' }}>
                  <div className="table-wrap" style={{ marginBottom: '8px' }}>
                    <table>
                      <thead>
                        <tr>
                          <th>Period</th>
                          <th>Regular (exact)</th>
                          <th>Repairs (exact)</th>
                          <th>Total (exact)</th>
                          <th>Recent Use (exact)</th>
                          <th>Range (exact)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(['7d', '30d', '90d'] as const).map(h => (
                          <tr key={h}>
                            <td>{h}</td>
                            <td className="num">{forecast.routine_forecast[h]}</td>
                            <td className="num">{forecast.open_breakdown_included ? forecast.open_breakdown_jobs.qty : 0}</td>
                            <td className="num">{forecast.forecast[h]}</td>
                            <td className="num">{forecast.baseline[h]}</td>
                            <td className="num">{forecast.uncertainty[h].low} – {forecast.uncertainty[h].high}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div style={{ color: 'var(--text-muted)' }}>
                    <strong>Method:</strong> Trend from Past Usage · <strong>Overall weekly average:</strong> {forecast.weekly_avg_qty} ·{' '}
                    <strong>Last 12 weeks average:</strong> {forecast.recent_12wk_weekly_avg} · <strong>Weeks of data:</strong> {forecast.data_points_weeks} weeks
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  )
}
