import { GAS, HOSSEIN, ROUTE, type Snapshot } from './scenario'

/** Level 3 as a volume: from its floor edge up to the slab above it. */
const LEVEL_3_VOLUME =
  'M462,450 L462,398 L573,345 L795,448 L1137,296 L1137,390 L705,582 Z'
const LEVEL_3_EDGE = '573,402 464,450 705,580 1135,390'
const routePoints = ROUTE.map((p) => `${p.x},${p.y}`).join(' ')

export function SiteOverlay({
  s,
  px,
  id,
}: {
  s: Snapshot
  px: number
  id: string
}) {
  const isolate = s.phase === 2 || s.phase === 3
  const showRoute = s.phase === 3 ? s.accepted : s.phase === 4
  const gas = [0, 0.55, 0.9, 0.9, 0.9, 0.3][s.phase]

  return (
    <>
      <defs>
        <radialGradient id={`${id}-gas`}>
          <stop offset="0" stopColor="#fbb961" stopOpacity=".95" />
          <stop offset=".55" stopColor="#fbc987" stopOpacity=".42" />
          <stop offset="1" stopColor="#fbc987" stopOpacity="0" />
        </radialGradient>
      </defs>

      <path
        className="dim"
        fillRule="evenodd"
        d={`M0,0 H1500 V1000 H0 Z ${LEVEL_3_VOLUME}`}
        style={{ opacity: isolate ? 1 : 0 }}
      />

      <g className="gas" style={{ opacity: gas }}>
        <ellipse
          className="puff a"
          cx={GAS.x}
          cy={GAS.y}
          rx="52"
          ry="30"
          fill={`url(#${id}-gas)`}
        />
        <ellipse
          className="puff b"
          cx={GAS.x - 26}
          cy={GAS.y + 16}
          rx="66"
          ry="36"
          fill={`url(#${id}-gas)`}
        />
        <ellipse
          className="puff c"
          cx={GAS.x + 22}
          cy={GAS.y - 12}
          rx="44"
          ry="26"
          fill={`url(#${id}-gas)`}
        />
      </g>

      <polyline
        className="level-edge"
        points={LEVEL_3_EDGE}
        fill="none"
        stroke="#fbb961"
        strokeWidth={3 * px}
        strokeLinejoin="round"
        strokeLinecap="round"
        style={{ opacity: s.phase >= 1 && s.phase <= 4 ? 1 : 0 }}
      />

      <g
        style={{ opacity: showRoute ? 1 : 0 }}
        className="route"
        fill="none"
        strokeLinejoin="round"
        strokeLinecap="round"
      >
        <polyline
          points={routePoints}
          stroke="#1f2022"
          strokeOpacity=".55"
          strokeWidth={9 * px}
        />
        <polyline
          points={routePoints}
          stroke="#ffffff"
          strokeWidth={4 * px}
          strokeDasharray={`${0.1 * px} ${9 * px}`}
        />
        <polyline
          points={routePoints}
          stroke="#fbb961"
          strokeWidth={5 * px}
          pathLength={1}
          strokeDasharray="1 2"
          strokeDashoffset={1 - s.route}
          style={{ opacity: s.route > 0 ? 1 : 0 }}
        />
      </g>

      {s.tone !== 'calm' && (
        <g fill="none" stroke="#fbb961" strokeWidth={2.5 * px}>
          <ellipse
            className="ring"
            cx={HOSSEIN.x}
            cy={HOSSEIN.y}
            rx={44 * px}
            ry={24 * px}
          />
          <ellipse
            className="ring late"
            cx={HOSSEIN.x}
            cy={HOSSEIN.y}
            rx={44 * px}
            ry={24 * px}
          />
        </g>
      )}
    </>
  )
}
