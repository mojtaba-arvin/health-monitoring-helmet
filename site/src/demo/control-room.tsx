import {
  ArrowRight,
  Check,
  TriangleAlert,
  WifiOff,
  Wifi,
  X,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useI18n } from '@/lib/i18n'
import type { MessageKey } from '@/lib/messages'
import { cn } from '@/lib/utils'
import { DECIMALS, HAZARDS, SITES, SITE_IDS, type Worker } from './fixtures'
import {
  isPastLimit,
  peopleNearby,
  readVital,
  type Incident,
  type Phase,
} from './model'
import { Report } from './report'
import { useSim } from './sim'
import { MapLegend, SiteMap } from './site-map'
import { MotionLine, VitalGrid } from './vitals'

export type ControlTab = 'live' | 'people' | 'report'

const TABS: ControlTab[] = ['live', 'people', 'report']

export function ControlRoom({
  tab,
  onTab,
}: {
  tab: ControlTab
  onTab: (tab: ControlTab) => void
}) {
  const { t, clock, pick, dir } = useI18n()
  const { state, dispatch } = useSim()

  return (
    <section
      aria-label={t('role.control')}
      className="@container overflow-hidden rounded-xl border bg-card"
    >
      <Tabs
        dir={dir}
        value={tab}
        onValueChange={(value) => onTab(value as ControlTab)}
        className="gap-0"
      >
        <header className="flex flex-wrap items-center gap-x-6 gap-y-3 border-b px-4 py-3 @3xl:px-6">
          <TabsList className="p-1 group-data-[orientation=horizontal]/tabs:h-11">
            {TABS.map((item) => (
              <TabsTrigger key={item} value={item} className="px-4">
                {t(`tab.${item}`)}
              </TabsTrigger>
            ))}
          </TabsList>
          <label className="flex items-center gap-2 text-sm">
            <span className="sr-only">{t('site.label')}</span>
            <select
              value={state.siteId}
              onChange={(event) => {
                const siteId = SITE_IDS.find((id) => id === event.target.value)
                if (siteId) dispatch({ type: 'site', siteId })
              }}
              className="focus-ring h-11 max-w-full rounded-md border border-input bg-card px-3 font-medium text-foreground"
            >
              {SITE_IDS.map((id) => (
                <option key={id} value={id}>
                  {pick(SITES[id].name)}
                </option>
              ))}
            </select>
          </label>
          <bdi dir="ltr" className="ms-auto text-lg font-medium tabular-nums">
            {clock(state.t)}
          </bdi>
        </header>

        <Network />

        <TabsContent value="live">
          <StatusLine />
          <div className="grid @3xl:grid-cols-[minmax(0,1fr)_19rem]">
            <div className="min-w-0 @3xl:border-e">
              <SiteMap interactive />
              <div className="border-t px-4 py-3 @3xl:px-6">
                <MapLegend />
              </div>
            </div>
            <SidePanel />
          </div>
        </TabsContent>
        <TabsContent value="people">
          <People onShow={() => onTab('live')} />
        </TabsContent>
        <TabsContent value="report">
          <Report key={state.siteId} />
        </TabsContent>
      </Tabs>
    </section>
  )
}

function Network() {
  const { t } = useI18n()
  const { state } = useSim()
  return (
    <p
      role="status"
      className={cn(
        'flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-sm @3xl:px-6',
        state.online
          ? 'text-muted-foreground'
          : 'bg-foreground font-medium text-background',
      )}
    >
      {state.online ? (
        <Wifi className="size-4" aria-hidden="true" />
      ) : (
        <WifiOff className="size-4" aria-hidden="true" />
      )}
      {t(state.online ? 'net.online' : 'net.offline')}
      {!state.online && (
        <span className="opacity-75">
          {t('net.queued', { n: state.queued })}
        </span>
      )}
    </p>
  )
}

const STATUS: Record<Phase, MessageKey> = {
  calm: 'status.calm',
  alert: 'status.alert',
  dispatched: 'status.alert',
  enroute: 'status.coming',
  onsite: 'status.onsite',
  closed: 'status.closed',
}

/** The one sentence the operator needs, before any number or chart. */
function StatusLine() {
  const { t, pick, duration } = useI18n()
  const { state, site, victim, phase } = useSim()
  const { incident } = state
  const active = phase !== 'calm' && phase !== 'closed'
  const zone = site.zones.find((z) => z.id === victim?.zone)

  return (
    <div
      className={cn(
        'flex min-h-28 flex-wrap items-center gap-x-6 gap-y-3 border-b px-4 py-5 transition-colors duration-500 @3xl:px-6',
        active && 'bg-amber text-on-amber',
      )}
    >
      <div role="status" className="min-w-0 flex-1 basis-64">
        <p className="text-2xl leading-snug font-bold text-balance @3xl:text-3xl">
          {t(STATUS[phase], {
            n: site.workers.length,
            name: victim ? pick(victim.name) : '',
          })}
        </p>
        {active && incident && zone && (
          <p className="mt-1 flex items-center gap-2 font-medium">
            <TriangleAlert className="size-4" aria-hidden="true" />
            {t(`hazard.${incident.hazard}`)} · {pick(zone.name)}
          </p>
        )}
      </div>
      {incident && (
        <p className="flex items-baseline gap-3">
          <bdi dir="ltr" className="text-5xl font-semibold tabular-nums">
            {duration((incident.arrivedAt ?? state.t) - incident.alertAt)}
          </bdi>
          <span className="max-w-24 text-sm leading-tight">
            {t(incident.arrivedAt ? 'status.total' : 'status.since')}
          </span>
        </p>
      )}
    </div>
  )
}

function SidePanel() {
  const { state, site, victim } = useSim()
  const picked = site.workers.find((w) => w.id === state.selected)
  if (picked && picked !== victim) return <PersonPanel worker={picked} />
  if (victim && state.incident)
    return <IncidentPanel worker={victim} incident={state.incident} />
  return <CalmPanel />
}

function CalmPanel() {
  const { t, pick, num } = useI18n()
  const { site } = useSim()
  return (
    <div className="p-4 @3xl:p-5">
      <h2 className="text-lg font-semibold">{t('side.calmTitle')}</h2>
      <p className="mt-1 text-sm text-muted-foreground">{t('side.calmBody')}</p>
      <h3 className="mt-7 text-sm font-medium">{t('side.zones')}</h3>
      <ul className="mt-2 divide-y">
        {site.zones
          .map((zone) => ({
            zone,
            count: site.workers.filter((w) => w.zone === zone.id).length,
          }))
          .filter(({ count }) => count > 0)
          .map(({ zone, count }) => (
            <li key={zone.id} className="flex justify-between py-2.5 text-sm">
              <span>{pick(zone.name)}</span>
              <span className="font-semibold tabular-nums">{num(count)}</span>
            </li>
          ))}
      </ul>
    </div>
  )
}

function PanelHead({
  worker,
  onClose,
}: {
  worker: Worker
  onClose?: () => void
}) {
  const { t, pick } = useI18n()
  const { state, site } = useSim()
  const zone = site.zones.find((z) => z.id === worker.zone)
  return (
    <div className="flex items-start gap-2">
      <div className="min-w-0 flex-1">
        <h2 className="text-lg font-semibold">{pick(worker.name)}</h2>
        <p className="text-sm text-muted-foreground">
          {zone && pick(zone.name)}
        </p>
        <MotionLine worker={worker} incident={state.incident} at={state.t} />
      </div>
      {onClose && (
        <Button
          variant="ghost"
          size="icon-lg"
          onClick={onClose}
          aria-label={t('side.back')}
        >
          <X />
        </Button>
      )}
    </div>
  )
}

function PersonPanel({ worker }: { worker: Worker }) {
  const { t, num } = useI18n()
  const { state, dispatch } = useSim()
  return (
    <div className="space-y-4 p-4 @3xl:p-5">
      <PanelHead
        worker={worker}
        onClose={() => dispatch({ type: 'select', workerId: null })}
      />
      <VitalGrid worker={worker} incident={state.incident} at={state.t} />
      <p className="flex justify-between border-t pt-3 text-sm">
        {t('v.battery')}
        <span className="font-semibold">
          {num(worker.battery)}
          {t('u.spo2')}
        </span>
      </p>
    </div>
  )
}

const MILESTONES = [
  ['phase.alert', 'alertAt'],
  ['phase.dispatched', 'dispatchedAt'],
  ['phase.enroute', 'acceptedAt'],
  ['phase.onsite', 'arrivedAt'],
  ['phase.closed', 'closedAt'],
] as const satisfies readonly (readonly [MessageKey, keyof Incident])[]

function IncidentPanel({
  worker,
  incident,
}: {
  worker: Worker
  incident: Incident
}) {
  const { t, duration } = useI18n()
  const { state, dispatch, phase } = useSim()
  const { why, confidence } = HAZARDS[incident.hazard]

  return (
    <div className="space-y-5 p-4 @3xl:p-5">
      <PanelHead worker={worker} />

      {phase === 'alert' && (
        <div className="grid gap-2">
          <Button
            size="lg"
            className="h-12 text-base"
            onClick={() => dispatch({ type: 'dispatch' })}
          >
            {t('act.dispatch')}
          </Button>
          <Button
            variant="ghost"
            className="h-11"
            onClick={() => dispatch({ type: 'false' })}
          >
            {t('act.false')}
          </Button>
        </div>
      )}

      {phase === 'alert' ? (
        <div>
          <h3 className="text-sm font-semibold">{t('side.why')}</h3>
          <ul className="mt-2 space-y-1.5 text-sm">
            {why.map((key) => (
              <li key={key} className="flex gap-2">
                <Check className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                {t(key)}
              </li>
            ))}
          </ul>
          {confidence && (
            <p className="mt-2 text-sm text-muted-foreground">
              {t('side.sure', { n: confidence })}
            </p>
          )}
        </div>
      ) : (
        <div>
          <h3 className="text-sm font-semibold">{t('side.timeline')}</h3>
          <ol className="mt-2 space-y-2 text-sm">
            {MILESTONES.map(([key, field]) => {
              const at = incident[field]
              return (
                <li
                  key={key}
                  className={cn(
                    'flex items-center gap-3',
                    at === undefined && 'text-muted-foreground',
                  )}
                >
                  <span
                    className={cn(
                      'size-2.5 rounded-full border-2',
                      at === undefined
                        ? 'border-input'
                        : 'border-foreground bg-foreground',
                    )}
                  />
                  {t(key)}
                  {at !== undefined && (
                    <bdi dir="ltr" className="ms-auto font-medium tabular-nums">
                      {duration(at - incident.alertAt)}
                    </bdi>
                  )}
                </li>
              )
            })}
          </ol>
        </div>
      )}

      <VitalGrid worker={worker} incident={incident} at={state.t} />
    </div>
  )
}

function People({ onShow }: { onShow: () => void }) {
  const { t, pick, num } = useI18n()
  const { state, dispatch, site, victim, phase } = useSim()
  const { incident, evacuatedAt, t: now } = state
  const leaving = evacuatedAt === null ? [] : peopleNearby(site, incident)
  const inDanger = phase === 'closed' ? null : victim
  const rows = [...site.workers].sort(
    (a, b) => Number(b === inDanger) - Number(a === inDanger),
  )
  const sign = t('u.spo2')

  return (
    <table className="w-full text-start text-sm">
      <thead className="border-b text-muted-foreground">
        <tr className="[&>th]:px-4 [&>th]:py-3 [&>th]:text-start [&>th]:font-medium @3xl:[&>th]:px-6">
          <th scope="col">{t('people.name')}</th>
          <th scope="col">{t('people.zone')}</th>
          <th scope="col">{t('people.state')}</th>
          <th scope="col" className="@max-2xl:hidden">
            {t('v.hr')}
          </th>
          <th scope="col" className="@max-2xl:hidden">
            {t('v.spo2')}
          </th>
          <th scope="col" className="@max-lg:hidden">
            {t('v.battery')}
          </th>
          <th className="w-0">
            <span className="sr-only">{t('tab.live')}</span>
          </th>
        </tr>
      </thead>
      <tbody className="divide-y">
        {rows.map((worker) => {
          const zone = site.zones.find((z) => z.id === worker.zone)
          const help = worker === inDanger
          return (
            <tr
              key={worker.id}
              className={cn(
                '[&>td]:px-4 [&>td]:py-2 @3xl:[&>td]:px-6',
                help && 'bg-amber text-on-amber',
              )}
            >
              <td className="font-medium">{pick(worker.name)}</td>
              <td>{zone && pick(zone.name)}</td>
              <td className={cn(help && 'font-semibold')}>
                {t(
                  help
                    ? 'people.help'
                    : leaving.includes(worker) && phase !== 'closed'
                      ? 'people.leaving'
                      : 'people.ok',
                )}
              </td>
              {(['hr', 'spo2'] as const).map((key) => {
                const value = readVital(key, worker, now, incident)
                return (
                  <td
                    key={key}
                    className={cn(
                      'tabular-nums @max-2xl:hidden',
                      isPastLimit(key, value) && 'font-bold',
                    )}
                  >
                    {num(value, DECIMALS[key])}
                    {key === 'spo2' && sign}
                  </td>
                )
              })}
              <td className="tabular-nums @max-lg:hidden">
                {num(worker.battery)}
                {sign}
              </td>
              <td>
                <Button
                  variant="ghost"
                  size="icon-lg"
                  aria-label={t('people.show', { name: pick(worker.name) })}
                  onClick={() => {
                    dispatch({ type: 'select', workerId: worker.id })
                    onShow()
                  }}
                >
                  <ArrowRight className="rtl:rotate-180" />
                </Button>
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
