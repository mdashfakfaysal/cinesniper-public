export type BookingMode = "instant_alert" | "assisted_booking" | "auto_purchase";
export type WatchlistStatus = "active" | "paused" | "completed" | "expired";

export interface ProviderCapabilities {
  provider_id: string;
  display_name: string;
  is_simulated: boolean;
  supports_public_catalogue: boolean;
  supports_live_seat_map: boolean;
  supports_assisted_checkout_link: boolean;
  supports_programmatic_seat_hold: boolean;
  supports_unattended_auto_purchase: boolean;
  unattended_blocker_reason: string | null;
  max_seats_per_booking: number;
  hold_duration_minutes: number;
  currency: string;
}

export interface Venue {
  id: string;
  short_code: string;
  slug: string;
  name: string;
  city: string;
  address: string;
  is_active: boolean;
}

export interface Movie {
  id: string;
  title: string;
  title_bn: string;
  slug: string;
  synopsis: string;
  poster_url: string;
  duration_minutes: number | null;
  release_date: string | null;
  local_release_date: string | null;
  language: string;
  genres: string[];
  formats: string[];
  is_now_showing: boolean;
  is_upcoming: boolean;
}

export interface Showtime {
  id: string;
  movie_id: string;
  venue_id: string;
  date: string;
  time: string;
  format: string;
  status: string;
  total_seats: number;
  available_seats: number;
  min_price_paisa: number;
  max_price_paisa: number;
  booking_url: string;
  is_simulated: boolean;
}

export interface Seat {
  seat_id: string;
  row: string;
  column: number;
  label: string;
  category: string;
  price_paisa: number;
  status: "available" | "locked" | "booked" | "unavailable";
  width: number;
  wheelchair: boolean;
  couple_seat: boolean;
}

export interface SeatMap {
  show_id: string;
  total_seats: number;
  available_seats: number;
  locked_seats: number;
  booked_seats: number;
  online_sales_open: boolean;
  reverse_row_order: boolean;
  reverse_column_order: boolean;
  aisle_layout: {
    aisles_are_authoritative: boolean;
    aisle_after_rows: string[];
    aisle_after_columns: number[];
  };
  section_bands: Array<{ name: string; rows: string[] }>;
  seats: Seat[];
  pricing: Record<string, number>;
  is_simulated: boolean;
}

export interface SeatRecommendation {
  rank: number;
  seat_labels: string[];
  row: string;
  category: string;
  total_price_paisa: number;
  total_price_display: string;
  score: number;
  is_adjacent: boolean;
  reasons: string[];
  score_breakdown: Record<string, number>;
}

export interface SeatWeights {
  horizontal_center: number;
  vertical_distance: number;
  adjacency: number;
  user_preference: number;
  category_value: number;
}

/** Mirrors backend `SeatPreferences` (POST /api/seats/evaluate). */
export interface SeatPreferences {
  ticket_count: number;
  max_total_budget_paisa: number | null;
  preferred_categories: string[];
  preferred_rows: string[];
  prohibited_rows: string[];
  preferred_seats: string[];
  require_adjacent: boolean;
  allow_alternatives: boolean;
  allow_wheelchair: boolean;
  prefer_couple_seats: boolean;
  ideal_depth_ratio: number;
  weights: SeatWeights;
}

export interface SeatEvaluation {
  seat_map: SeatMap;
  recommendations: SeatRecommendation[];
  checkout_url: string;
}

export interface WatchlistRecord {
  id: string;
  movie_title: string;
  alternative_titles: string[];
  preferred_branches: string[];
  allow_alternative_branches: boolean;
  preferred_dates: string[];
  opening_day_only: boolean;
  first_available_screening: boolean;
  preferred_showtimes: string[];
  alternative_showtimes: string[];
  preferred_formats: string[];
  ticket_count: number;
  max_total_budget_bdt: number;
  preferred_seat_category: string | null;
  preferred_rows: string[];
  prohibited_rows: string[];
  preferred_seats: string[];
  require_adjacent: boolean;
  allow_alternative_seats: boolean;
  notify_telegram: boolean;
  notify_desktop: boolean;
  booking_mode: BookingMode;
  status: WatchlistStatus;
  expires_at: string | null;
  auto_purchase_opt_in: boolean;
  matched_movie_id: string | null;
  matched_movie_title: string | null;
  match_confidence: number;
  created_at: string;
  updated_at: string;
}

export interface BookingRecord {
  id: string;
  watchlist_id: string | null;
  movie_id?: string;
  venue_id?: string;
  provider_id: string;
  mode: BookingMode;
  state: string;
  movie_title: string;
  venue_name: string;
  show_id: string;
  show_date: string;
  show_time: string;
  show_format: string;
  seat_labels: string[];
  seat_category: string;
  ticket_count: number;
  total_price_paisa: number;
  total_price_display: string;
  checkout_url: string;
  provider_reference: string | null;
  failure_reason: string | null;
  is_simulated: boolean;
  state_history: Array<{ from: string; to: string; at: string; note: string }>;
  created_at: string;
  updated_at: string;
}

export interface HealthResponse {
  status: string;
  timezone: string;
  memory_mb: number;
  cpu_percent: number;
  telegram_enabled: boolean;
  monitor: {
    running: boolean;
    uptime_seconds: number;
    provider: ProviderCapabilities;
    total_polls: number;
    total_requests: number;
    total_errors: number;
    total_detections: number;
    last_poll_at: string | null;
    last_provider_latency_ms: number | null;
    last_processing_latency_ms: number | null;
    last_error: string | null;
    schema_drift_detected: boolean;
    auth_expired: boolean;
    emergency_stop: boolean;
    circuit_breaker: {
      state: string;
      consecutive_failures: number;
      cooldown_remaining_seconds: number;
    };
    catalogue_counts: {
      venues: number;
      movies: number;
      now_showing: number;
      upcoming: number;
      shows: number;
      visibility_horizon_days: number | null;
    };
    detected_releases: Array<{
      detected_at: string;
      movie_title: string;
      venue_name: string;
      show_date: string;
      show_time: string;
      seats: string[];
      total_price_display: string;
      state: string;
      is_simulated: boolean;
    }>;
  };
}
