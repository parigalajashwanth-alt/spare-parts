export interface PartSuggestion {
  part_code: string
  description: string
  usable_qty: number
}

export default function PartSuggestList({
  suggestions,
  onSelect,
}: {
  suggestions: PartSuggestion[]
  onSelect: (item: PartSuggestion) => void
}) {
  if (suggestions.length === 0) return null

  return (
    <div
      role="listbox"
      aria-label="Part suggestions"
      style={{
        position: 'absolute',
        top: 'calc(100% + 4px)',
        left: 0,
        right: 0,
        backgroundColor: '#FFFFFF',
        border: '1px solid var(--border)',
        borderRadius: '6px',
        boxShadow: '0 6px 18px rgba(43, 43, 43, 0.12)',
        zIndex: 80,
        maxHeight: '300px',
        overflowY: 'auto',
      }}
    >
      {suggestions.map((s) => (
        <button
          key={s.part_code}
          type="button"
          role="option"
          onMouseDown={(e) => {
            e.preventDefault()
            onSelect(s)
          }}
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: '10px',
            width: '100%',
            textAlign: 'left',
            backgroundColor: '#FFFFFF',
            color: 'var(--charcoal)',
            border: 'none',
            borderBottom: '1px solid #EDE7DA',
            borderRadius: 0,
            padding: '9px 12px',
            fontSize: '13px',
          }}
        >
          <span style={{ minWidth: 0 }}>
            <strong>{s.description}</strong>{' '}
            <span style={{ color: 'var(--teal)', fontWeight: 600 }}>({s.part_code})</span>
          </span>
          <span style={{ fontSize: '12px', color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>
            {s.usable_qty} available
          </span>
        </button>
      ))}
    </div>
  )
}
