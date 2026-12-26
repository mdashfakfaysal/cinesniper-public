import sample from "./sample.json";
import type { SeatEvaluation, SeatPreferences } from "../types";

const state = structuredClone(sample);
const monitor = state.health.monitor;
const template = sample.watchlists[0];

// Offline approximation for exploring seat preferences in the static demo.
function evaluate(id: string, p: Partial<SeatPreferences>) {
  const result = (sample.seats as unknown as Record<string, SeatEvaluation>)[id];
  if (!result) throw new Error("Choose a sample screening.");
  const map = result.seat_map;
  const rows = [...new Set(map.seats.map(s => s.row))];
  const columns = Math.max(...map.seats.map(s => s.column));
  const count = p.ticket_count || 2;
  const weights = p.weights ?? {horizontal_center:.3, vertical_distance:.3, adjacency:.15, user_preference:.15, category_value:.1};
  const valid = map.seats.filter(s => s.status === "available" && (!s.wheelchair || p.allow_wheelchair)
    && !p.prohibited_rows?.includes(s.row) && (!p.preferred_categories?.length || p.preferred_categories.includes(s.category)));
  const groups = valid.flatMap((first, i) => {
    const group = valid.slice(i, i + count);
    if (group.length !== count || group.some(s => s.row !== first.row || s.category !== first.category)) return [];
    const adjacent = group.every((s,j) => !j || (s.column === group[j-1].column + 1 &&
      !map.aisle_layout.aisle_after_columns.includes(s.column - 1)));
    const total = group.reduce((sum,s) => sum + s.price_paisa, 0);
    if ((!adjacent && p.require_adjacent !== false) || (p.max_total_budget_paisa && total > p.max_total_budget_paisa)) return [];
    const center = group.reduce((sum,s) => sum+s.column,0)/count;
    const depth = rows.indexOf(first.row)/Math.max(1,rows.length-1);
    const factors = {
      horizontal_center: 100*(1-Math.abs(2*center-columns-1)/columns),
      vertical_distance: 100*(1-Math.abs(depth-(p.ideal_depth_ratio ?? .62))),
      adjacency: adjacent ? 100 : 0,
      user_preference: p.preferred_rows?.includes(first.row) || group.some(s => p.preferred_seats?.includes(s.label)) ? 100 : 50,
      category_value: Math.min(100,4000000/first.price_paisa),
    };
    const score = Object.entries(weights).reduce((sum,[k,w]) => sum+w*factors[k as keyof typeof factors],0)
      / (Object.values(weights).reduce((a,b)=>a+b,0) || 1);
    return [{seat_labels:group.map(s=>s.label),row:first.row,category:first.category,total_price_paisa:total,
      total_price_display:"৳"+(total/100).toLocaleString(),score,is_adjacent:adjacent,
      reasons:[adjacent ? "Together in one row" : "Split group", "Simulated pricing"],score_breakdown:factors}];
  });
  return {...result, recommendations:groups.sort((a,b)=>b.score-a.score).slice(0,5).map((g,i)=>({...g,rank:i+1}))};
}

export function simulate(path: string, init?: RequestInit) {
  const url = new URL(path, location.origin);
  const [, ,key,id] = url.pathname.split("/");
  const q = url.searchParams;
  const body = JSON.parse(String(init?.body ?? "{}"));
  if (key === "shows" && id) return evaluate(id, {
    ticket_count:Number(q.get("ticket_count")), max_total_budget_paisa:Number(q.get("max_budget_bdt"))*100,
    preferred_categories:q.getAll("category"), require_adjacent:q.get("require_adjacent") !== "false",
  });
  if (key === "seats") return evaluate(body.show_id,body.preferences);
  if (key === "watchlists" && init?.method) {
    if (init.method === "DELETE") {
      state.watchlists = state.watchlists.filter(w=>w.id!==id);
      return {deleted:true};
    }
    if (id) return Object.assign(state.watchlists.find(w=>w.id===id)!,body);
    const movie = state.movies.find(m=>m.title===body.movie_title);
    const watch = {...template,...body,id:crypto.randomUUID(),created_at:new Date().toISOString(),
      matched_movie_id:movie?.id,matched_movie_title:movie?.title,match_confidence:movie ? 1 : 0};
    state.watchlists.unshift(watch);
    return watch;
  }
  if (key === "emergency-stop") {
    monitor.emergency_stop = id !== "clear";
    monitor.running = false;
    return {};
  }
  if (key === "monitor") {
    if (monitor.emergency_stop) throw new Error("Clear the emergency stop first.");
    if (id === "poll") {
      monitor.total_polls++;
      monitor.last_poll_at = new Date().toISOString();
    } else monitor.running = id === "start";
    return {running:monitor.running};
  }
  return structuredClone(state[key as keyof typeof state]);
}
