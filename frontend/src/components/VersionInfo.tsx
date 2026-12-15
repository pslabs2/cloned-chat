import { useEffect, useState } from 'react'
import { version as webVersion } from '../../package.json'
import { fetchApiVersion, type ApiVersion } from '../lib/api'

const REPO_URL = 'https://github.com/pslabs2/cloned-chat'
const WEB_COMMIT = import.meta.env.VITE_GIT_SHA || 'dev'

function Commit({ sha }: { sha: string }) {
  const short = /^[0-9a-f]{7,40}$/.test(sha) ? sha.slice(0, 7) : sha
  return (
    <span>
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

export function VersionInfo() {
  const [apiBuild, setApiBuild] = useState<ApiVersion | null>(null)
  const [apiStatus, setApiStatus] = useState('Loading…')

  useEffect(() => {
    const controller = new AbortController()
    fetchApiVersion(controller.signal)
      .then(setApiBuild)
      .catch(() => {
        if (!controller.signal.aborted) setApiStatus('Unavailable')
      })
    return () => controller.abort()
  }, [])

  return (
    <dl className="version-info">
      <div><dt>Frontend version</dt><dd>{webVersion}</dd></div>
      <div><dt>Frontend commit</dt><dd><Commit sha={WEB_COMMIT} /></dd></div>
      <div><dt>Backend version</dt><dd>{apiBuild?.version ?? apiStatus}</dd></div>
      <div><dt>Backend commit</dt><dd>{apiBuild ? <Commit sha={apiBuild.commit} /> : apiStatus}</dd></div>
    </dl>
  )
}
