import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { Breakdown } from '../api'

// dataviz tokens (light mode)
const SERIES = '#2a78d6'
const SERIES_2 = '#1baf7a'
const GRID = '#e1e0d9'
const MUTED = '#898781'
const INK = '#0b0b0b'
const SURFACE = '#fcfcfb'

const tick = { fill: MUTED, fontSize: 11 }

const tooltipStyle = {
  background: SURFACE,
  border: `1px solid ${GRID}`,
  borderRadius: 6,
  fontSize: 12,
  color: INK,
  boxShadow: '0 2px 8px rgba(11,11,11,0.08)',
}

function ChartCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-grid bg-surface p-3">
      <h3 className="mb-2 text-xs font-medium text-ink-secondary">{title}</h3>
      {children}
    </div>
  )
}

export function AgeHistogram({ data }: { data: Breakdown['age_histogram'] }) {
  return (
    <ChartCard title="Age distribution">
      <ResponsiveContainer width="100%" height={140}>
        <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 0 }} barCategoryGap="20%">
          <CartesianGrid vertical={false} stroke={GRID} strokeWidth={1} />
          <XAxis dataKey="bucket" tick={tick} tickLine={false} axisLine={{ stroke: GRID }} interval={1} />
          <YAxis tick={tick} tickLine={false} axisLine={false} width={44}
            tickFormatter={(v: number) => (v >= 1000 ? `${v / 1000}k` : String(v))} />
          <Tooltip cursor={{ fill: 'rgba(11,11,11,0.04)' }} contentStyle={tooltipStyle}
            formatter={(v) => [Number(v).toLocaleString(), 'Patients']} />
          <Bar dataKey="count" fill={SERIES} radius={[4, 4, 0, 0]} maxBarSize={24} />
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  )
}

export function GenderSplit({ data }: { data: Breakdown['gender_split'] }) {
  const named = data.map((d) => ({
    ...d,
    label: d.gender === 'F' ? 'Female' : d.gender === 'M' ? 'Male' : d.gender,
  }))
  return (
    <ChartCard title="Sex">
      <ResponsiveContainer width="100%" height={90}>
        <BarChart data={named} layout="vertical" margin={{ top: 0, right: 48, bottom: 0, left: 0 }}>
          <XAxis type="number" hide />
          <YAxis type="category" dataKey="label" tick={{ ...tick, fill: INK }} tickLine={false}
            axisLine={false} width={56} />
          <Tooltip cursor={{ fill: 'rgba(11,11,11,0.04)' }} contentStyle={tooltipStyle}
            formatter={(v) => [Number(v).toLocaleString(), 'Patients']} />
          <Bar dataKey="count" radius={[0, 4, 4, 0]} maxBarSize={20}
            label={{ position: 'right', fill: MUTED, fontSize: 11, formatter: (v: unknown) => Number(v).toLocaleString() }}>
            {named.map((d) => (
              <Cell key={d.gender} fill={d.gender === 'F' ? SERIES_2 : SERIES} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  )
}

export function TopConditions({ data }: { data: Breakdown['top_conditions'] }) {
  const trimmed = data.map((d) => ({
    ...d,
    short: d.condition.replace(/\s*\((disorder|finding|situation|problem)\)\s*$/i, ''),
  }))
  return (
    <ChartCard title="Most common conditions in cohort">
      <ResponsiveContainer width="100%" height={160}>
        <BarChart data={trimmed} layout="vertical" margin={{ top: 0, right: 48, bottom: 0, left: 0 }}>
          <XAxis type="number" hide />
          <YAxis type="category" dataKey="short" tick={{ ...tick, fill: INK }} tickLine={false}
            axisLine={false} width={170} />
          <Tooltip cursor={{ fill: 'rgba(11,11,11,0.04)' }} contentStyle={tooltipStyle}
            formatter={(v) => [Number(v).toLocaleString(), 'Patients']} />
          <Bar dataKey="count" fill={SERIES} radius={[0, 4, 4, 0]} maxBarSize={16}
            label={{ position: 'right', fill: MUTED, fontSize: 11, formatter: (v: unknown) => Number(v).toLocaleString() }} />
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  )
}
