import { useEffect, useState } from 'react'
import { docsAPI, importAPI } from '../api'
import { formatDateHuman } from '../utils/formatDisplay'

const TABLE_LABELS: Record<string, string> = {
  parts: 'Parts List',
  usage_history: 'Past Weekly Usage',
  purchase_orders: 'Purchase Orders',
  stock_movements: 'Stock Changes',
  maintenance_jobs: 'Repair & Maintenance Jobs',
  machine_condition: 'Machine Health Readings',
}

export default function Settings({
  asOfDate,
  user,
}: {
  asOfDate: string
  onChangeAsOfDate?: (d: string) => void
  user: any
}) {
  const [docsData, setDocsData] = useState<any>(null)
  const [tables, setTables] = useState<any[]>([])
  const [selectedTable, setSelectedTable] = useState('parts')
  const [file, setFile] = useState<File | null>(null)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [uploading, setUploading] = useState(false)

  const canImport = user?.role === 'Store Officer'

  useEffect(() => {
    if (canImport) {
      importAPI.tables().then(res => setTables(res.data.tables)).catch(() => {})
    }
  }, [canImport])

  useEffect(() => {
    docsAPI.list(asOfDate).then(res => setDocsData(res.data)).catch(() => {})
  }, [asOfDate])

  const handleUpload = async () => {
    if (!file || !canImport) return
    setUploading(true); setMsg(''); setErr('')
    try {
      const res = await importAPI.uploadCsv(selectedTable, file)
      setMsg(res.data.message)
      setFile(null)
    } catch (e: any) {
      setErr(e.response?.data?.detail || e.message)
    }
    setUploading(false)
  }

  const activeTable = tables.find(t => t.name === selectedTable)

  return (
    <div style={{ minWidth: 0 }}>
      <div style={{ marginBottom: '16px' }}>
        <h1 style={{ fontSize: '24px', marginBottom: '2px' }}>Data &amp; Rules</h1>
        <p style={{ fontSize: '13.5px', color: 'var(--text-muted)' }}>
          Company rule documents for your selected date{canImport ? ' and CSV data upload' : ''}.
        </p>
      </div>

      {canImport && (
        <div className="card">
          <h2>Upload Data File (CSV)</h2>
          {msg && <div style={{ backgroundColor: 'var(--ok-bg)', padding: '10px', borderRadius: '6px', marginBottom: '10px', color: 'var(--ok)', overflowWrap: 'anywhere' }}>{msg}</div>}
          {err && <div className="error" style={{ overflowWrap: 'anywhere' }}>{err}</div>}
          <div className="grid">
            <div className="form-group">
              <label>What Are You Uploading?</label>
              <select value={selectedTable} onChange={(e) => setSelectedTable(e.target.value)} style={{ maxWidth: '100%' }}>
                {tables.map(t => <option key={t.name} value={t.name}>{TABLE_LABELS[t.name] || t.name}</option>)}
              </select>
            </div>
            <div className="form-group">
              <label>Choose CSV File:</label>
              <input type="file" accept=".csv" onChange={(e) => setFile(e.target.files?.[0] || null)} style={{ maxWidth: '100%' }} />
            </div>
          </div>
          <button onClick={handleUpload} disabled={!file || uploading}>{uploading ? 'Uploading...' : 'Upload CSV File'}</button>
          {activeTable && (
            <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '10px', whiteSpace: 'normal', overflowWrap: 'anywhere', wordBreak: 'break-word', lineHeight: 1.5 }}>
              <strong>Required columns:</strong>{' '}
              {activeTable.required_columns.map((col: string, idx: number) => (
                <span key={col}>
                  <code style={{ overflowWrap: 'anywhere', wordBreak: 'break-word' }}>{col}</code>
                  {idx < activeTable.required_columns.length - 1 ? ', ' : ''}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {docsData && (
        <div className="card">
          <h2>Company Rules &amp; Source Documents (Date: {formatDateHuman(docsData.as_of_date)})</h2>
          <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '12px' }}>
            Check which company rule books are active for your selected date before approving or ordering.
          </p>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Source Document</th><th>Version</th><th>Active Dates</th><th>Status</th></tr></thead>
              <tbody>
                {docsData.documents.map((d: any) => (
                  <tr key={d.filename}>
                    <td><strong>{d.title}</strong><div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>{d.filename}</div></td>
                    <td>{d.version}</td>
                    <td>{d.effective_from ? formatDateHuman(d.effective_from) : 'No start date'}{d.effective_to ? ` to ${formatDateHuman(d.effective_to)}` : ' onward'}</td>
                    <td>
                      <span className={`badge ${d.active_for_date ? 'badge-ok' : 'badge-high'}`}>
                        {d.active_for_date ? 'In Effect' : 'Replaced'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
            Shows which rule books are active on your chosen date and which older versions were replaced.
          </p>
        </div>
      )}
    </div>
  )
}
