import { useCallback, useEffect, useState } from 'react'
import { getHealth } from '../services/api'

// Polls GET /api/health/ so the header can show a live status light.
export default function useHealth(intervalMs = 60000) {
  const [health, setHealth] = useState({ state: 'checking', routing: null, weather: null })

  const check = useCallback(async () => {
    try {
      const data = await getHealth()
      const weather = data.services?.weather
      const routing = data.services?.routing
      const degraded = weather !== 'ok' || routing !== 'configured'
      setHealth({ state: degraded ? 'degraded' : 'ok', routing, weather })
    } catch {
      setHealth({ state: 'offline', routing: null, weather: null })
    }
  }, [])

  useEffect(() => {
    check()
    const timer = setInterval(check, intervalMs)
    return () => clearInterval(timer)
  }, [check, intervalMs])

  return health
}
