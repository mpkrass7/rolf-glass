/**
 * HTTP entry point: GET /api/options and POST /api/recommend.
 * Same contract as the local FastAPI backend, so the React app works with either.
 */
import Anthropic from '@anthropic-ai/sdk'
import { GLASSES, parseFilters, recommend } from './recommender'

interface Env {
  AI: Ai
  RATE_LIMITER: RateLimit
  ANTHROPIC_API_KEY: string
  ALLOWED_ORIGINS: string
  CLAUDE_MODEL: string
}

const DRINK_ORDER = [
  'beer',
  'wine',
  'whiskey',
  'cocktail',
  'champagne',
  'shots & cordials',
  'water & soft drinks',
  'serveware & decor',
]

function corsHeaders(req: Request, env: Env): Record<string, string> {
  const origin = req.headers.get('Origin') ?? ''
  const allowed = env.ALLOWED_ORIGINS.split(',').map((s) => s.trim())
  return allowed.includes(origin)
    ? {
        'Access-Control-Allow-Origin': origin,
        'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
        'Access-Control-Allow-Headers': 'Content-Type',
        Vary: 'Origin',
      }
    : {}
}

function json(data: unknown, status: number, headers: Record<string, string>): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  })
}

function options() {
  const counts = new Map<string, number>()
  for (const g of GLASSES) for (const d of g.drink_types) counts.set(d, (counts.get(d) ?? 0) + 1)
  const prices = GLASSES.map((g) => g.min_price_per_piece)
  return {
    drink_types: DRINK_ORDER.filter((d) => counts.get(d)).map((d) => ({ value: d, count: counts.get(d) })),
    price_min: Math.min(...prices),
    price_max: Math.max(...prices),
    glass_count: GLASSES.length,
  }
}

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const cors = corsHeaders(req, env)
    const { pathname } = new URL(req.url)

    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors })

    if (req.method === 'GET' && pathname === '/api/options') {
      return json(options(), 200, { ...cors, 'Cache-Control': 'public, max-age=3600' })
    }

    if (req.method === 'POST' && pathname === '/api/recommend') {
      const ip = req.headers.get('CF-Connecting-IP') ?? 'unknown'
      const { success } = await env.RATE_LIMITER.limit({ key: ip })
      if (!success) {
        return json({ detail: 'Too many requests. Wait a minute and try again.' }, 429, cors)
      }
      let body: unknown
      try {
        body = await req.json()
      } catch {
        return json({ detail: 'Request body must be JSON.' }, 400, cors)
      }
      const result = await recommend(parseFilters(body), {
        ai: env.AI,
        claude: new Anthropic({ apiKey: env.ANTHROPIC_API_KEY }),
        model: env.CLAUDE_MODEL,
      })
      return json(result, 200, cors)
    }

    return json({ detail: 'Not found' }, 404, cors)
  },
} satisfies ExportedHandler<Env>
