import { useState } from 'react'
import { Download } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useI18n } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import {
  HAZARDS,
  LIMITS,
  REPORT,
  RESPONSE_TARGET,
  type VitalKey,
} from './fixtures'
import { eventText, readVital, type Incident } from './model'
import { useSim } from './sim'
import { MotionLine, VitalGrid } from './vitals'

export function Report() {
  const { t, num, duration } = useI18n()
  const { site } = useSim()
  const data = REPORT[site.id]

  return (
    <div className="divide-y">
      <section className="px-4 py-6 @3xl:px-6">
        <p className="text-sm text-muted-foreground">{t('report.last30')}</p>
        <div className="mt-3 flex flex-wrap items-end gap-x-12 gap-y-6">
          <p>
            <bdi dir="ltr" className="block text-6xl font-semibold">
              {duration(data.response)}
            </bdi>
            <span className="mt-1 block text-sm">{t('report.response')}</span>
          </p>
          <Figure value={num(data.incidents)} label={t('report.incidents')} />
          <Figure value={num(data.near)} label={t('report.near')} />
          <Figure
            value={`${num(data.falseShare, 1)}${t('u.spo2')}`}
            label={t('report.false')}
          />
        </div>
      </section>
      <Weekly />
      <Replay />
      <EventLog />
    </div>
  )
}

function Figure({ value, label }: { value: string; label: string }) {
  return (
    <p>
      <bdi className="block text-3xl font-semibold">{value}</bdi>
      <span className="mt-1 block text-sm text-muted-foreground">{label}</span>
    </p>
  )
}

function Weekly() {
  const { t, duration } = useI18n()
  const { site } = useSim()
  const [asTable, setAsTable] = useState(false)
  const [active, setActive] = useState<number | null>(null)
  const values = REPORT[site.id].weekly
  const target = RESPONSE_TARGET[site.id]
  const top = Math.ceil(Math.max(...values, target) / 60) * 60
  const xOf = (i: number) => ((i + 0.5) / values.length) * 100
  const yOf = (value: number) => 100 - (value / top) * 100
  const shown = active ?? values.length - 1

  return (
    <section className="px-4 py-6 @3xl:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">{t('report.weekly')}</h2>
        <Button
          variant="outline"
          className="h-11"
          onClick={() => setAsTable(!asTable)}
        >
          {t(asTable ? 'report.asChart' : 'report.asTable')}
        </Button>
      </div>

      {asTable ? (
        <table className="mt-4 w-full max-w-md text-sm">
          <tbody className="divide-y">
            {values.map((value, i) => (
              <tr key={i}>
                <th scope="row" className="py-2 text-start font-normal">
                  {t('report.week', { n: i + 1 })}
                </th>
                <td className="py-2 text-end font-medium tabular-nums">
                  <bdi dir="ltr">{duration(value)}</bdi>
                </td>
              </tr>
            ))}
            <tr className="text-muted-foreground">
              <th scope="row" className="py-2 text-start font-normal">
                {t('report.target')}
              </th>
              <td className="py-2 text-end tabular-nums">
                <bdi dir="ltr">{duration(target)}</bdi>
              </td>
            </tr>
          </tbody>
        </table>
      ) : (
        <div
          dir="ltr"
          className="mt-8 grid grid-cols-[3rem_1fr] text-xs text-muted-foreground"
          onPointerLeave={() => setActive(null)}
        >
          <div className="relative h-44">
            {[0, 0.5, 1].map((share) => (
              <span
                key={share}
                className="absolute -translate-y-1/2 tabular-nums"
                style={{ top: `${100 - share * 100}%` }}
              >
                {duration(top * share)}
              </span>
            ))}
          </div>
          <div className="relative h-44">
            <svg
              viewBox="0 0 100 100"
              preserveAspectRatio="none"
              className="absolute inset-0 size-full overflow-visible"
              aria-hidden="true"
            >
              {[0, 50, 100].map((y) => (
                <path
                  key={y}
                  d={`M0 ${y}H100`}
                  stroke="var(--border)"
                  vectorEffect="non-scaling-stroke"
                />
              ))}
              <path
                d={`M0 ${yOf(target)}H100`}
                stroke="var(--muted-foreground)"
                strokeWidth="1.5"
                strokeDasharray="6 4"
                vectorEffect="non-scaling-stroke"
              />
              <polyline
                points={values.map((v, i) => `${xOf(i)},${yOf(v)}`).join(' ')}
                fill="none"
                stroke="var(--foreground)"
                strokeWidth="2"
                strokeLinejoin="round"
                strokeLinecap="round"
                vectorEffect="non-scaling-stroke"
              />
            </svg>
            <span
              className="absolute start-1 translate-y-1"
              style={{ top: `${yOf(target)}%` }}
            >
              <bdi>{t('report.target')}</bdi> <bdi>{duration(target)}</bdi>
            </span>
            <span
              className="absolute size-3.5 -translate-1/2 rounded-full border-2 border-foreground bg-amber"
              style={{ left: `${xOf(shown)}%`, top: `${yOf(values[shown])}%` }}
            />
            <span
              className="absolute -translate-x-1/2 -translate-y-9 rounded bg-foreground px-2 py-0.5 text-sm font-medium text-background tabular-nums"
              style={{ left: `${xOf(shown)}%`, top: `${yOf(values[shown])}%` }}
            >
              {duration(values[shown])}
            </span>
            <div className="absolute inset-0 flex">
              {values.map((value, i) => (
                <button
                  key={i}
                  type="button"
                  className="focus-ring h-full flex-1 rounded"
                  aria-label={`${t('report.week', { n: i + 1 })}: ${duration(value)}`}
                  onPointerEnter={() => setActive(i)}
                  onFocus={() => setActive(i)}
                  onBlur={() => setActive(null)}
                  onClick={() => setActive(i)}
                />
              ))}
            </div>
          </div>
          <span />
          <div className="mt-2 flex">
            {values.map((_, i) => (
              <span
                key={i}
                className={cn(
                  'flex-1 text-center',
                  i === shown && 'font-semibold text-foreground',
                )}
              >
                <WeekLabel n={i + 1} />
              </span>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}

function WeekLabel({ n }: { n: number }) {
  const { t, num } = useI18n()
  return (
    <>
      <bdi className="@max-2xl:hidden">{t('report.week', { n })}</bdi>
      <span className="@2xl:hidden">{num(n)}</span>
    </>
  )
}

const BEFORE = 20
const AFTER = 60
const MOMENTS = Array.from({ length: BEFORE + AFTER + 1 }, (_, i) => i - BEFORE)

const SCALE: Record<VitalKey, readonly [low: number, high: number]> = {
  hr: [50, 170],
  spo2: [75, 100],
  temp: [36, 39],
  gas: [0, 50],
  field: [0, 18],
}

function Replay() {
  const { t, pick, clock } = useI18n()
  const { state, site } = useSim()
  const incidents = state.history[site.id]
  const [chosen, setChosen] = useState<number | null>(null)
  const [moment, setMoment] = useState(0)

  const incident =
    incidents.find((item) => item.alertAt === chosen) ?? incidents[0]
  const worker = site.workers.find((w) => w.id === incident.workerId)
  if (!worker) return null

  const label = (item: Incident) => {
    const person = site.workers.find((w) => w.id === item.workerId)
    return `${t(`hazard.${item.hazard}`)} · ${person ? pick(person.name) : ''} · ${clock(item.alertAt)}`
  }

  return (
    <section className="px-4 py-6 @3xl:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">{t('report.replay')}</h2>
          <p className="text-sm text-muted-foreground">
            {t('report.replayHint')}
          </p>
        </div>
        <select
          aria-label={t('report.replayPick')}
          value={incident.alertAt}
          onChange={(event) => setChosen(Number(event.target.value))}
          className="focus-ring h-11 max-w-full rounded-md border border-input bg-card px-3 text-sm font-medium text-foreground"
        >
          {incidents.map((item) => (
            <option key={item.alertAt} value={item.alertAt}>
              {label(item)}
            </option>
          ))}
        </select>
      </div>

      <div className="mt-5 grid gap-6 @3xl:grid-cols-[1fr_19rem]">
        <div className="min-w-0">
          <ReplayChart
            incident={incident}
            moment={moment}
            read={(key, offset) =>
              readVital(key, worker, incident.alertAt + offset, incident)
            }
          />
          <input
            type="range"
            dir="ltr"
            min={-BEFORE}
            max={AFTER}
            value={moment}
            onChange={(event) => setMoment(Number(event.target.value))}
            aria-label={t('report.replayAt')}
            aria-valuetext={t(moment < 0 ? 'report.before' : 'report.after', {
              n: Math.abs(moment),
            })}
            className="mt-3 h-11 w-full cursor-pointer accent-foreground"
          />
          <p className="flex flex-wrap items-baseline justify-between gap-2">
            <span className="font-medium">
              {t(moment < 0 ? 'report.before' : 'report.after', {
                n: Math.abs(moment),
              })}
            </span>
            <MotionLine
              worker={worker}
              incident={incident}
              at={incident.alertAt + moment}
            />
          </p>
        </div>
        <VitalGrid
          worker={worker}
          incident={moment < -6 ? null : incident}
          at={incident.alertAt + moment}
          trace={false}
        />
      </div>
    </section>
  )
}

function ReplayChart({
  incident,
  moment,
  read,
}: {
  incident: Incident
  moment: number
  read: (key: VitalKey, offset: number) => number
}) {
  const { t, num } = useI18n()
  const key = HAZARDS[incident.hazard].signals[0]
  const [low, high] = SCALE[key]
  const xOf = (offset: number) => ((offset + BEFORE) / (BEFORE + AFTER)) * 100
  const yOf = (value: number) => 100 - ((value - low) / (high - low)) * 100
  const limit = LIMITS[key]

  return (
    <figure>
      <figcaption className="text-sm font-medium">
        {t(`v.${key}`)} ({t(`u.${key}`)})
      </figcaption>
      <div dir="ltr" className="relative mt-2 h-40 bg-map" aria-hidden="true">
        <div
          className="absolute inset-y-0 end-0 bg-amber-soft"
          style={{ left: `${xOf(0)}%` }}
        />
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          className="absolute inset-0 size-full overflow-visible"
        >
          <path
            d={`M0 ${yOf(limit)}H100`}
            stroke="var(--muted-foreground)"
            strokeWidth="1.5"
            strokeDasharray="6 4"
            vectorEffect="non-scaling-stroke"
          />
          <polyline
            points={MOMENTS.map((m) => `${xOf(m)},${yOf(read(key, m))}`).join(
              ' ',
            )}
            fill="none"
            stroke="var(--foreground)"
            strokeWidth="2"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
          />
          <path
            d={`M${xOf(moment)} 0V100`}
            stroke="var(--foreground)"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        <span
          className="absolute left-2 -translate-y-5 text-xs text-muted-foreground"
          style={{ top: `${yOf(limit)}%` }}
        >
          <bdi>{t('v.limit')}</bdi> <bdi>{num(limit, limit % 1 ? 1 : 0)}</bdi>
        </span>
        <span
          className="absolute bottom-1 ps-1.5 text-xs font-medium"
          style={{ left: `${xOf(0)}%` }}
        >
          <bdi>{t('phase.alert')}</bdi>
        </span>
        <span
          className="absolute size-3.5 -translate-1/2 rounded-full border-2 border-foreground bg-amber"
          style={{
            left: `${xOf(moment)}%`,
            top: `${yOf(read(key, moment))}%`,
          }}
        />
      </div>
    </figure>
  )
}

function EventLog() {
  const i18n = useI18n()
  const { t, clock, pick } = i18n
  const { state, site } = useSim()
  const entries = state.log[site.id]

  const download = () => {
    const quote = (text: string) => `"${text.replaceAll('"', '""')}"`
    const rows = [
      [t('site.label'), t('report.time'), t('report.event')],
      ...entries.map((entry) => [
        pick(site.name),
        clock(entry.at),
        eventText(entry, site, i18n),
      ]),
    ]
    // The leading mark tells Excel the file is UTF-8.
    const csv =
      '\uFEFF' + rows.map((row) => row.map(quote).join(',')).join('\r\n')
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `salamatbaan-${site.id}.csv`
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <section className="px-4 py-6 @3xl:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">{t('report.log')}</h2>
        <Button variant="outline" className="h-11" onClick={download}>
          <Download aria-hidden="true" />
          {t('report.download')}
        </Button>
      </div>
      <ol className="mt-3 divide-y text-sm">
        {[...entries].reverse().map((entry, i) => (
          <li key={entries.length - i} className="flex gap-4 py-2.5">
            <bdi
              dir="ltr"
              className="shrink-0 text-muted-foreground tabular-nums"
            >
              {clock(entry.at)}
            </bdi>
            <span className={cn(entry.key === 'log.alert' && 'font-semibold')}>
              {eventText(entry, site, i18n)}
            </span>
          </li>
        ))}
      </ol>
    </section>
  )
}
