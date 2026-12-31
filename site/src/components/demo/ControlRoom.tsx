import { Server, Wifi, WifiOff } from 'lucide-react'
import { clock, digits, percent, type Copy, type Lang } from '@/i18n'
import { PEOPLE, type PersonState, type Snapshot } from './scenario'
import { place, SiteView, type Camera } from './SiteView'
import { SiteOverlay } from './SiteOverlay'

const CAMERAS: Camera[] = [
  { x: 750, y: 500, zoom: 1 },
  { x: 720, y: 500, zoom: 1.45, anchorX: 0.58 },
  { x: 655, y: 490, zoom: 2, anchorX: 0.6 },
  { x: 930, y: 590, zoom: 1.1, anchorX: 0.64 },
  { x: 965, y: 575, zoom: 1.1, anchorX: 0.64 },
  { x: 690, y: 500, zoom: 2.15, anchorX: 0.62 },
]

const isAlert = (state: PersonState) => state === 'watch' || state === 'danger'

type Props = { s: Snapshot; copy: Copy['demo']; lang: Lang; dir: 'rtl' | 'ltr' }

export function ControlRoom({ s, copy, lang, dir }: Props) {
  const camera = CAMERAS[s.phase] ?? CAMERAS[0]!

  return (
    <div className={`control tone-${s.tone}`}>
      <header className="control-head">
        <div className="control-status">
          <span className="status-dot" />
          <strong key={s.phase} className="swap">
            {copy.headline[s.phase]}
          </strong>
        </div>
        <ul className="control-chips">
          <li>
            <Server size={15} />
            {copy.localServer}
          </li>
          <li>
            {s.online ? <Wifi size={15} /> : <WifiOff size={15} />}
            {s.online ? copy.online : copy.offline}
          </li>
        </ul>
      </header>

      <div className="control-body">
        <div className="stage">
          <SiteView
            camera={camera}
            widths={[1400, 2000, 2800]}
            sizes="(min-width: 760px) 2000px, 1000px"
            overlay={(px) => <SiteOverlay s={s} px={px} id="room" />}
          >
            {PEOPLE.map((person, i) => {
              const state = s.states[i] ?? 'ok'
              const name = copy.people[i]
              return (
                <div
                  key={person.face}
                  className={`pin ${isAlert(state) ? 'is-alert' : ''} ${s.phase >= 1 && person.floor !== 3 ? 'is-far' : ''}`}
                  style={place(i === 1 ? s.ali : person.at)}
                >
                  <div className="pin-body">
                    <span className="pin-name" dir={dir}>
                      {name}
                    </span>
                    <img
                      src={`/img/face-${person.face}.jpg`}
                      alt=""
                      width={40}
                      height={40}
                    />
                    <i />
                  </div>
                </div>
              )
            })}
            <div
              className="pin team"
              style={{ ...place(s.team), opacity: s.phase >= 3 ? 1 : 0 }}
            >
              <div className="pin-body">
                <span className="pin-name" dir={dir}>
                  {copy.team}
                </span>
                <img src="/img/face-6.jpg" alt="" width={40} height={40} />
                <i />
              </div>
            </div>
            <div
              className="map-tag"
              dir={dir}
              style={{
                ...place({ x: 705, y: 592 }),
                opacity: s.phase >= 1 && s.phase <= 3 ? 1 : 0,
              }}
            >
              <div>
                <span>{copy.floorTag}</span>
                <span className="is-gas">{copy.gasLabel}</span>
              </div>
            </div>
          </SiteView>
          <LevelStack s={s} copy={copy} lang={lang} dir={dir} />
          <p className="stage-unit" dir={dir}>
            {copy.unit}
          </p>
        </div>
        <VitalsPanel s={s} copy={copy} lang={lang} dir={dir} />
      </div>

      <ul className="crew">
        {PEOPLE.map((person, i) => {
          const state = s.states[i] ?? 'ok'
          return (
            <li key={person.face} className={isAlert(state) ? 'is-alert' : ''}>
              <img
                src={`/img/face-${person.face}.jpg`}
                alt=""
                width={38}
                height={38}
              />
              <span>
                <b>{copy.people[i]}</b>
                <small>{copy.state[state]}</small>
              </span>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

/** The building as stacked floors, with one dot for each person on it. */
function LevelStack({ s, copy, lang, dir }: Props) {
  return (
    <div className="levels" dir={dir}>
      {[4, 3, 2, 1, 0].map((floor) => (
        <div
          key={floor}
          className={`level ${floor === 3 && s.tone !== 'calm' ? 'is-alert' : ''}`}
        >
          <svg viewBox="0 0 60 26" width="54" height="23">
            <path d="M30,3 L57,13 L30,23 L3,13 Z" />
            {PEOPLE.filter((p) => p.floor === floor).map((p, i) => (
              <circle key={p.face} cx={24 + i * 13} cy={13} r="3" />
            ))}
          </svg>
          <span>
            {floor === 0 ? copy.ground : `${copy.floor} ${digits(floor, lang)}`}
          </span>
        </div>
      ))}
    </div>
  )
}

function VitalsPanel({ s, copy, lang, dir }: Props) {
  const p = copy.panel
  const calm = s.phase === 0
  const reason = [
    p.calmText,
    p.warnReason,
    p.dangerReason,
    p.dangerReason,
    p.dangerReason,
    p.rescuedReason,
  ]
  const rows = [
    {
      label: p.heart,
      value: digits(s.heart, lang),
      word: p.heartWords[s.levels.heart],
      level: s.levels.heart,
    },
    {
      label: p.oxygen,
      value: percent(s.oxygen, lang),
      word: s.phase === 5 ? p.oxygenRising : p.oxygenWords[s.levels.oxygen],
      level: s.levels.oxygen,
    },
    {
      label: p.air,
      value: '',
      word: p.airWords[s.levels.air],
      level: s.levels.air,
    },
    {
      label: p.motion,
      value: '',
      word: p.motionWords[s.levels.motion],
      level: s.levels.motion,
    },
  ]

  return (
    <aside className={`vitals ${calm ? 'is-calm' : ''}`} dir={dir}>
      <div className="vitals-who">
        <img src="/img/face-5.jpg" alt="" width={52} height={52} />
        <div>
          <b>{calm ? p.calmTitle : copy.people[0]}</b>
          <small>
            {calm
              ? p.calmText
              : `${copy.floor} ${digits(3, lang)}${lang === 'en' ? ', ' : '، '}${copy.spot}`}
          </small>
        </div>
      </div>
      <div className="vitals-more">
        <p className="vitals-reason">{reason[s.phase]}</p>
        <Heartbeat fast={s.levels.heart > 0} />
        <ul>
          {rows.map((row) => (
            <li key={row.label} className={`level-${row.level}`}>
              <span>{row.label}</span>
              <b>
                {row.value && <em>{row.value}</em>}
                {row.word}
              </b>
              <i>
                <u />
                <u />
                <u />
              </i>
            </li>
          ))}
        </ul>
        <p className="vitals-clock" style={{ opacity: s.phase >= 2 ? 1 : 0 }}>
          <span>{p.elapsed}</span>
          <b>{clock(s.elapsed, lang)}</b>
        </p>
      </div>
    </aside>
  )
}

const BEAT = 'h18 l4,-5 l5,5 h6 l3,5 l6,-26 l6,34 l5,-13 h8 l6,-7 l7,7 h26'

export function Heartbeat({ fast }: { fast: boolean }) {
  return (
    <div className={`beat ${fast ? 'is-fast' : ''}`} dir="ltr">
      <svg viewBox="0 0 800 44" preserveAspectRatio="none">
        <path d={`M0,26 ${Array.from({ length: 8 }, () => BEAT).join(' ')}`} />
      </svg>
    </div>
  )
}
