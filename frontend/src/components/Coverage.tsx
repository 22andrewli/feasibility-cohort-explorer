import type { Coverage as CoverageData } from '../api'

/**
 * Shown when a query lands on a concept this dataset barely has, or when the
 * user asks what's queryable. Synthea models general-population lives, so
 * coverage is uneven — this is the honest answer to "what CAN I ask?".
 */
export function Coverage({ coverage }: { coverage: CoverageData }) {
  const { reason, sparse, areas } = coverage

  return (
    <div className="rounded-lg border border-grid bg-surface p-3">
      <h3 className="text-xs font-medium text-ink-secondary">
        {reason === 'sparse_concept'
          ? 'Try one of these instead'
          : 'What you can query'}
      </h3>

      <p className="mt-1.5 text-xs leading-relaxed text-ink-muted">
        {reason === 'sparse_concept' && sparse.length > 0 && (
          <>
            {sparse.map((s, i) => (
              <span key={s.label}>
                {i > 0 && ', '}
                <span className="text-ink-secondary">{s.label}</span>
                {s.patients === 0
                  ? ' has no patients'
                  : ` has only ${s.patients.toLocaleString()}`}
              </span>
            ))}
            {' in this dataset. '}
          </>
        )}
        These synthetic patients are a general population, so everyday primary-care
        conditions are well represented and many specialist areas are thin or absent.
      </p>

      <div className="mt-3 space-y-2">
        {areas.map((a) => (
          <div key={a.area} className="grid grid-cols-[minmax(88px,1fr)_2fr] gap-x-3 text-xs">
            <div className="font-medium text-ink">{a.area}</div>
            <div className="min-w-0 space-y-0.5">
              {a.conditions.map((c) => (
                <div key={c.code} className="flex items-baseline justify-between gap-2">
                  {/* min-w-0: without it the flex child's automatic minimum size
                      keeps `truncate` from ever shrinking, and a long condition
                      name forces the whole pane wider than the viewport. */}
                  <span className="min-w-0 truncate text-ink-secondary" title={c.name}>
                    {c.name}
                  </span>
                  <span className="shrink-0 tabular-nums text-ink-muted">
                    {c.patients.toLocaleString()}
                  </span>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>

      <p className="mt-3 border-t border-grid pt-2 text-[11px] text-ink-muted">
        Patient counts are per condition — a patient with several conditions in an area
        appears in each, so these don't sum to an area total.
      </p>
    </div>
  )
}
