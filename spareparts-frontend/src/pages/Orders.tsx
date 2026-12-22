import { useEffect, useState } from 'react'
import { ordersAPI, partRequestsAPI, partsAPI, suppliersAPI } from '../api'
import { formatDateHuman, formatMoney } from '../utils/formatDisplay'

export default function Orders({ user }: { user?: any }) {
  const isRequester = user?.role === 'Requester'
  const canReviewRequests = user?.role === 'Store Officer' || user?.role === 'Purchase Manager'
  const [orders, setOrders] = useState<any[]>([])
  const [partRequests, setPartRequests] = useState<any[]>([])
  const [parts, setParts] = useState<any[]>([])
  const [suppliers, setSuppliers] = useState<any[]>([])
  const [loading, setLoading] = useState(false)
  const [mode, setMode] = useState<'list' | 'create' | 'request'>('list')
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [auditPo, setAuditPo] = useState<string | null>(null)
  const [auditLogs, setAuditLogs] = useState<any[]>([])
  const [actionPo, setActionPo] = useState<any | null>(null)
  const [actionNotes, setActionNotes] = useState('')
  const [promisedDate, setPromisedDate] = useState('')
  const [editPo, setEditPo] = useState<any | null>(null)
  const [editForm, setEditForm] = useState({ supplier_id: '', qty: '1', notes: '' })
  const [reviewReq, setReviewReq] = useState<any | null>(null)
  const [reviewDraftForm, setReviewDraftForm] = useState({
    supplier_id: '',
    qty: '1',
    order_type: 'routine',
    notes: '',
  })
  const [reqForm, setReqForm] = useState({
    part_code: '',
    machine_id: 'M01',
    qty: '1',
    needed_by_date: '2026-12-25',
    reason: '',
  })
  const [formData, setFormData] = useState({
    part_code: '',
    supplier_id: '',
    qty: '1',
    order_type: 'routine',
    machine_id: '',
    requested_by: 'user',
    notes: '',
  })

  const refreshOrders = async () => {
    const [updatedOrders, updatedReqs] = await Promise.all([
      ordersAPI.list(),
      partRequestsAPI.list(),
    ])
    setOrders(updatedOrders.data)
    setPartRequests(updatedReqs.data)
  }

  useEffect(() => {
    ordersAPI.list().then(res => setOrders(res.data)).catch(err => setError(err.response?.data?.detail || err.message))
    partRequestsAPI.list().then(res => setPartRequests(res.data)).catch(err => setError(err.response?.data?.detail || err.message))
    partsAPI.list().then(res => setParts(res.data)).catch(err => setError(err.response?.data?.detail || err.message))
    if (!isRequester) {
      suppliersAPI.list().then(res => setSuppliers(res.data)).catch(err => setError(err.response?.data?.detail || err.message))
    }
  }, [isRequester])

  const supplierNameMap = new Map(suppliers.map((s: any) => [s.supplier_id, s.name]))

  const getNextStepRoles = (o: any): string[] => {
    if (!o || (o.status !== 'pending_approval' && o.status !== 'draft')) return []
    if (Array.isArray(o.next_step_roles)) return o.next_step_roles
    const approvers: string[] = o.required_approvers || []
    if (o.has_unconfirmed_substitute) {
      return o.engineer_confirmed ? approvers.filter((r) => r !== 'Maintenance Engineer') : ['Maintenance Engineer']
    }
    return approvers
  }

  const isStep1Engineer = (o: any): boolean => {
    return Boolean(o && (o.status === 'pending_approval' || o.status === 'draft') && o.has_unconfirmed_substitute && !o.engineer_confirmed)
  }

  const canActOnOrder = (o: any): boolean => {
    if (!o || (o.status !== 'pending_approval' && o.status !== 'draft')) return false
    const role = user?.role
    if (!role) return false
    const nextRoles = getNextStepRoles(o)
    if (isStep1Engineer(o)) {
      return role === 'Maintenance Engineer'
    }
    return nextRoles.includes(role) || role === 'Plant Head'
  }

  const statusBadgeClass = (status: string) => {
    if (status === 'pending_approval' || status === 'closed_short' || status === 'draft') return 'badge-medium'
    if (status === 'cancelled') return 'badge-high'
    return 'badge-low'
  }

  const statusLabel = (status: string) => {
    const map: Record<string, string> = {
      pending_approval: 'Waiting for Approval',
      draft: 'Draft',
      open: 'On Order',
      received: 'Received',
      closed_short: 'Delivered Short',
      cancelled: 'Cancelled',
    }
    return map[status] || status
  }

  const actionLabel = (action: string) => {
    const map: Record<string, string> = {
      CREATE_DRAFT_PO: 'Draft Purchase Order Created',
      CONFIRM_SUBSTITUTE: 'Substitute Compatibility Confirmed',
      APPROVE_PO: 'Purchase Order Approved',
      REJECT_PO: 'Purchase Order Rejected',
    }
    return map[action] || action
  }

  const parsedQty = parseInt(formData.qty, 10)
  const qtyValid = formData.qty.trim() !== '' && Number.isInteger(parsedQty) && parsedQty >= 1 && parsedQty <= 100000

  const handleSubmit = async () => {
    setError('')
    setSuccess('')
    if (!qtyValid) {
      setError('Quantity must be a whole number of 1 or more.')
      return
    }
    setLoading(true)
    try {
      const payload: any = { ...formData, qty: parsedQty }
      if (!payload.machine_id) delete payload.machine_id
      const res = await ordersAPI.draft(payload)
      const costTxt = !isRequester && res.data.total_cost_inr != null
        ? ` (₹${Number(res.data.total_cost_inr).toLocaleString('en-IN')})`
        : ''
      setSuccess(
        `Draft request ${res.data.po_id} created${costTxt}. ` +
        `Needs approval from: ${res.data.required_approvers.join(', ')}. No real order was placed.`
      )
      setFormData({ part_code: '', supplier_id: '', qty: '1', order_type: 'routine', machine_id: '', requested_by: 'user', notes: '' })
      setMode('list')
      await refreshOrders()
    } catch (err: any) {
      const detail = err.response?.data?.detail
      setError(Array.isArray(detail) ? detail.map((d: any) => d.msg).join('; ') : (detail || err.message))
    }
    setLoading(false)
  }

  const handleApproval = async (action: 'approve' | 'reject') => {
    if (!actionPo) return
    setError('')
    setSuccess('')
    setLoading(true)
    try {
      const res = await ordersAPI.approve(actionPo.po_id, {
        action,
        performed_by: 'session-user',
        promised_date: promisedDate || undefined,
        notes: actionNotes || undefined,
      })
      setSuccess(
        res.data.message || `Purchase Order ${res.data.po_id} ${action === 'approve' ? 'approved' : 'rejected'} (${statusLabel(res.data.new_status)}).`
      )
      setActionPo(null)
      setActionNotes('')
      setPromisedDate('')
      await refreshOrders()
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setLoading(false)
  }

  const openAudit = async (poId: string) => {
    setError('')
    try {
      const res = await ordersAPI.audit(poId)
      setAuditPo(poId)
      setAuditLogs(res.data)
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
  }

  const handleSaveEdit = async () => {
    if (!editPo) return
    setError('')
    setSuccess('')
    const parsedQty = parseInt(editForm.qty, 10)
    if (!Number.isInteger(parsedQty) || parsedQty <= 0) {
      setError('Quantity must be a whole number of 1 or more.')
      return
    }
    setLoading(true)
    try {
      const res = await ordersAPI.edit(editPo.po_id, {
        supplier_id: editForm.supplier_id,
        qty: parsedQty,
        notes: editForm.notes || undefined,
      })
      setSuccess(res.data.message || `Draft Purchase Order ${editPo.po_id} updated.`)
      setEditPo(null)
      await refreshOrders()
    } catch (err: any) {
      const detail = err.response?.data?.detail
      setError(Array.isArray(detail) ? detail.map((d: any) => d.msg).join('; ') : (detail || err.message))
    }
    setLoading(false)
  }

  const handleCreatePartRequest = async () => {
    setError('')
    setSuccess('')
    const parsedQty = parseInt(reqForm.qty, 10)
    if (!Number.isInteger(parsedQty) || parsedQty <= 0) {
      setError('Quantity must be a whole number of 1 or more.')
      return
    }
    setLoading(true)
    try {
      const res = await partRequestsAPI.create({
        part_code: reqForm.part_code,
        machine_id: reqForm.machine_id,
        qty: parsedQty,
        needed_by_date: reqForm.needed_by_date,
        reason: reqForm.reason,
      })
      setSuccess(`Part request ${res.data.request_id} submitted (${res.data.part_code} × ${res.data.qty} for ${res.data.machine_id}). A Purchase Manager or Store Officer will review it.`)
      setReqForm({ part_code: '', machine_id: 'M01', qty: '1', needed_by_date: '2026-12-25', reason: '' })
      setMode('list')
      await refreshOrders()
    } catch (err: any) {
      const detail = err.response?.data?.detail
      setError(Array.isArray(detail) ? detail.map((d: any) => d.msg).join('; ') : (detail || err.message))
    }
    setLoading(false)
  }

  const handleReviewCreateDraft = async () => {
    if (!reviewReq) return
    setError('')
    setSuccess('')
    const parsedQty = parseInt(reviewDraftForm.qty, 10)
    if (!Number.isInteger(parsedQty) || parsedQty <= 0) {
      setError('Quantity must be a whole number of 1 or more.')
      return
    }
    setLoading(true)
    try {
      const res = await partRequestsAPI.createDraft(reviewReq.request_id, {
        supplier_id: reviewDraftForm.supplier_id,
        qty: parsedQty,
        order_type: reviewDraftForm.order_type,
        notes: reviewDraftForm.notes || undefined,
      })
      setSuccess(res.data.message)
      setReviewReq(null)
      setReviewDraftForm({ supplier_id: '', qty: '1', order_type: 'routine', notes: '' })
      await refreshOrders()
    } catch (err: any) {
      const detail = err.response?.data?.detail
      setError(Array.isArray(detail) ? detail.map((d: any) => d.msg).join('; ') : (detail || err.message))
    }
    setLoading(false)
  }

  const handleRejectRequest = async (requestId: string) => {
    setError('')
    setSuccess('')
    setLoading(true)
    try {
      await partRequestsAPI.reject(requestId, { notes: reviewDraftForm.notes || 'Declined by reviewer.' })
      setSuccess(`Part request ${requestId} declined.`)
      setReviewReq(null)
      await refreshOrders()
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setLoading(false)
  }

  if (mode === 'request') {
    const reqQtyValid = Number.isInteger(Number(reqForm.qty)) && Number(reqForm.qty) > 0
    return (
      <div className="card">
        <h2>Request a Part</h2>
        <p style={{ fontSize: '12.5px', color: 'var(--text-muted)', marginBottom: '12px' }}>
          Submit a part request. A Purchase Manager or Store Officer will review it and create a draft Purchase Order if needed.
        </p>
        {error && <div className="error">Could not submit request: {error}</div>}
        <div className="form-group">
          <label>Part:</label>
          <select value={reqForm.part_code} onChange={(e) => setReqForm({ ...reqForm, part_code: e.target.value })}>
            <option value="">-- Choose a part --</option>
            {parts.map(p => (
              <option key={p.part_code} value={p.part_code}>{p.part_code} - {p.description}</option>
            ))}
          </select>
        </div>
        <div className="form-group">
          <label>Machine:</label>
          <select value={reqForm.machine_id} onChange={(e) => setReqForm({ ...reqForm, machine_id: e.target.value })}>
            {['M01', 'M02', 'M03', 'M04', 'M05'].map(m => <option key={m} value={m}>{m}</option>)}
          </select>
        </div>
        <div className="form-group">
          <label>Quantity:</label>
          <input type="number" min="1" max="100000" value={reqForm.qty} onChange={(e) => setReqForm({ ...reqForm, qty: e.target.value })} />
        </div>
        <div className="form-group">
          <label>Needed-by Date:</label>
          <input type="date" value={reqForm.needed_by_date} onChange={(e) => setReqForm({ ...reqForm, needed_by_date: e.target.value })} />
        </div>
        <div className="form-group">
          <label>Reason:</label>
          <textarea value={reqForm.reason} onChange={(e) => setReqForm({ ...reqForm, reason: e.target.value })} rows={3} placeholder="Explain why this part is needed..." />
        </div>
        <button onClick={handleCreatePartRequest} disabled={!reqForm.part_code || !reqForm.machine_id || !reqQtyValid || !reqForm.needed_by_date || !reqForm.reason.trim() || loading}>
          {loading ? 'Submitting...' : 'Submit Part Request'}
        </button>
        <button onClick={() => { setError(''); setMode('list') }} style={{ marginLeft: '8px', backgroundColor: '#6c757d' }}>
          Cancel
        </button>
      </div>
    )
  }

  if (mode === 'create' && !isRequester) {
    return (
      <div className="card">
        <h2>Create Draft Purchase Order</h2>
        <p style={{ fontSize: '12.5px', color: 'var(--text-muted)', marginBottom: '12px' }}>
          This saves a draft only. No real order is placed, and a person must always approve it.
        </p>
        {error && <div className="error">Could not save draft: {error}</div>}
        <div className="form-group">
          <label>Part:</label>
          <select value={formData.part_code} onChange={(e) => setFormData({ ...formData, part_code: e.target.value })}>
            <option value="">-- Choose a part --</option>
            {parts.map(p => (
              <option key={p.part_code} value={p.part_code}>{p.part_code} - {p.description}</option>
            ))}
          </select>
        </div>
        <div className="form-group">
          <label>Supplier:</label>
          <select value={formData.supplier_id} onChange={(e) => setFormData({ ...formData, supplier_id: e.target.value })}>
            <option value="">-- Choose a supplier --</option>
            {suppliers.map(s => (
              <option key={s.supplier_id} value={s.supplier_id}>{s.supplier_id} - {s.name}</option>
            ))}
          </select>
        </div>
        <div className="form-group">
          <label>Machine (optional, checks if the part fits):</label>
          <select value={formData.machine_id} onChange={(e) => setFormData({ ...formData, machine_id: e.target.value })}>
            <option value="">-- Any machine --</option>
            {['M01', 'M02', 'M03', 'M04', 'M05'].map(m => <option key={m} value={m}>{m}</option>)}
          </select>
        </div>
        <div className="form-group">
          <label>Quantity:</label>
          <input type="number" min="1" max="100000" value={formData.qty} onChange={(e) => setFormData({ ...formData, qty: e.target.value })} />
        </div>
        <div className="form-group">
          <label>Order Speed:</label>
          <select value={formData.order_type} onChange={(e) => setFormData({ ...formData, order_type: e.target.value })}>
            <option value="routine">Regular Order</option>
            <option value="urgent">Urgent Breakdown Order</option>
          </select>
        </div>
        <div className="form-group">
          <label>Notes:</label>
          <textarea value={formData.notes} onChange={(e) => setFormData({ ...formData, notes: e.target.value })} rows={3} placeholder="Reason for ordering..." />
        </div>
        <button onClick={handleSubmit} disabled={!formData.part_code || !formData.supplier_id || !qtyValid || loading}>
          {loading ? 'Saving...' : 'Save Draft Purchase Order'}
        </button>
        <button onClick={() => { setError(''); setMode('list') }} style={{ marginLeft: '8px', backgroundColor: '#6c757d' }}>
          Cancel
        </button>
      </div>
    )
  }

  return (
    <div>
      <div className="card">
        <h2>{isRequester ? 'My Requests' : 'Purchase Orders & Approvals'}</h2>
        {success && (
          <div style={{ backgroundColor: '#d4edda', borderLeft: '4px solid #28a745', color: '#155724', padding: '12px', borderRadius: '4px', marginBottom: '12px' }}>
            {success}
          </div>
        )}
        {error && <div className="error">{error}</div>}
        {isRequester ? (
          <button onClick={() => { setError(''); setSuccess(''); setMode('request') }}>+ Request a Part</button>
        ) : (
          <button onClick={() => { setError(''); setSuccess(''); setMode('create') }}>+ New Draft Purchase Order</button>
        )}
      </div>

      {reviewReq && canReviewRequests && (
        <div className="card" style={{ borderLeft: '4px solid var(--accent)' }}>
          <h2>Review Part Request {reviewReq.request_id}</h2>
          <p style={{ fontSize: '13px', marginBottom: '10px' }}>
            <strong>Requested by:</strong> {reviewReq.requester_name} ({reviewReq.requester_email})<br />
            <strong>Part &amp; Machine:</strong> {reviewReq.part_code} × {reviewReq.qty} for {reviewReq.machine_id}<br />
            <strong>Needed by:</strong> {formatDateHuman(reviewReq.needed_by_date)}<br />
            <strong>Reason:</strong> {reviewReq.reason}
          </p>
          <div className="form-group">
            <label>Supplier:</label>
            <select value={reviewDraftForm.supplier_id} onChange={(e) => setReviewDraftForm({ ...reviewDraftForm, supplier_id: e.target.value })}>
              <option value="">-- Choose a supplier --</option>
              {suppliers.map(s => (
                <option key={s.supplier_id} value={s.supplier_id}>{s.supplier_id} - {s.name}</option>
              ))}
            </select>
          </div>
          <div className="form-group">
            <label>Quantity:</label>
            <input type="number" min="1" max="100000" value={reviewDraftForm.qty} onChange={(e) => setReviewDraftForm({ ...reviewDraftForm, qty: e.target.value })} />
          </div>
          <div className="form-group">
            <label>Order Speed:</label>
            <select value={reviewDraftForm.order_type} onChange={(e) => setReviewDraftForm({ ...reviewDraftForm, order_type: e.target.value })}>
              <option value="routine">Regular Order</option>
              <option value="urgent">Urgent Breakdown Order</option>
            </select>
          </div>
          <div className="form-group">
            <label>Review Notes:</label>
            <input value={reviewDraftForm.notes} onChange={(e) => setReviewDraftForm({ ...reviewDraftForm, notes: e.target.value })} placeholder="Optional note for this request" />
          </div>
          <button onClick={handleReviewCreateDraft} disabled={!reviewDraftForm.supplier_id || loading} style={{ backgroundColor: '#28a745' }}>
            Create Draft Purchase Order
          </button>
          <button onClick={() => handleRejectRequest(reviewReq.request_id)} disabled={loading} style={{ marginLeft: '8px', backgroundColor: '#c33' }}>
            Decline Request
          </button>
          <button onClick={() => setReviewReq(null)} style={{ marginLeft: '8px', backgroundColor: '#6c757d' }}>
            Close
          </button>
        </div>
      )}

      {(isRequester || partRequests.length > 0) && (
        <div className="card">
          <h2>{isRequester ? 'My Part Requests' : 'Part Requests from Team'}</h2>
          <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '12px' }}>
            {isRequester
              ? 'Only your own part requests are shown here. Track whether a Purchase Manager or Store Officer has created a draft order.'
              : 'Review spare part requests from team members and turn approved requests into draft Purchase Orders.'}
          </p>
          {partRequests.length === 0 ? (
            <p style={{ fontSize: '13px', color: 'var(--text-muted)' }}>No part requests submitted yet.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Request ID</th>
                    {!isRequester && <th>Requested By</th>}
                    <th>Part Code</th>
                    <th>Machine</th>
                    <th>Qty</th>
                    <th>Needed By</th>
                    <th>Reason</th>
                    <th>Status</th>
                    <th>Draft Order</th>
                    {canReviewRequests && <th>Actions</th>}
                  </tr>
                </thead>
                <tbody>
                  {partRequests.map((r) => (
                    <tr key={r.request_id}>
                      <td><strong>{r.request_id}</strong></td>
                      {!isRequester && <td>{r.requester_name}</td>}
                      <td>{r.part_code}</td>
                      <td>{r.machine_id}</td>
                      <td className="num">{r.qty}</td>
                      <td>{formatDateHuman(r.needed_by_date)}</td>
                      <td>{r.reason}</td>
                      <td>
                        <span className={`badge ${r.status === 'Draft Created' ? 'badge-low' : r.status === 'Rejected' ? 'badge-high' : 'badge-medium'}`}>
                          {r.status}
                        </span>
                      </td>
                      <td>{r.linked_po_id || 'Pending review'}</td>
                      {canReviewRequests && (
                        <td style={{ whiteSpace: 'nowrap' }}>
                          {r.status === 'Pending Review' && (
                            <button
                              onClick={() => {
                                setReviewReq(r)
                                setReviewDraftForm({ supplier_id: '', qty: String(r.qty), order_type: 'routine', notes: '' })
                              }}
                              style={{ padding: '5px 10px', fontSize: '12px' }}
                            >
                              Review &amp; Create Draft
                            </button>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {editPo && (
        <div className="card" style={{ borderLeft: '4px solid var(--teal)' }}>
          <h2>Edit Draft Purchase Order {editPo.po_id} ({editPo.part_code})</h2>
          <p style={{ fontSize: '12.5px', color: 'var(--text-muted)', marginBottom: '12px' }}>
            Changing quantity or supplier recalculates cost and required approvers and clears earlier fit confirmations or approvals.
          </p>
          <div className="form-group">
            <label>Supplier:</label>
            <select value={editForm.supplier_id} onChange={(e) => setEditForm({ ...editForm, supplier_id: e.target.value })}>
              {suppliers.map(s => (
                <option key={s.supplier_id} value={s.supplier_id}>{s.supplier_id} - {s.name}</option>
              ))}
            </select>
          </div>
          <div className="form-group">
            <label>Quantity:</label>
            <input type="number" min="1" max="100000" value={editForm.qty} onChange={(e) => setEditForm({ ...editForm, qty: e.target.value })} />
          </div>
          <div className="form-group">
            <label>Reason for Edit:</label>
            <input value={editForm.notes} onChange={(e) => setEditForm({ ...editForm, notes: e.target.value })} placeholder="Optional note recorded in Activity History" />
          </div>
          <button onClick={handleSaveEdit} disabled={!editForm.supplier_id || loading}>
            {loading ? 'Saving...' : 'Save Changes'}
          </button>
          <button onClick={() => setEditPo(null)} style={{ marginLeft: '8px', backgroundColor: '#6c757d' }}>Cancel</button>
        </div>
      )}

      {actionPo && (
        <div className="card" style={{ borderLeft: '4px solid #f0ad4e' }}>
          <h2>
            {canActOnOrder(actionPo) ? 'Review' : 'View'} Purchase Order {actionPo.po_id} ({actionPo.part_code} × {actionPo.qty_ordered} — {formatMoney(actionPo.total_cost_inr)})
          </h2>
          <p style={{ fontSize: '13px', marginBottom: '10px' }}>
            <strong>Who must approve:</strong> {(actionPo.required_approvers || []).join(' → ')}<br />
            <span style={{ color: 'var(--text-muted)' }}>
              {canActOnOrder(actionPo)
                ? (isStep1Engineer(actionPo)
                    ? 'Step 1 of 2: Confirming fit checks part compatibility only and does not approve spending.'
                    : 'Your account User Permission is allowed to act on this step.')
                : `Read-only: ${getNextStepRoles(actionPo).join(' or ')} must act next${isStep1Engineer(actionPo) ? ' (Step 1: confirm fit before spending approval)' : ''}. Your User Permission (${user?.role}) cannot act on this step.`}
            </span>
          </p>
          {canActOnOrder(actionPo) && (
            <>
              {!isStep1Engineer(actionPo) && (
                <div className="form-group">
                  <label>Expected Delivery Date (if approving):</label>
                  <input type="date" value={promisedDate} onChange={(e) => setPromisedDate(e.target.value)} />
                </div>
              )}
              <div className="form-group">
                <label>Notes:</label>
                <input value={actionNotes} onChange={(e) => setActionNotes(e.target.value)} placeholder="Reason for confirming, approving, or rejecting" />
              </div>
              <button onClick={() => handleApproval('approve')} disabled={loading} style={{ backgroundColor: '#28a745' }}>
                {isStep1Engineer(actionPo) ? 'Confirm Fit' : 'Approve'}
              </button>
              <button onClick={() => handleApproval('reject')} disabled={loading} style={{ marginLeft: '8px', backgroundColor: '#c33' }}>Reject</button>
            </>
          )}
          <button onClick={() => setActionPo(null)} style={{ marginLeft: canActOnOrder(actionPo) ? '8px' : 0, backgroundColor: '#6c757d' }}>Close</button>
        </div>
      )}

      {auditPo && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h2>Activity History — {auditPo}</h2>
            <button onClick={() => setAuditPo(null)} style={{ backgroundColor: '#6c757d' }}>Close</button>
          </div>
          {auditLogs.length === 0 ? (
            <p style={{ color: 'var(--text-muted)', fontSize: '13px' }}>No activity history recorded for this Purchase Order yet.</p>
          ) : (
            <>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>When</th><th>What Happened</th><th>Done By</th><th>Notes</th></tr></thead>
                  <tbody>
                    {auditLogs.map(l => (
                      <tr key={l.id}>
                        <td>{formatDateHuman(l.timestamp, 'No time recorded')}</td>
                        <td><strong>{actionLabel(l.action)}</strong></td>
                        <td>{l.performed_by}</td>
                        <td>{l.notes}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
                Shows who created, approved, or rejected this Purchase Order and when.
              </p>
            </>
          )}
        </div>
      )}

      <div className="card">
        <h2>{isRequester ? 'My Requests' : 'All Purchase Orders'}</h2>
        <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '12px' }}>
          {isRequester
            ? 'Track the spare part requests you submitted and see who needs to approve them.'
            : 'Review open, draft, and past Purchase Orders, and approve or reject items matching your permission.'}
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{isRequester ? 'Request ID' : 'Purchase Order'}</th>
                <th>Part Code</th>
                {!isRequester && <th>Supplier</th>}
                <th>Qty</th>
                {!isRequester && <th>Total Cost (₹)</th>}
                <th>Speed</th>
                <th>Status</th>
                <th>Approval Status / Needed From</th>
                {!isRequester && <th>Actions</th>}
              </tr>
            </thead>
            <tbody>
              {orders.map((o) => (
                <tr key={o.po_id}>
                  <td><strong>{o.po_id}</strong></td>
                  <td>{o.part_code}</td>
                  {!isRequester && <td>{o.supplier_name || supplierNameMap.get(o.supplier_id) || o.supplier_id}</td>}
                  <td className="num">{o.qty_ordered}</td>
                  {!isRequester && <td className="num">{formatMoney(o.total_cost_inr)}</td>}
                  <td><span className={`badge ${o.order_type === 'urgent' ? 'badge-high' : 'badge-low'}`}>{o.order_type === 'urgent' ? 'Urgent' : 'Regular'}</span></td>
                  <td><span className={`badge ${statusBadgeClass(o.status)}`}>{statusLabel(o.status)}</span></td>
                  <td style={{ fontSize: '12px' }}>
                    {(o.status === 'pending_approval' || o.status === 'draft') ? (
                      <>
                        {(o.required_approvers || []).join(' → ')}
                        {o.has_unconfirmed_substitute && (
                          <div style={{ fontSize: '11px', color: o.engineer_confirmed ? 'var(--ok)' : 'var(--warn)' }}>
                            {o.engineer_confirmed ? '✓ Engineer confirmed fit' : 'Step 1: Engineer must confirm fit'}
                          </div>
                        )}
                      </>
                    ) : o.approved_by ? (
                      <div>
                        Approved by <strong>{o.approved_by}</strong>
                        {o.approved_at ? ` on ${formatDateHuman(o.approved_at)}` : ''}
                      </div>
                    ) : (
                      <span style={{ color: 'var(--text-muted)' }}>No approval needed now</span>
                    )}
                  </td>
                  {!isRequester && (
                    <td style={{ whiteSpace: 'nowrap' }}>
                      {(o.status === 'pending_approval' || o.status === 'draft') && (
                        <>
                          <button onClick={() => setActionPo(o)} style={{ marginRight: '6px', padding: '5px 10px', fontSize: '12px' }}>
                            {canActOnOrder(o) ? 'Review' : 'View'}
                          </button>
                          {o.can_edit && (
                            <button
                              onClick={() => {
                                setError('')
                                setSuccess('')
                                setEditPo(o)
                                setEditForm({
                                  supplier_id: o.supplier_id || '',
                                  qty: String(o.qty_ordered || 1),
                                  notes: '',
                                })
                              }}
                              style={{ marginRight: '6px', padding: '5px 10px', fontSize: '12px', backgroundColor: '#426B8F' }}
                            >
                              Edit
                            </button>
                          )}
                        </>
                      )}
                      <button onClick={() => openAudit(o.po_id)} style={{ backgroundColor: '#6c757d', padding: '5px 10px', fontSize: '12px' }}>History</button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '10px' }}>
          Lists all past, open, and draft Purchase Orders along with who must approve new drafts.
        </p>
      </div>
    </div>
  )
}
