export interface BuyOption {
  product_id: number
  pack_size: number
  price: number
  price_per_piece: number
  compare_at_price: number | null
  on_sale: boolean
  channel: 'retail' | 'wholesale' | 'both'
  available: boolean
  url: string
}

export interface Glass {
  key: string
  name: string
  glass_shape: string | null
  drink_types: string[]
  capacity_oz: number | null
  height_in: number | null
  diameter_in: number | null
  collection: string[]
  dishwasher_safe: boolean | null
  made_in: string | null
  decoration: string | null
  description: string
  image_url: string | null
  options: BuyOption[]
  min_price_per_piece: number
}

export interface Recommendation {
  glass: Glass
  why: string
  headline: string | null
  match_score: number
}

export interface RecommendResponse {
  intro: string
  top_pick: Recommendation | null
  runners_up: Recommendation[]
  candidates_considered: number
  used_llm: boolean
}

export interface Options {
  drink_types: { value: string; count: number }[]
  price_min: number
  price_max: number
  glass_count: number
}

export type Size = 'small' | 'medium' | 'large'

export interface Filters {
  drink_types: string[]
  max_price_per_glass: number | null
  size: Size | null
  dishwasher_safe_only: boolean
  about: string
}
