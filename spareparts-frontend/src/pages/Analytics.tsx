import { useState } from 'react'
import Overstock from './Overstock'
import WhatIf from './WhatIf'
import Anomalies from './Anomalies'

export default function Analytics({
  asOfDate,
  onSelectPart,
}: {
  asOfDate: string
  onSelectPart: (code: string) => void
}) {
  const [tab, setTab] = useState<'overstock' | 'whatif' | 'anomalies'>('overstock')

  return (
    <div>
      <div className="card" style={{ padding: '14px 18px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
          <h2 style={{ margin: 0, border: 'none', padding: 0 }}>Too Much Stock &amp; Checks</h2>
          <div className="nav">
            <button onClick={() => setTab('overstock')} className={tab === 'overstock' ? 'active' : ''}>
              Too Much Stock
            </button>
            <button onClick={() => setTab('whatif')} className={tab === 'whatif' ? 'active' : ''}>
              Try a Change
            </button>
            <button onClick={() => setTab('anomalies')} className={tab === 'anomalies' ? 'active' : ''}>
              Unusual Activity
            </button>
          </div>
        </div>
      </div>

      {tab === 'overstock' && <Overstock asOfDate={asOfDate} onSelectPart={onSelectPart} />}
      {tab === 'whatif' && <WhatIf asOfDate={asOfDate} />}
      {tab === 'anomalies' && <Anomalies asOfDate={asOfDate} onSelectPart={onSelectPart} />}
    </div>
  )
}
