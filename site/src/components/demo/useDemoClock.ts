import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react'
import { LOOP, STILL_FRAME } from './scenario'

const TICK = 100
const REDUCED_MOTION = '(prefers-reduced-motion: reduce)'

const subscribeToMotion = (onChange: () => void) => {
  const query = window.matchMedia(REDUCED_MOTION)
  query.addEventListener('change', onChange)
  return () => query.removeEventListener('change', onChange)
}

/** Runs the scenario by itself while the demo is on screen. */
export function useDemoClock() {
  const rootRef = useRef<HTMLDivElement>(null)
  const reduced = useSyncExternalStore(
    subscribeToMotion,
    () => window.matchMedia(REDUCED_MOTION).matches,
    () => false,
  )
  // Null until the visitor or the clock sets it, so the motion preference decides the start.
  const [time, setTime] = useState<number | null>(null)
  const [choice, setChoice] = useState<boolean | null>(null)
  const [visible, setVisible] = useState(false)

  const start = reduced ? STILL_FRAME : 0
  const t = time ?? start
  const playing = choice ?? !reduced

  useEffect(() => {
    const node = rootRef.current
    if (!node) return
    const observer = new IntersectionObserver(
      ([entry]) => setVisible(Boolean(entry?.isIntersecting)),
      { threshold: 0.15 },
    )
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!playing || !visible) return
    let last = performance.now()
    const id = window.setInterval(() => {
      const now = performance.now()
      // A background tab throttles timers; never let that skip part of the story.
      const step = Math.min(now - last, 250) / 1000
      last = now
      setTime((current) => ((current ?? start) + step) % LOOP)
    }, TICK)
    return () => window.clearInterval(id)
  }, [playing, visible, start])

  const toggle = useCallback(() => setChoice(!playing), [playing])
  return { rootRef, t, playing, toggle, seek: setTime }
}
