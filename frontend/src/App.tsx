import { useEffect, useState } from 'react'

type Health = { status: 'ok' | 'degraded'; database: 'up' | 'down' }
type State = 'loading' | 'unreachable' | Health

function describe(state: State): string {
  if (state === 'loading') return 'Checking the server...'
  if (state === 'unreachable') return 'Backend is not reachable.'
  return state.database === 'up'
    ? 'Backend and database are running.'
    : 'Backend is running, but the database is down.'
}

export default function App() {
  const [state, setState] = useState<State>('loading')

  useEffect(() => {
    // A 503 response still carries a Health body, so res.ok is not checked.
    fetch('/api/health')
      .then((res) => res.json() as Promise<Health>)
      .then(setState)
      .catch(() => setState('unreachable'))
  }, [])

  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 bg-slate-50 p-6 text-center">
      <h1 className="text-3xl font-semibold text-slate-900">VoiceDesk AI</h1>
      <p className="text-slate-600">AI voice receptionist for a demo clinic</p>
      <p role="status" className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-slate-800">
        {describe(state)}
      </p>
    </main>
  )
}
