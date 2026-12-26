import { useCallback, useEffect, useRef, useState } from 'react'
import {
  AUTH_STATE_CHANGED_EVENT, disconnectGitHub, fetchAuth, signOut, type AuthInfo,
} from './api'

const SIGN_IN_ERRORS: Record<string, string> = {
  account_exists: 'An account already uses this email. Sign in with that provider, then connect GitHub.',
  oauth_failed: 'Sign-in could not be completed. Please try again.',
}

export function useAuth(
  refreshModels: () => Promise<void>,
  clearCopilotModels: () => void,
) {
  const [auth, setAuth] = useState<AuthInfo>({ user: null, github: null })
  const authRef = useRef(auth)
  const authCheckedRef = useRef(false)
  const [loading, setLoading] = useState(true)
  const [sessionExpired, setSessionExpired] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(() => {
    const errorCode = new URLSearchParams(window.location.search).get('auth_error')
    return errorCode
      ? SIGN_IN_ERRORS[errorCode] ?? 'Sign-in could not be completed.'
      : null
  })

  const refresh = useCallback(async () => {
    const result = await fetchAuth()
    const currentIdentity = authRef.current.user?.id ?? null
    const nextIdentity = result.user?.id ?? null
    if (authCheckedRef.current && currentIdentity !== nextIdentity) {
      setSessionExpired(true)
      clearCopilotModels()
      return
    }
    authCheckedRef.current = true
    authRef.current = result
    setAuth(result)
    if (!result.github?.connected) clearCopilotModels()
    await refreshModels()
  }, [clearCopilotModels, refreshModels])

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    if (params.has('auth') || params.has('auth_error')) window.history.replaceState(null, '', '/')
    void refresh()
      .catch(() => setError('Account information could not be loaded.'))
      .finally(() => setLoading(false))
  }, [refresh])

  useEffect(() => {
    const revalidate = () => {
      if (document.visibilityState === 'visible') {
        void refresh().catch(() => setError('Account information could not be loaded.'))
      }
    }
    window.addEventListener('focus', revalidate)
    window.addEventListener(AUTH_STATE_CHANGED_EVENT, revalidate)
    document.addEventListener('visibilitychange', revalidate)
    return () => {
      window.removeEventListener('focus', revalidate)
      window.removeEventListener(AUTH_STATE_CHANGED_EVENT, revalidate)
      document.removeEventListener('visibilitychange', revalidate)
    }
  }, [refresh])

  const disconnect = useCallback(async () => {
    setBusy(true)
    setError(null)
    try {
      await disconnectGitHub()
      const updated = {
        ...authRef.current,
        github: { connected: false, login: null, can_disconnect: false },
      }
      authRef.current = updated
      setAuth(updated)
      clearCopilotModels()
      await refreshModels()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'GitHub could not be disconnected.')
    } finally {
      setBusy(false)
    }
  }, [clearCopilotModels, refreshModels])

  const logout = useCallback(async () => {
    setBusy(true)
    setError(null)
    try {
      await signOut()
      window.location.reload()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Sign out failed.')
    } finally {
      setBusy(false)
    }
  }, [])

  return {
    auth,
    loading,
    sessionExpired,
    busy,
    error,
    signIn: (provider: 'google' | 'github') => {
      window.location.assign(`/api/auth/${provider}/start`)
    },
    connectGitHub: () => window.location.assign('/api/auth/github/link'),
    disconnect,
    logout,
    clearError: () => setError(null),
  }
}
