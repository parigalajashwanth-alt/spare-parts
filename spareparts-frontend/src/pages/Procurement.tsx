import { useState } from 'react'
import Orders from './Orders'
import Urgent from './Urgent'

export default function Procurement({ asOfDate, user }: { asOfDate: string; user?: any }) {
  const [tab, setTab] = useState<'orders' | 'urgent'>('orders')
  const isRequester = user?.role === 'Requester'

  return (
    <div>
      <div className="card" style={{ padding: '14px 18px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
          <h2 style={{ margin: 0, border: 'none', padding: 0 }}>
            {isRequester ? 'My Requests & Urgent Check' : 'Orders & Urgent Requests'}
          </h2>
          <div className="nav">
            <button onClick={() => setTab('orders')} className={tab === 'orders' ? 'active' : ''}>
              {isRequester ? 'My Requests' : 'Purchase Orders & Approvals'}
            </button>
            <button onClick={() => setTab('urgent')} className={tab === 'urgent' ? 'active' : ''}>
              Urgent Breakdown Check
            </button>
          </div>
        </div>
      </div>

      {tab === 'orders' ? <Orders user={user} /> : <Urgent asOfDate={asOfDate} user={user} />}
    </div>
  )
}
