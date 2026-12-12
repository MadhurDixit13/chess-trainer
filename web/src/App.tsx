import { useEffect, useState } from 'react'
import { fetchHealth } from './api.ts'
import { hashPath, useLocationHash } from './location.ts'
import { AnalysisPage } from './pages/AnalysisPage.tsx'
import { HomePage } from './pages/HomePage.tsx'
import { PlayPage } from './pages/PlayPage.tsx'
import { PuzzlesPage } from './pages/PuzzlesPage.tsx'
import { ReviewPage } from './pages/ReviewPage.tsx'
import { SettingsPage } from './pages/SettingsPage.tsx'

const PAGES = [
  { hash: '#/', label: 'Home', Page: HomePage },
  { hash: '#/analysis', label: 'Analysis', Page: AnalysisPage },
  { hash: '#/puzzles', label: 'Puzzles', Page: PuzzlesPage },
  { hash: '#/play', label: 'Play', Page: PlayPage },
  { hash: '#/review', label: 'Review', Page: ReviewPage },
  { hash: '#/settings', label: 'Settings', Page: SettingsPage },
]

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
  const path = hashPath(useLocationHash())
  // A page owns the paths below it, such as #/puzzles/themes.
  const current =
    PAGES.find((page) => path === page.hash || path.startsWith(`${page.hash}/`)) ??
    PAGES[0]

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
