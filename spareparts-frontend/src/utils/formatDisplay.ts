const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export function formatMoney(value: number | null | undefined, fallback = 'Price not listed yet'): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return fallback
  return `₹${Math.round(Number(value)).toLocaleString('en-IN')}`
}

export function formatExactMoney(value: number | null | undefined, fallback = 'Price not listed yet'): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return fallback
  return `₹${Number(value).toLocaleString('en-IN')}`
}

export function formatDateHuman(raw: string | null | undefined, fallback = 'No date set yet'): string {
  if (!raw) return fallback
  const datePart = String(raw).trim().slice(0, 10)
  const parts = datePart.split('-')
  if (parts.length !== 3) return String(raw)
  const year = Number(parts[0])
  const monthIdx = Number(parts[1]) - 1
  const day = Number(parts[2])
  if (!Number.isFinite(year) || monthIdx < 0 || monthIdx > 11 || !Number.isFinite(day)) return String(raw)
  return `${day} ${MONTHS[monthIdx]} ${year}`
}

export function formatDays(days: number | null | undefined, fallback = 'Not enough past use to estimate'): string {
  if (days === null || days === undefined || Number.isNaN(Number(days))) return fallback
  const rounded = Math.round(Number(days))
  if (rounded === 0) return 'Today (0 days)'
  return rounded === 1 ? '1 day' : `${rounded} days`
}

export function formatMatchStrength(score: number): string {
  if (score >= 0.75) return 'Strong match'
  if (score >= 0.45) return 'Good match'
  return 'Possible match'
}

export function formatLateRateWords(lateCount: number, totalCount: number): string {
  if (!totalCount || totalCount <= 0) return 'No completed deliveries yet'
  if (!lateCount || lateCount <= 0) return 'Always delivered on time'
  const ratio = Math.max(1, Math.round(totalCount / lateCount))
  if (ratio === 1) return 'Often delivers late'
  return `Delivers late 1 in ${ratio} times`
}

export function formatFullDeliveryWords(fulfilledCount: number, totalCount: number): string {
  if (!totalCount || totalCount <= 0) return 'No completed orders yet'
  if (fulfilledCount >= totalCount) return 'Always delivered in full'
  return `Delivered in full ${fulfilledCount} of ${totalCount} times`
}

export function formatOverstockRiskLabel(risk: string): string {
  if (risk === 'HIGH') return 'High: you have much more than you need'
  if (risk === 'MEDIUM') return 'Medium: you have extra stock to watch'
  return 'Low: stock level looks healthy'
}

export function formatStockoutRiskLabel(risk: string): string {
  if (risk === 'HIGH') return 'High: likely to run out soon'
  if (risk === 'MEDIUM') return 'Medium: keep an eye on stock'
  return 'Low: stock level looks safe'
}
