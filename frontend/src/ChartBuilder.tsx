import { useEffect, useState } from "react";
import { Download, Save, Trash2 } from "lucide-react";
import { api, clock, num, templateKey } from "./api";
import { Logs } from "./Panels";
import {
  aggregate,
  download,
  fields,
  initial,
  journal,
  labels,
  metrics,
  slots,
  sum,
  type Config,
  type Cube,
  type Field,
} from "./chartModel";
import "./builder.css";

type Saved = { name: string; config: Config };
function load(): Saved[] {
  try {
    const list = JSON.parse(localStorage.getItem(templateKey()) ?? "[]");
    return list.filter(
      ({ config: c, name }: Saved) =>
        typeof name === "string" &&
        fields.includes(c.group) &&
        Object.hasOwn(metrics, c.metric) &&
        typeof c.text === "string" &&
        fields.every(
          (f) =>
            Array.isArray(c.filters[f]) &&
            c.filters[f].every((v) => typeof v === "string"),
        ),
    );
  } catch {
    return [];
  }
}
const format = (v: number) => num(Math.round(v * 100) / 100);
const date = (v: number) =>
  new Date(v).toLocaleString("ru-RU", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
export function ChartPlot({
  c,
  visible,
  edge,
  all,
  index,
  focus,
  inspect,
}: {
  c: Config;
  visible: ReturnType<typeof aggregate>["rows"];
  edge: (i: number) => number;
  all: number[];
  index: number;
  focus: (index?: number) => void;
  inspect: (i: number) => void;
}) {
  const span = (i: number) => clock(edge(i)) + "–" + clock(edge(i + 1));
  const sums = slots.map((i) => sum(visible.map((r) => r.values[i])));
  const max =
    c.view === "bars"
      ? Math.max(...sums)
      : Math.max(0, ...visible.flatMap((r) => r.values));
  const ceiling =
    c.metric === "share"
      ? 100
      : Math.max(
          c.metric === "count" ? 4 : 0.04,
          Math.ceil(max / (c.metric === "count" ? 4 : 0.04)) *
            (c.metric === "count" ? 4 : 0.04),
        );
  return (
    <>
      <div className="ar-chart" onMouseLeave={() => focus(undefined)}>
        {[0, 1, 2, 3, 4].map((y) => (
          <div key={y} className="ar-guide" style={{ bottom: y * 25 + "%" }}>
            <small>{format((y * ceiling) / 4)}</small>
          </div>
        ))}
        {slots.map((i) => (
          <button
            key={i}
            className={index === i ? "ar-highlight" : ""}
            aria-label={span(i) + " · событий " + all[i]}
            onFocus={() => focus(i)}
            onBlur={() => focus(undefined)}
            onMouseEnter={() => focus(i)}
            onClick={() => inspect(i)}
          >
            {c.view === "bars" &&
              visible.map((r) => (
                <span
                  key={r.name}
                  style={{
                    height: (r.values[i] * 100) / ceiling + "%",
                    background: r.color,
                  }}
                />
              ))}
          </button>
        ))}
        {c.view === "lines" && (
          <svg
            viewBox="0 0 30 100"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            {visible.map((r) => (
              <path
                key={r.name}
                d={r.values
                  .map((v, i) =>
                    c.metric === "share" && !all[i]
                      ? ""
                      : (!i || (c.metric === "share" && !all[i - 1])
                          ? "M"
                          : "L") +
                        (i + 0.5) +
                        " " +
                        (100 - (100 * v) / ceiling) +
                        "l0.001 0",
                  )
                  .join(" ")}
                fill="none"
                stroke={r.color}
                strokeLinejoin="round"
                strokeLinecap="round"
                strokeWidth="2.4"
                vectorEffect="non-scaling-stroke"
              />
            ))}
          </svg>
        )}
      </div>
      <div className="ar-times">
        {[0, 10, 20, 30].map((i) => (
          <small key={i}>{clock(edge(i)).slice(0, 5)}</small>
        ))}
      </div>
    </>
  );
}
export default function ChartBuilder({
  stamp,
  profileAllowed = false,
  panel,
}: {
  stamp: number;
  profileAllowed?: boolean;
  panel?: {
    config: Config;
    title: string;
    apply: (title: string, c: Config) => void;
    cancel: () => void;
  };
}) {
  const [c, set] = useState<Config>(panel?.config ?? initial);
  const [title, setTitle] = useState(panel?.title ?? "");
  const [saved, save] = useState(load),
    [name, rename] = useState(""),
    [note, notify] = useState("");
  const [result, store] = useState<{ data: Cube; query: string }>();
  const [failed, fail] = useState(false),
    [retry, reload] = useState(0);
  const [hover, focus] = useState<number>();
  const [detail, open] = useState<{ index: number; series?: string }>();
  const query = new URLSearchParams({
    minutes: String(c.minutes),
    contains: c.text,
  }).toString();
  const data = result?.query === query ? result.data : undefined;
  useEffect(() => {
    if (detail) return;
    let alive = true;
    const timer = setTimeout(
      () =>
        api<Cube>("/chart?stamp=" + stamp + "&" + query)
          .then((data) => {
            if (alive) {
              store({ data, query });
              fail(false);
            }
          })
          .catch(() => {
            if (alive) fail(true);
          }),
      240,
    );
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [stamp, query, detail, retry]);
  function change(patch: Partial<Config>) {
    set({ ...c, ...patch });
    open(undefined);
    focus(undefined);
    notify("");
  }
  function filter(f: Field, values: string[]) {
    change({ filters: { ...c.filters, [f]: values } });
  }
  function preset(next: Config, title = "") {
    change(next);
    rename(title);
  }
  const [revision, version] = useState<number | null>(null);
  const [pending, busy] = useState(false);
  const path = "/dashboards/templates/me";
  async function profile() {
    busy(true);
    try {
      const library = await api<{revision:number; items:Saved[]}>(path);
      version(library.revision);
      save(library.items);
      notify("");
    } catch {
      notify("Не удалось загрузить шаблоны профиля");
    } finally {
      busy(false);
    }
  }
  async function persist(list: Saved[], message: string) {
    if (revision !== null) {
      if (list.length > 30) return notify("В профиле можно хранить до 30 шаблонов");
      busy(true);
      try {
        const library = await api<{revision:number; items:Saved[]}>(path, {revision, items:list});
        version(library.revision);
        save(library.items);
        notify(message);
      } catch (error) {
        notify(String(error).endsWith("409")
          ? "Шаблоны изменились в другой вкладке. Обновите список перед сохранением."
          : "Не удалось сохранить шаблоны профиля");
      } finally {
        busy(false);
      }
      return;
    }
    try {
      localStorage.setItem(templateKey(), JSON.stringify(list));
      save(list);
      notify(message);
    } catch {
      notify("Браузер не разрешил сохранение");
    }
  }
  const options = {
    topic: data?.titles ?? [],
    service: [...new Set(data?.series.map((r) => r.service))].sort(),
    level: ["INFO", "WARN", "ERROR", "CRITICAL"],
  };
  const { total, rows } = aggregate(
    data ?? { stamp, step: 1, titles: [], series: [] },
    c,
  );
  const visible = rows.slice(0, 10);
  const edge = (i: number) =>
    (data?.stamp ?? stamp) - (30 - i) * (data?.step ?? 0);
  const span = (i: number) => clock(edge(i)) + "–" + clock(edge(i + 1));
  const all = total.slice(30);
  const index = hover ?? detail?.index ?? all.indexOf(Math.max(...all));
  function inspect(i: number, series?: string) {
    open({ index: i, series });
    requestAnimationFrame(() =>
      document
        .querySelector(".builder-detail")
        ?.scrollIntoView({ block: "start" }),
    );
  }
  const match = saved.some((s) => s.name === name.trim());
  return (
    <div className="activity-report builder">
      {panel && (
        <div className="ar-line panel-editor">
          <input
            aria-label="Заголовок панели"
            maxLength={80}
            placeholder="Заголовок панели"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <button className="control" onClick={panel.cancel}>
            Отмена
          </button>
          <button
            className="control db-primary"
            disabled={!title.trim()}
            onClick={() => panel.apply(title.trim(), c)}
          >
            Применить к дашборду
          </button>
        </div>
      )}
      <div className="ar-line">
        {profileAllowed && <>
          <select aria-label="Хранилище шаблонов" disabled={pending}
            value={revision === null ? "local" : "profile"}
            onChange={e=>{
              if(e.target.value==="profile") void profile();
              else {version(null); save(load()); notify("");}
            }}>
            <option value="local">В браузере</option>
            <option value="profile">В профиле</option>
          </select>
          {revision !== null && <button className="control" disabled={pending}
            onClick={profile}>Обновить список</button>}
        </>}
        <select disabled={pending}
          aria-label="Шаблоны графиков"
          value=""
          onChange={(e) => {
            const v = e.target.value;
            if (v === "topics") preset(initial);
            else if (v === "critical")
              preset({
                ...initial,
                group: "service",
                filters: { ...initial.filters, level: ["CRITICAL"] },
                view: "bars",
              });
            else if (v === "mix")
              preset({
                ...initial,
                group: "level",
                filters: { ...initial.filters, level: [] },
                metric: "share",
                view: "bars",
              });
            else if (v) {
              const s = saved[+v];
              preset(s.config, s.name);
            }
          }}
        >
          <option value="" disabled>
            Открыть шаблон
          </option>
          <optgroup label="Быстрый старт">
            <option value="topics">Сравнение тем ошибок</option>
            <option value="critical">Критические по сервисам</option>
            <option value="mix">Состав потока по уровням</option>
          </optgroup>
          {!!saved.length && (
            <optgroup label="Мои графики">
              {saved.map((s, i) => (
                <option key={s.name} value={i}>
                  {s.name}
                </option>
              ))}
            </optgroup>
          )}
        </select>
        <div className="ar-tabs">
          {[15, 60, 360, 1440].map((n, i) => (
            <button
              key={n}
              aria-pressed={c.minutes === n}
              onClick={() => change({ minutes: n })}
            >
              {["15 мин", "1 час", "6 часов", "24 часа"][i]}
            </button>
          ))}
        </div>
        <small>{data && date(edge(0)) + " — " + date(edge(30))}</small>
      </div>
      <div className="builder-body">
        <aside className="card">
          <div className="ar-line">
            <h2>Настройки</h2>
            <button onClick={() => preset(initial)}>Сбросить</button>
          </div>
          <label>
            Группировать по
            <select
              value={c.group}
              onChange={(e) => change({ group: e.target.value as Field })}
            >
              {fields.map((f) => (
                <option key={f} value={f}>
                  {labels[f]}
                </option>
              ))}
            </select>
          </label>
          <label>
            Показатель
            <select
              value={c.metric}
              onChange={(e) =>
                change({ metric: e.target.value as Config["metric"] })
              }
            >
              {Object.entries(metrics).map(([v, t]) => (
                <option value={v} key={v}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <label>
            Фрагмент сообщения
            <input
              type="search"
              maxLength={120}
              placeholder="Например, timeout"
              value={c.text}
              onChange={(e) => change({ text: e.target.value })}
            />
          </label>
          {fields.map((f) => {
            const list = c.filters[f];
            return (
              <details key={f} open={f === "topic"}>
                <summary>
                  {labels[f]} · {list.length || "Все"}
                </summary>
                <div className="builder-options">
                  <button
                    aria-pressed={!list.length}
                    onClick={() => filter(f, [])}
                  >
                    Все
                  </button>
                  {[...new Set([...options[f], ...list])].map((v) => (
                    <button
                      key={v}
                      aria-pressed={list.includes(v)}
                      onClick={() =>
                        filter(
                          f,
                          list.includes(v)
                            ? list.filter((x) => x !== v)
                            : [...list, v],
                        )
                      }
                    >
                      {v}
                    </button>
                  ))}
                </div>
              </details>
            );
          })}
          <small>
            В одной группе достаточно одного совпадения. Между группами
            действуют все условия.
          </small>
        </aside>
        <section className="card builder-plot">
          <div className="ar-line">
            <h2>
              {labels[c.group]} · {metrics[c.metric].toLowerCase()}
            </h2>
            <div className="ar-tabs">
              <button
                aria-pressed={c.view === "lines"}
                onClick={() => change({ view: "lines" })}
              >
                Линии
              </button>
              <button
                aria-pressed={c.view === "bars"}
                onClick={() => change({ view: "bars" })}
              >
                Столбцы
              </button>
            </div>
            <button
              disabled={!data || !rows.length}
              onClick={() => data && download(data, c, rows)}
            >
              <Download />
              CSV
            </button>
          </div>
          <div className="builder-tags">
            {fields.flatMap((f) =>
              c.filters[f].map((v) => (
                <button
                  key={f + v}
                  title={"Убрать фильтр · " + labels[f]}
                  onClick={() =>
                    filter(
                      f,
                      c.filters[f].filter((x) => x !== v),
                    )
                  }
                >
                  {v} ×
                </button>
              )),
            )}
          </div>
          {failed && (
            <p role="alert">
              Данные не обновились.{" "}
              <button onClick={() => reload(retry + 1)}>Повторить</button>
            </p>
          )}
          {!data ? (
            !failed && <p>Загружаем данные…</p>
          ) : (
            <>
              <div className="ar-line">
                <small>
                  Событий за период <b>{num(sum(all))}</b> · ранее{" "}
                  {num(sum(total.slice(0, 30)))}
                </small>
                <small>
                  Шаг{" "}
                  {data.step === 30000 ? "30 сек" : data.step / 60000 + " мин"}
                </small>
              </div>
              {!sum(all) && (
                <p>
                  За этот период совпадений нет. Измените фильтры или увеличьте
                  интервал.
                </p>
              )}
              {rows.length > visible.length && (
                <p>
                  Показаны 10 крупнейших групп из {rows.length}. В CSV входят
                  все группы.
                </p>
              )}
              {c.metric === "share" && (
                <small>
                  Доля от всех отфильтрованных событий в каждом интервале. Без
                  событий доля не определена.
                </small>
              )}
              {sum(all) > 0 && (
                <>
                  <ChartPlot
                    {...{ c, visible, edge, all, index, focus, inspect }}
                  />
                  <div className="ar-readout">
                    {hover === undefined && !detail
                      ? "Пик по числу событий · "
                      : ""}
                    {span(index)} · <b>{num(all[index])}</b> событий
                  </div>
                  <small>
                    Нажмите на график для просмотра интервала или на строку ниже
                    для разбора одной группы.
                  </small>
                </>
              )}
              {!!rows.length && (
                <div className="builder-table">
                  <div>
                    <span>Группа</span>
                    <span>
                      {c.metric === "share"
                        ? "Доля, %"
                        : c.metric === "rate"
                          ? "В минуту"
                          : "Интервал"}
                    </span>
                    <span>Всего</span>
                    <span>Ранее</span>
                  </div>
                  {visible.map((r) => (
                    <button key={r.name} onClick={() => inspect(index, r.name)}>
                      <span>
                        <i style={{ background: r.color }} />
                        {r.name}
                      </span>
                      <b>
                        {c.metric === "share" && !all[index]
                          ? "—"
                          : format(r.values[index])}
                      </b>
                      <span>{num(r.now)}</span>
                      <span>{num(r.before)}</span>
                    </button>
                  ))}
                </div>
              )}
              <small>
                «Всего» и «Ранее» — количество событий за выбранный и предыдущий
                периоды. Пропуски в сборе могут снижать значения.
              </small>
            </>
          )}
        </section>
      </div>
      {detail && data && (
        <div className="builder-detail ar-detail">
          <div className="ar-line">
            <h2>
              {detail.series ?? "Вся выборка"} · {date(edge(detail.index))} —{" "}
              {clock(edge(detail.index + 1))}
            </h2>
            <button onClick={() => open(undefined)}>Закрыть интервал ×</button>
          </div>
          <small>График зафиксирован до закрытия интервала.</small>
          <Logs
            key={detail.index + ":" + detail.series}
            params={journal(data, c, detail.index, detail.series)}
            active=""
            compact={false}
            expand={() => open(undefined)}
          />
        </div>
      )}
      {!panel && (
        <div className="card builder-save">
          <div className="ar-line">
            <input
              placeholder="Название графика"
              aria-label="Название графика"
              value={name}
              onChange={(e) => {
                rename(e.target.value);
                notify("");
              }}
              maxLength={64}
            />
            <button
              className="control"
              disabled={pending || !name.trim()}
              onClick={() =>
                persist(
                  [
                    { name: name.trim(), config: c },
                    ...saved.filter((s) => s.name !== name.trim()),
                  ],
                  "Сохранено в «Мои графики»",
                )
              }
            >
              <Save />
              {match ? "Обновить шаблон" : "Сохранить шаблон"}
            </button>
            {match && (
              <button disabled={pending}
                onClick={() => {
                  persist(
                    saved.filter((s) => s.name !== name.trim()),
                    "Шаблон удалён",
                  );
                  rename("");
                }}
              >
                <Trash2 />
                Удалить шаблон
              </button>
            )}
            <small role="status">
              {pending ? "Синхронизация…" : note || (revision === null ? "Настройки сохраняются только в этом браузере." : "В профиле сохраняются настройки и текст фильтра. Не вводите секреты.")}
            </small>
          </div>
        </div>
      )}
      <small>
        Темы определены по шаблонам часового снимка SBERT. Для обоих периодов
        используется один словарь. INFO и неизвестные шаблоны попадают в «Без
        темы». Группы с одинаковым названием объединены.
      </small>
    </div>
  );
}
