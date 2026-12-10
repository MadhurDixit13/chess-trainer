import { useEffect, useState } from 'react'

// Pages live after the # in the URL, such as #/analysis?game=12, so no router
// is needed.

export function useLocationHash(): string {
  const [hash, setHash] = useState(window.location.hash)
  useEffect(() => {
    const update = () => setHash(window.location.hash)
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return hash
}

// The page part, such as #/analysis.
export function hashPath(hash: string): string {
  return hash.split('?')[0]
}

export function hashParam(hash: string, name: string): string | null {
  const queryStart = hash.indexOf('?')
  if (queryStart === -1) return null
  return new URLSearchParams(hash.slice(queryStart + 1)).get(name)
}
