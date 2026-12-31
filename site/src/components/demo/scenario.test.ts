import { describe, expect, it } from 'vitest'
import { phaseAt, snapshot } from './scenario'

describe('incident demonstration timeline', () => {
  it('moves through all six scripted phases', () => {
    expect([0, 8, 12, 17, 22, 32].map(phaseAt)).toEqual([0, 1, 2, 3, 4, 5])
  })
  it('keeps calm, warning, danger and rescue states consistent', () => {
    expect(snapshot(0).tone).toBe('calm')
    expect(snapshot(8).tone).toBe('watch')
    expect(snapshot(12).tone).toBe('danger')
    expect(snapshot(32).states[0]).toBe('rescued')
    expect(snapshot(32).tone).toBe('calm')
  })
})
