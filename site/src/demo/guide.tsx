import {
  Activity,
  ArrowDownToLine,
  CloudAlert,
  Siren,
  Thermometer,
  Zap,
  type LucideIcon,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import { useI18n } from '@/lib/i18n'
import type { MessageKey } from '@/lib/messages'
import type { Hazard } from './fixtures'
import type { Phase, SimAction } from './model'
import { useSim } from './sim'

export const HAZARD_ICONS: Record<Hazard, LucideIcon> = {
  gas: CloudAlert,
  fall: ArrowDownToLine,
  electric: Zap,
  heat: Thermometer,
  sos: Siren,
}

const STEPS: Record<
  Exclude<Phase, 'calm' | 'closed'>,
  { step: number; text: MessageKey; action: SimAction; label: MessageKey }
> = {
  alert: {
    step: 1,
    text: 'guide.alert',
    action: { type: 'dispatch' },
    label: 'act.dispatch',
  },
  dispatched: {
    step: 2,
    text: 'guide.dispatched',
    action: { type: 'accept' },
    label: 'act.accept',
  },
  enroute: {
    step: 3,
    text: 'guide.enroute',
    action: { type: 'arrive' },
    label: 'act.arrive',
  },
  onsite: {
    step: 4,
    text: 'guide.onsite',
    action: { type: 'close' },
    label: 'act.close',
  },
}

/** One strip that always says what is happening and offers the next step. */
export function Guide({ onReport }: { onReport: () => void }) {
  const { t } = useI18n()
  const { state, dispatch, site, phase } = useSim()

  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-xl border bg-card px-4 py-3 max-lg:rounded-b-none max-lg:border-x-0 max-lg:border-b-0 sm:px-6">
      <div className="flex min-w-0 flex-1 basis-80 flex-wrap items-center gap-x-4 gap-y-2">
        {phase === 'calm' && (
          <>
            <p className="font-semibold">{t('guide.pick')}</p>
            <div className="flex flex-wrap gap-2">
              {site.hazards.map(({ hazard }) => {
                const Icon = HAZARD_ICONS[hazard]
                return (
                  <Button
                    key={hazard}
                    variant="outline"
                    className="h-11"
                    onClick={() => dispatch({ type: 'start', hazard })}
                  >
                    <Icon aria-hidden="true" />
                    {t(`hazard.${hazard}`)}
                  </Button>
                )
              })}
            </div>
          </>
        )}
        {phase !== 'calm' && phase !== 'closed' && (
          <>
            <p className="min-w-0 flex-1 basis-60" role="status">
              <span className="block text-xs text-muted-foreground">
                {t('guide.step', { n: STEPS[phase].step, total: 4 })}
              </span>
              <span className="font-semibold">{t(STEPS[phase].text)}</span>
            </p>
            <Button
              className="h-11 px-5"
              onClick={() => dispatch(STEPS[phase].action)}
            >
              {t(STEPS[phase].label)}
            </Button>
          </>
        )}
        {phase === 'closed' && (
          <>
            <p className="min-w-0 flex-1 basis-60 font-semibold" role="status">
              {t('guide.closed')}
            </p>
            <Button variant="outline" className="h-11" onClick={onReport}>
              <Activity aria-hidden="true" />
              {t('guide.report')}
            </Button>
            <Button
              className="h-11"
              onClick={() => dispatch({ type: 'reset' })}
            >
              {t('guide.again')}
            </Button>
          </>
        )}
      </div>
      <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm font-medium">
        {t('guide.internet')}
        <Switch
          checked={state.online}
          onCheckedChange={(online) => dispatch({ type: 'online', online })}
        />
      </label>
    </div>
  )
}
