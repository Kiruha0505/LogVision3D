import { useEffect, useState } from "react";
import { request } from "./api";

const labels = {
  activate: "Создать сотрудника",
  invite: "Пригласить",
  reset: "Сбросить пароль",
};
const types = {
  activate: "Активация",
  invite: "Приглашение",
  reset: "Сброс пароля",
};
type Kind = keyof typeof labels;
type Grant = {
  id: string;
  username: string;
  kind: Kind;
  expires: string;
  role: string;
};
type Member = {
  username: string;
  pending: boolean;
  role: string;
  blocked: boolean;
};
const url = "/api/v1/admin/access";
const date = (v: string) => new Date(v).toLocaleString("ru-RU");
export default function Access({
  members,
  reload,
}: {
  members: Member[];
  reload: () => Promise<void>;
}) {
  const [kind, select] = useState<Kind>("activate");
  const [codes, list] = useState<Grant[]>([]);
  const [issued, set] = useState<Grant & { code: string }>();
  const [error, warn] = useState("");
  const [busy, lock] = useState(false);
  const [name, edit] = useState("");
  const pending = members.find(
    (m) => m.pending && m.username === name.toLowerCase(),
  );
  const eligible = members.filter((m) => !m.blocked && m.role !== "admin");
  async function refresh() {
    const r = await request(url);
    if (!r.ok) throw Error("Не удалось обновить список");
    const next: Grant[] = await r.json();
    list(next);
    set((old) => (next.some((g) => g.id === old?.id) ? old : undefined));
  }
  useEffect(() => {
    refresh().catch(() => warn("Не удалось получить список кодов"));
  }, []);
  useEffect(() => {
    if (!issued) return;
    const timer = setTimeout(() => set(undefined), 120000);
    return () => clearTimeout(timer);
  }, [issued]);
  async function send(data: FormData | string) {
    lock(true);
    warn("");
    set(undefined);
    try {
      const r =
        typeof data === "string"
          ? await request(url + "/" + data, { method: "DELETE" })
          : await request(url, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                kind,
                username: name,
                role: data.get("role") || "observer",
                confirmation: data.get("confirmation"),
              }),
            });
      if (r.status === 429)
        throw Error("Слишком много попыток. Попробуйте позже.");
      const result = await r.json();
      if (!r.ok) throw Error(result.detail || "Не удалось выполнить операцию");
      if (result.code) set(result);
      await Promise.all([refresh(), reload()]);
    } catch (e) {
      warn((e as Error).message);
    } finally {
      lock(false);
    }
  }
  return (
    <div className="access-area">
      <div className="ar-line">
        <div className="ar-tabs">
          {(Object.keys(labels) as Kind[]).map((k) => (
            <button
              key={k}
              type="button"
              disabled={busy}
              aria-pressed={kind === k}
              onClick={() => {
                select(k);
                edit("");
                set(undefined);
                warn("");
              }}
            >
              {labels[k]}
            </button>
          ))}
        </div>
      </div>
      <small>
        {kind === "reset"
          ? "Сначала подтвердите личность сотрудника. Код действует 15 минут. После смены пароля старые сеансы завершатся."
          : kind === "activate"
            ? "Аккаунт появится сразу. Сотрудник задаст пароль при активации. Для повторной выдачи введите его логин."
            : "Аккаунт появится после принятия приглашения. Роль назначаете вы. Код действует 24 часа."}{" "}
        Новый код заменяет прежний для этого логина.
      </small>
      <form
        key={kind}
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          e.currentTarget.reset();
          void send(data);
        }}
      >
        <label>
          Логин сотрудника
          {kind === "reset" ? (
            <select
              required
              value={name}
              onChange={(e) => edit(e.target.value)}
            >
              <option value="">Выберите сотрудника</option>
              {eligible
                .filter((m) => !m.pending)
                .map((m) => (
                  <option key={m.username}>{m.username}</option>
                ))}
            </select>
          ) : (
            <input
              value={name}
              onChange={(e) => edit(e.target.value)}
              autoComplete="off"
              placeholder="Например, ivan.petrov"
              required
              pattern="[A-Za-z0-9._\-]{3,32}"
              maxLength={32}
            />
          )}
        </label>
        {kind !== "reset" && (
          <label>
            Роль
            {kind === "activate" && pending ? (
              <b>
                {pending.role === "observer" ? "Наблюдатель" : "Разработчик"}
              </b>
            ) : (
              <select name="role">
                <option value="observer">Наблюдатель</option>
                <option value="developer">Разработчик</option>
              </select>
            )}
          </label>
        )}
        <label>
          Ваш пароль администратора
          <input
            type="password"
            autoComplete="current-password"
            name="confirmation"
            required
            minLength={10}
            maxLength={128}
          />
        </label>
        <button className="control db-primary" disabled={busy}>
          {kind === "activate" && !pending
            ? "Создать и выдать код"
            : "Выдать код"}
        </button>
      </form>
      {error && <div role="alert">{error}</div>}
      {issued && (
        <div className="access-issued" role="status">
          <b>
            {types[issued.kind]} · {issued.username} · до {date(issued.expires)}
          </b>
          <div className="access-row">
            <code>{issued.code}</code>
            <button
              className="control"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(issued.code);
                  warn("Код скопирован");
                } catch {
                  warn("Выделите код и скопируйте вручную");
                }
              }}
            >
              Копировать
            </button>
            <button className="control" onClick={() => set(undefined)}>
              Скрыть
            </button>
          </div>
          <small>
            Передайте логин и код лично или по защищённому каналу. На странице
            входа выберите «
            {issued.kind === "reset"
              ? "Забыли пароль?"
              : "У меня есть приглашение"}
            ». Код скроется через две минуты.
          </small>
        </div>
      )}
      <details
        onToggle={(e) => {
          if (e.currentTarget.open)
            refresh().catch(() => warn("Обновите страницу"));
        }}
      >
        <summary>Действующие коды · {codes.length}</summary>
        {codes.map((g) => (
          <div key={g.id} className="access-row">
            <b>{g.username}</b> {types[g.kind]} · до {date(g.expires)}{" "}
            <button
              className="control"
              disabled={busy}
              onClick={() => send(g.id)}
            >
              Отозвать
            </button>
          </div>
        ))}
      </details>
    </div>
  );
}
