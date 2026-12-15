export type ThemePreference = 'dark' | 'light' | 'system'
export type ColorScheme = 'dark' | 'light'

export const THEME_STORAGE_KEY = 'cloned-chat-theme'

export function getThemePreference(value: string | null): ThemePreference {
  return value === 'light' || value === 'system' || value === 'dark' ? value : 'dark'
}

export function resolveColorScheme(
  preference: ThemePreference,
  systemPreference: ColorScheme,
): ColorScheme {
  return preference === 'system' ? systemPreference : preference
}
