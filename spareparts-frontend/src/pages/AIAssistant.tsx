import { useEffect, useRef, useState } from 'react'
import { assistantAPI, docsAPI } from '../api'
import { formatDateHuman } from '../utils/formatDisplay'

const HELP_MENU_OPTIONS: {
  num: number
  title: string
  prompt: string
  type: 'query' | 'message'
}[] = [
  { num: 1, title: 'Parts & Stock', prompt: 'How many BRG-204 are available to use?', type: 'query' },
  { num: 2, title: 'Expected Demand', prompt: 'What is the expected need for BRG-204 in the next 30 days?', type: 'query' },
  { num: 3, title: 'Urgent Breakdown', prompt: 'Machine M01 needs 3 BRG-204 within 24 hours. What can we do?', type: 'query' },
  { num: 4, title: 'Part Search', prompt: 'Find a part called prox sensor.', type: 'query' },
  { num: 5, title: 'Suppliers', prompt: 'Which supplier can deliver BRG-204 fastest?', type: 'query' },
  { num: 6, title: 'Orders', prompt: 'Which purchase orders are waiting for approval?', type: 'query' },
  { num: 7, title: 'Too Much Stock', prompt: 'Which parts have too much stock?', type: 'query' },
  { num: 8, title: 'Company Rules', prompt: 'Who must approve an order above ₹50,000?', type: 'query' },
  { num: 9, title: 'Read a Message', prompt: 'Paste a maintenance request or supplier message.', type: 'message' },
]

const AGENT_LABELS: Record<string, string> = {
  ProcurementSearchAgent: 'Part & Supplier Checker',
  DemandInventoryAgent: 'Stock & Demand Checker',
}

const TOOL_LABELS: Record<string, string> = {
  search_parts: 'Searched parts list',
  check_compatibility: 'Checked machine fit',
  compare_suppliers: 'Compared supplier prices & delivery times',
  retrieve_policy_docs: 'Checked company rules',
  get_stockout_status: 'Checked stock & open Purchase Orders',
  get_demand_forecast: 'Calculated expected future need',
  get_overstock_risk: 'Checked for Too Much Stock',
}

export default function AIAssistant({ asOfDate, user }: { asOfDate: string; user?: any }) {
  const [tab, setTab] = useState<'coordinator' | 'rag' | 'parser'>('coordinator')
  const [showMenu, setShowMenu] = useState(true)
  const [modeInfo, setModeInfo] = useState<any>(null)
  const coordInputRef = useRef<HTMLTextAreaElement | null>(null)
  const msgInputRef = useRef<HTMLTextAreaElement | null>(null)

  const [coordQuery, setCoordQuery] = useState('')
  const [coordRes, setCoordRes] = useState<any>(null)

  const [ragQuery, setRagQuery] = useState('What is the rule for Too Much Stock and when do we reorder?')
  const [includeSuperseded, setIncludeSuperseded] = useState(false)
  const [ragRes, setRagRes] = useState<any>(null)

  const [msgType, setMsgType] = useState<'maintenance' | 'supplier'>('maintenance')
  const [msgText, setMsgText] = useState('Conveyor M01 bearing failed, need 3 BRG-204 within 24 hours urgently.')
  const [parseRes, setParseRes] = useState<any>(null)

  const [loading, setLoading] = useState(false)
  const [showTraceDetails, setShowTraceDetails] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    assistantAPI.mode().then(res => setModeInfo(res.data)).catch(() => {})
  }, [])

  const modeLabel = (m?: string) => (m === 'gemini' ? 'Gemini AI' : 'Built-in Backup (no external AI used)')

  const runCoord = async () => {
    setLoading(true); setError(''); setCoordRes(null)
    try {
      const res = await assistantAPI.coordinate({ query: coordQuery, as_of: asOfDate })
      setCoordRes(res.data)
      if (res.data?.is_unrelated) {
        setShowMenu(true)
      }
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setLoading(false)
  }

  const pickMenuOption = (opt: (typeof HELP_MENU_OPTIONS)[number]) => {
    setError('')
    if (opt.type === 'message') {
      setTab('parser')
      setMsgText('')
      setParseRes(null)
      setShowMenu(false)
      setTimeout(() => msgInputRef.current?.focus(), 40)
    } else {
      setTab('coordinator')
      setCoordQuery(opt.prompt)
      setShowMenu(false)
      setTimeout(() => coordInputRef.current?.focus(), 40)
    }
  }

  const runRag = async () => {
    setLoading(true); setError(''); setRagRes(null)
    try {
      const res = await docsAPI.query(ragQuery, asOfDate, includeSuperseded)
      setRagRes(res.data)
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setLoading(false)
  }

  const runParse = async () => {
    setLoading(true); setError(''); setParseRes(null)
    try {
      const res = await assistantAPI.parseMessage(msgText, msgType, asOfDate)
      setParseRes(res.data)
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setLoading(false)
  }

  const compatLabel = (s: string) => {
    if (s === 'CONFIRMED') return 'Confirmed Fit'
    if (s === 'UNCONFIRMED') return 'Compatibility not confirmed'
    if (s === 'INCOMPATIBLE') return 'Does Not Fit'
    return 'Not Listed'
  }

  return (
    <div>
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', alignItems: 'center', marginBottom: '12px' }}>
          <h2 style={{ marginBottom: 0, border: 'none', paddingBottom: 0 }}>AI Helper</h2>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn-outline"
              onClick={() => setShowMenu((v) => !v)}
              style={{ padding: '6px 12px', fontSize: '12.5px' }}
            >
              {showMenu ? 'Hide Menu' : 'Menu'}
            </button>
            {modeInfo && (
              <span className={`badge ${modeInfo.gemini_configured ? 'badge-low' : 'badge-medium'}`}>
                Mode: {modeLabel(modeInfo.ai_mode)}
              </span>
            )}
          </div>
        </div>
        <div className="nav">
          <button onClick={() => { setTab('coordinator'); setError('') }} className={tab === 'coordinator' ? 'active' : ''}>Ask About Any Part or Breakdown</button>
          <button onClick={() => { setTab('rag'); setError('') }} className={tab === 'rag' ? 'active' : ''}>Ask Company Rules</button>
          <button onClick={() => { setTab('parser'); setError('') }} className={tab === 'parser' ? 'active' : ''}>Read a Request or Supplier Message</button>
        </div>
      </div>

      {showMenu && (
        <div className="card" style={{ borderLeft: '4px solid var(--cocoa-brown)' }}>
          <p style={{ fontWeight: 700, fontSize: '14.5px', color: 'var(--cocoa-brown)', marginBottom: '6px' }}>
            Hi! I can help with your spare parts. Choose a topic or type your question.
          </p>
          <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '12px' }}>
            Signed in as <strong>{user?.role || 'User'}</strong>. Clicking an option fills the box so you can edit it before sending. The AI Helper never approves or places orders.
          </p>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '8px' }}>
            {HELP_MENU_OPTIONS.filter((opt) => user?.role !== 'Requester' || [1, 3, 4, 9].includes(opt.num)).map((opt) => (
              <button
                key={opt.num}
                type="button"
                className="btn-outline"
                onClick={() => pickMenuOption(opt)}
                style={{
                  textAlign: 'left',
                  padding: '10px 12px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '3px',
                  alignItems: 'flex-start',
                  whiteSpace: 'normal',
                }}
              >
                <span style={{ fontWeight: 700, fontSize: '13px', color: 'var(--cocoa-brown)' }}>
                  {opt.num}. {opt.title}
                </span>
                <span style={{ fontSize: '12px', color: 'var(--text-muted)', fontWeight: 400 }}>
                  {opt.prompt}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      {error && <div className="error">Could not complete request: {error}</div>}

      {tab === 'coordinator' && (
        <div className="card">
          <h2>Ask About Any Part or Breakdown (Date: {formatDateHuman(asOfDate)})</h2>
          <p style={{ fontSize: '12.5px', color: 'var(--text-muted)', marginBottom: '10px' }}>
            Checks stock, machine fit, suppliers, and company rules together. High-risk or unclear choices are always sent to a person to approve.
          </p>
          <div className="form-group">
            <label>Your Question:</label>
            <textarea
              ref={coordInputRef}
              rows={3}
              value={coordQuery}
              onChange={(e) => setCoordQuery(e.target.value)}
              placeholder="Choose a topic from the Menu above or type your question..."
              style={{ maxWidth: '100%' }}
            />
          </div>
          <button onClick={runCoord} disabled={loading || !coordQuery.trim()}>{loading ? 'Checking...' : 'Get Answer'}</button>

          {coordRes && (
            <div style={{ marginTop: '16px' }}>
              {coordRes.direct_answer && (
                <div style={{ backgroundColor: '#F3FAFF', borderLeft: '4px solid #4A3028', padding: '12px 14px', borderRadius: '8px', marginBottom: '12px', fontSize: '13.5px' }}>
                  <strong style={{ color: '#4A3028' }}>Direct Answer:</strong>
                  <div style={{ marginTop: '4px' }}>{coordRes.direct_answer}</div>
                </div>
              )}

              {coordRes.required_part_summary && (
                <div style={{ backgroundColor: '#FFFFFF', border: '1px solid #E4ECF4', padding: '12px', borderRadius: '8px', marginBottom: '10px', fontSize: '13px' }}>
                  <strong>Requested Part: {coordRes.required_part_summary.part_code}</strong>{' '}
                  <span className={`badge ${coordRes.required_part_summary.compatibility_status === 'CONFIRMED' ? 'badge-low' : 'badge-medium'}`}>
                    {compatLabel(coordRes.required_part_summary.compatibility_status)}
                  </span>
                  <div style={{ marginTop: '6px' }}>
                    Available to Use: <strong>{coordRes.required_part_summary.usable_qty}</strong> · Set Aside: {coordRes.required_part_summary.reserved_qty} · Confirmed Purchase Orders: {coordRes.required_part_summary.confirmed_incoming_qty} · Delivery Time: {coordRes.required_part_summary.lead_time_days} days · Suggested Order: <strong>{coordRes.required_part_summary.suggested_reorder_qty}</strong>
                  </div>
                </div>
              )}

              {coordRes.substitute_assessment && (
                <div style={{ backgroundColor: '#FEF3C7', borderLeft: '4px solid #92400E', padding: '12px', borderRadius: '8px', marginBottom: '10px', fontSize: '13px' }}>
                  <strong>Proposed Substitute (Checked Separately): {coordRes.substitute_assessment.part_code}</strong>{' '}
                  <span className={`badge ${coordRes.substitute_assessment.compatibility_status === 'CONFIRMED' ? 'badge-low' : 'badge-high'}`}>
                    {compatLabel(coordRes.substitute_assessment.compatibility_status)}
                  </span>
                  <div style={{ marginTop: '4px' }}>{coordRes.substitute_assessment.verdict}</div>
                </div>
              )}

              {coordRes.fallback_reason && coordRes.ai_mode === 'local_fallback' && (
                <div style={{ backgroundColor: '#fef3cd', borderLeft: '4px solid #f0ad4e', padding: '8px 10px', borderRadius: '4px', fontSize: '12px', color: '#856404', marginBottom: '10px' }}>
                  <strong>Using Built-in Backup:</strong> {coordRes.fallback_reason}
                </div>
              )}

              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '10px' }}>
                <span className={`badge ${coordRes.action_priority === 'URGENT' ? 'badge-high' : 'badge-low'}`}>
                  {coordRes.action_priority === 'URGENT' ? 'Urgent' : 'Routine'}
                </span>
                <span className="badge badge-low">Rules {coordRes.policy_version}</span>
                <span className={`badge ${coordRes.route_to_human_review ? 'badge-medium' : 'badge-low'}`}>
                  {coordRes.route_to_human_review ? 'Needs Person to Review' : 'Info Only'}
                </span>
                <span className="badge badge-low">{modeLabel(coordRes.ai_mode)}</span>
              </div>

              <div className="grid">
                <div style={{ backgroundColor: '#d1ecf1', padding: '12px', borderRadius: '6px', fontSize: '13px' }}>
                  <strong>Confirmed Facts</strong>
                  {coordRes.confirmed_facts.length === 0 ? <div>No direct stock facts matched.</div> : coordRes.confirmed_facts.map((f: string, i: number) => <div key={i} style={{ marginTop: '4px' }}>• {f}</div>)}
                </div>
                <div style={{ backgroundColor: '#fef3cd', padding: '12px', borderRadius: '6px', fontSize: '13px' }}>
                  <strong>Suggested Next Steps (Person must approve)</strong>
                  {coordRes.ai_suggestions.length === 0 ? <div>None.</div> : coordRes.ai_suggestions.map((s: string, i: number) => <div key={i} style={{ marginTop: '4px' }}>• {s}</div>)}
                </div>
              </div>

              {coordRes.human_review_reasons?.length > 0 && (
                <div className="error" style={{ marginTop: '10px' }}>
                  <strong>Why a Person Must Review:</strong>
                  {coordRes.human_review_reasons.map((r: string, i: number) => <div key={i}>• {r}</div>)}
                </div>
              )}

              <div style={{ marginTop: '14px' }}>
                <button
                  type="button"
                  className="btn-outline"
                  onClick={() => setShowTraceDetails(v => !v)}
                  style={{ fontSize: '12px', padding: '5px 10px' }}
                >
                  {showTraceDetails ? 'Hide details' : 'See details'}
                </button>
              </div>
              {showTraceDetails && (
                <>
                  <h3 style={{ marginTop: '12px', fontSize: '14px' }}>How This Answer Was Checked</h3>
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>Helper</th><th>Check Run</th><th>What It Found</th></tr></thead>
                      <tbody>
                        {coordRes.agent_trace.map((t: any, i: number) => (
                          <tr key={i}>
                            <td><strong>{AGENT_LABELS[t.agent] || t.agent}</strong></td>
                            <td>{TOOL_LABELS[t.tool] || t.tool}</td>
                            <td>{t.result_summary}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
                    Lists every check the helper ran to put this answer together.
                  </p>
                </>
              )}
            </div>
          )}
        </div>
      )}

      {tab === 'rag' && (
        <div className="card">
          <h2>Ask Company Rules (Date: {asOfDate})</h2>
          <div className="form-group">
            <label>Your Question:</label>
            <input value={ragQuery} onChange={(e) => setRagQuery(e.target.value)} style={{ maxWidth: '100%' }} />
          </div>
          <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px', marginBottom: '12px' }}>
            <input type="checkbox" checked={includeSuperseded} onChange={(e) => setIncludeSuperseded(e.target.checked)} />
            Also search older replaced rules (for comparison)
          </label>
          <button onClick={runRag} disabled={loading || !ragQuery.trim()}>{loading ? 'Searching...' : 'Search Company Rules'}</button>

          {ragRes && (
            <div style={{ marginTop: '16px' }}>
              {ragRes.fallback_reason && ragRes.ai_mode === 'local_fallback' && (
                <div style={{ backgroundColor: '#fef3cd', borderLeft: '4px solid #f0ad4e', padding: '8px 10px', borderRadius: '4px', fontSize: '12px', color: '#856404', marginBottom: '10px' }}>
                  <strong>Using Built-in Backup:</strong> {ragRes.fallback_reason} Showing exact wording from your Source Documents.
                </div>
              )}
              <div style={{ backgroundColor: '#fef3cd', padding: '12px', borderRadius: '6px', whiteSpace: 'pre-line', fontSize: '13px', marginBottom: '12px' }}>
                <strong>Suggested Answer ({modeLabel(ragRes.ai_mode)}):</strong>
                <div style={{ marginTop: '6px' }}>{ragRes.answer}</div>
              </div>
              <h3 style={{ fontSize: '14px', marginBottom: '6px' }}>Source Documents</h3>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Source Document</th><th>Version</th><th>Active Dates</th><th>Exact Rule Text</th></tr></thead>
                  <tbody>
                    {ragRes.citations.map((c: any, i: number) => (
                      <tr key={i}>
                        <td><strong>{c.title}</strong><div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>{c.filename}</div></td>
                        <td>{c.version}{c.superseded && <span className="badge badge-high" style={{ marginLeft: '4px' }}>Replaced</span>}</td>
                        <td>{c.effective_from ? formatDateHuman(c.effective_from) : 'No start date'}{c.effective_to ? ` → ${formatDateHuman(c.effective_to)}` : ' onward'}</td>
                        <td>{c.text}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
                Exact lines from the company rule files that apply on your chosen date.
              </p>
            </div>
          )}
        </div>
      )}

      {tab === 'parser' && (
        <div className="card">
          <h2>Read a Request or Supplier Message</h2>
          <div className="form-group">
            <label>Message From:</label>
            <select
              value={msgType}
              onChange={(e) => {
                const t = e.target.value as 'maintenance' | 'supplier'
                setMsgType(t)
                setMsgText(
                  t === 'maintenance'
                    ? 'Conveyor M01 bearing failed, need 3 BRG-204 within 24 hours urgently.'
                    : 'QuickSpares can deliver BRG204-A tomorrow for Rs 543 plus Rs 130 urgent fee.'
                )
                setParseRes(null)
              }}
            >
              <option value="maintenance">Maintenance Team Request</option>
              <option value="supplier">Supplier Message or Quote</option>
            </select>
          </div>
          <div className="form-group">
            <label>Paste Message Here:</label>
            <textarea
              ref={msgInputRef}
              rows={3}
              value={msgText}
              onChange={(e) => setMsgText(e.target.value)}
              placeholder="Paste a maintenance request or supplier message..."
              style={{ maxWidth: '100%' }}
            />
          </div>
          <button onClick={runParse} disabled={loading || !msgText.trim()}>{loading ? 'Reading...' : 'Read Details'}</button>

          {parseRes && (
            <div style={{ marginTop: '16px', backgroundColor: '#f8f9fa', padding: '14px', borderRadius: '8px' }}>
              {parseRes.fallback_reason && parseRes.ai_mode === 'local_fallback' && (
                <div style={{ backgroundColor: '#fef3cd', borderLeft: '4px solid #f0ad4e', padding: '8px 10px', borderRadius: '4px', fontSize: '12px', color: '#856404', marginBottom: '8px' }}>
                  <strong>Using Built-in Backup:</strong> Extracted details using built-in rules.
                </div>
              )}
              <div style={{ marginBottom: '10px' }}>
                <span className="badge badge-low">{modeLabel(parseRes.ai_mode)}</span>
                <strong style={{ marginLeft: '8px', fontSize: '13px' }}>Details Found (Please check before acting)</strong>
              </div>
              <div className="grid" style={{ marginBottom: 0 }}>
                {Object.entries(parseRes.parsed).map(([k, v]) => (
                  <div key={k} className="stat-box" style={{ padding: '10px 12px' }}>
                    <h3 style={{ fontSize: '11px' }}>{k.replace(/_/g, ' ')}</h3>
                    <div style={{ fontSize: '13.5px', fontWeight: 600 }}>
                      {v === null || v === undefined ? 'Not mentioned' : typeof v === 'boolean' ? (v ? 'Yes' : 'No') : String(v)}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
