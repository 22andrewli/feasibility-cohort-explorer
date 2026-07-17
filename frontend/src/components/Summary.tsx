import type { CohortResult, Criterion } from '../api'
import { describeCriterion } from '../api'
import { AgeHistogram, GenderSplit, TopConditions } from './Charts'
import { Coverage } from './Coverage'

function Chip({
  criterion,
  excluded,
  onRemove,
  disabled,
}: {
  criterion: Criterion
  excluded?: boolean
  onRemove: () => void
  disabled: boolean
}) {
  return (
    <span
      className={
        excluded
          ? 'inline-flex items-center gap-1.5 rounded-full border border-danger/30 bg-danger/5 py-1 pl-3 pr-1.5 text-xs text-danger'
          : 'inline-flex items-center gap-1.5 rounded-full border border-series/30 bg-accent-soft/40 py-1 pl-3 pr-1.5 text-xs text-ink'
      }
    >
      {excluded && <span className="font-semibold">NOT</span>}
      {describeCriterion(criterion)}
      <button
        onClick={onRemove}
        disabled={disabled}
        aria-label={`Remove ${describeCriterion(criterion)}`}
        className="grid h-4 w-4 place-items-center rounded-full text-ink-muted transition-colors hover:bg-ink/10 hover:text-ink disabled:opacity-40"
      >
        ×
      </button>
    </span>
  )
}

export function Summary({
  result,
  loading,
  onRemoveCriterion,
}: {
  result: CohortResult | null
  loading: boolean
  onRemoveCriterion: (list: 'inclusion' | 'exclusion', index: number) => void
}) {
  if (!result) {
    return (
      <div className="grid h-full place-items-center p-8 text-center text-sm text-ink-muted">
        <div>
          <div className="mb-2 text-4xl font-semibold text-baseline">—</div>
          Your cohort will appear here once you describe it.
        </div>
      </div>
    )
  }

  const { ir, count, total, breakdown, issues, coverage } = result
  const pct = total > 0 ? ((count / total) * 100).toFixed(1) : '0'
  const hasChips = ir.inclusion.length > 0 || ir.exclusion.length > 0

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 overflow-y-auto p-4">
      {/* hero figure — with no criteria the count is the whole population, so
          don't label it "matching": after a query that resolved to nothing,
          "114,594 matching patients" reads as an answer to the question asked. */}
      <div className={loading ? 'opacity-50 transition-opacity' : 'transition-opacity'}>
        <div className="text-xs font-medium uppercase tracking-wide text-ink-muted">
          {hasChips ? 'Matching patients' : 'Patients in dataset'}
        </div>
        <div className="text-5xl font-semibold tabular-nums:none">
          {count.toLocaleString()}
        </div>
        <div className="mt-1 text-sm text-ink-secondary">
          {hasChips
            ? `${pct}% of ${total.toLocaleString()} synthetic patients`
            : 'No criteria applied yet'}
        </div>
      </div>

      {/* criteria chips */}
      {hasChips && (
        <div className="flex flex-wrap gap-1.5">
          {ir.inclusion.map((c, i) => (
            <Chip key={`i${i}`} criterion={c} disabled={loading}
              onRemove={() => onRemoveCriterion('inclusion', i)} />
          ))}
          {ir.exclusion.map((c, i) => (
            <Chip key={`e${i}`} criterion={c} excluded disabled={loading}
              onRemove={() => onRemoveCriterion('exclusion', i)} />
          ))}
        </div>
      )}

      {/* validation notes */}
      {issues.map((issue, i) => (
        <div
          key={i}
          className={
            issue.severity === 'error'
              ? 'rounded-md border border-danger/30 bg-danger/5 px-3 py-2 text-xs text-danger'
              : 'rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-xs text-warn'
          }
        >
          {issue.message}
        </div>
      ))}

      {/* coverage guide — sparse concept, or the user asked what's queryable */}
      {coverage && (
        <div className={loading ? 'opacity-50' : undefined}>
          <Coverage coverage={coverage} />
        </div>
      )}

      {/* breakdown charts */}
      {count > 0 && (
        <div className={loading ? 'space-y-3 opacity-50' : 'space-y-3'}>
          <AgeHistogram data={breakdown.age_histogram} />
          <div className="grid gap-3">
            <GenderSplit data={breakdown.gender_split} />
            <TopConditions data={breakdown.top_conditions} />
          </div>
        </div>
      )}
    </div>
  )
}
