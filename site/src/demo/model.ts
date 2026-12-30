import type { I18n } from '@/lib/i18n'
import type { MessageKey } from '@/lib/messages'
import {
  EARLIER,
  HAZARDS,
  LIMITS,
  SITES,
  START_TIME,
  type Hazard,
  type Point,
  type Site,
  type SiteId,
  type VitalKey,
  type Worker,
} from './fixtures'

/*
 * The simulated site. Readings and positions are pure functions of time, so
 * server and browser agree and any past moment can be replayed exactly.
 */

export type Incident = {
  hazard: Hazard
  workerId: string
  alertAt: number
  dispatchedAt?: number
  acceptedAt?: number
  arrivedAt?: number
  closedAt?: number
}

export type Phase =
  'calm' | 'alert' | 'dispatched' | 'enroute' | 'onsite' | 'closed'

export type LogEntry = {
  at: number
  key: MessageKey
  hazard?: Hazard
  workerId?: string
}

export type SimState = {
  siteId: SiteId
  t: number
  incident: Incident | null
  evacuatedAt: number | null
  online: boolean
  queued: number
  selected: string | null
  log: Record<SiteId, LogEntry[]>
  history: Record<SiteId, Incident[]>
}

export type SimAction =
  | { type: 'tick' }
  | { type: 'site'; siteId: SiteId }
  | { type: 'start'; hazard: Hazard }
  | { type: 'dispatch' }
  | { type: 'false' }
  | { type: 'accept' }
  | { type: 'arrive' }
  | { type: 'close' }
  | { type: 'reset' }
  | { type: 'evacuate' }
  | { type: 'online'; online: boolean }
  | { type: 'select'; workerId: string | null }

/** Seconds the rescue team needs to reach the worker in the demo. */
const TRAVEL_SECONDS = 20
/** Readings start to move a little before the alert fires. */
const ONSET_LEAD = 6

export function phaseOf(incident: Incident | null): Phase {
  if (!incident) return 'calm'
  if (incident.closedAt !== undefined) return 'closed'
  if (incident.arrivedAt !== undefined) return 'onsite'
  if (incident.acceptedAt !== undefined) return 'enroute'
  if (incident.dispatchedAt !== undefined) return 'dispatched'
  return 'alert'
}

function earlier(siteId: SiteId): Incident {
  const past = EARLIER[siteId]
  return {
    ...past,
    dispatchedAt: past.alertAt + 11,
    acceptedAt: past.alertAt + 24,
    arrivedAt: past.alertAt + 131,
    closedAt: past.alertAt + 418,
  }
}

function openingLog(siteId: SiteId): LogEntry[] {
  const past = earlier(siteId)
  const { hazard, workerId } = past
  return [
    { at: 21600, key: 'log.shift' },
    { at: 22327, key: 'log.check' },
    { at: past.alertAt, key: 'log.alert', hazard, workerId },
    { at: past.dispatchedAt!, key: 'log.dispatched' },
    { at: past.acceptedAt!, key: 'log.enroute' },
    { at: past.arrivedAt!, key: 'log.onsite', workerId },
    { at: past.closedAt!, key: 'log.closed', workerId },
  ]
}

export function createState(init: {
  siteId?: SiteId
  hazard?: Hazard
  online?: boolean
}): SimState {
  const base: SimState = {
    siteId: init.siteId ?? 'refinery',
    t: START_TIME,
    incident: null,
    evacuatedAt: null,
    online: true,
    queued: 0,
    selected: null,
    log: {
      refinery: openingLog('refinery'),
      mine: openingLog('mine'),
      substation: openingLog('substation'),
    },
    history: {
      refinery: [earlier('refinery')],
      mine: [earlier('mine')],
      substation: [earlier('substation')],
    },
  }
  const offline =
    init.online === false
      ? reduce(base, { type: 'online', online: false })
      : base
  return init.hazard
    ? reduce(offline, { type: 'start', hazard: init.hazard })
    : offline
}

function record(state: SimState, entry: Omit<LogEntry, 'at'>): SimState {
  const { siteId } = state
  return {
    ...state,
    queued: state.online ? 0 : state.queued + 1,
    log: {
      ...state.log,
      [siteId]: [...state.log[siteId], { ...entry, at: state.t }],
    },
  }
}

/** Leaves the incident behind. An unfinished one also leaves the log. */
function clearIncident(state: SimState): SimState {
  const { incident, siteId } = state
  const cleared = {
    ...state,
    incident: null,
    evacuatedAt: null,
    selected: null,
  }
  if (!incident || incident.closedAt !== undefined) return cleared
  return {
    ...cleared,
    log: {
      ...state.log,
      [siteId]: state.log[siteId].filter(
        (entry) =>
          entry.at < incident.alertAt ||
          entry.key === 'log.offline' ||
          entry.key === 'log.synced',
      ),
    },
  }
}

export function reduce(state: SimState, action: SimAction): SimState {
  const { incident, t } = state
  const phase = phaseOf(incident)

  switch (action.type) {
    case 'tick':
      return { ...state, t: t + 1 }
    case 'site':
      return { ...clearIncident(state), siteId: action.siteId }
    case 'select':
      return { ...state, selected: action.workerId }
    case 'reset':
      return clearIncident(state)
    case 'online': {
      if (action.online === state.online) return state
      const next = { ...state, online: action.online }
      return record(next, { key: action.online ? 'log.synced' : 'log.offline' })
    }
    case 'start': {
      const clean = clearIncident(state)
      const match = SITES[clean.siteId].hazards.find(
        (item) => item.hazard === action.hazard,
      )
      if (!match) return state
      return record(
        { ...clean, incident: { ...match, alertAt: t } },
        {
          key: 'log.alert',
          ...match,
        },
      )
    }
    case 'evacuate':
      if (!incident || phase === 'closed' || state.evacuatedAt !== null)
        return state
      return record({ ...state, evacuatedAt: t }, { key: 'log.evacuate' })
    case 'false': {
      if (!incident || phase !== 'alert') return state
      const next = { ...state, incident: null, evacuatedAt: null }
      return record(next, { key: 'log.false', workerId: incident.workerId })
    }
    case 'dispatch':
      if (!incident || phase !== 'alert') return state
      return record(
        {
          ...state,
          selected: null,
          incident: { ...incident, dispatchedAt: t },
        },
        { key: 'log.dispatched' },
      )
    case 'accept':
      if (!incident || phase !== 'dispatched') return state
      return record(
        { ...state, incident: { ...incident, acceptedAt: t } },
        { key: 'log.enroute' },
      )
    case 'arrive':
      if (!incident || phase !== 'enroute') return state
      return record(
        { ...state, incident: { ...incident, arrivedAt: t } },
        { key: 'log.onsite', workerId: incident.workerId },
      )
    case 'close': {
      if (!incident || phase !== 'onsite') return state
      const closed = { ...incident, closedAt: t }
      return record(
        {
          ...state,
          incident: closed,
          history: {
            ...state.history,
            [state.siteId]: [closed, ...state.history[state.siteId]],
          },
        },
        { key: 'log.closed', workerId: incident.workerId },
      )
    }
  }
}

// ---------------------------------------------------------------- readings

const clamp = (value: number, min = 0, max = 1) =>
  Math.min(max, Math.max(min, value))
const mix = (a: number, b: number, k: number) => a + (b - a) * k

/** A stable number per person, so everyone behaves a little differently. */
const seedOf = (worker: Worker) => worker.at[0] * 7 + worker.at[1] * 13

function restingValue(key: VitalKey, worker: Worker, t: number) {
  const seed = seedOf(worker)
  switch (key) {
    case 'hr':
      return 74 + (seed % 17) + 4 * Math.sin(t / 7 + seed)
    case 'spo2':
      return 97 + (seed % 2) + 0.4 * Math.sin(t / 11 + seed)
    case 'temp':
      return 36.6 + (seed % 5) * 0.08 + 0.05 * Math.sin(t / 19 + seed)
    case 'gas':
      return 1 + 0.6 * Math.sin(t / 9 + seed)
    case 'field':
      return 2.6 + (seed % 3) * 0.7 + 0.3 * Math.sin(t / 8 + seed)
  }
}

export function readVital(
  key: VitalKey,
  worker: Worker,
  t: number,
  incident: Incident | null,
) {
  const rest = restingValue(key, worker, t)
  if (incident?.workerId !== worker.id) return rest
  const target = HAZARDS[incident.hazard].target[key]
  if (target === undefined) return rest
  const danger = clamp((t - incident.alertAt + ONSET_LEAD) / 8)
  const recovery =
    incident.arrivedAt === undefined
      ? 0
      : clamp((t - incident.arrivedAt - 2) / 25) * 0.75
  const wobble = (rest - restingValue(key, worker, 0)) * 0.3
  return mix(rest, target + wobble, danger * (1 - recovery))
}

export const isPastLimit = (key: VitalKey, value: number) =>
  key === 'spo2' ? value < LIMITS.spo2 : value > LIMITS[key]

/** Seconds without movement, or null while the person is moving. */
export function stillFor(worker: Worker, t: number, incident: Incident | null) {
  if (incident?.workerId !== worker.id || !HAZARDS[incident.hazard].still)
    return null
  return Math.max(0, t - incident.alertAt + ONSET_LEAD)
}

// --------------------------------------------------------------- positions

export function routeBetween(site: Site, from: Point, to: Point): Point[] {
  return 'y' in site.via
    ? [from, [from[0], site.via.y], [to[0], site.via.y], to]
    : [from, [site.via.x, from[1]], [site.via.x, to[1]], to]
}

function lengthOf(path: Point[]) {
  return path
    .slice(1)
    .reduce(
      (sum, [x, y], i) => sum + Math.hypot(x - path[i][0], y - path[i][1]),
      0,
    )
}

function pointAlong(path: Point[], share: number): Point {
  let left = lengthOf(path) * clamp(share)
  for (let i = 1; i < path.length; i++) {
    const [ax, ay] = path[i - 1]
    const [bx, by] = path[i]
    const step = Math.hypot(bx - ax, by - ay)
    if (left <= step && step > 0)
      return [mix(ax, bx, left / step), mix(ay, by, left / step)]
    left -= step
  }
  return path[path.length - 1]
}

function strolling(site: Site, worker: Worker, t: number): Point {
  const seed = seedOf(worker)
  const tunnel = 'x' in site.via
  return [
    worker.at[0] + (tunnel ? 14 : 7) * Math.sin(t / 9 + seed),
    worker.at[1] + (tunnel ? 1.5 : 6) * Math.cos(t / 11 + seed),
  ]
}

/** Everyone else in the same area as the worker in danger. */
export function peopleNearby(site: Site, incident: Incident | null) {
  const victim = site.workers.find((w) => w.id === incident?.workerId)
  return victim
    ? site.workers.filter((w) => w.zone === victim.zone && w.id !== victim.id)
    : []
}

/** 0 while still in the area, 1 at the muster point. */
export function evacuationShare(index: number, t: number, evacuatedAt: number) {
  return clamp((t - evacuatedAt - 1 - index) / (9 + index * 3))
}

export function workerPosition(worker: Worker, state: SimState): Point {
  const site = SITES[state.siteId]
  const { incident, evacuatedAt, t } = state
  if (incident?.workerId === worker.id)
    return strolling(site, worker, incident.alertAt)
  if (incident && evacuatedAt !== null) {
    const index = peopleNearby(site, incident).indexOf(worker)
    if (index >= 0) {
      const from = strolling(site, worker, evacuatedAt)
      const to: Point = [site.muster[0] + index * 32, site.muster[1]]
      return pointAlong(
        routeBetween(site, from, to),
        evacuationShare(index, t, evacuatedAt),
      )
    }
  }
  return strolling(site, worker, t)
}

export function rescueState(state: SimState) {
  const site = SITES[state.siteId]
  const { incident, t } = state
  const victim = site.workers.find((w) => w.id === incident?.workerId)
  if (!incident || !victim || incident.dispatchedAt === undefined)
    return { at: site.rescueBase, path: null, metersLeft: 0 }
  const path = routeBetween(
    site,
    site.rescueBase,
    workerPosition(victim, state),
  )
  const share =
    incident.arrivedAt !== undefined
      ? 1
      : incident.acceptedAt !== undefined
        ? clamp((t - incident.acceptedAt) / TRAVEL_SECONDS)
        : 0
  // Stop just beside the worker so both markers stay visible.
  const [x, y] = pointAlong(path, share)
  return {
    at: [x + 30 * share, y] as Point,
    path,
    metersLeft: Math.round((lengthOf(path) * (1 - share) * 0.6) / 5) * 5,
  }
}

export function eventText(entry: LogEntry, site: Site, { t, pick }: I18n) {
  const worker = site.workers.find((w) => w.id === entry.workerId)
  return t(entry.key, {
    name: worker ? pick(worker.name) : '',
    hazard: entry.hazard ? t(`hazard.${entry.hazard}`) : '',
  })
}
