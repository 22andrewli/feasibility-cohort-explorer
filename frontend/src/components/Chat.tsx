import { useEffect, useRef, useState } from 'react'

export interface ChatMessage {
  role: 'user' | 'assistant'
  text: string
  isError?: boolean
}

const EXAMPLES = [
  'Diabetic patients over 60 on metformin',
  'Women with hypertension and an HbA1c over 7',
  'Patients with chronic kidney disease, excluding anyone on dialysis',
  'Adults under 40 with asthma',
]

export function Chat({
  messages,
  loading,
  onSend,
}: {
  messages: ChatMessage[]
  loading: boolean
  onSend: (text: string) => void
}) {
  const [input, setInput] = useState('')
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  const send = (text: string) => {
    const trimmed = text.trim()
    if (!trimmed || loading) return
    setInput('')
    onSend(trimmed)
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
        {messages.length === 0 && (
          <div className="mt-6">
            <p className="mb-3 text-sm text-ink-secondary">
              Describe the patients you're looking for, in plain English. Refine the
              cohort conversationally — add, change, or drop criteria as you go.
            </p>
            <div className="flex flex-col items-start gap-2">
              {EXAMPLES.map((e) => (
                <button
                  key={e}
                  onClick={() => send(e)}
                  className="rounded-full border border-grid bg-surface px-3 py-1.5 text-left text-sm text-ink-secondary transition-colors hover:border-series hover:text-ink"
                >
                  {e}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={m.role === 'user' ? 'flex justify-end' : 'flex justify-start'}>
            <div
              className={
                m.role === 'user'
                  ? 'max-w-[85%] rounded-2xl rounded-br-sm bg-series px-3.5 py-2 text-sm text-white'
                  : m.isError
                    ? 'max-w-[85%] rounded-2xl rounded-bl-sm border border-danger/30 bg-danger/5 px-3.5 py-2 text-sm text-danger'
                    : 'max-w-[85%] rounded-2xl rounded-bl-sm border border-grid bg-surface px-3.5 py-2 text-sm text-ink'
              }
            >
              {m.text}
            </div>
          </div>
        ))}
        {loading && (
          <div className="flex justify-start">
            <div className="rounded-2xl rounded-bl-sm border border-grid bg-surface px-3.5 py-2 text-sm text-ink-muted">
              <span className="inline-flex gap-1">
                <span className="animate-bounce [animation-delay:0ms]">·</span>
                <span className="animate-bounce [animation-delay:120ms]">·</span>
                <span className="animate-bounce [animation-delay:240ms]">·</span>
              </span>
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>
      <form
        className="border-t border-grid p-3"
        onSubmit={(e) => {
          e.preventDefault()
          send(input)
        }}
      >
        <div className="flex gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="e.g. exclude anyone with kidney failure"
            className="min-w-0 flex-1 rounded-lg border border-grid bg-surface px-3 py-2 text-sm outline-none placeholder:text-ink-muted focus:border-series"
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="rounded-lg bg-series px-4 py-2 text-sm font-medium text-white transition-opacity disabled:opacity-40"
          >
            Send
          </button>
        </div>
      </form>
    </div>
  )
}
