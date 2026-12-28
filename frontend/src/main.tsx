import { createRoot } from "react-dom/client";
import { useEffect, useState } from "react";
import {
  Activity,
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
import Scene from "./Scene";
import ActivityReport from "./ActivityReport";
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
      ws.onmessage = () => {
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
        setError(
          !stamp && Date.now() - s.stamp > Math.max(45000, s.refresh * 3000)
            ? "Данные устарели. Проверьте состояние ML-обработчика."
            : "",
        );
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
  }, [params, stamp, stamp ? 0 : tick]);
  const clusters = snapshot?.clusters || [],
    noise = snapshot?.anomalies || null;
  const selected =
    active === "noise" ? noise : clusters.find((c) => c.id === active);
  const all = noise ? [...clusters, noise] : clusters;
  const counts = all.reduce((a, c) => a + c.count, 0);
  const trend = Array.from({ length: 30 }, (_, i) =>
    all.reduce((a, c) => a + c.trend[i], 0),
  );
  const totalCritical = clusters.filter((c) => c.priority === 1).length;
  const reset = () => {
    setActive("");
    setService("");
    setLevel("");
    setMode("semantic");
    setMinutes(15);
  };
  const go = (i: number) => {
    setPage(i);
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
          <span className={live ? "connected" : ""}>
            <i />
            {live ? "Подключено" : "Переподключение"}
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
                    : "Обновлено в " + clock(snapshot.stamp)}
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
                onClick={() => setFilters(!filters)}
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
              Вход HDBSCAN
              <select
                value={mode}
                onChange={(e) => {
                  setActive("");
                  setMode(e.target.value);
                }}
              >
                <option value="semantic">SBERT · 384D</option>
                <option value="projected">t-SNE · 3D</option>
              </select>
            </label>
            <button onClick={reset}>Сбросить</button>
            <button onClick={() => setFilters(false)}>
              <X />
            </button>
          </div>
        )}
        {(error || snapshot?.error || !!snapshot?.omitted) && (
          <div className="notice">
            {error ||
              snapshot?.error ||
              "Вне лимита анализа: " + snapshot?.omitted}
          </div>
        )}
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
              <div className="danger">
                <TriangleAlert />
                <div>
                  <small>Критические кластеры</small>
                  <strong>{totalCritical}</strong>
                </div>
              </div>
              <button onClick={() => setActive("noise")} disabled={!noise}>
                <ScanLine />
                <div>
                  <small>Аномальные события</small>
                  <strong>{num(noise?.count || 0)}</strong>
                </div>
              </button>
            </div>
            <div className="workspace">
              <Scene
                groups={clusters}
                noise={noise}
                active={active}
                onPick={setActive}
                params={params + "&stamp=" + snapshot?.stamp}
              />
              {selected ? (
                <Details
                  c={selected}
                  params={params + "&stamp=" + snapshot?.stamp}
                  back={() => setActive("")}
                  open={() => setPage(1)}
                />
              ) : (
                <List items={clusters} pick={setActive} anomalies={noise} />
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
              <ChartBuilder stamp={snapshot.stamp} />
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
