import { useEffect, useRef, useState, type PointerEvent } from "react";
import {
  Copy,
  GripVertical,
  MoveDiagonal2,
  Pencil,
  Plus,
  RefreshCw,
  Save,
  Trash2,
  X,
  House,
  Users,
} from "lucide-react";
import { api, clock, num } from "./api";
import ChartBuilder, { ChartPlot } from "./ChartBuilder";
import { Logs } from "./Panels";
import { aggregate, metrics, sum, journal, type Cube } from "./chartModel";
import {
  arrange,
  example,
  fresh,
  server,
  sorted,
  type Panel,
  type Board,
  type Info,
} from "./boardModel";
import "./dashboards.css";

const query = (p: Panel) =>
  new URLSearchParams({
    minutes: String(p.config.minutes),
    contains: p.config.text,
  }).toString();
type Selection = { title: string; params: string };
function Graph({
  p,
  data,
  inspect,
}: {
  p: Panel;
  data: Cube;
  inspect: (selection: Selection) => void;
}) {
  const [hover, focus] = useState<number>();
  const c = p.config;
  const { total, rows } = aggregate(data, c),
    visible = rows.slice(0, 10),
    all = total.slice(30);
  const edge = (i: number) => data.stamp - (30 - i) * data.step;
  const index = hover ?? all.indexOf(Math.max(...all));
  function show(i: number, series?: string) {
    inspect({
      title:
        p.title +
        (series ? " · " + series : "") +
        " · " +
        new Date(edge(i)).toLocaleString("ru-RU") +
        " — " +
        clock(edge(i + 1)),
      params: journal(data, c, i, series),
    });
  }
  return (
    <>
      <div className="db-meta">
        <small>
          {metrics[c.metric]} ·{" "}
          {c.minutes < 60 ? c.minutes + " мин" : c.minutes / 60 + " ч"}
        </small>
        <small>
          Всего <b>{num(sum(all))}</b>
        </small>
      </div>
      {!sum(all) ? (
        <p>Нет событий за период</p>
      ) : (
        <>
          <ChartPlot
            {...{ c, visible, edge, all, index, focus }}
            inspect={(i) => show(i)}
          />
          <small>
            {hover === undefined ? "Пик · " : ""}
            {clock(edge(index))}–{clock(edge(index + 1))} · {num(all[index])}{" "}
            событий{rows.length > 10 ? " · показан топ-10" : ""}
          </small>
          <div className="db-legend">
            {visible.map((r) => (
              <button
                key={r.name}
                title={"Открыть журнал · " + r.name}
                onClick={() => show(index, r.name)}
              >
                <i style={{ background: r.color }} />
                {r.name}{" "}
                <b>
                  {c.metric === "share" && !all[index]
                    ? "—"
                    : num(Math.round(r.values[index] * 100) / 100)}
                </b>
              </button>
            ))}
          </div>
        </>
      )}
    </>
  );
}

type Drag = {
  p: Panel;
  resize: boolean;
  left: number;
  top: number;
  px: number;
  list: Panel[];
};
type ResizeKey = "x" | "y" | "w" | "h";
function position(p: Panel, x: number, y: number, w: number, h: number) {
  const width = Math.max(4, Math.min(w, 12));
  return {
    ...p,
    x: Math.max(0, Math.min(x, 12 - width)),
    y: Math.max(0, Math.min(y, 300)),
    w: width,
    h: Math.max(3, Math.min(h, 10)),
  };
}
export default function Dashboards({
  stamp,
  active,
  start: initialHome,
  readonly,
}: {
  stamp: number;
  active: boolean;
  start: string | null;
  readonly: boolean;
}) {
  const [home, setHome] = useState(initialHome);
  const [sharing, share] = useState(false);
  const [members, updateMembers] = useState<
    { username: string; role: string }[]
  >([]);
  const [login, setLogin] = useState(""),
    [access, setAccess] = useState("viewer");
  const [list, setList] = useState<Info[]>([]);
  const [board, set] = useState<Board>(example);
  const [dirty, mark] = useState(false),
    [busy, lock] = useState(true),
    [error, fail] = useState("");
  const [editing, edit] = useState(false),
    [editor, configure] = useState<Panel>();
  const [selection, select] = useState<Selection>();
  const [cubes, store] = useState<Record<string, Cube | undefined>>({});
  const [drag, start] = useState<Drag>(),
    [preview, draw] = useState<Panel[]>();
  const grid = useRef<HTMLDivElement>(null);
  const [undo, remember] = useState<Panel[][]>([]);
  const [adjust, choose] = useState("");
  const [last, loaded] = useState(false);
  const queries = JSON.stringify([...new Set(board.panels.map(query))].sort());
  useEffect(() => {
    if (!active || editor || selection) return;
    let alive = true;
    const keys: string[] = JSON.parse(queries);
    Promise.all(
      keys.map(async (k) => {
        try {
          return [
            k,
            await api<Cube>("/chart?stamp=" + stamp + "&" + k),
          ] as const;
        } catch {
          return [k, undefined] as const;
        }
      }),
    ).then((data) => {
      if (alive) {
        store(Object.fromEntries(data));
        loaded(true);
      }
    });
    return () => {
      alive = false;
    };
  }, [stamp, queries, active, editor, selection]);
  useEffect(() => {
    if (!dirty && !editor) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = true;
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, editor]);
  function replace(b: Board) {
    share(false);
    updateMembers([]);
    setLogin("");
    setAccess("viewer");
    set(b);
    mark(false);
    remember([]);
    edit(!b.id && !readonly);
    choose("");
    select(undefined);
    configure(undefined);
  }
  async function run(task: () => Promise<void>) {
    lock(true);
    fail("");
    try {
      await task();
    } catch (e) {
      fail(
        e instanceof Error && !(e instanceof TypeError)
          ? e.message
          : "Не удалось связаться с сервером. Повторите попытку.",
      );
    } finally {
      lock(false);
    }
  }
  async function refresh(id?: string) {
    const items = await server<Info[]>();
    setList(items);
    const item =
      items.find((r) => r.id === id) ??
      items.find((r) => r.id === home) ??
      items[0];
    replace(
      item
        ? await server<Board>("/" + item.id)
        : readonly
          ? { name: "Нет доступных дашбордов", panels: [] }
          : example(),
    );
  }
  useEffect(() => {
    void run(() => refresh());
  }, []);
  useEffect(() => {
    if (!active || busy) return;
    let alive = true;
    async function sync() {
      try {
        const items = await server<Info[]>();
        if (!alive) return;
        setList(items);
        const fresh = items.find((r) => r.id === board.id);
        if (home && !items.some((r) => r.id === home)) setHome(null);
        if (board.id && !fresh) {
          replace({ name: "Новый дашборд", panels: [] });
          fail("Дашборд удалён или доступ отозван.");
        } else if (fresh && fresh.role !== board.role) {
          replace(await server<Board>("/" + fresh.id));
        }
      } catch {
        /* The next refresh retries without discarding drafts. */
      }
    }
    const timer = setInterval(sync, 15000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [active, busy, board.id, board.role, home]);
  function grant(username: string, role: string) {
    void run(async () => {
      updateMembers(
        await server<typeof members>("/" + board.id + "/shares", "PUT", {
          username: username.trim(),
          role,
        }),
      );
      setLogin("");
      setAccess("viewer");
    });
  }
  function leave() {
    return !dirty || confirm("Выйти без сохранения изменений дашборда?");
  }
  function save(copy = false) {
    void run(async () => {
      const update = board.id && !copy;
      const saved = await server<Info & Board>(
        update ? "/" + board.id + "?revision=" + board.revision : "",
        update ? "PUT" : "POST",
        copy
          ? { ...board, name: board.name.trim().slice(0, 70) + " · копия" }
          : board,
      );
      setList([saved, ...list.filter((b) => b.id !== saved.id)]);
      replace(saved);
    });
  }
  function change(panels: Panel[]) {
    remember([...undo.slice(-19), board.panels]);
    set({ ...board, panels });
    mark(true);
    select(undefined);
  }
  function openEditor(p: Panel) {
    configure(p);
    select(undefined);
    window.scrollTo(0, 0);
  }
  function inspect(s: Selection) {
    select(s);
    requestAnimationFrame(() =>
      document.querySelector(".db-records")?.scrollIntoView({ block: "start" }),
    );
  }
  function begin(
    e: PointerEvent<HTMLButtonElement>,
    p: Panel,
    resize: boolean,
  ) {
    if (
      e.button !== 0 ||
      !grid.current ||
      window.matchMedia("(max-width: 860px)").matches
    )
      return;
    e.currentTarget.setPointerCapture(e.pointerId);
    start({
      p,
      resize,
      left: e.clientX,
      top: e.clientY,
      px: (grid.current.clientWidth + 12) / 12,
      list: board.panels,
    });
  }
  function move(e: PointerEvent<HTMLButtonElement>) {
    if (!drag || !e.currentTarget.hasPointerCapture(e.pointerId)) return;
    const { p, resize, left, top, px, list } = drag;
    const dx = Math.round((e.clientX - left) / px),
      dy = Math.round((e.clientY - top) / 104);
    const target = resize
      ? position(p, p.x, p.y, Math.min(12 - p.x, p.w + dx), p.h + dy)
      : position(p, p.x + dx, p.y + dy, p.w, p.h);
    draw(arrange(list, target));
  }
  function handle(p: Panel, resize = false) {
    return (
      <button
        className={resize ? "db-resize" : "db-grip"}
        title={(resize ? "Размер" : "Переместить") + " · " + p.title}
        onPointerDown={(e) => begin(e, p, resize)}
        onPointerMove={move}
        onPointerUp={() => {
          if (preview && drag) change(preview);
          draw(undefined);
          start(undefined);
        }}
        onPointerCancel={() => {
          draw(undefined);
          start(undefined);
        }}
        onClick={(e) => {
          if (e.detail === 0) choose(p.id);
        }}
      >
        {resize ? <MoveDiagonal2 /> : <GripVertical />}
      </button>
    );
  }
  const selected = board.panels.find((p) => p.id === adjust);
  const manages = board.role === "owner" || board.role === "manager";
  if (editor)
    return (
      <div className="db-editor">
        <ChartBuilder
          stamp={stamp}
          panel={{
            ...editor,
            cancel: () => configure(undefined),
            apply: (title, config) => {
              change(arrange(board.panels, { ...editor, title, config }));
              configure(undefined);
              edit(true);
              choose("");
            },
          }}
        />
      </div>
    );
  return (
    <div className="db-wrap">
      <div className="ar-line db-tools">
        <select
          aria-label="Выбрать дашборд"
          disabled={busy}
          value={board.id ?? ""}
          onChange={(e) => {
            const id = e.target.value;
            if (leave()) void run(() => refresh(id));
          }}
        >
          {!board.id && (
            <option value="">
              {readonly ? "Нет дашбордов" : "Новый дашборд"}
            </option>
          )}
          {list.map((b) => (
            <option key={b.id} value={b.id}>
              {b.id === home ? "★ " : ""}
              {b.name} ·{" "}
              {b.role === "owner" ? "Мой" : !b.author ? "Общий" : b.author}
            </option>
          ))}
        </select>
        <button
          className="control"
          disabled={busy}
          title="Обновить с сервера"
          onClick={() => {
            if (leave()) void run(() => refresh(board.id));
          }}
        >
          <RefreshCw />
        </button>
        {!readonly && (
          <button
            className="control"
            disabled={busy}
            onClick={() => {
              if (leave()) {
                replace({ name: "Новый дашборд", panels: [] });
                fail("");
              }
            }}
          >
            <Plus />
            Новый
          </button>
        )}
        <small role="status">
          {busy
            ? "Связь с сервером…"
            : dirty || !board.id
              ? readonly
                ? "Только просмотр"
                : "Не сохранено"
              : "На сервере · версия " +
                board.revision +
                " · " +
                new Date(board.updated!).toLocaleString("ru-RU")}
        </small>
      </div>
      {error && <p role="alert">{error}</p>}
      <fieldset disabled={busy}>
        <div className="ar-line db-tools">
          {editing ? (
            <input
              aria-label="Название дашборда"
              value={board.name}
              maxLength={80}
              onChange={(e) => {
                set({ ...board, name: e.target.value });
                mark(true);
              }}
            />
          ) : (
            <h2>{board.name}</h2>
          )}
          <div className="db-actions">
            {!editing && board.id && (
              <>
                <button
                  className={
                    "control" + (board.id === home ? " home-active" : "")
                  }
                  aria-pressed={home === board.id}
                  onClick={() =>
                    void run(async () => {
                      const result = await server<{ home: string | null }>(
                        "/home",
                        "PUT",
                        { home: board.id === home ? null : board.id! },
                      );
                      setHome(result.home);
                    })
                  }
                >
                  <House />
                  {board.id === home
                    ? "Стартовый · снять"
                    : "Открывать при входе"}
                </button>
                {manages && board.author && (
                  <button
                    className="control"
                    aria-expanded={sharing}
                    onClick={() => {
                      if (sharing) share(false);
                      else
                        void run(async () => {
                          updateMembers(
                            await server<typeof members>(
                              "/" + board.id + "/shares",
                            ),
                          );
                          share(true);
                        });
                    }}
                  >
                    <Users />
                    Поделиться
                  </button>
                )}
                {!readonly && board.role !== "owner" && (
                  <button className="control" onClick={() => save(true)}>
                    <Copy />
                    Создать личную копию
                  </button>
                )}
              </>
            )}
            {editing ? (
              <>
                <button
                  className="control"
                  disabled={board.panels.length >= 20}
                  onClick={() => openEditor(fresh(board.panels))}
                >
                  <Plus />
                  Добавить график
                </button>
                {!!undo.length && (
                  <button
                    className="control"
                    onClick={() => {
                      set({ ...board, panels: undo[undo.length - 1] });
                      remember(undo.slice(0, -1));
                      mark(true);
                      choose("");
                    }}
                  >
                    Отменить шаг
                  </button>
                )}
                {board.id && (
                  <>
                    <button
                      className="control"
                      disabled={!board.name.trim()}
                      onClick={() => save(true)}
                    >
                      <Copy />
                      Сохранить копию
                    </button>
                    {manages && (
                      <button
                        className="control"
                        title="Удалить дашборд"
                        onClick={() => {
                          if (
                            confirm(
                              "Удалить «" +
                                board.name +
                                "» с сервера для всех пользователей?",
                            )
                          )
                            void run(async () => {
                              await server(
                                "/" + board.id + "?revision=" + board.revision,
                                "DELETE",
                              );
                              if (home === board.id) setHome(null);
                              await refresh();
                            });
                        }}
                      >
                        <Trash2 />
                      </button>
                    )}
                    <button
                      className="control"
                      onClick={() => {
                        if (leave()) void run(() => refresh(board.id));
                      }}
                    >
                      Отмена
                    </button>
                  </>
                )}
                <button
                  className="control db-primary"
                  disabled={!board.name.trim()}
                  onClick={() => save()}
                >
                  <Save />
                  Сохранить на сервере
                </button>
              </>
            ) : (
              (board.role === "editor" || manages) && (
                <button
                  className="control"
                  onClick={() => {
                    share(false);
                    edit(true);
                    select(undefined);
                  }}
                >
                  <Pencil />
                  Изменить дашборд
                </button>
              )
            )}
          </div>
        </div>
        <small>
          {editing
            ? "Перетащите панель за левый значок, измените размер за правый нижний угол или нажмите на размеры. Соседние панели сдвигаются автоматически. "
            : "Выберите интервал на графике для просмотра журнала. "}
          {board.role === "manager"
            ? "Администрирование · " + (board.author ?? "Общий дашборд")
            : readonly
              ? "Наблюдатель · только просмотр"
              : board.role === "legacy"
                ? "Общий дашборд до введения аккаунтов · только просмотр."
                : board.author && board.role !== "owner"
                  ? "Владелец · " +
                    board.author +
                    " · " +
                    (board.role === "editor"
                      ? "редактирование"
                      : "только просмотр")
                  : "Вы владелец. Доступом можно управлять после сохранения."}
        </small>
        {sharing && manages && (
          <section className="card grant">
            <h2>Доступ коллег</h2>
            <small>
              Введите логин зарегистрированного коллеги. Редактор может менять
              панели и название. Владелец и администратор управляют доступом и
              удалением. Наблюдатели могут только просматривать данные.
            </small>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                grant(login, access);
              }}
            >
              <input
                aria-label="Логин коллеги"
                placeholder="Логин коллеги"
                value={login}
                required
                maxLength={32}
                onChange={(e) => setLogin(e.target.value)}
              />
              <select
                aria-label="Права коллеги"
                value={access}
                onChange={(e) => setAccess(e.target.value)}
              >
                <option value="viewer">Просмотр</option>
                <option value="editor">Редактирование</option>
              </select>
              <button className="control db-primary" disabled={!login.trim()}>
                Предоставить доступ
              </button>
            </form>
            {!members.length && <small>Пока доступ есть только у вас.</small>}
            {members.map((m) => (
              <div key={m.username} className="grant-row">
                <b>{m.username}</b>
                <select
                  aria-label={"Права · " + m.username}
                  value={m.role}
                  onChange={(e) => grant(m.username, e.target.value)}
                >
                  <option value="viewer">Просмотр</option>
                  <option value="editor">Редактирование</option>
                </select>
                <button
                  className="control"
                  onClick={() => grant(m.username, "revoke")}
                >
                  Отозвать доступ
                </button>
              </div>
            ))}
          </section>
        )}
        {editing && selected && (
          <div className="db-adjust card">
            <b>{selected.title}</b>
            {(["x", "y", "w", "h"] as ResizeKey[]).map((key, i) => {
              const min = [0, 0, 4, 3][i],
                max = [12 - selected.w, 300, 12 - selected.x, 10][i],
                offset = i < 2 ? 1 : 0;
              return (
                <label key={key}>
                  {["Столбец", "Строка", "Ширина", "Высота"][i]}
                  <select
                    value={selected[key]}
                    onChange={(e) =>
                      change(
                        arrange(board.panels, {
                          ...selected,
                          [key]: +e.target.value,
                        }),
                      )
                    }
                  >
                    {Array.from({ length: max - min + 1 }, (_, n) => (
                      <option key={n} value={n + min}>
                        {n + min + offset}
                      </option>
                    ))}
                  </select>
                </label>
              );
            })}
            <button title="Закрыть размеры" onClick={() => choose("")}>
              <X />
            </button>
          </div>
        )}
        {!board.panels.length && (
          <div className="card db-empty">
            <h2>Пока нет графиков</h2>
            {(editing || manages || board.role === "editor") && (
              <button
                className="control"
                onClick={() => {
                  edit(true);
                  openEditor(fresh([]));
                }}
              >
                Добавить первый график
              </button>
            )}
          </div>
        )}
        <div className={"db-grid" + (drag ? " moving" : "")} ref={grid}>
          {board.panels.map((item) => {
            const p = preview?.find((q) => q.id === item.id) ?? item;
            const data = cubes[query(p)];
            return (
              <section
                key={p.id}
                className={
                  "card db-panel" + (drag?.p.id === p.id ? " dragged" : "")
                }
                style={{
                  gridColumn: p.x + 1 + " / span " + p.w,
                  gridRow: p.y + 1 + " / span " + p.h,
                  order: p.y * 12 + p.x,
                }}
              >
                <div className="db-head">
                  {editing && handle(p)}
                  <h2 title={p.title}>{p.title}</h2>
                  {editing && (
                    <>
                      <button
                        title={"Положение и размер · " + p.title}
                        onClick={() => choose(adjust === p.id ? "" : p.id)}
                      >
                        {p.w} × {p.h}
                      </button>
                      <button
                        title={"Настроить · " + p.title}
                        onClick={() => openEditor(p)}
                      >
                        <Pencil />
                      </button>
                      <button
                        title={"Дублировать · " + p.title}
                        disabled={board.panels.length >= 20}
                        onClick={() =>
                          change(
                            [...board.panels, fresh(board.panels, p)].sort(
                              sorted,
                            ),
                          )
                        }
                      >
                        <Copy />
                      </button>
                      <button
                        title={"Убрать · " + p.title}
                        onClick={() =>
                          change(board.panels.filter((q) => q.id !== p.id))
                        }
                      >
                        <X />
                      </button>
                    </>
                  )}
                </div>
                {data ? (
                  <Graph p={p} data={data} inspect={inspect} />
                ) : (
                  <p>{last ? "Данные пока недоступны" : "Загрузка…"}</p>
                )}
                {editing && handle(p, true)}
              </section>
            );
          })}
        </div>
      </fieldset>
      {selection && (
        <div className="ar-detail db-records">
          <div className="ar-line">
            <h2>{selection.title}</h2>
            <button onClick={() => select(undefined)}>
              Закрыть интервал ×
            </button>
          </div>
          <small>Графики зафиксированы до закрытия интервала.</small>
          <Logs
            key={selection.params}
            params={selection.params}
            active=""
            compact={false}
            expand={() => select(undefined)}
          />
        </div>
      )}
    </div>
  );
}
