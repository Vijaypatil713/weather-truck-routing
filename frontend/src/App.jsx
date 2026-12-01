import { Route, Routes } from 'react-router-dom'
import Header from './components/Header'
import useHealth from './hooks/useHealth'
import About from './pages/About'
import Dashboard from './pages/Dashboard'

export default function App() {
  const health = useHealth()
  return (
    <>
      <Header health={health} />
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/about" element={<About />} />
        <Route path="*" element={<main className="page"><h1>Page not found</h1></main>} />
      </Routes>
      <footer className="app-footer">
        Weather data by Open-Meteo · Routing by OpenRouteService · Map data © OpenStreetMap contributors
      </footer>
    </>
  )
}
