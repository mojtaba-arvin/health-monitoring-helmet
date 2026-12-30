import { useI18n } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import type { Point, Zone } from './fixtures'
import { rescueState, workerPosition } from './model'
import { useSim } from './sim'

/** Rounded so the server and every browser write the same position. */
const place = ([x, y]: Point) =>
  `translate(${Math.round(x * 10) / 10}px, ${Math.round(y * 10) / 10}px)`

const range = (count: number) => Array.from({ length: count }, (_, i) => i)

/** Light line drawing that makes each area recognisable. */
function ZoneArt({ zone }: { zone: Zone }) {
  const { x, y, w, h } = zone
  switch (zone.look) {
    case 'tanks':
      return (
        <>
          {range(3).map((i) => (
            <g key={i}>
              <circle cx={x + 45 + i * 70} cy={y + 92} r="28" />
              <circle cx={x + 45 + i * 70} cy={y + 92} r="19" />
            </g>
          ))}
        </>
      )
    case 'columns':
      return (
        <>
          {range(4).map((i) => (
            <rect
              key={i}
              x={x + 26 + i * 48}
              y={y + 52 + (i % 2) * 20}
              width="22"
              height={78 - (i % 2) * 20}
              rx="11"
            />
          ))}
          <path d={`M${x + 16} ${y + 140}H${x + w - 16}`} />
        </>
      )
    case 'machines':
      return (
        <>
          {range(3).map((i) => (
            <g key={i}>
              <rect
                x={x + 22 + i * ((w - 44) / 3)}
                y={y + h * 0.32}
                width={(w - 44) / 3 - 14}
                height={h * 0.3}
                rx="4"
              />
              <path
                d={`M${x + 32 + i * ((w - 44) / 3)} ${y + h * 0.47}h${(w - 44) / 3 - 34}`}
              />
            </g>
          ))}
        </>
      )
    case 'pipes':
      return (
        <>
          {range(4).map((i) => (
            <path
              key={i}
              d={`M${x + 20} ${y + 56 + i * 15}H${x + w - 60 - i * 15}V${y + h - 18}`}
            />
          ))}
        </>
      )
    case 'building':
      return (
        <rect
          x={x + 16}
          y={y + h * 0.36}
          width={w - 32}
          height={h * 0.5}
          rx="4"
        />
      )
    case 'towers':
      return (
        <>
          {range(4).map((i) => {
            const cx = x + 110 + i * 175
            return (
              <path
                key={i}
                d={`M${cx - 15} ${y + 84}L${cx} ${y + 34}L${cx + 15} ${y + 84}M${cx - 20} ${y + 50}H${cx + 20}`}
              />
            )
          })}
          <path d={`M${x + 12} ${y + 50}H${x + w - 12}`} />
        </>
      )
    case 'transformers':
      return (
        <>
          {range(3).map((i) => {
            const cx = x + 90 + i * 128
            return (
              <g key={i}>
                <rect x={cx - 38} y={y + 40} width="76" height="48" rx="4" />
                <circle cx={cx - 10} cy={y + 64} r="14" />
                <circle cx={cx + 10} cy={y + 64} r="14" />
              </g>
            )
          })}
        </>
      )
    default:
      return null
  }
}

export function SiteMap({
  compact = false,
  interactive = false,
  className,
}: {
  /** Phone version: bigger marks, and only the people who matter. */
  compact?: boolean
  interactive?: boolean
  className?: string
}) {
  const { t, pick, dir } = useI18n()
  const { state, dispatch, site, victim, phase } = useSim()
  const rescue = rescueState(state)
  const road = site.via
  const people = compact
    ? site.workers.filter((w) => w === victim)
    : site.workers

  return (
    <svg
      viewBox="0 0 800 500"
      role={interactive ? 'group' : 'img'}
      aria-label={t('map.label', { site: pick(site.name) })}
      className={cn('block w-full bg-map', compact && 'map-compact', className)}
      style={{ direction: 'ltr' }}
    >
      {/* Ways between areas */}
      <path
        d={
          'y' in road
            ? `M10 ${road.y}H790`
            : `M${road.x} 82V${site.zones[site.zones.length - 1].y + 40}`
        }
        stroke="var(--muted)"
        strokeWidth={'y' in road ? 24 : 44}
        strokeLinecap="round"
      />

      {site.zones.map((zone) => {
        const alarmed = victim?.zone === zone.id && phase !== 'closed'
        return (
          <g key={zone.id}>
            <rect
              x={zone.x}
              y={zone.y}
              width={zone.w}
              height={zone.h}
              rx={zone.look === 'tunnel' ? zone.h / 2 : 12}
              fill={alarmed ? 'var(--amber-soft)' : 'var(--card)'}
              stroke={alarmed ? 'var(--amber-line)' : 'var(--map-line)'}
              strokeWidth={alarmed ? 2.5 : 1.5}
              style={{ transition: 'fill 0.4s, stroke 0.4s' }}
            />
            <g
              fill="none"
              stroke="var(--map-line)"
              strokeWidth="2"
              strokeLinecap="round"
            >
              <ZoneArt zone={zone} />
            </g>
            <text
              className="map-label"
              x={
                zone.look === 'tunnel'
                  ? zone.x + (dir === 'rtl' ? zone.w - 32 : 32)
                  : zone.x + (dir === 'rtl' ? zone.w - 14 : 14)
              }
              y={zone.y + 27}
              textAnchor={dir === 'rtl' ? 'end' : 'start'}
            >
              {pick(zone.name)}
            </text>
          </g>
        )
      })}

      {rescue.path && phase !== 'closed' && (
        <polyline
          points={rescue.path.map((p) => p.join(',')).join(' ')}
          fill="none"
          stroke="var(--foreground)"
          strokeWidth={compact ? 6 : 3.5}
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeDasharray="1 11"
        />
      )}

      {people.map((worker) => {
        const inDanger = worker === victim && phase !== 'closed'
        const picked = worker.id === state.selected
        const named = worker === victim || picked
        const choose = () =>
          dispatch({ type: 'select', workerId: picked ? null : worker.id })
        return (
          <g
            key={worker.id}
            className={cn(
              'map-move',
              interactive && 'group/dot cursor-pointer outline-none',
            )}
            style={{ transform: place(workerPosition(worker, state)) }}
            {...(interactive && {
              role: 'button',
              tabIndex: 0,
              'aria-label': pick(worker.name),
              'aria-pressed': picked,
              onClick: choose,
              onKeyDown: (event: React.KeyboardEvent) => {
                if (event.key !== 'Enter' && event.key !== ' ') return
                event.preventDefault()
                choose()
              },
            })}
          >
            {interactive && (
              <circle
                r="24"
                fill="transparent"
                strokeWidth="3"
                className="stroke-transparent group-focus-visible/dot:stroke-foreground"
              />
            )}
            {inDanger && phase !== 'onsite' && (
              <circle
                r="13"
                className="map-alert map-pulse"
                fill="var(--amber)"
              />
            )}
            <circle
              r={inDanger ? 13 : 8}
              className={inDanger ? 'map-alert' : 'map-dot'}
              fill={
                inDanger
                  ? 'var(--amber)'
                  : picked
                    ? 'var(--foreground)'
                    : 'var(--person)'
              }
              stroke={inDanger ? 'var(--foreground)' : 'var(--card)'}
              strokeWidth={inDanger ? 3 : 2.5}
            />
            {inDanger && (
              <path
                d="M0 -6V1M0 5.5V6"
                stroke="var(--on-amber)"
                strokeWidth="3"
                strokeLinecap="round"
              />
            )}
            {named && (
              <text className="map-name" y="-28" textAnchor="middle">
                {pick(worker.name)}
              </text>
            )}
          </g>
        )
      })}

      <g className="map-move" style={{ transform: place(rescue.at) }}>
        <g transform={compact ? 'scale(1.7)' : undefined}>
          <rect
            x="-13"
            y="-13"
            width="26"
            height="26"
            rx="7"
            fill="var(--foreground)"
            stroke="var(--card)"
            strokeWidth="2.5"
          />
          <path
            d="M0 -6V6M-6 0H6"
            stroke="var(--background)"
            strokeWidth="3"
            strokeLinecap="round"
          />
        </g>
      </g>
    </svg>
  )
}

export function MapLegend() {
  const { t } = useI18n()
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted-foreground">
      <li className="flex items-center gap-2">
        <span className="size-2.5 rounded-full bg-person" />
        {t('map.legendPerson')}
      </li>
      <li className="flex items-center gap-2">
        <span className="size-3 rounded-full border-2 border-foreground bg-amber" />
        {t('map.legendAlert')}
      </li>
      <li className="flex items-center gap-2">
        <svg viewBox="-13 -13 26 26" className="size-4" aria-hidden="true">
          <rect
            x="-13"
            y="-13"
            width="26"
            height="26"
            rx="7"
            fill="currentColor"
            className="text-foreground"
          />
          <path
            d="M0 -6V6M-6 0H6"
            stroke="var(--background)"
            strokeWidth="3"
            strokeLinecap="round"
          />
        </svg>
        {t('map.rescue')}
      </li>
    </ul>
  )
}
