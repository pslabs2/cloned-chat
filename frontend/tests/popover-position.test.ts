import assert from 'node:assert/strict'
import { test } from 'node:test'
import { getPopoverPosition } from '../src/lib/popover-position.ts'

const rect = (left: number, top: number, width: number, height: number) => ({
  left, top, width, right: left + width, bottom: top + height,
})

test('places a long welcome-state menu below when more space is available', () => {
  assert.deepEqual(getPopoverPosition(rect(350, 300, 80, 36), rect(300, 250, 600, 100), {
    width: 1200, height: 800,
  }), { left: 300, width: 320, maxHeight: 384, top: 348 })
})

test('places a long menu above a docked composer within the viewport', () => {
  assert.deepEqual(getPopoverPosition(rect(80, 580, 80, 36), rect(60, 540, 300, 100), {
    width: 375, height: 667,
  }), { left: 60, width: 300, maxHeight: 384, bottom: 99 })
})

test('clamps a menu to narrow and short viewports', () => {
  assert.deepEqual(getPopoverPosition(rect(100, 145, 60, 30), rect(90, 100, 320, 100), {
    width: 250, height: 300,
  }), { left: 8, width: 234, maxHeight: 125, bottom: 167 })
})
