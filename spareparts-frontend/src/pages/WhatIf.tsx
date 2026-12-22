import { useEffect, useState } from 'react'
import { partsAPI, whatifAPI } from '../api'
import { formatWholeParts } from '../utils/formatDemand'
import { formatDateHuman, formatDays, formatMoney, formatOverstockRiskLabel, formatStockoutRiskLabel } from '../utils/formatDisplay'

export default function WhatIf({ asOfDate }: { asOfDate: string }) {
  const [parts, setParts] = useState<any[]>([])
  const [selectedPart, setSelectedPart] = useState('')
  const [demand, setDemand] = useState('1.0')
  const [leadTime, setLeadTime] = useState('')
  const [orderQty, setOrderQty] = useState('')
  const [result, setResult] = useState<any>(null)
  const [showDetails, setShowDetails] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    partsAPI.list()
      .then(res => setParts(res.data))
      .catch(err => setError(err.response?.data?.detail || err.message))
  }, [])

  const handleAnalyze = () => {
    if (!selectedPart) return
    setError('')
    setResult(null)

    const demandNum = parseFloat(demand)
    if (!Number.isFinite(demandNum) || demandNum <= 0 || demandNum > 20) {
      setError('Demand change must be between 0.1 and 20.')
      return
    }
    const payload: any = { part_code: selectedPart, demand_multiplier: demandNum }
    if (leadTime !== '') {
      const lt = parseInt(leadTime, 10)
      if (!Number.isInteger(lt) || lt < 0 || lt > 365) {
        setError('Delivery Time must be a whole number between 0 and 365 days.')
        return
      }
      payload.lead_time_days = lt
    }
    if (orderQty !== '') {
      const oq = parseInt(orderQty, 10)
      if (!Number.isInteger(oq) || oq < 0 || oq > 100000) {
        setError('Order quantity must be 0 or more.')
        return
      }
      payload.order_qty = oq
    }

    setLoading(true)
    whatifAPI.analyze(selectedPart, payload, asOfDate)
      .then(res => {
        setResult(res.data)
        setLoading(false)
      })
      .catch(err => {
        const detail = err.response?.data?.detail
        setError(Array.isArray(detail) ? detail.map((d: any) => d.msg).join('; ') : (detail || err.message))
        setLoading(false)
      })
  }

  return (
    <div>
      <div className="card">
        <h2>Try a Change</h2>
        <p style={{ color: 'var(--text-muted)', marginBottom: '16px', fontSize: '13.5px' }}>
          Change how much is used, Delivery Time, or order quantity to see how it affects when stock runs out, Too Much Stock risk, and cost.
        </p>

        <div className="form-group">
          <label>Choose a Part:</label>
          <select value={selectedPart} onChange={(e) => { setSelectedPart(e.target.value); setResult(null); setError('') }}>
            <option value="">-- Choose a part --</option>
            {parts.map(p => (
              <option key={p.part_code} value={p.part_code}>{p.part_code} - {p.description}</option>
            ))}
          </select>
        </div>

        <div className="form-group">
          <label>Usage Change (1.0 = normal, 1.5 = 50% more):</label>
          <input type="number" step="0.1" min="0.1" max="20" value={demand} onChange={(e) => setDemand(e.target.value)} />
        </div>

        <div className="form-group">
          <label>Delivery Time in Days (optional):</label>
          <input type="number" min="0" max="365" value={leadTime} onChange={(e) => setLeadTime(e.target.value)} placeholder="Leave blank to use normal Delivery Time" />
        </div>

        <div className="form-group">
          <label>Order Quantity (optional):</label>
          <input type="number" min="0" max="100000" value={orderQty} onChange={(e) => setOrderQty(e.target.value)} placeholder="Leave blank to use suggested amount" />
        </div>

        <button onClick={handleAnalyze} disabled={!selectedPart || loading}>
          {loading ? 'Checking...' : 'Test This Change'}
        </button>
      </div>

      {error && <div className="error">{error}</div>}

      {result && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '6px' }}>
            <h2 style={{ marginBottom: 0, border: 'none', paddingBottom: 0 }}>Results for {result.part_code} (Rules {result.policy_version})</h2>
            <button type="button" className="btn-outline" onClick={() => setShowDetails(v => !v)} style={{ fontSize: '12px', padding: '5px 10px' }}>
              {showDetails ? 'Hide details' : 'See details'}
            </button>
          </div>
          <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '12px' }}>
            Compare your normal plan against this test change before deciding whether to adjust your order.
          </p>
          <div className="grid">
            <div className="stat-box">
              <h3>Your Test Settings</h3>
              <p>Usage: ×{result.scenario.demand_multiplier}</p>
              <p>Delivery Time: {formatDays(result.scenario.lead_time_days)}</p>
              <p>Order Qty: {result.scenario.order_qty} parts</p>
            </div>
            <div className="stat-box">
              <h3>Normal Plan</h3>
              <p>30-Day Need: {formatWholeParts(result.baseline['30d_forecast'])}</p>
              <p>Suggested Order: {formatWholeParts(result.baseline.suggested_reorder_qty)}</p>
              <p>Normal Cost: {formatMoney(result.baseline.reorder_cost_inr)}</p>
              {showDetails && <small style={{ color: 'var(--text-muted)' }}>Exact 30d: {result.baseline['30d_forecast']}</small>}
            </div>
            <div className="stat-box">
              <h3>With Your Change</h3>
              <p>30-Day Need: {formatWholeParts(result.forecast['30d_forecast'])}</p>
              <p>Buffer Stock Needed: {formatWholeParts(result.forecast.safety_stock_recommended)}</p>
              <p>Days Stock Will Last: {formatDays(result.forecast.projected_cover_days)}</p>
              {showDetails && <small style={{ color: 'var(--text-muted)' }}>Exact 30d: {result.forecast['30d_forecast']}</small>}
            </div>
            <div className="stat-box">
              <h3>Risk &amp; Cost Effect</h3>
              <p>Run-Out Risk: <span className={`badge badge-${result.impact.stockout_risk.toLowerCase()}`}>{formatStockoutRiskLabel(result.impact.stockout_risk)}</span></p>
              <p>Too Much Stock Risk: <span className={`badge badge-${result.impact.excess_stock_risk.toLowerCase()}`}>{formatOverstockRiskLabel(result.impact.excess_stock_risk)}</span></p>
              <p>Cost Difference: {formatMoney(result.impact.cost_change_inr)}</p>
            </div>
          </div>
          {result.impact.estimated_stockout_date && (
            <div className="stat-box">
              <h3>Expected Run-Out Date</h3>
              <p style={{ fontSize: '18px', fontWeight: 'bold' }}>
                {formatDateHuman(result.impact.estimated_stockout_date)} ({formatDays(result.impact.days_to_stockout)} left)
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
