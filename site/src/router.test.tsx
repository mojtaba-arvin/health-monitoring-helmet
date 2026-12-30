import { describe, expect, it } from 'vitest'
import { getRouter } from './router'

describe('static application router', () => {
  it('creates the home and interactive demo routes', () => {
    const router = getRouter()
    expect(router.routeTree).toBeDefined()
    expect(router.routesByPath['/']).toBeDefined()
    expect(router.routesByPath['/demo']).toBeDefined()
  })
})
