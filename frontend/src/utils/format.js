export const dash = '—'

export function formatNumber(value, digits = 1) {
  return value === null || value === undefined ? dash : Number(value).toFixed(digits)
}

export function formatMiles(value) {
  return value === null || value === undefined ? dash : `${Number(value).toLocaleString('en-US', { maximumFractionDigits: 1 })} mi`
}

export function formatDuration(seconds) {
  const totalMinutes = Math.round(seconds / 60)
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  return hours > 0 ? `${hours}h ${String(minutes).padStart(2, '0')}m` : `${minutes}m`
}

// Show an ISO instant in the ORIGIN's time zone (e.g. 'Asia/Kolkata').
export function formatDateTime(iso, timeZone) {
  if (!iso) return dash
  try {
    return new Intl.DateTimeFormat('en-US', {
      timeZone,
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
      timeZoneName: 'short',
    }).format(new Date(iso))
  } catch {
    return new Date(iso).toLocaleString()
  }
}

export function todayLocalISO() {
  return new Date().toLocaleDateString('en-CA') // YYYY-MM-DD in the browser's time zone
}

export function addHoursISO(iso, hours) {
  return new Date(new Date(iso).getTime() + hours * 3600 * 1000).toISOString()
}
