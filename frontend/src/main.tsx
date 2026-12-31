import { createRoot } from "react-dom/client";
import { Component, lazy, Suspense, useEffect, useState, type ReactNode } from "react";
import {
  Activity,
  Box,
  ListFilter,
  ChartNoAxesCombined,
  ChevronDown,
  Clock3,
  History as HistoryIcon,
  Layers,
  LayoutDashboard,
  ListTree,
  Settings2,
  SlidersHorizontal,
  TriangleAlert,
  X,
  Pause,
  Play,
  ScanLine,
} from "lucide-react";
import "@fontsource-variable/manrope";
import "@fontsource/jetbrains-mono/400.css";
import "./style.css";
import "./workspace.css";
import { api, clock, num, type Demo, type Snapshot } from "./api";
const Scene = lazy(() => import("./Scene"));
import ActivityReport from "./ActivityReport";
import { Incidents, StartCase } from "./Incidents";
import ChartBuilder from "./ChartBuilder";
import Dashboards from "./Dashboards";
import AccountGate from "./Account";
import Admin from "./Admin";
import type { Account } from "./api";
import { LogOut } from "lucide-react";
import {
  Analytics,
  Details,
  Emulator,
  History,
  List,
  Logs,
  Spark,
} from "./Panels";

import "./console.css";

class MapBoundary extends Component<{ children: ReactNode }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed
      ? <div className="space card map-unavailable" role="status">Карта недоступна. Выберите кластер в списке или откройте журнал.</div>
      : this.props.children;
  }
}

const pages = ["Обзор", "Журнал", "Аналитика", "История"];
const icons = [LayoutDashboard, ListTree, ChartNoAxesCombined, HistoryIcon];
function App({ account, logout }: { account: Account; logout: () => void }) {
  const [custom, setCustom] = useState(account.home ? 2 : 0);
  const [visitedBoards, visitBoards] = useState(!!account.home);
  const [page, setPage] = useState(account.home ? 2 : 0),
    [mode, setMode] = useState("semantic"),
    [minutes, setMinutes] = useState(15);
  const [service, setService] = useState(""),
    [level, setLevel] = useState(""),
    [active, setActive] = useState("");
  const [stamp, setStamp] = useState(0),
    [snapshot, setSnapshot] = useState<Snapshot>(),
    [demo, setDemo] = useState<Demo>();
  const [error, setError] = useState(""),
    [live, setLive] = useState(false),
    [tick, setTick] = useState(0);
  const [onlyP1, showP1] = useState(false);
  const preference = "lv.view." + account.id + (matchMedia("(max-width: 760px)").matches ? ".small" : ".wide");
  const [map, showMap] = useState(() => {
    try {
      const view = localStorage.getItem(preference);
      if (view) return view === "map";
    } catch { /* Browser storage disabled */ }
    return !matchMedia("(max-width: 760px), (prefers-reduced-motion: reduce)").matches;
  });
  const [order, sort] = useState("priority");
  function toggleMap() {
    try { localStorage.setItem(preference, map ? "list" : "map"); } catch { /* Session only */ }
    showMap(!map);
  }
  const [visible, setVisible] = useState(!document.hidden);
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const clockTick = window.setInterval(() => setNow(Date.now()), 5000);
    const visibility = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      clearInterval(clockTick);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, []);
  const [filters, setFilters] = useState(false),
    [emulator, setEmulator] = useState(false);
  const params = new URLSearchParams({
    mode,
    minutes: String(minutes),
    service,
    level,
  }).toString();
  useEffect(() => {
    let stopped = false,
      ws: WebSocket,
      timer: number;
    const connect = () => {
      ws = new WebSocket(
        (location.protocol === "https:" ? "wss://" : "ws://") +
          location.host +
          "/ws/metrics",
      );
      ws.onopen = () => {
        setLive(true);
        setTick((x) => x + 1);
      };
      ws.onmessage = ({ data }) => {
        if (JSON.parse(data).event === "heartbeat") return;
        setTick((x) => x + 1);
      };
      ws.onclose = () => {
        setLive(false);
        if (!stopped) timer = window.setTimeout(connect, 3000);
      };
    };
    connect();
    const poll = window.setInterval(() => {
      if (ws.readyState !== 1) setTick((x) => x + 1);
    }, 5000);
    return () => {
      stopped = true;
      ws.close();
      clearTimeout(timer);
      clearInterval(poll);
    };
  }, []);
  useEffect(() => {
    if (!visible) return;
    let alive = true;
    api<Demo>("/demo")
      .then((d) => {
        if (alive) setDemo(d);
      })
      .catch(() => {});
    api<Snapshot>("/clusters?" + params + (stamp ? "&stamp=" + stamp : ""))
      .then((s) => {
        if (!alive) return;
        setSnapshot(s);
        setError("");
        setNow(Date.now());
        setActive((id) =>
          s.clusters.some((c) => c.id === id) || (id === "noise" && s.anomalies)
            ? id
            : "",
        );
      })
      .catch((e) => {
        if (alive) setError(e.message);
      });
    return () => {
      alive = false;
    };
  }, [params, stamp, stamp ? 0 : tick, visible]);
  const stale = !stamp && snapshot && now - snapshot.stamp > Math.max(45000, snapshot.refresh * 3000);
  const clusters = snapshot?.clusters || [],
    noise = snapshot?.anomalies || null;

  const all = noise ? [...clusters, noise] : clusters;
  const counts = all.reduce((a, c) => a + c.count, 0);
  const trend = Array.from({ length: all[0]?.trend.length ?? 30 }, (_, i) =>
    all.reduce((a, c) => a + c.trend[i], 0),
  );
  const totalCritical = clusters.filter((c) => c.priority === 1).length;
  const displayed = onlyP1 ? clusters.filter(c => c.priority === 1) : clusters;
  const selected = active === "noise" && !onlyP1 ? noise : displayed.find(c => c.id === active);
  const ordered = order === "priority" ? displayed : [...displayed].sort((a,b) =>
    order === "count" ? b.count-a.count : b.last-a.last);
  const reset = () => {
    showP1(false);
    setActive("");
    setService("");
    setLevel("");
    setMode("semantic");
    setMinutes(15);
  };
  const go = (i: number) => {
    setPage(i);
    showP1(false);
    setActive("");
    setFilters(false);
    if (i === 0 && level === "INFO") setLevel("");
  };
  return (
    <>
      <header>
        <div className="brand">
          <svg
            width="35"
            height="38"
            viewBox="0 0 36 38"
            fill="none"
            strokeWidth="2.7"
            strokeLinejoin="round"
          >
            <path stroke="#59e0fc" d="M18 2 33 11 18 20 3 11Z" />
            <path stroke="#5891ff" d="M3 11v16l15 9 15-9V11M18 20v16" />
            <path stroke="#92bbff" d="m3 19 15 9 15-9" />
          </svg>
          LogVision <span>3D</span>
        </div>
        <nav>
          {pages.map((p, i) => {
            const Icon = icons[i];
            return (
              <button
                key={p}
                aria-current={page === i ? "page" : undefined}
                className={page === i ? "current" : ""}
                onClick={() => go(i)}
              >
                <Icon />
                {p}
              </button>
            );
          })}
        </nav>
        <div className="tools status">
          <span role="status" aria-atomic="true" className={live ? "connected" : ""}>
            <i />
            {live ? "На связи" : "Переподключение"}
          </span>
          {account.role === "admin" && (
            <button className="control" onClick={() => go(4)}>
              <Settings2 />
              Управление
            </button>
          )}
          <button
            className="control account-exit"
            onClick={logout}
            title={"Выйти · " + account.username}
            aria-label={"Выйти · " + account.username}
          >
            <b>{account.username}</b>
            <LogOut />
          </button>
        </div>
      </header>
      <main>
        <div className="heading">
          <div>
            <h1>
              {
                [
                  "Карта инцидентов",
                  "Журнал логов",
                  "Аналитика",
                  "История",
                  "Администрирование",
                ][page]
              }
            </h1>
            <div className="subtitle">
              {stamp ? (
                <button onClick={() => setStamp(0)}>
                  <Play />
                  Вернуться к потоку
                </button>
              ) : (
                <>
                  {demo && <b className="source-mode">{demo.live ? "LIVE" : "ДЕМО"}</b>}
                  <i className={demo?.paused ? "off" : "on"} />
                  {demo?.live ? (demo.last ? "Внешние логи" : "Ожидание внешних логов") : demo?.paused
                    ? "Эмуляция приостановлена"
                    : demo?.scenarios[demo.mode] || "Подготовка системы"}
                </>
              )}
              {snapshot && (
                <>
                  <span>·</span>
                  {stamp
                    ? new Date(stamp).toLocaleString("ru-RU")
                    : "Снимок " + clock(snapshot.stamp)}
                  {!stamp && demo?.live && demo.last && <span>Приём {clock(Number(demo.last))}</span>}
                  {stale && <strong role="status">Данные устарели</strong>}
                </>
              )}
            </div>
          </div>
          {page === 2 && snapshot && (
            <button
              className="control"
              onClick={() => setStamp(stamp ? 0 : snapshot.stamp)}
            >
              {stamp ? <Play /> : <Pause />}
              {stamp ? "Продолжить" : "Зафиксировать снимок"}
            </button>
          )}
          {page < 2 && (
            <div className="tools">
              <button
                className="control"
                title={stamp ? "Вернуться к потоку" : "Зафиксировать снимок"}
                onClick={() => setStamp(stamp ? 0 : snapshot?.stamp || 0)}
              >
                {stamp ? <Play /> : <Pause />}
              </button>
              <label className="control">
                <Clock3 />
                <select
                  aria-label="Интервал"
                  value={minutes}
                  onChange={(e) => setMinutes(+e.target.value)}
                >
                  {[5, 15, 30, 60].map((n) => (
                    <option key={n} value={n}>
                      {n === 60 ? "Последний час" : "Последние " + n + " мин"}
                    </option>
                  ))}
                </select>
                <ChevronDown />
              </label>
              <button
                className={
                  "control " +
                  (filters || service || level || mode !== "semantic"
                    ? "picked"
                    : "")
                }
                aria-expanded={filters} onClick={() => setFilters(!filters)}
              >
                <SlidersHorizontal />
                Фильтры
              </button>
            </div>
          )}
        </div>
        {filters && page < 2 && (
          <div className="filters card">
            <label>
              Сервис
              <select
                value={service}
                onChange={(e) => setService(e.target.value)}
              >
                <option value="">Все сервисы</option>
                {snapshot?.services.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
            <label>
              Уровень
              <select value={level} onChange={(e) => setLevel(e.target.value)}>
                <option value="">Все уровни</option>
                {[
                  "WARN",
                  "ERROR",
                  "CRITICAL",
                  ...(page === 1 ? ["INFO"] : []),
                ].map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
            <label>
              Группировка
              <select
                value={mode}
                onChange={(e) => {
                  setActive("");
                  setMode(e.target.value);
                }}
              >
                <option value="semantic">По смыслу · SBERT 384D</option>
                <option value="projected">По расположению · t-SNE 3D</option>
              </select>
            </label>
            <button onClick={reset}>Сбросить</button>
            <button aria-label="Закрыть фильтры" onClick={() => setFilters(false)}>
              <X />
            </button>
          </div>
        )}
        {(error || snapshot?.error) && <div className="notice" role="alert">{error || snapshot?.error}</div>}
        {page === 0 && (
          <>
            <div className="metrics card">
              <div>
                <Activity />
                <div>
                  <small>События на карте</small>
                  <strong>{num(counts)}</strong>
                </div>
                <Spark values={trend} color="#579dfd" />
              </div>
              <div>
                <Layers />
                <div>
                  <small>Кластеры</small>
                  <strong>{clusters.length}</strong>
                </div>
              </div>
              <button className="danger" aria-pressed={onlyP1} onClick={() => {
                setActive(""); showP1(!onlyP1);
              }}>
                <TriangleAlert />
                <div>
                  <small>Кластеры P1</small>
                  <strong>{totalCritical}</strong>
                </div>
              </button>
              <button onClick={() => { showP1(false); setActive("noise"); }} disabled={!noise}>
                <ScanLine />
                <div>
                  <small>Аномальные события</small>
                  <strong>{num(noise?.count || 0)}</strong>
                </div>
              </button>
            </div>
            <section className="scope" aria-label="Охват карты">
              <div>
                <span>{service || "Все сервисы"} · {level || "WARN и выше"}</span>
                {snapshot?.coverage_known && (level === "" || level === "CRITICAL") &&
                  <button className="critical-link" onClick={() => {
                    setLevel("CRITICAL"); go(1);
                  }}>CRITICAL · {num(snapshot.critical_events ?? 0)} →</button>}
                {!!snapshot?.omitted && <strong role="status">
                  {snapshot.coverage_known ? "Вне анализа" : "Вне анализа за час по всем сервисам"} · {num(snapshot.omitted)}
                  {!!snapshot.critical_outside && " (CRITICAL: " + num(snapshot.critical_outside) + ")"}
                </strong>}
                {onlyP1 && <button className="control picked" onClick={() => showP1(false)}>Только P1 ×</button>}
              </div>
              <div role="group" aria-label="Вид обзора" className="view-switch">
                <button aria-pressed={map} onClick={()=>!map && toggleMap()}><Box/>3D-карта</button>
                <button aria-pressed={!map} onClick={()=>map && toggleMap()}><ListFilter/>Список</button>
              </div>
            </section>
            <div className={map ? "workspace" : "workspace compact-work"}>
              {map && visible && snapshot && !displayed.length && (onlyP1 || !noise) ?
                <div className="space card map-unavailable">
                  <div>
                    <strong role="status">{onlyP1 ? "Критических групп P1 нет" : "В этом интервале нет событий по выбранным условиям"}</strong>
                    <p>{onlyP1 ? "Посмотрите группы остальных приоритетов." : "Проверьте фильтры, интервал и поступление логов."}</p>
                    {onlyP1 ? <button className="control" onClick={()=>showP1(false)}>Все приоритеты</button> :
                      (service || level || minutes !== 15) && <button className="control" onClick={reset}>Сбросить фильтры</button>}
                  </div>
                </div> :
                map && visible && <MapBoundary><Suspense fallback={<div className="space">Загрузка карты…</div>}><Scene
                groups={displayed}
                noise={onlyP1 ? null : noise}
                active={active}
                onPick={setActive}
                params={params + "&stamp=" + snapshot?.stamp}
              /></Suspense></MapBoundary>}
              {selected ? (
                <Details
                  c={selected}
                  extra={snapshot && selected.id !== "noise" && account.role !== "observer" &&
                    <StartCase source={{stamp:snapshot.stamp,gid:selected.id,mode,minutes,level,service}}
                      done={()=>go(3)}/>}
                  params={params + "&stamp=" + snapshot?.stamp}
                  back={() => setActive("")}
                  open={() => setPage(1)}
                />
              ) : (
                <List order={order} sort={sort} items={ordered} pick={setActive} anomalies={onlyP1 ? null : noise} />
              )}
            </div>
          </>
        )}
        {page === 1 && selected && (
          <button className="control chip" onClick={() => setActive("")}>
            {selected.title}
            <X />
          </button>
        )}
        {page < 2 && (
          <Logs
            key={params}
            params={params + (snapshot ? "&stamp=" + snapshot.stamp : "")}
            active={active}
            compact={page === 0}
            expand={() => setPage(1)}
          />
        )}
        {page === 2 && snapshot && (
          <>
            <div className="ar-tabs chart-switch">
              <button aria-pressed={!custom} onClick={() => setCustom(0)}>
                Общая сводка
              </button>
              <button aria-pressed={custom === 1} onClick={() => setCustom(1)}>
                <ChartNoAxesCombined />
                Конструктор графиков
              </button>
              <button
                aria-pressed={custom === 2}
                onClick={() => {
                  visitBoards(true);
                  setCustom(2);
                }}
              >
                <LayoutDashboard />
                Дашборды
              </button>
            </div>
            {custom === 1 ? (
              <ChartBuilder stamp={snapshot.stamp} profileAllowed={account.role !== "observer"} />
            ) : (
              custom === 0 && (
                <>
                  <ActivityReport stamp={snapshot.stamp} />
                  <Analytics m={snapshot.metrics} />
                </>
              )
            )}
          </>
        )}
        {visitedBoards && snapshot && (
          <div hidden={page !== 2 || custom !== 2}>
            <Dashboards
              stamp={snapshot.stamp}
              active={page === 2 && custom === 2}
              start={account.home}
              readonly={account.role === "observer"}
            />
          </div>
        )}
        {page === 4 && account.role === "admin" && (
          <Admin
            account={account}
            demo={demo}
            emulator={() => setEmulator(true)}
            boards={() => {
              visitBoards(true);
              setCustom(2);
              go(2);
            }}
          />
        )}
        {page === 3 && <Incidents account={account} open={async s=>{
          try {
            const query = new URLSearchParams({mode:s.mode,minutes:String(s.minutes),
              level:s.level,service:s.service,stamp:String(s.stamp)});
            const data=await api<Snapshot>("/clusters?"+query);
            go(0);setSnapshot(data);setStamp(s.stamp);setMinutes(s.minutes);
            setService(s.service);setLevel(s.level);setMode(s.mode);setActive(s.gid);
          } catch {setError("Снимок недоступен. Сводка и заметка сохранены в карточке.");}
        }}/>}
        {page === 3 && (
          <History
            pick={(ts) => {
              reset();
              setStamp(ts);
              go(0);
            }}
          />
        )}
      </main>
      {emulator && demo && (
        <Emulator
          demo={demo}
          update={setDemo}
          close={() => setEmulator(false)}
        />
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(
  <AccountGate>
    {(account, logout) => (
      <App key={account.id} account={account} logout={logout} />
    )}
  </AccountGate>,
);
