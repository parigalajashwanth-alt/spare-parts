import { useState } from 'react'
import { authAPI, setStoredToken } from '../api'
import { IconBox, IconTrend, IconUsers, SpareFlowLogo } from '../components/Icons'

const COMMON_PASSWORDS = new Set([
  'password@123', 'password123', 'password123!', 'password@1', 'p@ssword123',
  'welcome@123', 'admin@123', 'qwerty@123', 'spareflow@123', 'letmein@123',
  'changeme@123', 'pass@1234', 'abc@12345', 'india@123', 'test@1234',
  '12345678', '123456789', 'qwertyuiop',
])

export default function Login({
  onAuth,
}: {
  onAuth: (user: any) => void
}) {
  const [mode, setMode] = useState<'signin' | 'register'>('signin')
  const [email, setEmail] = useState('')
  const [fullName, setFullName] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [remember, setRemember] = useState(true)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const pwLower = password.toLowerCase()
  const emailLocal = (email.split('@')[0] || '').trim().toLowerCase()
  const nameTokens = fullName.toLowerCase().split(/[^a-z0-9]+/).filter((t) => t.length >= 3)
  const nameJoined = fullName.trim().toLowerCase().replace(/\s+/g, '')
  const containsNameOrEmail =
    (emailLocal.length >= 3 && pwLower.includes(emailLocal)) ||
    (nameJoined.length >= 3 && pwLower.includes(nameJoined)) ||
    nameTokens.some((t) => pwLower.includes(t))

  const pwChecks = [
    { label: '8 to 64 characters', ok: password.length >= 8 && password.length <= 64 },
    { label: 'One uppercase letter (A–Z)', ok: /[A-Z]/.test(password) },
    { label: 'One lowercase letter (a–z)', ok: /[a-z]/.test(password) },
    { label: 'One number (0–9)', ok: /[0-9]/.test(password) },
    { label: 'One special character (!@#$...)', ok: /[^A-Za-z0-9\s]/.test(password) },
    { label: 'No spaces at the start or end', ok: password.length > 0 && !/^\s|\s$/.test(password) },
    { label: 'Does not contain your name or email name', ok: password.length > 0 && !containsNameOrEmail },
    { label: 'Not a common password (such as Password@123)', ok: password.length > 0 && !COMMON_PASSWORDS.has(pwLower) },
    { label: 'Confirm Password matches', ok: confirmPassword.length > 0 && password === confirmPassword },
  ]

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(''); setNotice('')
    if (mode === 'register') {
      if (password !== confirmPassword) {
        setError('Passwords do not match.')
        return
      }
      const failed = pwChecks.find((c) => !c.ok)
      if (failed) {
        setError(`Please fix password rule: ${failed.label}.`)
        return
      }
    }
    setLoading(true)
    try {
      const res = mode === 'signin'
        ? await authAPI.login(email, password)
        : await authAPI.register(email, fullName, password, confirmPassword)
      setStoredToken(res.data.access_token, remember)
      onAuth(res.data.user)
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message)
    }
    setLoading(false)
  }

  const handleForgot = async () => {
    setError(''); setNotice('')
    try {
      await authAPI.forgotPassword()
    } catch (err: any) {
      setNotice(err.response?.data?.detail || 'Not available in demo.')
    }
  }

  return (
    <div className="sf-login-wrap">
      <div className="sf-login-card">
        <div className="sf-login-hero">
          <svg
            viewBox="0 0 400 220"
            style={{ position: 'absolute', right: '-40px', bottom: '-20px', width: '340px', opacity: 0.14, pointerEvents: 'none' }}
            aria-hidden="true"
          >
            <path d="M0 160 C120 90, 250 200, 400 110 L400 220 L0 220 Z" fill="#A9D8FF" />
          </svg>

          <div style={{ position: 'relative', zIndex: 2 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '26px' }}>
              <SpareFlowLogo size={38} />
              <div>
                <div style={{ fontFamily: 'Poppins, sans-serif', fontWeight: 700, fontSize: '20px', lineHeight: 1.1 }}>SpareFlow</div>
                <div style={{ fontSize: '11px', color: '#D9C7BE', letterSpacing: '0.05em' }}>Predict · Procure · Perform</div>
              </div>
            </div>

            <h2 style={{ color: '#FFFFFF', fontSize: '28px', lineHeight: 1.2, marginBottom: '10px', border: 'none', padding: 0 }}>
              Smarter Inventory.<br />
              <span style={{ color: '#A9D8FF' }}>Stronger Operations.</span>
            </h2>
            <p style={{ fontSize: '13.5px', color: '#E8DBD4', maxWidth: '330px' }}>
              Smart helper for spare parts, stock levels, and purchasing.
            </p>
          </div>

          <div className="sf-login-tiles">
            <div className="sf-hero-tile">
              <div style={{ marginBottom: '6px' }}><IconBox size={20} color="#A9D8FF" /></div>
              Track Stock
            </div>
            <div className="sf-hero-tile">
              <div style={{ marginBottom: '6px' }}><IconTrend size={20} color="#A9D8FF" /></div>
              Plan Ahead
            </div>
            <div className="sf-hero-tile">
              <div style={{ marginBottom: '6px' }}><IconUsers size={20} color="#A9D8FF" /></div>
              Smarter Buying
            </div>
          </div>
        </div>

        <div className="sf-login-form-pane">
          <h2 style={{ fontSize: '22px', marginBottom: '4px', border: 'none', padding: 0 }}>
            {mode === 'signin' ? 'Welcome Back!' : 'Create Account'}
          </h2>
          <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '16px' }}>
            {mode === 'signin'
              ? 'Sign in to your account'
              : 'New accounts start with basic view-only User Permission (cannot approve orders).'}
          </p>

          {error && <div className="error">{error}</div>}
          {notice && (
            <div style={{ backgroundColor: 'var(--warn-bg)', borderLeft: '4px solid var(--warn)', padding: '10px 12px', borderRadius: '8px', marginBottom: '12px', fontSize: '12.5px', color: 'var(--warn)' }}>
              {notice}
            </div>
          )}

          <form onSubmit={handleSubmit}>
            {mode === 'register' && (
              <div className="form-group">
                <label>Full Name</label>
                <input value={fullName} onChange={(e) => setFullName(e.target.value)} required placeholder="Your name" style={{ maxWidth: '100%' }} />
              </div>
            )}
            <div className="form-group">
              <label>Email Address</label>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required placeholder="Enter your email" style={{ maxWidth: '100%' }} />
            </div>
            <div className="form-group">
              <label>Password</label>
              <div style={{ display: 'flex', gap: '6px' }}>
                <input type={showPw ? 'text' : 'password'} value={password} onChange={(e) => setPassword(e.target.value)} required style={{ maxWidth: '100%' }} />
                <button type="button" className="btn-outline" onClick={() => setShowPw(!showPw)} style={{ padding: '8px 12px', fontSize: '12px' }}>
                  {showPw ? 'Hide' : 'Show'}
                </button>
              </div>
            </div>

            {mode === 'register' && (
              <>
                <div className="form-group">
                  <label>Confirm Password</label>
                  <input
                    type={showPw ? 'text' : 'password'}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    required
                    placeholder="Re-enter your password"
                    style={{ maxWidth: '100%' }}
                  />
                </div>
                <ul style={{ listStyle: 'none', padding: '10px 12px', margin: '0 0 12px 0', backgroundColor: '#FAF6F0', borderRadius: '6px', border: '1px solid var(--border)', fontSize: '12px' }}>
                  {pwChecks.map((c) => (
                    <li key={c.label} style={{ color: c.ok ? '#155724' : 'var(--text-muted)', marginBottom: '3px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <span aria-hidden="true">{c.ok ? '✓' : '○'}</span>
                      <span>{c.label}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px', fontSize: '12.5px' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer' }}>
                <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
                Remember me
              </label>
              <button type="button" onClick={handleForgot} style={{ background: 'none', color: 'var(--denim-blue)', padding: 0, fontSize: '12.5px' }}>
                Forgot Password?
              </button>
            </div>

            <button type="submit" disabled={loading} style={{ width: '100%', padding: '11px' }}>
              {loading ? 'Please wait...' : mode === 'signin' ? 'Sign In →' : 'Create Account →'}
            </button>
          </form>

          <div style={{ textAlign: 'center', marginTop: '14px', fontSize: '13px' }}>
            {mode === 'signin' ? (
              <>New here? <button type="button" onClick={() => { setMode('register'); setConfirmPassword(''); setError(''); setNotice('') }} style={{ background: 'none', color: 'var(--cocoa-brown)', fontWeight: 700, padding: 0 }}>Create Account</button></>
            ) : (
              <>Already have an account? <button type="button" onClick={() => { setMode('signin'); setConfirmPassword(''); setError(''); setNotice('') }} style={{ background: 'none', color: 'var(--cocoa-brown)', fontWeight: 700, padding: 0 }}>Sign In</button></>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
