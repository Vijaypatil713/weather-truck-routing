import axios from 'axios'

// Dev: '/api' (proxied to Django by Vite). Production: full URL from VITE_API_BASE_URL.
const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 120000, // route + weather analysis can take a while on free hosting
})

// Turn any failed request into a readable sentence.
export function getErrorMessage(error) {
  const apiError = error?.response?.data?.error
  if (apiError) {
    if (apiError.details && typeof apiError.details === 'object') {
      const parts = Object.entries(apiError.details).map(([field, messages]) => {
        const text = Array.isArray(messages) ? messages.join(' ') : JSON.stringify(messages)
        return `${field.replace(/_/g, ' ')}: ${text}`
      })
      return `${apiError.message} ${parts.join(' | ')}`
    }
    return apiError.message
  }
  if (error?.code === 'ECONNABORTED') return 'The request timed out. Please retry.'
  if (error?.response) return `The server returned an error (${error.response.status}).`
  return 'Cannot reach the server. Check that the backend is running and try again.'
}

export const analyzeTrip = (payload) => api.post('/trips/analyze/', payload).then((r) => r.data)

export const searchPlaces = (query, signal) =>
  api.get('/geocode/', { params: { q: query }, signal }).then((r) => r.data.results)

export const getHealth = () => api.get('/health/', { timeout: 20000 }).then((r) => r.data)
