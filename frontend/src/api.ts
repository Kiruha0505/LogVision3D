export type Cluster = {
  id: string;
  title: string;
  hint: string;
  explanation?: {method:"rule"|"keywords";matched:number;templates:number};
  words: { word: string; weight: number }[];
  count: number;
  xyz: [number, number, number];
  points?: number[][];
  services: Record<string, number>;
  levels: Record<string, number>;
  priority: number;
  score: number;
  factors?: Record<string, number>;
  rate_comparison?: { recent: number; previous: number; seconds: number };
  growth: number;
  trend: number[];
  first: number;
  last: number;
};
export type Stats = {
  clusters: number;
  noise: number;
  silhouette: number | null;
  ms: number;
};
export type Metrics = {
  semantic: Stats;
  projected: Stats;
  templates: number;
  projection_ms: number;
  total_ms: number;
  encoded: number;
};
export type Snapshot = {
  stamp: number;
  clusters: Cluster[];
  services: string[];
  anomalies: Cluster | null;
  metrics: Metrics;
  omitted: number;
  coverage_known: boolean;
  critical_events: number | null;
  critical_outside: number | null;
  important_services: string[];
  error?: string;
  refresh: number;
};
export type Row = {
  id: string;
  ts: number;
  level: string;
  service: string;
  message: string;
  metadata: Record<string, string>;
  xyz?: [number, number, number];
};
export type Demo = {
  live?: boolean; last?: string | null;
  mode: string;
  paused: boolean;
  rate: number;
  scenarios: Record<string, string>;
};
export type HistoryItem = Metrics & { stamp: number; items: number };
export const colors = ["#92a7ff", "#ff7487", "#ff9943", "#f6d05c", "#41c9fc"];
export const priority = [
  "Аномалия",
  "Критический",
  "Высокий",
  "Средний",
  "Низкий",
];
export const num = (n: number) => n.toLocaleString("ru-RU");
export const clock = (ts: number) => new Date(ts).toLocaleTimeString("ru-RU");
export const mainService = (c: Cluster) => Object.keys(c.services)[0];
export const tint = (c: Cluster) => colors[c.id === "noise" ? 0 : c.priority];
export type Account = {
  id: string;
  username: string;
  home: string | null;
  role: "admin" | "developer" | "observer";
};
let identity = "";
export function identify(id: string) {
  identity = id;
}
export function templateKey() {
  return "logvision.charts.v1." + identity;
}
export async function request(url: string, options: RequestInit = {}) {
  const headers = new Headers(options.headers);
  headers.set("X-LogVision", "1");
  if (identity) headers.set("X-Account", identity);
  const res = await fetch(url, { ...options, headers, cache: "no-store" });
  if (res.status === 401 && identity && headers.get("X-Account") === identity)
    window.dispatchEvent(new Event("lv-expired"));
  return res;
}
export async function api<T>(url: string, body?: unknown): Promise<T> {
  const res = await request(
    "/api/v1" + url,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  if (!res.ok)
    throw Error(
      res.status === 503
        ? "Ожидание первого анализа…"
        : "Ошибка API " + res.status,
    );
  return res.json();
}
