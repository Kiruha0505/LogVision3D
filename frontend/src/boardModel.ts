import { initial, type Config } from "./chartModel";
import { request } from "./api";

export type Panel = {
  id: string;
  title: string;
  config: Config;
  x: number;
  y: number;
  w: number;
  h: number;
};
export type Board = {
  name: string;
  panels: Panel[];
  id?: string;
  revision?: number;
  updated?: string;
  role?: "owner" | "viewer" | "editor" | "legacy" | "manager";
  author?: string | null;
};
export type Info = Required<Omit<Board, "panels">>;
export const sorted = (a: Panel, b: Panel) => a.y - b.y || a.x - b.x;
const overlaps = (a: Panel, b: Panel) =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
export function arrange(list: Panel[], p: Panel) {
  const old = list.find((q) => q.id === p.id);
  const placed = [p];
  for (const item of list.filter((q) => q.id !== p.id).sort(sorted)) {
    let q = { ...item };
    if (
      old &&
      q.x === p.x &&
      q.y === p.y &&
      q.w === p.w &&
      q.h === p.h &&
      !overlaps(old, p)
    )
      q = { ...q, x: old.x, y: old.y };
    for (let hit; (hit = placed.find((r) => overlaps(r, q))); )
      q.y = hit.y + hit.h;
    if (q.y > 300) return list;
    placed.push(q);
  }
  return placed.sort(sorted);
}
export function fresh(panels: Panel[], source?: Panel): Panel {
  const p = {
    id: crypto.randomUUID(),
    title: source?.title.slice(0, 70) + " · копия",
    config: source?.config ?? initial,
    w: source?.w ?? 6,
    h: source?.h ?? 4,
    x: 0,
    y: 0,
  };
  if (!source) p.title = "График " + (panels.length + 1);
  for (p.y = 0; p.y <= 300; p.y++)
    for (p.x = 0; p.x + p.w <= 12; p.x++) {
      if (!panels.some((q) => overlaps(p, q))) return p;
    }
  throw new Error("Нет места");
}
export function example(): Board {
  const a = { ...fresh([]), title: "Ошибки по темам" };
  const b = {
    ...fresh([a]),
    title: "Критические по сервисам",
    config: {
      ...initial,
      group: "service" as const,
      view: "bars" as const,
      filters: { ...initial.filters, level: ["CRITICAL"] },
    },
  };
  return { name: "Рабочий обзор", panels: [a, b] };
}
export async function server<T>(
  path = "",
  method = "GET",
  board?: Board | { home: string | null } | { username: string; role: string },
): Promise<T> {
  const res = await request("/api/v1/dashboards" + path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: board
      ? JSON.stringify(
          "panels" in board
            ? { name: board.name.trim(), panels: board.panels }
            : board,
        )
      : undefined,
  });
  if (!res.ok) {
    const detail = (await res.json().catch(() => ({}))).detail;
    if (typeof detail === "string") throw new Error(detail);
    if (res.status === 409)
      throw new Error(
        "Дашборд изменён или удалён другим пользователем. Сохраните копию или загрузите актуальную версию.",
      );
    if (res.status === 422)
      throw new Error(
        "Проверьте название, размеры панелей и ограничения фильтров.",
      );
    throw new Error(
      res.status === 404
        ? "Дашборд удалён. Обновите список."
        : "Сервер недоступен. Повторите попытку.",
    );
  }
  return res.json();
}
