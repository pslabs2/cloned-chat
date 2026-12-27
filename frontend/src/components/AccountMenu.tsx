import { useState } from 'react'
import { GitBranch, Link2, LogOut, Unlink, UserRound } from 'lucide-react'
import type { AuthInfo } from '../lib/api'
import { Button, Popover } from './ui'

interface Props {
  auth: AuthInfo
  loading: boolean
  busy: boolean
  error: string | null
  onSignIn: (provider: 'google' | 'github') => void
  onConnectGitHub: () => void
  onDisconnectGitHub: () => void
  onSignOut: () => void
  onClearError: () => void
}

export function AccountMenu({
  auth, loading, busy, error, onSignIn, onConnectGitHub, onDisconnectGitHub, onSignOut,
  onClearError,
}: Props) {
  const [open, setOpen] = useState(false)
  return (
    <Popover
      label="Account"
      trigger={<><UserRound size={17} aria-hidden /><span>Account</span></>}
      triggerClassName="account-trigger"
      open={open}
      onOpenChange={setOpen}
    >
      <div className="account-menu">
        <div className="selector-title">{auth.user?.display_name ?? 'Your account'}</div>
        {auth.user && <p className="account-email">{auth.user.email}</p>}
        {loading && <p className="selector-hint" role="status">Loading account…</p>}
        {!loading && !auth.user && (
          <>
            <Button className="account-action" variant="ghost" onClick={() => onSignIn('google')}>
              Sign in with Google
            </Button>
            <Button className="account-action" variant="ghost" onClick={() => onSignIn('github')}>
              <GitBranch size={16} aria-hidden /> Sign in with GitHub
            </Button>
          </>
        )}
        {!loading && auth.user && (
          <>
            <p className="account-provider">
              <GitBranch size={15} aria-hidden />
              {auth.github?.connected
                ? `GitHub connected${auth.github.login ? ` as @${auth.github.login}` : ''}`
                : 'GitHub not connected'}
            </p>
            {auth.github?.connected && (
              <Button className="account-action" variant="ghost" disabled={busy} onClick={onConnectGitHub}>
                <Link2 size={16} aria-hidden /> Reauthorize GitHub
              </Button>
            )}
            {auth.github?.connected
              ? auth.github.can_disconnect
                ? <Button className="account-action" variant="ghost" disabled={busy} onClick={onDisconnectGitHub}>
                    <Unlink size={16} aria-hidden /> Disconnect GitHub
                  </Button>
                : <p className="account-email">Add another sign-in method before disconnecting GitHub.</p>
              : <Button className="account-action" variant="ghost" disabled={busy} onClick={onConnectGitHub}>
                  <Link2 size={16} aria-hidden /> Connect GitHub
                </Button>}
            <Button className="account-action" variant="ghost" disabled={busy} onClick={onSignOut}>
              <LogOut size={16} aria-hidden /> Sign out
            </Button>
          </>
        )}
        {error && <p className="account-error" role="alert">{error}</p>}
        {error && <Button variant="ghost" className="account-action" onClick={onClearError}>Dismiss</Button>}
      </div>
    </Popover>
  )
}
