import { useEffect, useState } from 'react'
import { fetchHealth } from './api.ts'
import { AnalysisPage } from './pages/AnalysisPage.tsx'
import { HomePage } from './pages/HomePage.tsx'
import { SettingsPage } from './pages/SettingsPage.tsx'

// Pages live after the # in the URL, such as #/settings, so no router is needed.
const PAGES = [
  { hash: '#/', label: 'Home', Page: HomePage },
  { hash: '#/analysis', label: 'Analysis', Page: AnalysisPage },
  { hash: '#/settings', label: 'Settings', Page: SettingsPage },
]

function useLocationHash(): string {
  const [hash, setHash] = useState(window.location.hash)
  useEffect(() => {
    const update = () => setHash(window.location.hash)
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return hash
}

type ServerStatus = 'checking' | 'up' | 'down'

const STATUS_TEXT: Record<ServerStatus, string> = {
  checking: 'Checking the server…',
  up: 'Server running',
  down: 'Server not reachable. Start everything with make dev.',
}

function ServerStatusLine() {
  const [serverStatus, setServerStatus] = useState<ServerStatus>('checking')

  useEffect(() => {
    // Skip the update if the page went away before the reply came back.
    let ignore = false
    fetchHealth()
      .then(() => {
        if (!ignore) setServerStatus('up')
      })
      .catch(() => {
        if (!ignore) setServerStatus('down')
      })
    return () => {
      ignore = true
    }
  }, [])

  return (
    <span className={`status status-${serverStatus}`}>
      {STATUS_TEXT[serverStatus]}
    </span>
  )
}

function App() {
  const hash = useLocationHash()
  const current = PAGES.find((page) => page.hash === hash) ?? PAGES[0]

  return (
    <>
      <header className="app-header">
        <a className="brand" href="#/">
          Chess Trainer
        </a>
        <nav>
          {PAGES.map((page) => (
            <a
              key={page.hash}
              href={page.hash}
              aria-current={page === current ? 'page' : undefined}
            >
              {page.label}
            </a>
          ))}
        </nav>
        <ServerStatusLine />
      </header>
      <main>
        <current.Page />
      </main>
    </>
  )
}

export default App
