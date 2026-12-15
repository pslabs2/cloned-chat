import assert from 'node:assert/strict'
import { test } from 'node:test'
import { getThemePreference, resolveColorScheme } from '../src/lib/theme.ts'

test('defaults missing or unsupported theme preferences to dark', () => {
  assert.equal(getThemePreference(null), 'dark')
  assert.equal(getThemePreference('unexpected'), 'dark')
})

test('accepts each supported theme preference', () => {
  assert.equal(getThemePreference('dark'), 'dark')
  assert.equal(getThemePreference('light'), 'light')
  assert.equal(getThemePreference('system'), 'system')
})

test('system preference follows the operating system color scheme', () => {
  assert.equal(resolveColorScheme('system', 'dark'), 'dark')
  assert.equal(resolveColorScheme('system', 'light'), 'light')
  assert.equal(resolveColorScheme('dark', 'light'), 'dark')
  assert.equal(resolveColorScheme('light', 'dark'), 'light')
})
