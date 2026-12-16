interface Rect {
  left: number
  right: number
  top: number
  bottom: number
  width: number
}

export function getPopoverPosition(
  trigger: Rect,
  anchor: Rect,
  viewport: { width: number; height: number },
) {
  const margin = 8
  const gap = 12
  const width = Math.min(320, anchor.width, Math.max(0, viewport.width - 2 * margin))
  const left = Math.max(margin, Math.min(anchor.left, viewport.width - width - margin))
  const above = Math.max(0, Math.min(viewport.height - 2 * margin, trigger.top - gap - margin))
  const below = Math.max(0, Math.min(viewport.height - 2 * margin, viewport.height - trigger.bottom - gap - margin))
  const placeAbove = above >= below
  const maxHeight = Math.min(384, placeAbove ? above : below)
  return {
    left,
    width,
    maxHeight,
    ...(placeAbove
      ? { bottom: viewport.height - trigger.top + gap }
      : { top: trigger.bottom + gap }),
  }
}
