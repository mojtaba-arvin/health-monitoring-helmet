import {
  createContext,
  useContext,
  useEffect,
  useReducer,
  type Dispatch,
  type ReactNode,
} from 'react'
import {
  SITES,
  type Hazard,
  type Site,
  type SiteId,
  type Worker,
} from './fixtures'
import {
  createState,
  phaseOf,
  reduce,
  type Phase,
  type SimAction,
  type SimState,
} from './model'

type Sim = {
  state: SimState
  dispatch: Dispatch<SimAction>
  site: Site
  phase: Phase
  /** The worker in danger, if any. */
  victim: Worker | null
}

const SimContext = createContext<Sim | null>(null)

export function SimProvider({
  siteId,
  hazard,
  online,
  children,
}: {
  siteId?: SiteId
  hazard?: Hazard
  online?: boolean
  children: ReactNode
}) {
  const [state, dispatch] = useReducer(
    reduce,
    { siteId, hazard, online },
    createState,
  )

  useEffect(() => {
    const timer = setInterval(() => dispatch({ type: 'tick' }), 1000)
    return () => clearInterval(timer)
  }, [])

  const site = SITES[state.siteId]
  const victim =
    site.workers.find((w) => w.id === state.incident?.workerId) ?? null

  return (
    <SimContext
      value={{ state, dispatch, site, victim, phase: phaseOf(state.incident) }}
    >
      {children}
    </SimContext>
  )
}

export function useSim() {
  const sim = useContext(SimContext)
  if (!sim) throw new Error('useSim must be used inside SimProvider')
  return sim
}
