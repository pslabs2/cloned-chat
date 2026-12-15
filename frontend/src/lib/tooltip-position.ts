interface Rect {
  left: number
  right: number
  top: number
  bottom: number
  width: number
  height: number
}

export function getTooltipPosition(trigger: Rect, tooltip: Rect, viewport: { width: number; height: number }) {
  const margin = 8
  const maxLeft = Math.max(margin, viewport.width - tooltip.width - margin)
  const left = Math.min(maxLeft, Math.max(margin, (trigger.left + trigger.right - tooltip.width) / 2))
  const above = trigger.bottom + tooltip.height > viewport.height && trigger.top > viewport.height - trigger.bottom
  const desiredTop = above ? trigger.top - tooltip.height : trigger.bottom
  const top = Math.max(0, Math.min(desiredTop, viewport.height - tooltip.height))
  return { left, top }
}
