/**
 * The scripted refinery incident. Everything on screen is derived from one
 * number, `t` (seconds into the loop), so the control room and the rescue
 * phone can never disagree. All values are simulated.
 *
 * Coordinates are in a 1500 x 1000 space laid over public/img/site-*.jpg.
 */
export type Point = { x: number; y: number }
export type Tone = 'calm' | 'watch' | 'danger'
export type PersonState =
  'ok' | 'watch' | 'danger' | 'moving' | 'safe' | 'rescued'

export const LOOP = 42
export const PHASE_STARTS = [0, 7, 11, 16, 21, 31]
/** Frame shown when the visitor prefers reduced motion. */
export const STILL_FRAME = 24

export const HOSSEIN: Point = { x: 655, y: 512 }
export const GAS: Point = { x: 665, y: 466 }

const ALI_FROM: Point = { x: 835, y: 494 }
const ALI_TO: Point = { x: 1010, y: 413 }

export const PEOPLE: { face: number; floor: number; at: Point }[] = [
  { face: 5, floor: 3, at: HOSSEIN },
  { face: 2, floor: 3, at: ALI_FROM },
  { face: 4, floor: 2, at: { x: 545, y: 642 } },
  { face: 1, floor: 1, at: { x: 385, y: 690 } },
  { face: 3, floor: 4, at: { x: 925, y: 335 } },
  { face: 0, floor: 0, at: { x: 690, y: 885 } },
]

export const ROUTE: Point[] = [
  { x: 1145, y: 792 },
  { x: 1190, y: 782 },
  { x: 1240, y: 745 },
  { x: 1240, y: 700 },
  { x: 1216, y: 665 },
  { x: 1283, y: 580 },
  { x: 1215, y: 572 },
  { x: 1283, y: 488 },
  { x: 1215, y: 480 },
  { x: 1283, y: 400 },
  { x: 1165, y: 378 },
  { x: 1120, y: 374 },
  { x: 780, y: 518 },
  { x: 752, y: 521 },
]
const STAIRS_START = 4
const STAIRS_END = 10

const cumulative = ROUTE.reduce<number[]>((acc, p, i) => {
  const prev = ROUTE[i - 1]
  acc.push(
    prev ? (acc[i - 1] ?? 0) + Math.hypot(p.x - prev.x, p.y - prev.y) : 0,
  )
  return acc
}, [])
const routeLength = cumulative[cumulative.length - 1] ?? 1
const shareAt = (index: number) => (cumulative[index] ?? 0) / routeLength

const mix = (a: number, b: number, k: number) => a + (b - a) * k

export function pointOnRoute(share: number): Point {
  const target = Math.min(1, Math.max(0, share)) * routeLength
  for (let i = 1; i < ROUTE.length; i++) {
    const a = ROUTE[i - 1]!
    const b = ROUTE[i]!
    const start = cumulative[i - 1]!
    const end = cumulative[i]!
    if (target <= end) {
      const k = end === start ? 0 : (target - start) / (end - start)
      return { x: mix(a.x, b.x, k), y: mix(a.y, b.y, k) }
    }
  }
  return ROUTE[ROUTE.length - 1]!
}

/** Linear interpolation through [time, value] keyframes. */
function track(t: number, keys: [number, number][]): number {
  const first = keys[0]!
  if (t <= first[0]) return first[1]
  for (let i = 1; i < keys.length; i++) {
    const [t0, v0] = keys[i - 1]!
    const [t1, v1] = keys[i]!
    if (t <= t1) return mix(v0, v1, (t - t0) / (t1 - t0))
  }
  return keys[keys.length - 1]![1]
}

export function phaseAt(t: number): number {
  let phase = 0
  PHASE_STARTS.forEach((start, i) => {
    if (t >= start) phase = i
  })
  return phase
}

export function snapshot(t: number) {
  const phase = phaseAt(t)
  const wobble = Math.round(Math.sin(t * 1.7) * 1.4)
  const heart =
    Math.round(
      track(t, [
        [0, 78],
        [7, 78],
        [11, 112],
        [14, 131],
        [22, 127],
        [31, 118],
        [40, 97],
      ]),
    ) + wobble
  const oxygen = Math.round(
    track(t, [
      [0, 97],
      [7, 97],
      [11, 91],
      [15, 86],
      [30, 87],
      [33, 89],
      [40, 95],
    ]),
  )
  const route = track(t, [
    [21, 0],
    [31, 1],
  ])
  const aliMove = track(t, [
    [16, 0],
    [20, 1],
  ])

  const heartLevel = heart > 120 ? 2 : heart > 100 ? 1 : 0
  const oxygenLevel = oxygen < 90 ? 2 : oxygen < 95 ? 1 : 0
  const airLevel = t < 7.5 ? 0 : phase < 2 || phase === 5 ? 1 : 2
  const motionLevel = phase === 0 ? 0 : phase === 1 ? 1 : 2

  const hossein: PersonState =
    phase === 0
      ? 'ok'
      : phase === 1
        ? 'watch'
        : phase === 5
          ? 'rescued'
          : 'danger'
  const ali: PersonState = phase < 3 ? 'ok' : aliMove < 1 ? 'moving' : 'safe'

  return {
    t,
    phase,
    tone: (phase === 0 || phase === 5
      ? 'calm'
      : phase === 1
        ? 'watch'
        : 'danger') as Tone,
    online: t < 3.5,
    /** Story time since detection; it runs faster than the clock during the climb. */
    elapsed: track(t, [
      [11, 0],
      [16, 5],
      [19, 12],
      [21, 16],
      [31, 160],
    ]),
    heart,
    oxygen,
    levels: {
      heart: heartLevel,
      oxygen: oxygenLevel,
      air: airLevel,
      motion: motionLevel,
    },
    route,
    team: pointOnRoute(route),
    leg:
      route < shareAt(STAIRS_START) ? 0 : route < shareAt(STAIRS_END) ? 1 : 2,
    accepted: t >= 19.2,
    states: [hossein, ali, 'ok', 'ok', 'ok', 'ok'] as PersonState[],
    ali: {
      x: mix(ALI_FROM.x, ALI_TO.x, aliMove),
      y: mix(ALI_FROM.y, ALI_TO.y, aliMove),
    },
  }
}

export type Snapshot = ReturnType<typeof snapshot>
