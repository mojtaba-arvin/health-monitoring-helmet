import { Pause, Play } from 'lucide-react'
import { dirOf, type Copy, type Lang } from '@/i18n'
import { ControlRoom } from './ControlRoom'
import { RescuePhone } from './RescuePhone'
import { LOOP, PHASE_STARTS, snapshot } from './scenario'
import { useDemoClock } from './useDemoClock'

export function Demo({ copy, lang }: { copy: Copy['demo']; lang: Lang }) {
  const { rootRef, t, playing, toggle, seek } = useDemoClock()
  const s = snapshot(t)
  const step = copy.steps[s.phase] ?? copy.steps[0]!

  return (
    <section id="demo" className="demo" aria-labelledby="demo-title">
      <div className="wrap demo-intro">
        <h2 id="demo-title">{copy.title}</h2>
        <p>{copy.lead}</p>
      </div>

      <div className="wrap" ref={rootRef}>
        <p className="sr-only">{copy.summary}</p>

        <div className="story">
          <div className="story-now">
            <p key={s.phase} className="swap">
              <b>{step.title}.</b> {step.text}
            </p>
            <button
              type="button"
              className="round-button"
              onClick={toggle}
              aria-label={playing ? copy.pause : copy.play}
            >
              {playing ? <Pause size={18} /> : <Play size={18} />}
            </button>
          </div>
          <ol className="story-steps">
            {copy.steps.map((item, i) => {
              const start = PHASE_STARTS[i] ?? 0
              const end = PHASE_STARTS[i + 1] ?? LOOP
              const fill = Math.min(1, Math.max(0, (t - start) / (end - start)))
              return (
                <li key={item.title} className={i === s.phase ? 'is-now' : ''}>
                  <button
                    type="button"
                    onClick={() => seek(start)}
                    aria-current={i === s.phase ? 'step' : undefined}
                  >
                    <i>
                      <u style={{ transform: `scaleX(${fill})` }} />
                    </i>
                    <span>{item.title}</span>
                  </button>
                </li>
              )
            })}
          </ol>
        </div>

        <div
          className="demo-screens"
          data-focus={s.phase === 3 || s.phase === 4 ? 'phone' : 'control'}
          aria-hidden="true"
        >
          <figure className="demo-control">
            <figcaption>{copy.controlRoom}</figcaption>
            <ControlRoom s={s} copy={copy} lang={lang} dir={dirOf(lang)} />
          </figure>
          <figure className="demo-phone">
            <figcaption>{copy.rescueApp}</figcaption>
            <RescuePhone s={s} copy={copy} lang={lang} />
          </figure>
        </div>

        <div className="demo-notes">
          <p>{copy.colorRule}</p>
          <p>{copy.note}</p>
        </div>
      </div>
    </section>
  )
}
