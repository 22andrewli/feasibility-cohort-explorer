import { useCallback, useState } from 'react'
import type { CohortResult, CriteriaIR } from './api'
import { count, EMPTY_IR, query } from './api'
import type { ChatMessage } from './components/Chat'
import { Chat } from './components/Chat'
import { Summary } from './components/Summary'

export default function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [result, setResult] = useState<CohortResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [showHow, setShowHow] = useState(false)

  const currentIR: CriteriaIR = result?.ir ?? EMPTY_IR

  const handleSend = useCallback(
    async (text: string) => {
      setMessages((m) => [...m, { role: 'user', text }])
      setLoading(true)
      try {
        const res = await query(text, currentIR)
        setResult(res)
        // Only claim a match count when criteria actually define a cohort —
        // with an empty IR the count is the whole population, and appending
        // "-> 114,594 matching patients" to "that concept isn't available"
        // reads as an answer to the question the user asked.
        const hasCriteria = res.ir.inclusion.length > 0 || res.ir.exclusion.length > 0
        const reply = res.assistant_reply ?? 'Updated.'
        setMessages((m) => [
          ...m,
          {
            role: 'assistant',
            text: hasCriteria
              ? `${reply} → ${res.count.toLocaleString()} matching patients.`
              : reply,
          },
        ])
      } catch (err) {
        setMessages((m) => [
          ...m,
          { role: 'assistant', isError: true, text: `Something went wrong: ${(err as Error).message}` },
        ])
      } finally {
        setLoading(false)
      }
    },
    [currentIR],
  )

  const handleRemove = useCallback(
    async (list: 'inclusion' | 'exclusion', index: number) => {
      const ir: CriteriaIR = {
        inclusion: [...currentIR.inclusion],
        exclusion: [...currentIR.exclusion],
      }
      ir[list].splice(index, 1)
      setLoading(true)
      try {
        setResult(await count(ir))
      } catch (err) {
        setMessages((m) => [
          ...m,
          { role: 'assistant', isError: true, text: `Re-count failed: ${(err as Error).message}` },
        ])
      } finally {
        setLoading(false)
      }
    },
    [currentIR],
  )

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-grid bg-surface px-4 py-3">
        <h1 className="text-base font-semibold">Feasibility Cohort Explorer</h1>
        <span className="rounded-full border border-warn/40 bg-warn/10 px-2 py-0.5 text-[11px] font-medium text-warn">
          Synthetic data — no real patients
        </span>
        <button
          onClick={() => setShowHow((s) => !s)}
          className="ml-auto text-xs text-ink-muted underline-offset-2 hover:text-ink hover:underline"
        >
          How it works
        </button>
      </header>

      {showHow && (
        <div className="border-b border-grid bg-accent-soft/30 px-4 py-3 text-xs leading-relaxed text-ink-secondary">
          Your message is translated by an LLM into a <b>validated structured query</b> (a
          "Criteria IR") — never raw SQL. Every diagnosis, drug, and lab is grounded to real
          ICD-10-CM / drug / LOINC codes via a terminology dictionary, validated server-side,
          and only then compiled into deterministic, parameterized SQL over a DuckDB database
          of{' '}Synthea synthetic patients. Unknown concepts are rejected honestly rather than
          silently returning zero.
        </div>
      )}

      <main className="mx-auto flex w-full max-w-6xl min-h-0 flex-1 flex-col md:flex-row">
        {/* min-w-0 on both panes: flex items default to min-width:auto, so wide
            content (long condition names in the coverage table) would otherwise
            push a pane past the viewport instead of truncating inside it. */}
        <section className="flex min-h-[45%] min-w-0 flex-1 flex-col border-b border-grid md:min-h-0 md:border-b-0 md:border-r">
          <Chat messages={messages} loading={loading} onSend={handleSend} />
        </section>
        <section className="min-h-0 min-w-0 flex-1 bg-page">
          <Summary result={result} loading={loading} onRemoveCriterion={handleRemove} />
        </section>
      </main>
    </div>
  )
}
