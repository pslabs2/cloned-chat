import { useEffect, useState } from 'react'
import { fetchApiVersion } from '../lib/api'

const REPO_URL = 'https://github.com/pslabs2/cloned-chat'
const WEB_COMMIT = import.meta.env.VITE_GIT_SHA || 'dev'

function Commit({ label, sha }: { label: string; sha: string }) {
  const short = /^[0-9a-f]{7,40}$/.test(sha) ? sha.slice(0, 7) : sha
  return (
    <span>
      {label}{' '}
      {!/^[0-9a-f]{7,40}$/.test(sha) ? (
        <code>{sha}</code>
      ) : (
        <a href={`${REPO_URL}/commit/${sha}`} target="_blank" rel="noreferrer" title={sha}>
          <code>{short}</code>
        </a>
      )}
    </span>
  )
}

/** Shows the commits the web and API builds that are currently serving came from. */
export function VersionInfo() {
  const [apiCommit, setApiCommit] = useState('…')

  useEffect(() => {
    const controller = new AbortController()
    fetchApiVersion(controller.signal)
      .then((v) => setApiCommit(v.commit))
      .catch(() => {
        if (!controller.signal.aborted) setApiCommit('unknown')
      })
    return () => controller.abort()
  }, [])

  return (
    <span className="version">
      <Commit label="web" sha={WEB_COMMIT} /> · <Commit label="api" sha={apiCommit} />
    </span>
  )
}
