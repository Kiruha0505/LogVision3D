import { useEffect, useState } from "react";
import { api, clock, num } from "./api";
import { Logs } from "./Panels";
import "./activity.css";

const levels = ["INFO", "WARN", "ERROR", "CRITICAL"] as const;
const colors = ["#427cc2", "#dbac54", "#cf5e32", "#ab2246"];
type Series = Partial<Record<(typeof levels)[number], number[]>>;
type Report = {
  stamp: number;
  minutes: number;
  step: number;
  series: Record<string, Series>;
};
const sum = (ns: number[]) => ns.reduce((a, b) => a + b, 0);
const indices = Array.from({ length: 30 }, (_, i) => i);
const percent = (n: number, total: number) =>
  total ? num(Math.round((1000 * n) / total) / 10) + " %" : "—";
const time = (ts: number) => clock(ts).slice(0, 5);
const dateTime = (ts: number) =>
  new Date(ts).toLocaleString("ru-RU", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
function values(groups: Series[], i: number) {
  return levels.map((level) => sum(groups.map((g) => g[level]?.[i] ?? 0)));
}
function totals(groups: Series[], offset: number) {
  return levels.map((level) =>
    sum(groups.map((g) => sum(g[level]?.slice(offset, offset + 30) ?? []))),
  );
}
function summary(ns: number[]) {
  const errors = ns[2] + ns[3];
  return [num(sum(ns)), num(errors), num(ns[3]), percent(errors, sum(ns))];
}

function Difference({current, previous, index}:{
  current:number[]; previous:number[]; index:number;
}) {
  if (!sum(previous) || !sum(current)) return null;
  const value = (ns:number[]) => [sum(ns),ns[2]+ns[3],ns[3],100*(ns[2]+ns[3])/sum(ns)][index];
  const change = Math.round((value(current)-value(previous))*10)/10;
  return <span className={"ar-delta " + (!index || !change ? "" : change>0 ? "up" : "down")}
    title="Разница с предыдущим периодом">
    {change>0?"+":""}{num(change)}{index===3?" п. п.":""}
  </span>;
}

export default function ActivityReport({ stamp }: { stamp: number }) {
  const [minutes, setMinutes] = useState(60);
  const [service, setService] = useState("");
  const [errors, setErrors] = useState(true);
  const [report, setReport] = useState<Report>();
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [compare, setCompare] = useState(true);
  const [view, setView] = useState<"total" | "growth" | "heat">("total");
  const [hover, setHover] = useState<number>();
  const [detail, setDetail] = useState<{
    end: number;
    service: string;
    data: Report;
  }>();
  const endStamp = detail?.data.stamp ?? stamp;
  useEffect(() => {
    if (detail) return;
    let alive = true;
    api<Report>("/activity?stamp=" + endStamp + "&minutes=" + minutes)
      .then((data) => {
        if (alive) {
          setReport(data);
          setFailed(false);
        }
      })
      .catch(() => {
        if (alive) setFailed(true);
      });
    return () => {
      alive = false;
    };
  }, [minutes, endStamp, retry, detail]);
  const data = detail?.data ?? report;
  const entries = Object.entries(data?.series ?? {});
  const groups = entries
    .filter(([s]) => !service || s === service)
    .map(([, g]) => g);
  const current = totals(groups, 30),
    previous = totals(groups, 0);
  const count = (ns: number[]) => (errors ? ns[2] + ns[3] : sum(ns));
  const bars = indices.map((i) => values(groups, i + 30));
  const earlier = indices.map((i) => values(groups, i));
  const baseline = earlier.map(count);
  const peak = Math.max(...bars.map(count));
  const maximum = Math.max(1, peak, ...(compare ? baseline : []));
  const unit = 10 ** Math.floor(Math.log10(maximum / 4));
  const step = Math.max(1, unit * [1, 2, 2.5, 5, 10].find(n => 4 * unit * n >= maximum)!);
  const top = 4 * Math.ceil(step);
  const rank = entries
    .map(([name, g]) => {
      const cells = indices.map((i) => count(values([g], i + 30)));
      const total = sum(cells), before = count(totals([g], 0));
      return { name, cells, total, before, change: total - before };
    })
    .sort((a, b) => (view === "growth" ? b.change - a.change : 0)
      || b.total - a.total || a.name.localeCompare(b.name));
  const maxTotal = rank.reduce((m, r) => Math.max(m, r.total, r.before), 1);
  const maxCell = rank.reduce((m, r) => Math.max(m, ...r.cells), 1);
  const start = (data?.stamp ?? 0) - minutes * 60000;
  const edge = (i: number) => start + i * (data?.step ?? 0);
  const span = (i: number) => clock(edge(i)) + "–" + clock(edge(i + 1));
  const focus = hover ?? bars.findIndex((b) => count(b) === peak);
  const label = errors ? "Ошибки" : "Все события";
  function inspect(i: number, name = service) {
    if (!data) return;
    setDetail({ end: edge(i + 1), service: name, data });
    requestAnimationFrame(() => document.querySelector(".activity-report .ar-detail")?.scrollIntoView({block:"start"}));
  }
  function clear() {
    setDetail(undefined);
    setHover(undefined);
  }
  const stepLabel = data && data.step < 60000 ? "30 с" : (data?.step ?? 0) / 60000 + " мин";
  const delta = (n: number) => (n > 0 ? "+" : "") + num(n);
  const series = errors ? "ошибок" : "событий";
  const color = errors ? "#ad3050" : "#14634e";
  function curve(rows: number[][], prior: boolean) {
    // A missing log interval is different from an interval with zero errors.
    const path = rows.map((row, i) => !sum(row) ? "" :
      (i && sum(rows[i - 1]) ? "L" : "M") + (i + .5) + " " + (100 - count(row) * 100 / top)
    ).join(" ");
    return <svg viewBox="0 0 30 100" preserveAspectRatio="none" aria-hidden="true">
      <path d={path} fill="none" stroke={prior ? "#79868e" : color}
        strokeWidth={prior ? 1.8 : 2.6} strokeDasharray={prior ? "5 4" : undefined}
        vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>;
  }
  return (
    <div className="activity-report">
      <div className="ar-line">
        <div className="ar-tabs">
          {[15, 60, 360, 1440].map((n, i) => (
            <button
              key={n}
              aria-pressed={minutes === n}
              onClick={() => {
                clear();
                setMinutes(n);
              }}
            >
              {["15 мин", "1 час", "6 часов", "24 часа"][i]}
            </button>
          ))}
        </div>
        <select
          aria-label="Сервис аналитики"
          value={service}
          onChange={(e) => {
            clear();
            setService(e.target.value);
          }}
        >
          <option value="">Все сервисы</option>
          {[
            ...new Set([
              ...Object.keys(data?.series ?? {}),
              ...(service ? [service] : []),
            ]),
          ]
            .sort()
            .map((s) => (
              <option key={s}>{s}</option>
            ))}
        </select>
        {data?.minutes === minutes && (
          <small>
            {dateTime(start)} — {dateTime(data.stamp)}
          </small>
        )}
      </div>
      {failed && (
        <p role="alert">
          Обновить данные не удалось.{" "}
          <button onClick={() => setRetry((x) => x + 1)}>Повторить</button>
        </p>
      )}
      {!data || data.minutes !== minutes ? (
        !failed && <p>Загружаем статистику…</p>
      ) : (
        <>
          <div className="ar-kpis">
            {summary(current).map((v, i) => (
              <div key={i}>
                <small>
                  {
                    [
                      "События",
                      "Ошибки и критические",
                      "Критические",
                      "Доля ошибок в логах",
                    ][i]
                  }
                </small>
                <strong>{v}</strong>
                <Difference current={current} previous={previous} index={i}/>
                <small>
                  Ранее {sum(previous) ? summary(previous)[i] : "—"}
                </small>
              </div>
            ))}
          </div>
          <small>
            Сравнение с предыдущим периодом той же длины ·{" "}
            {dateTime(start - minutes * 60000)} — {dateTime(start)}. Ошибки
            включают ERROR и CRITICAL.
            {bars.some((b) => !sum(b)) ||
            indices.some((i) => !sum(values(groups, i)))
              ? " Разрывы линий означают отсутствие записей. Сравнение может быть неполным."
              : ""}
          </small>
          <div className="ar-grid">
            <section className="card ar-plot">
              <div className="ar-line">
                <h2>Динамика {series}</h2>
                <div className="ar-tabs">
                  {[true, false].map(flag => <button key={String(flag)}
                    aria-pressed={errors === flag} onClick={() => { clear(); setErrors(flag); }}>
                    {flag ? "Ошибки" : "Все события"}
                  </button>)}
                </div>
              </div>
              <div className="ar-legend">
                <span><i style={{borderColor: color}}/>За {stepLabel}</span>
                <label><input type="checkbox" checked={compare} onChange={e => setCompare(e.target.checked)}/>
                  <i/>Предыдущий период</label>
              </div>
              <div className="ar-chart ar-trend" onMouseLeave={() => setHover(undefined)}>
                {[0,1,2,3,4].map(y => <div key={y} className="ar-guide" style={{bottom: y*25+"%"}}>
                  <small>{num(y*top/4)}</small>
                </div>)}
                {compare && curve(earlier,true)}
                {curve(bars,false)}
                {bars.map((row,i) => <button key={i}
                  aria-label={span(i)+" · "+label+" "+(sum(row) ? count(row) : "нет записей")}
                  onFocus={() => setHover(i)} onBlur={() => setHover(undefined)}
                  onMouseEnter={() => setHover(i)} onClick={() => inspect(i)}
                  className={focus===i && (peak || hover!==undefined) ? "ar-cursor" : ""}>
                  {compare && sum(earlier[i])>0 && <i style={{bottom: baseline[i]*100/top+"%",background:"#79868e"}}/>}
                  {sum(row)>0 && <i style={{bottom: count(row)*100/top+"%",background:color}}/>}
                </button>)}
              </div>
              <div className="ar-times">
                {[0,10,20,30].map(i => <small key={i}>{time(edge(i))}</small>)}
              </div>
              <div className="ar-readout" aria-live="polite">
                {!peak && hover===undefined ? (sum(current) ? "Ошибок за период нет" : "За период нет записей") : <>
                  {hover===undefined ? "Пик · " : ""}{span(focus)} · <b>{sum(bars[focus]) ? num(count(bars[focus])) : "нет записей"}</b>
                  {compare && <> · ранее {sum(earlier[focus]) ? num(baseline[focus]) : "нет записей"}</>}
                </>}
              </div>
              <small>Нажмите на интервал, чтобы открыть журнал.</small>
            </section>
            <section className="card ar-levels">
              <h2>Уровни событий</h2>
              <small>Доля от всех записей за период</small>
              {[3,2,1,0].map(i => <div key={levels[i]} className="ar-level">
                <div><strong>{levels[i]}</strong><b>{num(current[i])}</b>
                  <span>{percent(current[i],sum(current))}</span></div>
                <div className="ar-track"><i style={{width:100*current[i]/(sum(current)||1)+"%",background:colors[i]}}/></div>
              </div>)}
            </section>
          </div>
          {detail && (
            <section className="ar-detail">
              <div className="ar-line">
                <h2>
                  {detail.service || "Все сервисы"} · {label} ·{" "}
                  {clock(detail.end - data.step)}–{clock(detail.end)}
                </h2>
                <button onClick={clear}>Закрыть интервал ×</button>
              </div>
              <small>Графики зафиксированы на время просмотра журнала.</small>
              <Logs
                key={detail.end + ":" + detail.service}
                params={new URLSearchParams({
                  seconds: String(data.step / 1000),
                  stamp: String(detail.end),
                  service: detail.service,
                  errors_only: String(errors),
                }).toString()}
                active=""
                compact={false}
                expand={clear}
              />
            </section>
          )}
          <section className="card ar-map">
            <div className="ar-line">
              <h2>{label} по сервисам</h2>
              <div className="ar-tabs">
                {(["total","growth","heat"] as const).map((mode,i) =>
                  <button key={mode} aria-pressed={view===mode} onClick={() => setView(mode)}>
                    {["По числу","По приросту","По времени"][i]}
                  </button>)}
              </div>
            </div>
            <small>{view==="heat" ? "Чем темнее ячейка, тем больше "+series+". Нажмите на неё, чтобы открыть журнал." :
              "Метка на полосе показывает прошлый период. Нажмите на сервис, чтобы отфильтровать сводку."}</small>
            {!rank.length && <p>В обоих периодах нет записей.</p>}
            {view!=="heat" ? <div className="ar-ranking">
              <div className="ar-rank"><span>Сервис</span><span/><span>Сейчас</span><span>Ранее</span><span>Изменение</span></div>
              {rank.map(r => <button key={r.name} className="ar-rank" aria-pressed={service===r.name}
                onClick={() => { clear(); setService(service===r.name ? "" : r.name);
                  document.querySelector(".activity-report")?.scrollIntoView({block:"start"}); }}>
                <strong title={r.name}>{r.name}</strong>
                <span className="ar-track"><i style={{width:100*r.total/maxTotal+"%",background:color}}/>
                  <em style={{left:100*r.before/maxTotal+"%"}}/></span>
                <b>{num(r.total)}</b><span>{num(r.before)}</span>
                <b style={{color:!errors || !r.change ? "inherit" : r.change>0 ? "#a22649" : "#14634e"}}>{delta(r.change)}</b>
              </button>)}
            </div> : <div className="ar-scroll">
              <div className="ar-row">
                <small>Сервис</small>
                <div className="ar-times">
                  {[0, 10, 20, 30].map((i) => (
                    <small key={i}>{time(edge(i))}</small>
                  ))}
                </div>
                <small>Всего</small>
                <small>Ранее</small>
              </div>
              {rank.map((r) => (
                <div key={r.name} className="ar-row">
                  <button
                    title={r.name}
                    aria-pressed={service === r.name}
                    onClick={() => {
                      clear();
                      setService(service === r.name ? "" : r.name);
                    }}
                  >
                    {r.name}
                  </button>
                  <div className="ar-cells">
                    {r.cells.map((n, i) => (
                      <button
                        key={i}
                        title={r.name + " · " + span(i) + " · " + num(n)}
                        aria-label={r.name + " " + span(i) + " " + num(n)}
                        onClick={() => inspect(i, r.name)}
                        style={{
                          backgroundColor: n
                            ? "rgba(" +
                              (errors ? "168,39,68" : "23,106,82") +
                              "," +
                              (0.1 + (0.9 * n) / maxCell) +
                              ")"
                            : "#ecefe9",
                        }}
                      />
                    ))}
                  </div>
                  <b>{num(r.total)}</b>
                  <span>{num(r.before)}</span>
                </div>
              ))}
            </div>}
          </section>
        </>
      )}
    </div>
  );
}
