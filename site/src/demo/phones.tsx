import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Check,
  ShieldCheck,
  TriangleAlert,
  Vibrate,
  Volume2,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useI18n } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { HAZARDS } from './fixtures'
import { evacuationShare, peopleNearby, rescueState } from './model'
import { useSim } from './sim'
import { SiteMap } from './site-map'
import { MotionLine, VitalGrid } from './vitals'

function Phone({ label, children }: { label: string; children: ReactNode }) {
  const { clock } = useI18n()
  const { state } = useSim()
  return (
    <section
      aria-label={label}
      className="mx-auto w-full max-w-[23rem] rounded-[2.5rem] border-[10px] border-[#1b1c1e] bg-card dark:border-[#3a3d41]"
    >
      <div className="flex h-[41rem] flex-col overflow-hidden rounded-[1.9rem]">
        <p className="flex items-center justify-between px-6 pt-3 pb-2 text-sm font-medium">
          <span>{label}</span>
          <bdi dir="ltr" className="tabular-nums">
            {clock(state.t).slice(0, 5)}
          </bdi>
        </p>
        <div className="flex min-h-0 flex-1 flex-col">{children}</div>
      </div>
    </section>
  )
}

/** Scrolling content with the one main action always in reach. */
function Screen({
  children,
  action,
}: {
  children: ReactNode
  action?: ReactNode
}) {
  return (
    <>
      <div
        className="focus-ring min-h-0 flex-1 space-y-4 overflow-y-auto px-4 pt-2 pb-5"
        tabIndex={0}
      >
        {children}
      </div>
      {action && <div className="border-t p-4">{action}</div>}
    </>
  )
}

function Quiet({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-1 flex-col justify-center gap-2 px-8 pb-16">
      <ShieldCheck
        className="mb-2 size-10 text-muted-foreground"
        strokeWidth={1.5}
        aria-hidden="true"
      />
      <h2 className="text-2xl font-bold">{title}</h2>
      <div className="text-muted-foreground">{children}</div>
    </div>
  )
}

function HazardHead() {
  const { t, pick } = useI18n()
  const { state, site, victim } = useSim()
  const zone = site.zones.find((z) => z.id === victim?.zone)
  if (!victim || !state.incident || !zone) return null
  return (
    <div className="rounded-xl bg-amber p-4 text-on-amber">
      <p className="flex items-center gap-2 font-semibold">
        <TriangleAlert className="size-5" aria-hidden="true" />
        {t(`hazard.${state.incident.hazard}`)}
      </p>
      <p className="mt-2 text-2xl leading-snug font-bold">
        {pick(victim.name)}
      </p>
      <p className="font-medium">
        {pick(zone.name)} · {pick(site.name)}
      </p>
    </div>
  )
}

export function RescueApp() {
  const { t } = useI18n()
  const { phase } = useSim()
  return (
    <Phone label={t('role.rescue')}>
      {phase === 'calm' && (
        <Quiet title={t('rescue.ready')}>{t('rescue.readyBody')}</Quiet>
      )}
      {phase === 'alert' && (
        <Quiet title={t('rescue.ready')}>{t('rescue.waiting')}</Quiet>
      )}
      {phase === 'closed' && (
        <Quiet title={t('rescue.done')}>{t('rescue.doneBody')}</Quiet>
      )}
      {phase === 'dispatched' && <Mission />}
      {phase === 'enroute' && <OnTheWay />}
      {phase === 'onsite' && <OnSite />}
    </Phone>
  )
}

function Mission() {
  const { t } = useI18n()
  const { state, dispatch, victim } = useSim()
  if (!state.incident || !victim) return null
  return (
    <Screen
      action={
        <Button
          className="h-14 w-full text-lg"
          onClick={() => dispatch({ type: 'accept' })}
        >
          {t('act.accept')}
        </Button>
      }
    >
      <h2 className="text-lg font-semibold">{t('rescue.mission')}</h2>
      <HazardHead />
      <MotionLine worker={victim} incident={state.incident} at={state.t} />
      <div>
        <h3 className="text-sm font-semibold">{t('rescue.bring')}</h3>
        <ul className="mt-1 divide-y">
          {HAZARDS[state.incident.hazard].gear.map((key) => (
            <li key={key} className="py-2.5 text-lg">
              {t(key)}
            </li>
          ))}
        </ul>
      </div>
    </Screen>
  )
}

function OnTheWay() {
  const { t, pick } = useI18n()
  const { state, dispatch, victim } = useSim()
  if (!state.incident || !victim) return null
  const { metersLeft } = rescueState(state)
  return (
    <Screen
      action={
        <Button
          className="h-14 w-full text-lg"
          onClick={() => dispatch({ type: 'arrive' })}
        >
          {t('act.arrive')}
        </Button>
      }
    >
      <SiteMap compact className="-mx-4 w-[calc(100%+2rem)] max-w-none" />
      <p className="text-3xl font-bold">
        {metersLeft > 0
          ? t('rescue.left', { n: metersLeft })
          : t('rescue.here')}
      </p>
      <div>
        <h2 className="font-semibold">{pick(victim.name)}</h2>
        <MotionLine worker={victim} incident={state.incident} at={state.t} />
      </div>
      <VitalGrid worker={victim} incident={state.incident} at={state.t} />
    </Screen>
  )
}

function OnSite() {
  const { t, pick } = useI18n()
  const { state, dispatch, victim } = useSim()
  const [done, setDone] = useState<string[]>([])
  if (!state.incident || !victim) return null
  return (
    <Screen
      action={
        <Button
          className="h-14 w-full text-lg"
          onClick={() => dispatch({ type: 'close' })}
        >
          {t('act.close')}
        </Button>
      }
    >
      <h2 className="text-2xl font-bold">{pick(victim.name)}</h2>
      <div>
        <h3 className="text-sm font-semibold">{t('rescue.steps')}</h3>
        <ul className="mt-2 space-y-2">
          {HAZARDS[state.incident.hazard].steps.map((key) => {
            const checked = done.includes(key)
            return (
              <li key={key}>
                <button
                  type="button"
                  role="checkbox"
                  aria-checked={checked}
                  onClick={() =>
                    setDone(
                      checked ? done.filter((k) => k !== key) : [...done, key],
                    )
                  }
                  className="focus-ring flex min-h-14 w-full items-center gap-3 rounded-lg border border-input px-3 py-2 text-start font-medium"
                >
                  <span
                    className={cn(
                      'grid size-6 shrink-0 place-items-center rounded border-2 border-foreground',
                      checked && 'bg-foreground text-background',
                    )}
                  >
                    {checked && <Check className="size-4" aria-hidden="true" />}
                  </span>
                  {t(key)}
                </button>
              </li>
            )
          })}
        </ul>
      </div>
      <VitalGrid worker={victim} incident={state.incident} at={state.t} />
    </Screen>
  )
}

export function OfficerApp() {
  const { t, pick, num } = useI18n()
  const { state, dispatch, site, phase } = useSim()
  const near = peopleNearby(site, state.incident)
  const { evacuatedAt } = state

  if (phase === 'calm' || phase === 'closed') {
    const lowest = site.workers.reduce((a, b) =>
      b.battery < a.battery ? b : a,
    )
    return (
      <Phone label={t('role.officer')}>
        <Quiet title={t('officer.calm')}>
          <p>{t('officer.calmBody', { n: site.workers.length })}</p>
          <p className="mt-6 border-t pt-4 text-sm">
            {t('officer.battery')}
            <span className="block text-base font-medium text-foreground">
              {pick(lowest.name)} · {num(lowest.battery)}
              {t('u.spo2')}
            </span>
          </p>
        </Quiet>
      </Phone>
    )
  }

  const arrived = near.map(
    (_, i) =>
      evacuatedAt !== null && evacuationShare(i, state.t, evacuatedAt) >= 1,
  )
  return (
    <Phone label={t('role.officer')}>
      <Screen
        action={
          evacuatedAt === null &&
          near.length > 0 && (
            <Button
              className="h-14 w-full text-lg"
              onClick={() => dispatch({ type: 'evacuate' })}
            >
              {t('act.evacuate')}
            </Button>
          )
        }
      >
        <HazardHead />
        <h2 className="text-lg font-semibold" aria-live="polite">
          {evacuatedAt === null
            ? t('officer.near', { n: near.length })
            : t('officer.safe', {
                n: arrived.filter(Boolean).length,
                total: near.length,
              })}
        </h2>
        <ul className="divide-y">
          {near.map((worker, i) => (
            <li key={worker.id} className="flex items-center gap-2 py-3">
              <span className="font-medium">{pick(worker.name)}</span>
              {evacuatedAt !== null && (
                <span
                  className={cn(
                    'ms-auto flex items-center gap-1.5 text-sm',
                    arrived[i] ? 'font-semibold' : 'text-muted-foreground',
                  )}
                >
                  {arrived[i] && (
                    <Check className="size-4" aria-hidden="true" />
                  )}
                  {t(arrived[i] ? 'officer.reached' : 'officer.walking')}
                </span>
              )}
            </li>
          ))}
        </ul>
      </Screen>
    </Phone>
  )
}

const HOLD_MS = 1200

/** The worker has no phone: this is the module clipped to the helmet. */
export function WorkerHelmet() {
  const { t, pick } = useI18n()
  const { dispatch, site, victim, phase } = useSim()
  const sosWorker = site.workers.find(
    (w) =>
      w.id === site.hazards.find((item) => item.hazard === 'sos')?.workerId,
  )
  const wearer = victim ?? sosWorker
  const idle = phase === 'calm' || phase === 'closed'
  const mode = idle ? 'ok' : phase === 'alert' ? 'alert' : 'coming'

  return (
    <section
      aria-label={t('role.worker')}
      className="mx-auto flex min-h-[42rem] w-full max-w-[23rem] flex-col rounded-xl border bg-card p-6"
    >
      <h2 className="text-sm font-medium">
        {t('role.worker')}
        {wearer && (
          <span className="text-muted-foreground"> · {pick(wearer.name)}</span>
        )}
      </h2>
      <HelmetArt mode={mode} />
      <div role="status">
        <p className="text-2xl font-bold">{t(`helmet.${mode}`)}</p>
        <p className="mt-1 text-muted-foreground">{t(`helmet.${mode}Body`)}</p>
      </div>
      <div
        className={cn(
          'mt-4 flex gap-3 transition-opacity',
          mode === 'ok' && 'opacity-30',
        )}
        aria-hidden="true"
      >
        <Volume2 className="size-7" strokeWidth={1.7} />
        <Vibrate className="size-7" strokeWidth={1.7} />
      </div>
      <div className="mt-auto grid justify-items-center gap-3 pt-8">
        <SosButton
          disabled={!idle || !sosWorker}
          onHeld={() => dispatch({ type: 'start', hazard: 'sos' })}
        />
        <p className="text-sm text-muted-foreground" id="sos-hint">
          {t('helmet.hold')}
        </p>
      </div>
    </section>
  )
}

function SosButton({
  disabled,
  onHeld,
}: {
  disabled: boolean
  onHeld: () => void
}) {
  const [held, setHeld] = useState(false)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)

  useEffect(() => () => clearTimeout(timer.current), [])

  const press = () => {
    if (held || disabled) return
    setHeld(true)
    timer.current = setTimeout(() => {
      setHeld(false)
      onHeld()
    }, HOLD_MS)
  }
  const release = () => {
    clearTimeout(timer.current)
    setHeld(false)
  }

  return (
    <button
      type="button"
      disabled={disabled}
      aria-describedby="sos-hint"
      onPointerDown={press}
      onPointerUp={release}
      onPointerLeave={release}
      onPointerCancel={release}
      onContextMenu={(event) => event.preventDefault()}
      onKeyDown={(event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return
        event.preventDefault()
        if (!event.repeat) press()
      }}
      onKeyUp={release}
      onBlur={release}
      className="focus-ring relative grid size-32 touch-none place-items-center rounded-full bg-foreground text-2xl font-bold text-background transition-transform select-none active:scale-95 disabled:opacity-35"
    >
      SOS
      <svg
        viewBox="0 0 100 100"
        className="absolute -inset-2.5 -rotate-90"
        aria-hidden="true"
      >
        <circle
          cx="50"
          cy="50"
          r="47"
          pathLength="100"
          fill="none"
          stroke="var(--amber)"
          strokeWidth="5"
          className="hold-ring"
          data-held={held}
        />
      </svg>
    </button>
  )
}

function HelmetArt({ mode }: { mode: 'ok' | 'alert' | 'coming' }) {
  const { t } = useI18n()
  const lit = mode !== 'ok'
  return (
    <svg
      viewBox="0 0 300 190"
      role="img"
      aria-label={t('helmet.art')}
      className="my-4 w-full"
      fill="none"
      stroke="var(--foreground)"
      strokeWidth="5"
      strokeLinejoin="round"
      strokeLinecap="round"
    >
      <path
        d="M52 142C52 78 96 34 156 34S262 80 262 142Z"
        fill="var(--muted)"
      />
      <path
        d="M112 44C100 66 96 92 96 116M196 42C208 64 214 90 214 116"
        stroke="var(--input)"
      />
      <path
        d="M20 142H270C276 142 276 158 270 158H44C30 158 20 152 20 142Z"
        fill="var(--card)"
      />
      <rect
        x="120"
        y="76"
        width="72"
        height="44"
        rx="12"
        fill="var(--foreground)"
      />
      <g className={mode === 'alert' ? 'led-pulse' : undefined}>
        {lit && (
          <circle
            cx="140"
            cy="98"
            r="21"
            fill="var(--amber)"
            opacity="0.35"
            stroke="none"
          />
        )}
        <circle
          cx="140"
          cy="98"
          r="8"
          fill={lit ? 'var(--amber)' : 'var(--background)'}
          stroke="none"
        />
      </g>
      <circle
        cx="172"
        cy="98"
        r="9"
        stroke="var(--background)"
        strokeWidth="3"
      />
    </svg>
  )
}
