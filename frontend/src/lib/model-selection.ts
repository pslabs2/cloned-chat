import type { ModelInfo } from './api'

export function resolveModelSelection(
  models: ModelInfo[],
  stored: string | null,
  current: string | undefined,
  fallback: string,
): string {
  if (current && models.some((model) => model.id === current)) return current
  if (stored && models.some((model) => model.id === stored)) return stored
  return fallback
}
