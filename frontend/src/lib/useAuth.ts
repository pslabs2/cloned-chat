import { useCallback, useEffect, useRef, useState } from 'react'
import {
  AUTH_STATE_CHANGED_EVENT, connectGitHub, disconnectGitHub, fetchAuth, signOut, type AuthInfo,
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
  const refreshGenerationRef = useRef(0)
  const disconnectingRef = useRef(false)
  const identityChangedRef = useRef(false)
  const channelRef = useRef<BroadcastChannel | null>(null)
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
    if (disconnectingRef.current || identityChangedRef.current) return
    const generation = ++refreshGenerationRef.current
    const result = await fetchAuth()
    if (generation !== refreshGenerationRef.current || disconnectingRef.current) return
    const currentIdentity = authRef.current.user?.id ?? null
    const nextIdentity = result.user?.id ?? null
    if (authCheckedRef.current && currentIdentity !== nextIdentity) {
      identityChangedRef.current = true
      setSessionExpired(true)
      clearCopilotModels()
      return
    }
    authCheckedRef.current = true
    authRef.current = result
    setAuth(result)
    if (!result.github?.connected) clearCopilotModels()
    void refreshModels().catch(() => setError('Models could not be refreshed.'))
  }, [clearCopilotModels, refreshModels])

  useEffect(() => {
    const revalidate = () => {
      if (document.visibilityState === 'visible') {
        void refresh().catch(() => setError('Account information could not be loaded.'))
      }
    }
    const identityChanged = () => {
      refreshGenerationRef.current += 1
      identityChangedRef.current = true
      setSessionExpired(true)
      clearCopilotModels()
    }
    const channel = typeof BroadcastChannel === 'undefined'
      ? null : new BroadcastChannel('cloned-chat-auth')
    channelRef.current = channel
    if (channel) channel.onmessage = revalidate
    window.addEventListener('focus', revalidate)
    window.addEventListener(AUTH_STATE_CHANGED_EVENT, identityChanged)
    document.addEventListener('visibilitychange', revalidate)
    return () => {
      window.removeEventListener('focus', revalidate)
      window.removeEventListener(AUTH_STATE_CHANGED_EVENT, identityChanged)
      document.removeEventListener('visibilitychange', revalidate)
      channel?.close()
      if (channelRef.current === channel) channelRef.current = null
    }
  }, [clearCopilotModels, refresh])

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    if (params.has('auth')) channelRef.current?.postMessage('changed')
    if (params.has('auth') || params.has('auth_error')) window.history.replaceState(null, '', '/')
    void refresh()
      .catch(() => setError('Account information could not be loaded.'))
      .finally(() => setLoading(false))
  }, [refresh])

  const disconnect = useCallback(async () => {
    const user = authRef.current.user
    if (!user || disconnectingRef.current) return
    disconnectingRef.current = true
    refreshGenerationRef.current += 1
    setBusy(true)
    setError(null)
    try {
      await disconnectGitHub(user.id)
      refreshGenerationRef.current += 1
      const updated = {
        ...authRef.current,
        github: { connected: false, login: null, can_disconnect: false },
      }
      authRef.current = updated
      setAuth(updated)
      clearCopilotModels()
      await refreshModels()
      channelRef.current?.postMessage('changed')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'GitHub could not be disconnected.')
    } finally {
      refreshGenerationRef.current += 1
      disconnectingRef.current = false
      setBusy(false)
      void refresh().catch(() => setError('Account information could not be loaded.'))
    }
  }, [clearCopilotModels, refresh, refreshModels])

  const connect = useCallback(async () => {
    const user = authRef.current.user
    if (!user || sessionExpired) return
    setBusy(true)
    setError(null)
    try {
      const { url } = await connectGitHub(user.id)
      window.location.assign(url)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'GitHub could not be connected.')
      setBusy(false)
    }
  }, [sessionExpired])

  const logout = useCallback(async () => {
    setBusy(true)
    setError(null)
    try {
      await signOut()
      channelRef.current?.postMessage('changed')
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
    connectGitHub: connect,
    disconnect,
    logout,
    clearError: () => setError(null),
  }
}
