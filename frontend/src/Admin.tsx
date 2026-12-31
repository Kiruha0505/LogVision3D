import Sources from "./Sources";
import { useEffect, useState } from "react";
import {
  RefreshCw,
  Settings2,
  LayoutDashboard,
  ShieldCheck,
} from "lucide-react";
import { request, num, type Account, type Demo } from "./api";
import Access from "./Access";
import "./admin.css";

type Member = Pick<Account, "id" | "username" | "role"> & {
  pending: boolean;
  blocked: boolean;
  boards: number;
};
type Status = {
  pg_bytes: number;
  redis_bytes: number;
  ch_bytes: number | null;
  pg_ms: number;
  redis_ms: number;
  ch_ms: number;
  rows: number;
  writer: boolean;
  writer_error?: string;
  queue_age: number;
  rejected: number;
  worker: boolean;
  generator: boolean;
  error?: string;
  queue: number;
  stamp?: number;
};
type Options = {
  important_services: string[];
  cluster_size: number;
  similarity: number;
  perplexity: number;
  days: number;
};
type Entry = {
  id: number;
  actor: string;
  action: string;
  target: string;
  ts: string;
};
const roles = {
  admin: "Администратор",
  developer: "Разработчик",
  observer: "Наблюдатель",
};
const mb = (bytes: number) => num(Math.round(bytes / 104857.6) / 10) + " МБ";
async function admin<T>(path: string, body?: unknown): Promise<T> {
  const r = await request(
    "/api/v1/admin/" + path,
    body
      ? {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Проверьте значения полей",
    );
  return data;
}
function Health({
  demo,
  emulator,
  boards,
}: {
  demo?: Demo;
  emulator: () => void;
  boards: () => void;
}) {
  const [status, set] = useState<Status>(),
    [failed, fail] = useState(false),
    [time, stamp] = useState("");
  const [tick, refresh] = useState(0);
  useEffect(() => {
    let alive = true;
    const poll = () =>
      admin<Status>("status")
        .then((r) => {
          if (alive) {
            set(r);
            fail(false);
            stamp(new Date().toLocaleTimeString("ru-RU"));
          }
        })
        .catch(() => {
          if (alive) fail(true);
        });
    poll();
    const timer = setInterval(poll, 15000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [tick]);
  const s = status;
  return (
    <>
      <div className="ar-line">
        <h2>Состояние системы</h2>
        <button className="control" onClick={() => refresh(tick + 1)}>
          <RefreshCw />
          {time || "Проверить"}
        </button>
      </div>
      {failed && (
        <p role="alert">
          Нет ответа от API или хранилища сеансов. Последняя проверка не
          удалась.
        </p>
      )}
      {s && (
        <div className="admin-cards">
          {(
            [
              [
                "PostgreSQL",
                true,
                mb(s.pg_bytes),
                "Размер базы · " + s.pg_ms + " мс",
              ],
              [
                "ClickHouse",
                s.ch_bytes !== null,
                s.ch_bytes === null ? "Нет ответа" : mb(s.ch_bytes),
                s.ch_bytes === null
                  ? "Запрос не выполнен"
                  : num(s.rows) + " строк логов · " + s.ch_ms + " мс",
              ],
              [
                "Redis",
                true,
                mb(s.redis_bytes),
                "Занято памяти · " + s.redis_ms + " мс",
              ],
              [
                "ML-обработчик",
                s.worker && !s.error,
                s.error || (s.worker ? "Работает" : "Задержка"),
                s.stamp
                  ? "Снимок " + new Date(s.stamp).toLocaleString("ru-RU")
                  : "Нет снимка",
              ],
              [
                "Генератор",
                s.generator,
                s.generator
                  ? demo?.paused
                    ? "На паузе"
                    : (demo?.rate ?? "—") + " событий/с"
                  : "Нет сигнала",
                demo?.scenarios[demo.mode] ?? "—",
              ],
              ["Запись в БД", s.writer && !s.writer_error,
              s.writer_error || (s.writer ? "Работает" : "Нет сигнала"),
              "Отклонено пакетов в буфере · " + s.rejected],
            ["Очередь Redis", s.queue < 128, num(s.queue), "Ожидание старейшего пакета · " + s.queue_age + " с"],
            ] as const
          ).filter(([name]) => !demo?.live || name !== "Генератор").map(([name, ok, value, sub]) => (
            <article key={name} className="card">
              <h3>
                <i className={ok ? "ok" : ""} />
                {name}
              </h3>
              <strong>{value}</strong>
              <small>{sub}</small>
            </article>
          ))}
        </div>
      )}
      <div className="admin-links">
        {demo?.live ? <article className="card">
          <b>Приём внешних логов</b>
          <small>{demo.last ? "Последний пакет " + new Date(Number(demo.last)).toLocaleString("ru-RU") : "Пакетов пока нет"}</small>
          <small>POST /v1/logs (OTLP JSON) или /api/v1/logs (JSON)</small>
        </article> : <button className="card" disabled={!demo} onClick={emulator}>
          <Settings2 />
          <b>Эмулятор логов</b>
          <small>Сценарий, скорость потока и пауза</small>
        </button>}
        <button className="card" onClick={boards}>
          <LayoutDashboard />
          <b>Все дашборды</b>
          <small>Просмотр, редактирование, доступ и удаление</small>
        </button>
      </div>
    </>
  );
}
function Users({ self, live }: { self: string; live: boolean }) {
  const [rows, set] = useState<Member[]>([]),
    [query, filter] = useState(""),
    [busy, lock] = useState(false),
    [error, fail] = useState("");
  async function load() {
    set(await admin<Member[]>("users"));
  }
  useEffect(() => {
    load().catch(() => fail("Не удалось получить пользователей"));
  }, []);
  async function update(m: Member, patch: Partial<Member>) {
    const { blocked, role } = { ...m, ...patch };
    if (
      !confirm(
        "Пользователь " +
          m.username +
          " · " +
          roles[role] +
          " · " +
          (blocked ? "заблокирован" : "активен") +
          ". Завершить его сеансы и применить изменения?",
      )
    )
      return;
    lock(true);
    fail("");
    try {
      await admin("users/" + m.id, { blocked, role });
      await load();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      lock(false);
    }
  }
  return (
    <section className="card report">
      <div className="ar-line">
        <h2>Пользователи · {rows.length}</h2>
        <input
          placeholder="Поиск по логину"
          aria-label="Поиск по логину"
          value={query}
          onChange={(e) => filter(e.target.value)}
        />
      </div>
      <p>
        Наблюдатель просматривает данные. Разработчик создаёт дашборды и делится
        ими. Администратор управляет всей системой и видит все дашборды.
      </p>
      {error && <p role="alert">{error}</p>}
      {live && <Access members={rows} reload={load} />}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Логин</th>
              <th>Роль</th>
              <th>Дашборды</th>
              <th>Статус</th>
              <th>Действие</th>
            </tr>
          </thead>
          <tbody>
            {rows
              .filter((m) => m.username.includes(query.trim().toLowerCase()))
              .map((m) => (
                <tr key={m.id}>
                  <td>
                    {m.username}
                    {m.id === self ? " · вы" : ""}
                  </td>
                  <td>
                    <select
                      disabled={busy || m.id === self || m.pending}
                      aria-label={"Роль " + m.username}
                      value={m.role}
                      onChange={(e) =>
                        update(m, { role: e.target.value as Member["role"] })
                      }
                    >
                      {Object.entries(roles).map(([r, v]) => (
                        <option key={r} value={r}>
                          {v}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>{m.boards}</td>
                  <td>{m.blocked ? "Заблокирован" : m.pending ? "Ждёт активации" : "Активен"}</td>
                  <td>
                    {m.id !== self && (
                      <button
                        className="control"
                        disabled={busy}
                        onClick={() => update(m, { blocked: !m.blocked })}
                      >
                        {m.blocked ? "Разблокировать" : "Заблокировать"}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
function Settings() {
  const [initial, set] = useState<Options>(),
    [note, say] = useState(""),
    [busy, lock] = useState(false);
  useEffect(() => {
    admin<Options>("settings")
      .then(set)
      .catch(() => say("Не удалось получить настройки"));
  }, []);
  if (!initial) return <p>{note || "Загрузка…"}</p>;
  return (
    <form
      className="card report"
      onSubmit={async (e) => {
        e.preventDefault();
        const raw = new FormData(e.currentTarget);
        const important = String(raw.get("important") ?? "").trim().split(/[,\s]+/).filter(Boolean);
        raw.delete("important");
        const values = Object.fromEntries(
          [...raw].map(([k, v]) => [k, Number(v)]),
        );
        const shorter = values.days < initial.days;
        if (
          shorter &&
          !confirm(
            "Сократить хранение до " +
              values.days +
              " дн.? Старые логи, эмбеддинги и снимки будут удалены без возможности восстановления.",
          )
        )
          return;
        lock(true);
        say("");
        try {
          set(
            await admin<Options>("settings", {
              ...values,
              important_services: important,
              confirm_shorter: shorter,
            }),
          );
          say(
            "Сохранено. ML-обработчик применит параметры на следующем цикле.",
          );
        } catch (e) {
          say((e as Error).message);
        } finally {
          lock(false);
        }
      }}
    >
      <h2>Анализ и хранение</h2>
      <p>
        Эмбеддинги SBERT · 384 измерения. Настройки применяются ко всей
        установке. Существующие снимки сохраняют исходные результаты.
      </p>
      {(
        [
          [
            "cluster_size",
            "HDBSCAN · минимальный размер группы",
            3,
            30,
            1,
            "Число уникальных шаблонов. Меньшие группы считаются выбросами.",
          ],
          [
            "similarity",
            "SBERT · порог сходства",
            0,
            1,
            0.01,
            "Если сходство с ближайшим шаблоном ниже порога, сообщение считается аномалией.",
          ],
          [
            "perplexity",
            "t-SNE · перплексия",
            2,
            50,
            1,
            "Влияет на взаимное расположение точек в 3D. На малых выборках значение ограничивается автоматически.",
          ],
          [
            "days",
            "Срок хранения, дни",
            1,
            365,
            1,
            "Логи и эмбеддинги удаляются фоновыми операциями ClickHouse. История снимков и сценариев очищается при расчёте. Дашборды и аудит сохраняются.",
          ],
        ] as const
      ).map(([key, title, min, max, step, hint]) => (
        <label key={key} className="admin-option">
          <span>
            {title}
            <small>{hint}</small>
          </span>
          <input
            type="number"
            aria-label={title}
            name={key}
            min={min}
            max={max}
            step={step}
            required
            defaultValue={initial[key]}
          />
        </label>
      ))}
      <label className="admin-option">
        <span>Важные сервисы<small>Через запятую. У группы с таким сервисом вес до 8 баллов вместо 4. Пустое поле уравнивает все сервисы.</small></span>
        <input style={{width:"min(340px,100%)"}} name="important" defaultValue={initial.important_services.join(", ")} aria-label="Важные сервисы" />
      </label>
      <div className="ar-line">
        <button className="control db-primary" disabled={busy}>
          Сохранить настройки
        </button>
        <small role="status">{note}</small>
      </div>
    </form>
  );
}
function Audit() {
  const [rows, set] = useState<Entry[]>([]),
    [error, fail] = useState(""),
    [more, next] = useState(false);
  async function load(before?: number) {
    try {
      const data = await admin<Entry[]>(
        "audit" + (before ? "?before=" + before : ""),
      );
      next(data.length > 50);
      set([...(before ? rows : []), ...data.slice(0, 50)]);
      fail("");
    } catch {
      fail("Журнал недоступен");
    }
  }
  useEffect(() => {
    void load();
  }, []);
  return (
    <section className="card report">
      <div className="ar-line">
        <h2>Журнал действий</h2>
        <button className="control" onClick={() => load()}>
          <RefreshCw />
          Обновить
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Время</th>
              <th>Пользователь</th>
              <th>Действие</th>
              <th>Объект</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{new Date(r.ts).toLocaleString("ru-RU")}</td>
                <td>{r.actor}</td>
                <td>{r.action}</td>
                <td>{r.target || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {more && (
        <button className="control" onClick={() => load(rows.at(-1)?.id)}>
          Показать ещё
        </button>
      )}
    </section>
  );
}
export default function Admin({
  account,
  demo,
  emulator,
  boards,
}: {
  account: Account;
  demo?: Demo;
  emulator: () => void;
  boards: () => void;
}) {
  const [tab, go] = useState(0);
  return (
    <div className="activity-report admin">
      <div className="ar-line">
        <div className="ar-tabs">
          {["Система", "Пользователи", "ML и хранение", "Журнал действий", ...(demo?.live ? ["Источники"] : [])].map(
            (t, i) => (
              <button key={t} aria-pressed={tab === i} onClick={() => go(i)}>
                {t}
              </button>
            ),
          )}
        </div>
        <small>
          <ShieldCheck /> Администратор · {account.username}
        </small>
      </div>
      {tab === 0 ? (
        <Health {...{ demo, emulator, boards }} />
      ) : tab === 1 ? (
        <Users self={account.id} live={!!demo?.live} />
      ) : tab === 2 ? (
        <Settings />
      ) : tab === 4 && demo?.live ? (
        <Sources />
      ) : (
        <Audit />
      )}
    </div>
  );
}
