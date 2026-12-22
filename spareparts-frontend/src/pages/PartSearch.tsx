import { useRef, useState } from 'react'
import { partsAPI } from '../api'
import PartSuggestList, { PartSuggestion } from '../components/PartSuggestList'
import { formatMatchStrength } from '../utils/formatDisplay'

export default function PartSearch({ onSelectPart }: { onSelectPart: (code: string) => void }) {
  const [query, setQuery] = useState('')
  const [machineId, setMachineId] = useState('')
  const [suggestions, setSuggestions] = useState<PartSuggestion[]>([])
  const suggestSeq = useRef(0)
  const [results, setResults] = useState<any[]>([])
  const [searched, setSearched] = useState(false)
  const [showDetails, setShowDetails] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [confirmedCodes, setConfirmedCodes] = useState<Record<string, boolean>>({})

  const runSearchFor = async (qText: string) => {
    if (!qText.trim()) {
      setError('Type a Part Code, supplier code, part name, or machine name.')
      return
    }
    setSuggestions([])
    setLoading(true)
    setError('')
    setSearched(false)
    try {
      const res = await partsAPI.search(qText.trim(), machineId || undefined)
      setResults(res.data)
      setSearched(true)
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setLoading(false)
  }

  const handleSearch = () => runSearchFor(query)

  const handleQueryChange = (val: string) => {
    setQuery(val)
    const seq = ++suggestSeq.current
    if (!val.trim()) {
      setSuggestions([])
      return
    }
    partsAPI.suggest(val.trim())
      .then((res) => {
        if (seq === suggestSeq.current) setSuggestions(res.data || [])
      })
      .catch(() => {
        if (seq === suggestSeq.current) setSuggestions([])
      })
  }

  const compatLabel = (status: string) => {
    if (status === 'CONFIRMED') return 'Confirmed Fit'
    if (status === 'UNCONFIRMED') return 'Compatibility not confirmed'
    if (status === 'INCOMPATIBLE') return 'Does Not Fit'
    return status
  }

  return (
    <div>
      <div className="card">
        <h2>Part Search</h2>
        <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '14px' }}>
          Find parts by Part Code, supplier code (like <code>DIS-BRG204</code>), machine name (like <code>M01</code>), common name, or even with small spelling mistakes (like <code>baring</code>).
        </p>
        <div className="grid">
          <div className="form-group">
            <label>What Are You Looking For?</label>
            <div style={{ position: 'relative', maxWidth: '440px' }}>
              <input
                value={query}
                onChange={(e) => handleQueryChange(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') setSuggestions([])
                  else if (e.key === 'Enter') handleSearch()
                }}
                onBlur={() => setTimeout(() => setSuggestions([]), 120)}
                placeholder="e.g., BRG-204, DIS-BRG204, ball baring M01"
                style={{ maxWidth: '100%' }}
              />
              <PartSuggestList
                suggestions={suggestions}
                onSelect={(item) => {
                  setQuery(item.part_code)
                  setSuggestions([])
                  runSearchFor(item.part_code)
                }}
              />
            </div>
          </div>
          <div className="form-group">
            <label>Machine (optional):</label>
            <select value={machineId} onChange={(e) => setMachineId(e.target.value)}>
              <option value="">All machines</option>
              <option value="M01">M01 — CNV-500 Conveyor</option>
              <option value="M02">M02 — PKG-200 Packer</option>
              <option value="M03">M03 — HYD-80 Press</option>
              <option value="M04">M04 — CNC-350 Lathe</option>
              <option value="M05">M05 — AC-75 Compressor</option>
            </select>
          </div>
        </div>
        <button onClick={handleSearch} disabled={loading}>{loading ? 'Searching...' : 'Search Parts'}</button>
        <button onClick={() => { setQuery('bearing for M01'); setMachineId('M01') }} style={{ marginLeft: '8px', backgroundColor: '#6c757d' }}>
          Try: bearing for M01
        </button>
      </div>

      {error && <div className="error">{error}</div>}

      {searched && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '6px' }}>
            <h2 style={{ marginBottom: 0, border: 'none', paddingBottom: 0 }}>Matching Parts ({results.length})</h2>
            <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
              <button type="button" className="btn-outline" onClick={() => setShowDetails(v => !v)} style={{ fontSize: '12px', padding: '5px 10px' }}>
                {showDetails ? 'Hide details' : 'See details'}
              </button>
              {results[0]?.search_mode && (
                <span className={`badge ${results[0].search_mode === 'gemini_embeddings' ? 'badge-low' : 'badge-medium'}`}>
                  {results[0].search_mode === 'gemini_embeddings' ? 'Gemini Embeddings' : 'Built-in Text Backup'}
                </span>
              )}
            </div>
          </div>
          <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '12px' }}>
            Review the matches below and tick the confirmation box before viewing any unconfirmed part.
          </p>
          {results.length === 0 ? (
            <p style={{ color: 'var(--text-muted)' }}>No matching parts found. Try a simpler word or check the machine name.</p>
          ) : (
            <>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Part Code &amp; Name</th>
                      <th>Match Strength</th>
                      <th>Available to Use</th>
                      <th>Why It Matched</th>
                      <th>Machine Fit</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {results.map(r => {
                      const needsAck = r.requires_confirmation
                      const acked = !!confirmedCodes[r.part_code]
                      return (
                        <tr key={r.part_code}>
                          <td>
                            <strong>{r.part_code}</strong>
                            <div style={{ fontSize: '12px', color: '#555' }}>{r.description}</div>
                          </td>
                          <td>
                            <strong>{formatMatchStrength(r.match_score)}</strong>
                            {showDetails && <div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Score: {r.match_score.toFixed(2)}</div>}
                          </td>
                          <td className="num">{r.usable_qty}</td>
                          <td style={{ fontSize: '12px' }}>
                            {r.match_reasons.map((m: string, i: number) => <div key={i}>• {m}</div>)}
                          </td>
                          <td style={{ fontSize: '12px' }}>
                            {r.compatibility.length === 0 ? (
                              <span className="badge badge-medium">Not Listed</span>
                            ) : (
                              r.compatibility.map((c: any, i: number) => (
                                <div key={i} style={{ marginBottom: '2px' }}>
                                  {c.machine_id}: <span className={`badge ${c.status === 'CONFIRMED' ? 'badge-low' : c.status === 'UNCONFIRMED' ? 'badge-medium' : 'badge-high'}`}>{compatLabel(c.status)}</span>
                                </div>
                              ))
                            )}
                            {r.compatibility_warning && (
                              <div style={{ color: '#856404', marginTop: '4px' }}>{r.compatibility_warning}</div>
                            )}
                          </td>
                          <td>
                            {needsAck && (
                              <label style={{ display: 'flex', alignItems: 'center', gap: '4px', fontSize: '11px', marginBottom: '6px' }}>
                                <input
                                  type="checkbox"
                                  checked={acked}
                                  onChange={(e) => setConfirmedCodes({ ...confirmedCodes, [r.part_code]: e.target.checked })}
                                />
                                I understand fit must be confirmed
                              </label>
                            )}
                            <button onClick={() => onSelectPart(r.part_code)} disabled={needsAck && !acked}>
                              View Part
                            </button>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '10px' }}>
                Shows why each part matched and whether it is confirmed to fit your machine. Unconfirmed parts require ticking the confirmation box first.
              </p>
            </>
          )}
        </div>
      )}
    </div>
  )
}
