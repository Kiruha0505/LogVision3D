import { useEffect, useState, useRef, useId } from "react";
import {
  ArrowRight,
  ChevronRight,
  ChevronLeft,
  Clock3,
  Search,
  Pause,
  Play,
  X,
  Check,
} from "lucide-react";
import {
  api,
  clock,
  num,
  tint,
  priority,
  mainService,
  type Cluster,
  type Demo,
  type Row,
  type Metrics,
  type HistoryItem,
} from "./api";

export function Spark({
  values,
  color,
  large = false,
}: {
  values: number[];
  color: string;
  large?: boolean;
}) {
  const max = Math.max(1, ...values);
  const pts = values
    .map((v, i) =>
      [(i / (values.length - 1)) * 150, 36 - (v / max) * 33].join(","),
    )
    .join(" ");
  return (
    <svg
      className={large ? "graph" : "spark"}
      viewBox="0 0 150 40"
      preserveAspectRatio="none"
      aria-label="Динамика событий"
    >
      <polygon
        points={"0,40 " + pts + " 150,40"}
        fill={color}
        fillOpacity={0.11}
      />
      <polyline
        points={pts}
        fill="none"
        stroke={color}
        strokeLinejoin="round"
        strokeWidth={large ? 2 : 1.55}
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

export function List({
  order, sort,
  items,
  pick,
  anomalies,
}: {
  order: string;
  sort: (order:string)=>void;
  items: Cluster[];
  pick: (id: string) => void;
  anomalies: Cluster | null;
}) {
  return (
    <aside className="card side">
      <div className="section-title">
        <h2>
          Кластеры <em>{items.length}</em>
        </h2>
        <select className="sort-order" aria-label="Порядок кластеров" value={order} onChange={e=>sort(e.target.value)}>
          <option value="priority">По приоритету</option>
          <option value="count">По числу событий</option>
          <option value="last">Сначала свежие</option>
        </select>
      </div>
      <div className="incidents">
        {items.map((c) => (
          <button key={c.id} onClick={() => pick(c.id)} className="incident">
            <div
              className={"badge p"+c.priority}
            >
              P{c.priority}
            </div>
            <div className="title">
              <strong>{c.title}</strong>
              <small>
                {mainService(c)}
                {Object.keys(c.services).length > 1
                  ? " +" + (Object.keys(c.services).length - 1)
                  : ""}
              </small>
            </div>
            <span className="list-info">Балл {c.score} / 100</span>
            <span className="list-info">Последнее · {clock(c.last)}</span>
            <Spark values={c.trend} color={["","#c12f49","#b95312","#937007","#117c95"][c.priority]} />
            <b>{num(c.count)}</b>
            <ChevronRight size={14} />
          </button>
        ))}
        {!items.length && (
          <p className="quiet">Нет групп для выбранного фильтра</p>
        )}
      </div>
      <button
        className="anomaly"
        disabled={!anomalies}
        onClick={() => pick("noise")}
      >
        <span>✦</span> Аномалии <b>{num(anomalies?.count || 0)}</b>
        <ChevronRight size={15} />
      </button>
    </aside>
  );
}

function Examples({id, params}: {id:string; params:string}) {
  const [examples,setExamples] = useState<Row[]>([]);
  const [chosen,setChosen] = useState<Row>();
  const [failed,setFailed] = useState(false);
  useEffect(()=>{
    let active=true;
    const url="/clusters/"+id+"/logs?"+params+"&limit=1";
    Promise.all([api<Row[]>(url+"&oldest=true"),api<Row[]>(url+"&typical=true")])
      .then(([first,typical])=>{
        if(active){
          setFailed(false);
          setExamples([first[0],typical[0]].filter(Boolean));
        }
      }).catch(()=>{if(active)setFailed(true)});
    return ()=>{active=false};
  },[id,params]);
  return <section className="examples">
    {failed?<p>Не удалось загрузить примеры</p>:examples.map((row,index)=>
      <button key={index} onClick={()=>setChosen(row)}>
        <small>{index===0?"Первое в интервале":"Частая формулировка"} · {clock(row.ts)}</small>
        <span>{row.message.split(" | request_id=")[0]}</span>
      </button>)}
    {chosen&&<EventCard chosen={chosen} close={()=>setChosen(undefined)}/>}
  </section>;
}

export function Details({
  c,
  extra,
  params,
  back,
  open,
}: {
  c: Cluster;
  extra?: React.ReactNode;
  params: string;
  back: () => void;
  open: () => void;
}) {
  return (
    <aside className="card side">
      <div className="section-title">
        <button onClick={back}>
          <ChevronLeft />
          Кластеры
        </button>
        <small>
          {c.id === "noise" ? "Вне групп" : "Приоритет " + c.score + " / 100"}
        </small>
      </div>
      <div className="details">
        <div className="line">
          <i style={{ background: tint(c) }} />
          <small style={{ color: tint(c) }}>
            {c.id === "noise" ? "Аномалии" : priority[c.priority]}
          </small>
          <b>{num(c.count)} событий</b>
        </div>
        <h2>{c.title}</h2>
        {extra}
        <div className="chips">
          {Object.entries(c.services).map(([s, n]) => (
            <span key={s}>
              {s} · {num(n)}
            </span>
          ))}
        </div>
        <Spark values={c.trend} color={tint(c)} large />
        <div className="line">
          <small>От {clock(c.first)}</small>
          <small>До {clock(c.last)}</small>
        </div>
        <div className="levels">
          {Object.entries(c.levels).map(([s, n]) => (
            <span key={s} className={s}>
              {s} {num(n)}
            </span>
          ))}
        </div>
        <Examples key={c.id} id={c.id} params={params}/>
        <h3>Что проверить</h3>
        {c.explanation && <small className="hint-source">
          {c.explanation.method === "rule"
            ? "Правило совпало с " + c.explanation.matched + " из " + c.explanation.templates + " шаблонов группы в часовом снимке."
            : "Тема по ключевым словам. Для этой группы доступна общая рекомендация."}
        </small>}
        <p>{c.hint}</p>
        {c.rate_comparison && <p className="rate-note">
          За последние {c.rate_comparison.seconds} с зарегистрировано {num(c.rate_comparison.recent)} событий.
          За предыдущие {c.rate_comparison.seconds} с — {num(c.rate_comparison.previous)}.
        </p>}
        {c.factors && c.id !== "noise" && <details className="score-details">
          <summary>Почему P{c.priority} · {c.score} из 100</summary>
          <dl>{Object.entries({
            severity: "Уровни ошибок", frequency: "Число событий", growth: "Рост потока",
            service: "Важность сервиса", critical: "Наличие CRITICAL",
          }).map(([key,label])=><div key={key}><dt>{label}</dt>
            <dd>{c.factors![key].toLocaleString("ru-RU",{maximumFractionDigits:1})}</dd></div>)}</dl>
          <small>Баллы учитывают давность последнего события. Итог округлён.</small>
        </details>}
        {!!c.words.length && (
          <>
            <h3>Ключевые слова</h3>
            <div className="words">
              {c.words.map((w) => (
                <span
                  key={w.word}
                  style={{ fontSize: 11 + Math.min(11, 30 * w.weight) }}
                >
                  {w.word}{" "}
                </span>
              ))}
            </div>
          </>
        )}
      </div>
      <button className="anomaly" onClick={open}>
        События группы <ArrowRight />
      </button>
    </aside>
  );
}

export function Logs({
  params,
  active,
  compact,
  expand,
}: {
  params: string;
  active: string;
  compact: boolean;
  expand: () => void;
}) {
  const [rows, setRows] = useState<Row[]>([]),
    [query, setQuery] = useState(""),
    [page, setPage] = useState(0),
    [chosen, setChosen] = useState<Row>();
  const [error, setError] = useState(false);
  const limit = compact ? 5 : 30;
  const search = useRef<HTMLInputElement>(null);
  useEffect(()=>{
    function focusSearch(event:KeyboardEvent) {
      if(event.key!=="/" || event.ctrlKey || event.metaKey || event.altKey
        || document.querySelector("dialog[open]") || !search.current?.getClientRects().length
        || (event.target instanceof HTMLElement &&
          (event.target.isContentEditable || event.target.matches("input,textarea,select")))) return;
      event.preventDefault();
      search.current.focus();
    }
    window.addEventListener("keydown",focusSearch);
    return ()=>window.removeEventListener("keydown",focusSearch);
  },[]);
  useEffect(() => {
    setPage(0);
  }, [query, active, compact]);
  useEffect(() => {
    let alive = true;
    const stop = setTimeout(
      () =>
        api<Row[]>(
          (active ? "/clusters/" + active : "") +
            "/logs?" +
            params +
            "&q=" +
            encodeURIComponent(query) +
            "&limit=" +
            (limit + 1) +
            "&offset=" +
            page * limit,
        )
          .then((r) => {
            if (alive) {
              setRows(r);
              setError(false);
            }
          })
          .catch(() => {
            if (alive) setError(true);
          }),
      150,
    );
    return () => {
      alive = false;
      clearTimeout(stop);
    };
  }, [params, active, query, page, limit]);
  return (
    <section className="card logs">
      <div className="section-title">
        <h2>
          {active
            ? "События группы"
            : compact
              ? "Последние события"
              : "Журнал событий"}
        </h2>
        <div className="tools">
          <div className="search">
            <Search size={16} />
            <input
              ref={search} maxLength={200} aria-keyshortcuts="/"
              onKeyDown={e=>{if(e.key==="Escape")setQuery("")}}
              aria-label="Поиск по логам"
              placeholder="Поиск по логам"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {query ? <button aria-label="Очистить поиск" onClick={()=>{setQuery("");search.current?.focus()}}><X/></button> :
              <kbd aria-hidden="true">/</kbd>}
          </div>
          {compact && (
            <button onClick={expand}>
              Все события <ArrowRight />
            </button>
          )}
        </div>
      </div>
      <div className="scroll">
        <div className="log-row table-header">
          <span>Время</span>
          <span>Уровень</span>
          <span>Сервис</span>
          <span>Сообщение</span>
        </div>
        {error ? (
          <p className="quiet">Не удалось загрузить события</p>
        ) : rows.length ? (
          rows.slice(0, limit).map((r) => (
            <button key={r.id} className="log-row" onClick={() => setChosen(r)}>
              <small>{clock(r.ts)}</small>
              <span className={r.level}>{r.level}</span>
              <b>{r.service}</b>
              <span>{r.message}</span>
              <ChevronRight size={14} />
            </button>
          ))
        ) : (
          <p className="quiet">Событий не найдено</p>
        )}
      </div>
      {!compact && (
        <div className="pages">
          <button aria-label="Предыдущая страница" disabled={page === 0} onClick={() => setPage(page - 1)}>
            <ChevronLeft />
          </button>
          {page + 1}
          <button
            aria-label="Следующая страница" disabled={rows.length <= limit}
            onClick={() => setPage(page + 1)}
          >
            <ChevronRight />
          </button>
        </div>
      )}
      {chosen && (
        <EventCard chosen={chosen} close={() => setChosen(undefined)} />
      )}
    </section>
  );
}

function LogContext({row}:{row:Row}) {
  const [open,setOpen]=useState(false);
  const [rows,setRows]=useState<Row[]>();
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    if(!open)return;
    let active=true;
    setFailed(false);
    setRows(undefined);
    api<Row[]>("/logs/"+encodeURIComponent(row.id)+"/context")
      .then(data=>{if(active)setRows(data)})
      .catch(()=>{if(active)setFailed(true)});
    return ()=>{active=false};
  },[open,row.id]);
  return <section className="log-context">
    <button className="control" aria-expanded={open} onClick={()=>setOpen(!open)}>
      {open?"Скрыть соседние события":"Показать соседние события"}
    </button>
    {open&&<><p>{row.service} · все уровни · ±5 минут</p>
      {failed?<p>Не удалось загрузить события</p>:!rows?<p>Загрузка…</p>:
       rows.length===1?<p>В этом интервале есть только выбранная запись.</p>:
       <ol>{rows.map(item=><li key={item.id} className={item.id===row.id?"anchor-event":""}>
         <small>{clock(item.ts)} · {item.level}{item.id===row.id?" · выбрано":""}</small>
         <div>{item.message}</div>
       </li>)}</ol>}</>}
  </section>;
}

export function EventCard({
  chosen: initial,
  close,
}: {
  chosen: Row;
  close: () => void;
}) {
  const [chosen,setChosen] = useState(initial);
  const [chain,setChain] = useState<Row[]>([]);
  const [failed,setFailed] = useState(false);
  const [cursor,seek] = useState("");
  const [loading,busy] = useState(false);
  const [more,setMore] = useState(false);
  const [attempt,retry] = useState(0);
  const traceId=initial.metadata.trace_id;
  useEffect(()=>{
    if(!traceId)return;
    let active=true;
    busy(true);
    setFailed(false);
    api<Row[]>("/traces?trace_id="+encodeURIComponent(traceId)+cursor)
      .then(data=>{
        if(!active)return;
        setMore(data.length>200);
        setChain(old=>cursor ? old.concat(data.slice(0,200)) : data.slice(0,200));
      })
      .catch(()=>{if(active)setFailed(true)})
      .finally(()=>{if(active)busy(false)});
    return ()=>{active=false};
  },[traceId,cursor,attempt]);
  return (
    <Modal close={close} title="Подробности события">
      {failed&&<p>Ошибка загрузки трассировки <button onClick={()=>retry(n=>n+1)}>Повторить</button></p>}
      {chain.length>1&&<section className="chain">
        <h3>События одного запроса · {chain.length}{more&&"+"}</h3>
        {chain.map(row=><button key={row.id} aria-pressed={row.id===chosen.id} onClick={()=>setChosen(row)}>
          <small>+{num(row.ts-chain[0].ts)} мс</small>
          <strong>{row.service}</strong>
          <span>{row.message.split(" | request_id=")[0]}</span>
        </button>)}
      </section>}
      {loading&&<p role="status">Загрузка событий…</p>}
      {more&&!loading&&!failed&&<button className="control" onClick={()=>{
        const last=chain[chain.length-1];
        seek("&after_ts="+last.ts+"&after_id="+encodeURIComponent(last.id));
      }}>Показать следующие события</button>}
      <div className="tools">
        <span className={chosen.level}>{chosen.level}</span>
        <b>{chosen.service}</b>
        <small>{new Date(chosen.ts).toLocaleString("ru-RU")}</small>
      </div>
      <pre>{chosen.message}</pre>
      <LogContext key={chosen.id} row={chosen}/>
      {Object.entries(chosen.metadata).map(
        ([key, val]) =>
          val && (
            <div key={key}>
              <h3>{key === "stack" ? "Stack trace" : key}</h3>
              <pre>{val}</pre>
            </div>
          ),
      )}
      <small>ID · {chosen.id}</small>
    </Modal>
  );
}

function Modal({
  title,
  children,
  close,
}: {
  title: string;
  children: React.ReactNode;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const node = ref.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog ref={ref} className="overlay" aria-labelledby={titleId}
      onCancel={e => { e.preventDefault(); close(); }} onClick={close}>
      <section
        className="card modal"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="section-title">
          <h2 id={titleId}>{title}</h2>
          <button aria-label="Закрыть" onClick={close}>
            <X />
          </button>
        </div>
        <div className="body">{children}</div>
      </section>
    </dialog>
  );
}

export function Emulator({
  demo,
  close,
  update,
}: {
  demo: Demo;
  close: () => void;
  update: (d: Demo) => void;
}) {
  const [mode, setMode] = useState(demo.mode),
    [rate, setRate] = useState(demo.rate),
    [paused, setPaused] = useState(demo.paused),
    [error, setError] = useState(false);
  async function save() {
    try {
      update(await api<Demo>("/demo", { mode, rate, paused }));
      close();
    } catch {
      setError(true);
    }
  }
  return (
    <Modal title="Эмулятор логов" close={close}>
      <p>
        События на русском и английском языках поступают через API. Карта
        обновится после очередного анализа.
      </p>
      <h3>Сценарий</h3>
      <div className="choices">
        {Object.entries(demo.scenarios).map(([key, title]) => (
          <button
            key={key}
            className={key === mode ? "picked" : ""}
            onClick={() => setMode(key)}
          >
            {title}
            {key === mode && <Check />}
          </button>
        ))}
      </div>
      <h3>Скорость потока · {rate} событий/с</h3>
      <input
        type="range"
        min={1}
        max={50}
        value={rate}
        onChange={(e) => setRate(+e.target.value)}
      />
      {error && <p>Ошибка сохранения настроек</p>}
      <div className="line">
        <button className="control" onClick={() => setPaused(!paused)}>
          {paused ? <Pause /> : <Play />}
          {paused ? "Пауза" : "Генерация включена"}
        </button>
        <button className="primary" onClick={save}>
          Применить
        </button>
      </div>
    </Modal>
  );
}

export function Analytics({ m }: { m: Metrics }) {
  return (
    <section className="card report">
      <h2>Сравнение алгоритмов</h2>
      <p>
        Последний расчёт по {m.templates} уникальным шаблонам за час, до
        применения фильтров. Силуэт обеих группировок измеряется в пространстве
        SBERT. Чем ближе к 1, тем лучше разделены темы.
      </p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Вход HDBSCAN</th>
              <th>Кластеры</th>
              <th>Выбросы</th>
              <th>Силуэт</th>
              <th>Кластеризация</th>
            </tr>
          </thead>
          <tbody>
            {[m.semantic, m.projected].map((s, i) => (
              <tr key={i}>
                <td>{i ? "t-SNE · 3D" : "SBERT · 384D"}</td>
                <td>{s.clusters}</td>
                <td>{s.noise}</td>
                <td>{s.silhouette ?? "—"}</td>
                <td>{s.ms} мс</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        Проекция t-SNE заняла {m.projection_ms} мс. Полный перерасчёт занял{" "}
        {m.total_ms} мс, включая обработку {m.encoded} новых шаблонов.
      </p>
    </section>
  );
}

export function History({ pick }: { pick: (stamp: number) => void }) {
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [error, setError] = useState(false);
  useEffect(() => {
    api<HistoryItem[]>("/history")
      .then(setHistory)
      .catch(() => setError(true));
  }, []);
  return (
    <section className="card report">
      <h2>История анализа</h2>
      <p>Выберите снимок, чтобы изучить карту и логи на момент анализа.</p>
      {error && <p>Ошибка загрузки истории</p>}
      {history.map((h) => (
        <button className="history" key={h.stamp} onClick={() => pick(h.stamp)}>
          <Clock3 />
          {new Date(h.stamp).toLocaleString("ru-RU")}
          <small>{h.templates} шаблонов</small>
          <span>{h.semantic.clusters} кластеров</span>
          <ChevronRight />
        </button>
      ))}
    </section>
  );
}
