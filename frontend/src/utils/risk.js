// Display metadata for the five risk levels (the classification itself is
// done by the Django backend - the frontend only shows the result).
export const RISK = {
  1: { label: 'Low', color: '#2e9e5b' },
  2: { label: 'Moderate', color: '#e8b800' },
  3: { label: 'High', color: '#f28c28' },
  4: { label: 'Severe', color: '#d93025' },
  5: { label: 'No Travel', color: '#7a0c0c' },
}
export const UNKNOWN = { label: 'Unknown', color: '#94a3b8' }

export const riskInfo = (level) => RISK[level] ?? UNKNOWN

// One color per route on the map.
export const ROUTE_COLORS = ['#1d4ed8', '#7c3aed', '#0e7490']
