import { useEffect, useState } from 'react'
import {
  getThemePreference,
  resolveColorScheme,
  THEME_STORAGE_KEY,
  type ColorScheme,
  type ThemePreference,
} from './theme'

function readStoredTheme(): ThemePreference {
  try {
    return getThemePreference(window.localStorage.getItem(THEME_STORAGE_KEY))
  } catch {
    return 'dark'
  }
}

function getSystemPreference(): ColorScheme {
  return window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
}

export function useTheme() {
  const [theme, setTheme] = useState<ThemePreference>(readStoredTheme)
  const [systemPreference, setSystemPreference] = useState<ColorScheme>(getSystemPreference)

  useEffect(() => {
    const query = window.matchMedia('(prefers-color-scheme: light)')
    const updateSystemPreference = (event: MediaQueryListEvent) => {
      setSystemPreference(event.matches ? 'light' : 'dark')
    }
    query.addEventListener('change', updateSystemPreference)
    return () => query.removeEventListener('change', updateSystemPreference)
  }, [])

  useEffect(() => {
    const root = document.documentElement
    root.dataset.theme = theme
    root.style.colorScheme = resolveColorScheme(theme, systemPreference)
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme)
    } catch {
      // The selected theme still applies when storage is unavailable.
    }
  }, [theme, systemPreference])

  return { theme, setTheme }
}
