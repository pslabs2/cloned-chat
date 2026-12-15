import assert from 'node:assert/strict'
import { test } from 'node:test'
import { getTooltipPosition } from '../src/lib/tooltip-position.ts'

const rect = (left: number, top: number, width: number, height: number) => ({
  left, top, width, height, right: left + width, bottom: top + height,
})

test('clamps a sidebar tooltip within the viewport', () => {
  assert.deepEqual(getTooltipPosition(rect(210, 80, 32, 32), rect(0, 0, 280, 40), {
    width: 375, height: 667,
  }), { left: 86, top: 112 })
})

test('places a tooltip above a trigger near the bottom', () => {
  assert.deepEqual(getTooltipPosition(rect(0, 620, 32, 32), rect(0, 0, 160, 40), {
    width: 375, height: 667,
  }), { left: 8, top: 580 })
})
