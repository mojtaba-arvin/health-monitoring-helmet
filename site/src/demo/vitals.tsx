import { useI18n } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import {
  DECIMALS,
  HAZARDS,
  LIMITS,
  type VitalKey,
  type Worker,
} from './fixtures'
import { isPastLimit, readVital, stillFor, type Incident } from './model'
import { useSim } from './sim'

const HISTORY_SECONDS = 40

/** Smallest range a trace is drawn over, so calm readings look calm. */
const MIN_SPAN: Record<VitalKey, number> = {
  hr: 50,
  spo2: 12,
  temp: 1.6,
  gas: 10,
  field: 8,
}

function Trace({ values, minSpan }: { values: number[]; minSpan: number }) {
  const low = Math.min(...values)
  const high = Math.max(...values)
  const span = Math.max(high - low, minSpan)
  const floor = (high + low) / 2 - span / 2
  return (
    <svg
      viewBox="0 0 100 30"
      preserveAspectRatio="none"
      className="h-7 w-full"
      aria-hidden="true"
    >
      <polyline
        points={values
          .map(
            (value, i) =>
              `${((i / (values.length - 1)) * 100).toFixed(2)},${(28 - ((value - floor) / span) * 26).toFixed(2)}`,
          )
          .join(' ')}
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  )
}

export function VitalGrid({
  worker,
  incident,
  at,
  trace = true,
}: {
  worker: Worker
  incident: Incident | null
  at: number
  trace?: boolean
}) {
  const { t, num } = useI18n()
  const { site } = useSim()
  const signals =
    incident?.workerId === worker.id ? HAZARDS[incident.hazard].signals : []

  return (
    <dl className="grid grid-cols-2 gap-2">
      {site.vitals.map((key) => {
        const value = readVital(key, worker, at, incident)
        const over = isPastLimit(key, value)
        const flagged = over || signals.includes(key)
        return (
          <div
            key={key}
            className={cn(
              'rounded-lg p-3 transition-colors',
              flagged ? 'bg-amber text-on-amber' : 'bg-muted',
            )}
          >
            <dt className="text-xs leading-5">{t(`v.${key}`)}</dt>
            <dd>
              <span className="text-2xl font-semibold">
                {num(value, DECIMALS[key])}
              </span>{' '}
              <span className="text-xs">{t(`u.${key}`)}</span>
              <span
                className={cn(
                  'block text-xs leading-5',
                  flagged ? 'font-semibold' : 'text-muted-foreground',
                )}
              >
                {over
                  ? t('v.over')
                  : flagged
                    ? t('v.changing')
                    : `${t('v.limit')} ${num(LIMITS[key], LIMITS[key] % 1 ? 1 : 0)}`}
              </span>
              {trace && (
                <Trace
                  minSpan={MIN_SPAN[key]}
                  values={Array.from({ length: HISTORY_SECONDS + 1 }, (_, i) =>
                    readVital(key, worker, at - HISTORY_SECONDS + i, incident),
                  )}
                />
              )}
            </dd>
          </div>
        )
      })}
    </dl>
  )
}

export function MotionLine({
  worker,
  incident,
  at,
}: {
  worker: Worker
  incident: Incident | null
  at: number
}) {
  const { t } = useI18n()
  const still = stillFor(worker, at, incident)
  return (
    <p
      className={cn(
        'text-sm',
        still === null ? 'text-muted-foreground' : 'font-semibold',
      )}
    >
      {still === null ? t('v.moving') : t('v.still', { n: still })}
    </p>
  )
}
