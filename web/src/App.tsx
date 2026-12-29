import { useEffect, useLayoutEffect, useState } from 'react'
import { fetchHealth } from './api.ts'
import { hashPath, useLocationHash } from './location.ts'
import { HomePage } from './pages/HomePage.tsx'
import { OpeningsPage } from './pages/OpeningsPage.tsx'
import { PlayPage } from './pages/PlayPage.tsx'
import { PuzzlesPage } from './pages/PuzzlesPage.tsx'
import { ReviewPage } from './pages/ReviewPage.tsx'
import { SettingsPage } from './pages/SettingsPage.tsx'

const PAGES = [
  { hash: '#/', label: 'Home', Page: HomePage },
  { hash: '#/review', label: 'Review & analysis', Page: ReviewPage },
  { hash: '#/puzzles', label: 'Puzzles', Page: PuzzlesPage },
  { hash: '#/play', label: 'Play', Page: PlayPage },
  { hash: '#/openings', label: 'Openings', Page: OpeningsPage },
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
  const hash = useLocationHash()
  const route = hashPath(hash)
  const path = route === '#/analysis' ? '#/review' : route
  // A link below a board can otherwise open the next page halfway down.
  useLayoutEffect(() => {
    window.scrollTo(0, 0)
  }, [path])
  // A page owns the paths below it, such as #/puzzles/themes.
  const current =
    PAGES.find((page) => path === page.hash || path.startsWith(`${page.hash}/`)) ??
    PAGES[0]

  return (
    <>
      <header className="app-header">
        <a className="brand" href="#/">
          <span aria-hidden="true">♞</span> Chess Trainer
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
