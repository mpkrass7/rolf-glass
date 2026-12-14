import { useEffect, useRef, useState } from 'react'
import type { BuyOption, Filters, Options, Recommendation, RecommendResponse, Size } from './types'

// Empty in dev and local FastAPI (same origin). Set VITE_API_BASE to the Worker URL for GitHub Pages.
const API_BASE = (import.meta.env.VITE_API_BASE ?? '').replace(/\/$/, '')

const DRINK_LABELS: Record<string, string> = {
  beer: 'Beer',
  wine: 'Wine',
  whiskey: 'Whiskey',
  cocktail: 'Cocktails',
  champagne: 'Champagne',
  'shots & cordials': 'Shots & cordials',
  'water & soft drinks': 'Water & soft drinks',
  'serveware & decor': 'Serveware & decor',
}

const SIZES: { value: Size | null; label: string; hint: string }[] = [
  { value: null, label: 'Any', hint: '' },
  { value: 'small', label: 'Small', hint: 'under 9 oz' },
  { value: 'medium', label: 'Medium', hint: '9 to 15 oz' },
  { value: 'large', label: 'Large', hint: '15 oz and up' },
]

// Slider stops in $ per glass. The last stop means "no limit".
const BUDGET_STOPS = [10, 15, 20, 25, 30, 40, 50, 75, 0]

// 8.875 -> 8⅞, the way glassmakers write sizes.
const EIGHTHS = ['', '⅛', '¼', '⅜', '½', '⅝', '¾', '⅞']
function inches(n: number) {
  let whole = Math.floor(n)
  let eighth = Math.round((n - whole) * 8)
  if (eighth === 8) {
    whole += 1
    eighth = 0
  }
  return `${whole || ''}${EIGHTHS[eighth]}"`
}

const money = (n: number) => `$${n % 1 === 0 ? n.toFixed(0) : n.toFixed(2)}`

/**
 * The listing a runner-up card links to. Wholesale 12-packs sit behind a trade
 * login, so prefer the cheapest retail set (usually the set of 4, else the set of 2).
 */
function retailOption(options: BuyOption[]): BuyOption {
  const retail = options.filter((o) => o.channel !== 'wholesale')
  const pool = retail.length ? retail : options
  return pool.reduce((a, b) => (a.price_per_piece <= b.price_per_piece ? a : b))
}

function packLabel(o: BuyOption) {
  if (o.pack_size === 1) return 'Single'
  if (o.pack_size >= 12) return `${o.pack_size}-pack`
  return `Set of ${o.pack_size}`
}

export default function App() {
  const [options, setOptions] = useState<Options | null>(null)
  const [drinks, setDrinks] = useState<string[]>([])
  const [budgetIdx, setBudgetIdx] = useState(BUDGET_STOPS.length - 1)
  const [size, setSize] = useState<Size | null>(null)
  const [dishwasher, setDishwasher] = useState(false)
  const [about, setAbout] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<RecommendResponse | null>(null)
  const resultsRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    fetch(`${API_BASE}/api/options`)
      .then((r) => r.json())
      .then(setOptions)
      .catch(() => setError('The glass catalog did not load. Refresh the page to try again.'))
  }, [])

  const budget = BUDGET_STOPS[budgetIdx]

  const toggleDrink = (d: string) =>
    setDrinks((cur) => (cur.includes(d) ? cur.filter((x) => x !== d) : [...cur, d]))

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setLoading(true)
    setError(null)
    resultsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    const body: Filters = {
      drink_types: drinks,
      max_price_per_glass: budget || null,
      size,
      dishwasher_safe_only: dishwasher,
      about,
    }
    try {
      const r = await fetch(`${API_BASE}/api/recommend`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      if (r.status === 429) {
        setError('That was a lot of searches in a row. Wait a minute and try again.')
        return
      }
      if (!r.ok) throw new Error(`Server returned ${r.status}`)
      setResult(await r.json())
    } catch (err) {
      setError(`Recommendations did not come back (${(err as Error).message}). Try again in a moment.`)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="page">
      <header className="masthead">
        <p className="wordmark">Rolf Glass</p>
        <h1>Find your glass</h1>
        <p className="lede">
          Tell us what you pour and a little about yourself. We'll match you with a design from{' '}
          {options ? options.glass_count : 'hundreds of'} glasses engraved in Pennsylvania, and tell
          you why it suits you.
        </p>
      </header>

      <main className="layout">
        <form className="form" onSubmit={submit}>
          <fieldset>
            <legend>What are you drinking?</legend>
            <div className="chips">
              {(options?.drink_types ?? []).map((d) => (
                <button
                  type="button"
                  key={d.value}
                  className="chip"
                  aria-pressed={drinks.includes(d.value)}
                  onClick={() => toggleDrink(d.value)}
                >
                  {DRINK_LABELS[d.value] ?? d.value}
                </button>
              ))}
            </div>
            <p className="hint">Pick as many as you like, or none to see everything.</p>
          </fieldset>

          <fieldset>
            <legend>
              Budget per glass
              <output className="budget-value">{budget ? `up to ${money(budget)}` : 'no limit'}</output>
            </legend>
            <input
              type="range"
              min={0}
              max={BUDGET_STOPS.length - 1}
              step={1}
              value={budgetIdx}
              onChange={(e) => setBudgetIdx(Number(e.target.value))}
              aria-label="Budget per glass"
              aria-valuetext={budget ? `up to ${money(budget)} per glass` : 'no limit'}
            />
          </fieldset>

          <fieldset>
            <legend>How big a pour?</legend>
            <div className="segmented" role="radiogroup">
              {SIZES.map((s) => (
                <label key={s.label} className="segment">
                  <input
                    type="radio"
                    name="size"
                    checked={size === s.value}
                    onChange={() => setSize(s.value)}
                  />
                  <span>
                    {s.label}
                    {s.hint && <small>{s.hint}</small>}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          <label className="toggle">
            <input type="checkbox" checked={dishwasher} onChange={(e) => setDishwasher(e.target.checked)} />
            <span>Dishwasher safe only</span>
          </label>

          <fieldset>
            <legend>
              <label htmlFor="about">Tell us about you</label>
            </legend>
            <textarea
              id="about"
              rows={5}
              value={about}
              onChange={(e) => setAbout(e.target.value)}
              placeholder="I drink a bit of everything. Mostly a cold draft after work, sometimes bourbon when friends come over. I like things that are a little nerdy but still look nice on the table."
            />
          </fieldset>

          <button className="submit" type="submit" disabled={loading || !options}>
            {loading ? 'Finding your glass…' : 'Find my glass'}
          </button>
        </form>

        <section className="results" ref={resultsRef} aria-live="polite">
          {error && <p className="error">{error}</p>}
          {loading && <Pouring count={options?.glass_count} />}
          {!loading && !result && !error && <EmptyState />}
          {!loading && result && <Results result={result} />}
        </section>
      </main>

      <footer className="footer">
        An unofficial glass finder built on the public{' '}
        <a href="https://rolfglass.com" target="_blank" rel="noreferrer">
          rolfglass.com
        </a>{' '}
        catalog. Prices may have changed since the last update.
      </footer>
    </div>
  )
}

/** Hairline glass outline, drawn like an engraving. */
function GlassOutline({ fill = false }: { fill?: boolean }) {
  return (
    <svg className={`glass-outline${fill ? ' is-filling' : ''}`} viewBox="0 0 120 180" aria-hidden="true">
      <defs>
        <clipPath id="pint">
          <path d="M18 10 L102 10 L92 170 L28 170 Z" />
        </clipPath>
      </defs>
      {fill && (
        <g clipPath="url(#pint)">
          <rect className="beer" x="0" y="0" width="120" height="180" />
          <rect className="foam" x="0" y="0" width="120" height="14" />
        </g>
      )}
      <path className="rim" d="M18 10 L102 10 L92 170 L28 170 Z" />
      <path className="cut" d="M30 40 L90 40 M33 70 L87 70" />
      <path className="cut" d="M60 95 l12 18 l-12 18 l-12 -18 Z" />
    </svg>
  )
}

function Pouring({ count }: { count?: number }) {
  return (
    <div className="state">
      <GlassOutline fill />
      <p>Looking through {count ?? 'all the'} glasses for you.</p>
    </div>
  )
}

function EmptyState() {
  return (
    <div className="state">
      <GlassOutline />
      <p>Your match will show up here. Start with what you like to drink.</p>
    </div>
  )
}

function Results({ result }: { result: RecommendResponse }) {
  if (!result.top_pick) {
    return (
      <div className="state">
        <GlassOutline />
        <p>{result.intro}</p>
      </div>
    )
  }
  return (
    <div className="results-inner">
      {result.intro && <p className="intro">{result.intro}</p>}
      <TopPick rec={result.top_pick} />
      {result.runners_up.length > 0 && (
        <>
          <h2 className="also">Also worth a look</h2>
          <ol className="runners">
            {result.runners_up.map((r) => (
              <RunnerUp key={r.glass.key} rec={r} />
            ))}
          </ol>
        </>
      )}
    </div>
  )
}

function Specs({ rec }: { rec: Recommendation }) {
  const g = rec.glass
  const bits = [
    g.glass_shape,
    g.capacity_oz && `${g.capacity_oz} oz`,
    g.height_in && `${inches(g.height_in)} tall`,
    g.dishwasher_safe ? 'Dishwasher safe' : g.dishwasher_safe === false ? 'Hand wash' : null,
  ].filter(Boolean)
  return (
    <ul className="specs">
      {bits.map((b) => (
        <li key={String(b)}>{b}</li>
      ))}
    </ul>
  )
}

function BuyOptions({ options }: { options: BuyOption[] }) {
  return (
    <table className="buy">
      <caption className="visually-hidden">Ways to buy</caption>
      <tbody>
        {options.map((o) => (
          <tr key={o.product_id}>
            <th scope="row">
              {packLabel(o)}
              {o.channel === 'wholesale' && <span className="tag">Wholesale</span>}
              {o.on_sale && <span className="tag sale">On sale</span>}
            </th>
            <td>{money(o.price)}</td>
            <td className="per">{money(o.price_per_piece)} each</td>
            <td>
              <a href={o.url} target="_blank" rel="noreferrer">
                View
              </a>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function TopPick({ rec }: { rec: Recommendation }) {
  const g = rec.glass
  return (
    <article className="top">
      <div className="top-photo">
        {g.image_url && <img src={`${g.image_url}&width=900`} alt={g.name} />}
      </div>
      <div className="top-body">
        <p className="top-label">Your glass</p>
        {rec.headline && <h2 className="headline">{rec.headline}</h2>}
        <h3 className="glass-name">{g.name}</h3>
        <Specs rec={rec} />
        <p className="why">{rec.why}</p>
        <BuyOptions options={g.options} />
      </div>
    </article>
  )
}

function RunnerUp({ rec }: { rec: Recommendation }) {
  const g = rec.glass
  const link = retailOption(g.options)
  return (
    <li className="runner">
      <a className="runner-photo" href={link.url} target="_blank" rel="noreferrer">
        {g.image_url && <img src={`${g.image_url}&width=500`} alt="" loading="lazy" />}
      </a>
      <h3>
        <a href={link.url} target="_blank" rel="noreferrer">
          {g.name}
        </a>
      </h3>
      <p className="runner-price">
        {money(link.price_per_piece)} a glass in a {packLabel(link).toLowerCase()}
      </p>
      <p className="why">{rec.why}</p>
    </li>
  )
}
