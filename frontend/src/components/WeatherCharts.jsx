import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { RISK, UNKNOWN, riskInfo } from '../utils/risk'

const CATEGORIES = [
  ['Low', 'low_miles', 1],
  ['Moderate', 'moderate_miles', 2],
  ['High', 'high_miles', 3],
  ['Severe', 'severe_miles', 4],
  ['No Travel', 'no_travel_miles', 5],
  ['Unknown', 'unknown_miles', null],
]

function ChartCard({ title, children, hint }) {
  return (
    <div className="chart-card">
      <h4>{title}</h4>
      {hint && <p className="muted small">{hint}</p>}
      <ResponsiveContainer width="100%" height={260}>{children}</ResponsiveContainer>
    </div>
  )
}

export default function WeatherCharts({ result, route }) {
  const s = route.summary
  const byCategory = CATEGORIES.map(([name, key, level]) => ({ name, miles: s[key], color: riskInfo(level).color }))
  const distribution = byCategory.filter((item) => item.miles > 0)

  const comparison = result.routes.map((r) => ({
    name: r.name,
    Moderate: r.summary.moderate_miles,
    High: r.summary.high_miles,
    Severe: r.summary.severe_miles,
    'No Travel': r.summary.no_travel_miles,
    Unknown: r.summary.unknown_miles,
  }))
  const scores = result.routes.map((r) => ({ name: r.name, score: r.summary.average_risk_score }))

  const along = route.checkpoints.map((cp) => ({
    distance: cp.distance_miles, wind: cp.wind_mph, rain: cp.rain_in_hr, snow: cp.snow_in_hr,
  }))

  return (
    <div className="charts-grid">
      <ChartCard title={`Risk miles by category · ${route.name}`}>
        <BarChart data={byCategory}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="name" fontSize={12} />
          <YAxis fontSize={12} unit=" mi" />
          <Tooltip formatter={(v) => `${v} mi`} />
          <Bar dataKey="miles" radius={[4, 4, 0, 0]}>
            {byCategory.map((item) => <Cell key={item.name} fill={item.color} />)}
          </Bar>
        </BarChart>
      </ChartCard>

      <ChartCard title={`Weather risk distribution · ${route.name}`} hint={`Average risk score: ${s.average_risk_score ?? 'unknown'} (1 = Low, 5 = No Travel)`}>
        <PieChart>
          <Pie data={distribution} dataKey="miles" nameKey="name" innerRadius={55} outerRadius={90} paddingAngle={2}>
            {distribution.map((item) => <Cell key={item.name} fill={item.color} />)}
          </Pie>
          <Tooltip formatter={(v) => `${v} mi`} />
          <Legend />
        </PieChart>
      </ChartCard>

      <ChartCard title="Route comparison · risk miles">
        <BarChart data={comparison}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="name" fontSize={12} />
          <YAxis fontSize={12} unit=" mi" />
          <Tooltip />
          <Legend />
          <Bar dataKey="Moderate" fill={RISK[2].color} />
          <Bar dataKey="High" fill={RISK[3].color} />
          <Bar dataKey="Severe" fill={RISK[4].color} />
          <Bar dataKey="No Travel" fill={RISK[5].color} />
          <Bar dataKey="Unknown" fill={UNKNOWN.color} />
        </BarChart>
      </ChartCard>

      <ChartCard title="Route comparison · average risk score">
        <BarChart data={scores}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="name" fontSize={12} />
          <YAxis domain={[0, 5]} fontSize={12} />
          <Tooltip />
          <Bar dataKey="score" name="Average risk score" fill="#0f2742" radius={[4, 4, 0, 0]} />
        </BarChart>
      </ChartCard>

      <div className="chart-wide">
        <ChartCard title={`Weather conditions along ${route.name}`} hint="Each checkpoint's forecast at its own arrival time. Gaps mean the forecast was unavailable.">
          <LineChart data={along}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="distance" fontSize={12} unit=" mi" />
            <YAxis yAxisId="wind" fontSize={12} unit=" mph" />
            <YAxis yAxisId="precip" orientation="right" fontSize={12} unit=" in/h" />
            <Tooltip />
            <Legend />
            <Line yAxisId="wind" type="monotone" dataKey="wind" name="Wind (mph)" stroke="#0f2742" strokeWidth={2} dot={false} connectNulls={false} />
            <Line yAxisId="precip" type="monotone" dataKey="rain" name="Rain (in/h)" stroke="#1d7fd8" strokeWidth={2} dot={false} connectNulls={false} />
            <Line yAxisId="precip" type="monotone" dataKey="snow" name="Snow (in/h)" stroke="#8b5cf6" strokeWidth={2} dot={false} connectNulls={false} />
          </LineChart>
        </ChartCard>
      </div>
    </div>
  )
}
