export function formatWholeParts(value: number): string {
  if (value < 1) return '0 to 1 part'
  const rounded = Math.round(value)
  return rounded === 1 ? 'About 1 part' : `About ${rounded} parts`
}

export function formatWholeRange(low: number, high: number): string {
  const lo = Math.max(0, Math.floor(low))
  const hi = Math.max(lo, Math.ceil(high))
  return `${lo} to ${hi} parts`
}

export function format30DaySummary(value30d: number): string {
  if (value30d < 1) {
    return 'You will likely need 0 to 1 of this part in the next 30 days.'
  }
  const rounded = Math.round(value30d)
  return `You will likely need about ${rounded} of this part in the next 30 days.`
}
