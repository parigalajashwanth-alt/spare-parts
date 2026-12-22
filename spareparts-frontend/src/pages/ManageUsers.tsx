import { useEffect, useState } from 'react'
import { usersAPI } from '../api'
import { formatDateHuman } from '../utils/formatDisplay'

interface UserRow {
  id: number
  email: string
  full_name: string
  role: string
  account_status?: string
  is_demo: boolean
  created_at?: string | null
}

interface RoleAuditRow {
  id: number
  timestamp: string | null
  action: string
  entity_type: string
  entity_id: string
  performed_by: string
  notes?: string | null
}

const DEFAULT_ROLES = [
  'Requester',
  'Store Officer',
  'Purchase Manager',
  'Plant Head',
  'Maintenance Engineer',
  'Maintenance Manager',
  'Admin',
]

export default function ManageUsers({ user }: { user: any }) {
  const [users, setUsers] = useState<UserRow[]>([])
  const [roles, setRoles] = useState<string[]>(DEFAULT_ROLES)
  const [audit, setAudit] = useState<RoleAuditRow[]>([])
  const [loading, setLoading] = useState(true)
  const [savingId, setSavingId] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const isAdmin = user?.role === 'Admin'

  const loadAll = async () => {
    if (!isAdmin) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    try {
      const [uRes, aRes] = await Promise.all([usersAPI.list(), usersAPI.audit()])
      setUsers(uRes.data.users || [])
      if (Array.isArray(uRes.data.available_roles) && uRes.data.available_roles.length > 0) {
        setRoles(uRes.data.available_roles)
      }
      setAudit(aRes.data || [])
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setLoading(false)
  }

  useEffect(() => {
    loadAll()
  }, [isAdmin])

  if (!isAdmin) {
    return (
      <div className="card">
        <h2>Access Denied (Admin Only)</h2>
        <p style={{ fontSize: '13.5px', color: 'var(--text-muted)' }}>
          Only the Admin user permission can open Manage Users and change other users&apos; permissions.
        </p>
      </div>
    )
  }

  const handleRoleChange = async (target: UserRow, nextRole: string) => {
    if (nextRole === target.role) return
    setError('')
    setMessage('')
    setSavingId(target.id)
    try {
      const res = await usersAPI.updateRole(target.id, nextRole)
      setMessage(res.data.message || `Updated ${target.full_name} to ${nextRole}.`)
      await loadAll()
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setSavingId(null)
  }

  const handleStatusChange = async (target: UserRow, status: 'Approved' | 'Rejected') => {
    setError('')
    setMessage('')
    setSavingId(target.id)
    try {
      const res = await usersAPI.updateStatus(target.id, status, target.role)
      setMessage(res.data.message || `${status} ${target.full_name}.`)
      await loadAll()
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setSavingId(null)
  }

  const statusBadge = (st?: string) => {
    if (st === 'Waiting for Approval') return 'badge-medium'
    if (st === 'Rejected') return 'badge-high'
    return 'badge-low'
  }

  return (
    <div>
      <div className="sf-page-head">
        <div>
          <h1>Manage Users</h1>
          <p className="sf-page-sub">
            Assign User Permissions for team members. Changes take effect immediately and are recorded in Activity History.
          </p>
        </div>
      </div>

      <div className="card" style={{ borderLeft: '4px solid var(--denim-blue)', marginBottom: '16px' }}>
        <strong style={{ color: 'var(--denim-blue)' }}>Admin Rules:</strong>{' '}
        <span style={{ fontSize: '13px', color: 'var(--text-muted)' }}>
          Only the Admin can open this page. Nobody can change their own User Permission, and the Admin cannot approve Purchase Orders or confirm substitute parts.
        </span>
      </div>

      {error && <div className="error">{error}</div>}
      {message && (
        <div className="card" style={{ backgroundColor: '#ECFDF5', borderLeft: '4px solid #059669', color: '#065F46', marginBottom: '16px' }}>
          {message}
        </div>
      )}

      <div className="card">
        <h2>Team Accounts ({users.length})</h2>
        {loading ? (
          <div className="loading">Loading users...</div>
        ) : (
          <div className="sf-table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Status</th>
                  <th>Current User Permission</th>
                  <th>Change User Permission</th>
                  <th>Approve / Reject</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => {
                  const isSelf = u.id === user?.id
                  const accStatus = u.account_status || 'Approved'
                  return (
                    <tr key={u.id}>
                      <td>
                        <strong>{u.full_name}</strong>
                        {isSelf && <span className="badge badge-low" style={{ marginLeft: '6px' }}>You</span>}
                      </td>
                      <td>{u.email}</td>
                      <td>
                        <span className={`badge ${statusBadge(accStatus)}`}>{accStatus}</span>
                      </td>
                      <td>
                        <span className="badge badge-low">{u.role}</span>
                      </td>
                      <td>
                        {isSelf ? (
                          <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                            Cannot change your own role
                          </span>
                        ) : (
                          <select
                            aria-label={`Change role for ${u.email}`}
                            value={u.role}
                            disabled={savingId === u.id}
                            onChange={(e) => handleRoleChange(u, e.target.value)}
                          >
                            {roles.map((r) => (
                              <option key={r} value={r}>{r}</option>
                            ))}
                          </select>
                        )}
                      </td>
                      <td>
                        {isSelf ? (
                          <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>Locked (your own account)</span>
                        ) : (
                          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                            {accStatus !== 'Approved' && (
                              <button
                                type="button"
                                disabled={savingId === u.id}
                                onClick={() => handleStatusChange(u, 'Approved')}
                                style={{ padding: '5px 10px', fontSize: '12px' }}
                              >
                                Approve
                              </button>
                            )}
                            {accStatus !== 'Rejected' && (
                              <button
                                type="button"
                                className="btn-outline"
                                disabled={savingId === u.id}
                                onClick={() => handleStatusChange(u, 'Rejected')}
                                style={{ padding: '5px 10px', fontSize: '12px', color: 'var(--danger)', borderColor: 'var(--danger)' }}
                              >
                                Reject
                              </button>
                            )}
                          </div>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        <p className="sf-table-note">
          Pick a new User Permission from the drop-down to apply it immediately on the user&apos;s next action.
        </p>
      </div>

      <div className="card">
        <h2>Activity History (Permission Changes)</h2>
        {audit.length === 0 ? (
          <p style={{ fontSize: '13px', color: 'var(--text-muted)' }}>No permission changes recorded yet.</p>
        ) : (
          <div className="sf-table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Action</th>
                  <th>Changed By</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {audit.map((a) => (
                  <tr key={a.id}>
                    <td style={{ whiteSpace: 'nowrap', fontSize: '12px' }}>{formatDateHuman(a.timestamp, 'No time recorded')}</td>
                    <td>
                      <span className="badge badge-low">
                        {a.action === 'APPROVE_USER' ? 'Account Approved' : a.action === 'REJECT_USER' ? 'Account Rejected' : 'Role Changed'}
                      </span>
                    </td>
                    <td style={{ fontSize: '12.5px' }}>{a.performed_by}</td>
                    <td style={{ fontSize: '12.5px' }}>{a.notes || 'No extra details'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="sf-table-note">
          Every role change is logged here with the Admin&apos;s name, email, and time.
        </p>
      </div>
    </div>
  )
}
