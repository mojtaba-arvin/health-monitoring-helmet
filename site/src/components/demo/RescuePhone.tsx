import { Check, HardHat, Wind } from 'lucide-react'
import { clock, digits, percent, type Copy, type Lang } from '@/i18n'
import { HOSSEIN, type Snapshot } from './scenario'
import { place, SiteView } from './SiteView'
import { SiteOverlay } from './SiteOverlay'
import { Heartbeat } from './ControlRoom'

const ARRIVAL_SECONDS = 160

type Props = { s: Snapshot; copy: Copy['demo']; lang: Lang }

export function RescuePhone({ s, copy, lang }: Props) {
  const screen =
    s.phase < 3
      ? 'standby'
      : s.phase === 3
        ? 'call'
        : s.phase === 4
          ? 'route'
          : 'done'

  return (
    <div className={`phone show-${screen}`}>
      <div className="phone-screen">
        <div className="phone-bar">
          <span>{copy.team}</span>
          <span>{copy.phone.network}</span>
        </div>
        {screen === 'standby' && <Standby copy={copy} />}
        {screen === 'call' && <Call s={s} copy={copy} lang={lang} />}
        {screen === 'route' && <Route s={s} copy={copy} lang={lang} />}
        {screen === 'done' && <Done s={s} copy={copy} lang={lang} />}
      </div>
    </div>
  )
}

function Standby({ copy }: { copy: Copy['demo'] }) {
  return (
    <div className="screen standby">
      <span className="standby-badge">
        <HardHat size={44} strokeWidth={1.5} />
      </span>
      <small>{copy.phone.standby}</small>
      <b>{copy.phone.standbyTitle}</b>
      <p>{copy.phone.standbyText}</p>
    </div>
  )
}

function Call({ s, copy, lang }: Props) {
  return (
    <div className="screen call">
      <small>{copy.phone.urgent}</small>
      <img src="/img/face-5.jpg" alt="" width={104} height={104} />
      <b>{copy.people[0]}</b>
      <p className="call-floor">
        {copy.floor} {digits(3, lang)}
      </p>
      <p>{copy.spot}</p>
      <p className="call-reason">{copy.panel.dangerReason}</p>
      <div className={`slide ${s.accepted ? 'is-done' : ''}`}>
        <i>
          <Check size={22} strokeWidth={2.5} />
        </i>
        <span>{s.accepted ? copy.phone.accepted : copy.phone.accept}</span>
      </div>
    </div>
  )
}

function Route({ s, copy, lang }: Props) {
  return (
    <div className="screen route-screen">
      <div className="phone-map">
        <SiteView
          camera={{ x: s.team.x, y: s.team.y - 20, zoom: 3.2 }}
          widths={[1400]}
          sizes="1400px"
          overlay={(px) => <SiteOverlay s={s} px={px} id="phone" />}
        >
          <div className="me" style={place(s.team)}>
            <i />
          </div>
          <div className="pin is-alert" style={place(HOSSEIN)}>
            <div className="pin-body">
              <img src="/img/face-5.jpg" alt="" width={40} height={40} />
              <i />
            </div>
          </div>
        </SiteView>
      </div>
      <p className="route-step swap" key={s.leg}>
        {copy.phone.go[s.leg]}
      </p>
      <div className="route-eta">
        <span>{copy.phone.eta}</span>
        <b>{clock(ARRIVAL_SECONDS - s.elapsed, lang)}</b>
      </div>
      <div className="route-vitals">
        <div>
          <b>{copy.people[0]}</b>
          <span>
            {copy.panel.oxygen} <em>{percent(s.oxygen, lang)}</em>
          </span>
          <span>
            {copy.panel.heart} <em>{digits(s.heart, lang)}</em>
          </span>
        </div>
        <Heartbeat fast />
      </div>
      <p className="route-gear">
        <Wind size={17} />
        {copy.phone.gear}
      </p>
    </div>
  )
}

function Done({ s, copy, lang }: Props) {
  return (
    <div className="screen done">
      <span className="done-badge">
        <Check size={46} strokeWidth={2.2} />
      </span>
      <b>{copy.phone.arrived}</b>
      <p>{copy.phone.responseTime}</p>
      <strong>{clock(s.elapsed, lang)}</strong>
      <p>
        {copy.panel.oxygen}: {percent(s.oxygen, lang)}
      </p>
      <small>{copy.phone.report}</small>
    </div>
  )
}
