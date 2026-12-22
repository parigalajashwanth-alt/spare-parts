import { useEffect, useState } from 'react'
import { partsAPI } from '../api'

export default function Inventory({ onSelectPart }: { onSelectPart: (code: string) => void }) {
  const [parts, setParts] = useState<any[]>([])
  const [filter, setFilter] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    setLoading(true)
    partsAPI.list()
      .then(res => { setParts(res.data); setLoading(false) })
      .catch(err => { setError(err.response?.data?.detail || err.message); setLoading(false) })
  }, [])

  if (loading) return <div className="loading">Loading parts list...</div>
  if (error) return <div className="error">Could not load parts: {error}</div>

  const fl = filter.trim().toLowerCase()
  const filtered = fl
    ? parts.filter(p =>
        p.part_code.toLowerCase().includes(fl) ||
        p.description.toLowerCase().includes(fl) ||
        (p.common_name || '').toLowerCase().includes(fl)
      )
    : parts

  return (
    <div>
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', marginBottom: '6px' }}>
          <h2 style={{ marginBottom: 0, border: 'none', paddingBottom: 0 }}>Parts &amp; Stock ({filtered.length} of {parts.length} parts)</h2>
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter by Part Code or name..."
            style={{ maxWidth: '260px', width: '100%' }}
          />
        </div>
        <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '12px' }}>
          See exact stock counts for every spare part, and click Details to check machine fit or expected need.
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Part Code</th>
                <th>Part Name</th>
                <th>Importance</th>
                <th>Recorded / Counted</th>
                <th>Set Aside</th>
                <th>Available to Use</th>
                <th>Order Again When Stock Reaches</th>
                <th>Part Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map(p => (
                <tr key={p.part_code}>
                  <td>
                    <strong>{p.part_code}</strong>
                    {p.count_mismatch && <div style={{ fontSize: '11px', color: 'var(--danger)' }}>Physical count differs</div>}
                  </td>
                  <td>{p.description}</td>
                  <td><span className={`badge badge-${p.criticality.toLowerCase()}`}>{p.criticality}</span></td>
                  <td className="num">{p.system_qty} / {p.physical_qty}</td>
                  <td className="num">{p.reserved_qty}</td>
                  <td className="num"><strong>{p.usable_qty}</strong></td>
                  <td className="num">{p.reorder_level}</td>
                  <td>
                    <span className={`badge ${p.lifecycle_status === 'obsolete' ? 'badge-high' : 'badge-low'}`}>
                      {p.lifecycle_status === 'obsolete' ? 'No Longer Used' : 'In Use'}
                    </span>
                  </td>
                  <td><button onClick={() => onSelectPart(p.part_code)}>Details</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '10px' }}>
          Available to Use is recorded stock minus units Set Aside for scheduled jobs. Click Details to see suppliers, machine fit, and expected demand.
        </p>
      </div>
    </div>
  )
}
