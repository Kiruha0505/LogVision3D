export type Field = "topic" | "service" | "level";
export type Config = {
  group: Field;
  minutes: number;
  metric: "count" | "rate" | "share";
  view: "lines" | "bars";
  filters: Record<Field, string[]>;
  text: string;
};
export type Cube = {
  stamp: number;
  step: number;
  titles: string[];
  series: { service: string; level: string; topic: number; counts: number[] }[];
};
export const initial: Config = {
  group: "topic",
  minutes: 60,
  metric: "count",
  view: "lines",
  filters: { service: [], topic: [], level: ["ERROR", "CRITICAL"] },
  text: "",
};
export const fields: Field[] = ["topic", "service", "level"];
export const labels = {
  topic: "Темы ошибок",
  service: "Сервисы",
  level: "Уровни",
};
export const metrics = {
  count: "Число событий",
  rate: "Событий в минуту",
  share: "Доля в выборке, %",
};
export const slots = Array.from({ length: 30 }, (_, i) => i);
export const sum = (values: number[]) => values.reduce((a, b) => a + b, 0);
export const palette = [
  "#12654f",
  "#b43150",
  "#4265b4",
  "#c4770b",
  "#7950a1",
  "#108397",
  "#8a513b",
  "#657b1b",
  "#ce5789",
  "#485963",
];
export function aggregate(data: Cube, c: Config) {
  const map = new Map<string, number[]>(),
    total = Array<number>(60).fill(0);
  for (const row of data.series) {
    const attrs = { ...row, topic: data.titles[row.topic] };
    if (
      fields.some(
        (f) => c.filters[f].length && !c.filters[f].includes(attrs[f]),
      )
    )
      continue;
    const name = attrs[c.group];
    const counts = map.get(name) ?? Array<number>(60).fill(0);
    row.counts.forEach((v, i) => {
      counts[i] += v;
      total[i] += v;
    });
    map.set(name, counts);
  }
  const measure = (n: number, i: number) =>
    c.metric === "rate"
      ? (n * 60000) / data.step
      : c.metric === "share"
        ? (100 * n) / (total[i] || 1)
        : n;
  const rows = Array.from(map, ([name, counts]) => ({
    name,
    counts,
    now: sum(counts.slice(30)),
    before: sum(counts.slice(0, 30)),
  })).sort((a, b) => b.now - a.now || a.name.localeCompare(b.name));
  // Stable colours across refreshes even if two series trade positions.
  const names = rows.map((r) => r.name).sort();
  return {
    total,
    rows: rows.map((r) => ({
      ...r,
      color: palette[names.indexOf(r.name) % palette.length],
      values: r.counts.slice(30).map((v, i) => measure(v, i + 30)),
    })),
  };
}
export function journal(data: Cube, c: Config, i: number, series?: string) {
  const params = new URLSearchParams({
    stamp: String(data.stamp - (29 - i) * data.step),
    seconds: String(data.step / 1000),
    dictionary: String(data.stamp),
    contains: c.text,
  });
  for (const field of fields) {
    const selected =
      field === c.group && series !== undefined ? [series] : c.filters[field];
    for (const v of selected)
      params.append(
        field + "s",
        field === "topic" ? String(data.titles.indexOf(v)) : v,
      );
  }
  return params.toString();
}
export function download(
  data: Cube,
  c: Config,
  rows: ReturnType<typeof aggregate>["rows"],
) {
  const csv = (s: string) =>
    '"' + (/^[=+@\-\s]/.test(s) ? "'" : "") + s.replaceAll('"', '""') + '"';
  const records = [
    "Начало UTC;Конец UTC;" +
      labels[c.group] +
      ";События;" +
      metrics[c.metric] +
      ";События ранее",
  ];
  for (const row of rows)
    for (const i of slots) {
      const end = data.stamp - (29 - i) * data.step;
      records.push(
        [
          new Date(end - data.step).toISOString(),
          new Date(end).toISOString(),
          csv(row.name),
          row.counts[i + 30],
          +row.values[i].toFixed(4),
          row.counts[i],
        ].join(";"),
      );
    }
  const url = URL.createObjectURL(
    new Blob(["\uFEFF" + records.join("\r\n")], {
      type: "text/csv;charset=utf-8",
    }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "logvision-" + c.group + "-" + data.stamp + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
