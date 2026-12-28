import { useEffect, useState, type ReactNode } from "react";
import { ArrowRight, Box, Eye, EyeOff } from "lucide-react";
import { identify, request, type Account } from "./api";
import "./account.css";

export default function AccountGate({
  children,
}: {
  children: (account: Account, logout: () => void) => ReactNode;
}) {
  const [account, set] = useState<Account | null>();
  type Page = "login" | "register" | "setup" | "join" | "reset";
  const [mode, setMode] = useState<"demo" | "live" | "first">();
  const [page, change] = useState<Page>("login");
  const [notice, notify] = useState("");
  const register = page !== "login";
  const coded = register && page !== "register";
  function switchPage(next: Page) {
    change(next);
    show(false);
    notify("");
    fail("");
  }
  useEffect(() => {
    let active = true;
    async function init() {
      const mode = await request("/api/v1/demo");
      if (!mode.ok) throw Error();
      const data = await mode.json();
      if (data.live) {
        const res = await request("/api/v1/auth/setup");
        if (!res.ok) throw Error();
        const { first } = await res.json();
        if (!active) return;
        setMode(first ? "first" : "live");
        if (first) change("setup");
      } else if (active && data.scenarios) setMode("demo");
    }
    init().catch(() => {
      if (active) fail("Не удалось определить режим. Обновите страницу.");
    });
    return () => {
      active = false;
    };
  }, []);
  const [busy, lock] = useState(false),
    [visible, show] = useState(false);
  const [error, fail] = useState("");
  function enter(user: Account | null) {
    identify(user?.id ?? "");
    set(user);
    show(false);
    if (user) change("login");
  }
  useEffect(() => {
    function expired() {
      enter(null);
      fail("Сеанс завершён. Войдите снова.");
    }
    window.addEventListener("lv-expired", expired);
    request("/api/v1/auth/me")
      .then(async (r) => {
        if (r.status === 401) enter(null);
        else if (r.ok) enter(await r.json());
        else throw Error();
      })
      .catch(() => {
        enter(null);
        fail("Сервер недоступен. Повторите попытку.");
      });
    return () => window.removeEventListener("lv-expired", expired);
  }, []);
  async function logout() {
    if (!confirm("Выйти из аккаунта? Несохранённые изменения будут потеряны."))
      return;
    try {
      const res = await request("/api/v1/auth/logout", { method: "POST" });
      if (!res.ok) throw Error();
      enter(null);
      fail("");
    } catch {
      alert("Не удалось завершить сеанс на сервере. Повторите попытку.");
    }
  }
  if (account) return children(account, logout);
  if (account === undefined)
    return <div className="login-page">Проверяем сеанс…</div>;
  return (
    <div className="login-page">
      <div className="login-card">
        <section>
          <div className="login-brand">
            <Box />
            LogVision 3D
          </div>
          <svg viewBox="0 0 360 200" aria-hidden="true">
            {[
              [56, 110, 24],
              [158, 79, 49],
              [268, 135, 32],
              [297, 46, 16],
              [104, 165, 11],
            ].map(([x, y, r], j) => (
              <g
                key={j}
                transform={"translate(" + x + " " + y + ") rotate(-25)"}
                stroke={
                  ["#9ed0c3", "#d6dc91", "#f39a74", "#93aedb", "#e9ce76"][j]
                }
                fill="none"
                strokeWidth=".8"
              >
                <circle r={r} />
                {[0.2, 0.5, 0.8].map((n) => (
                  <g key={n}>
                    <ellipse rx={r * n} ry={r} />
                    <ellipse rx={r} ry={r * n} />
                  </g>
                ))}
              </g>
            ))}
          </svg>
          <h2>Рабочее пространство</h2>
          <p>Личные дашборды, общий журнал событий и 3D-карта инцидентов.</p>
        </section>
        <form
          key={page}
          onSubmit={async (e) => {
            e.preventDefault();
            const data = new FormData(e.currentTarget);
            notify("");
            if (coded && data.get("repeat") !== data.get("password")) {
              fail("Пароли не совпадают");
              return;
            }
            lock(true);
            fail("");
            try {
              const res = await request(
                "/api/v1/auth/" + (coded ? "redeem" : page),
                {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({
                    username: data.get("username"),
                    password: data.get("password"),
                    ...(coded
                      ? { kind: page, code: String(data.get("code")).trim() }
                      : {}),
                  }),
                },
              );
              if (res.status === 429) {
                fail("Слишком много попыток. Попробуйте позже.");
                return;
              }
              const result = await res.json();
              if (res.ok && page === "reset") {
                switchPage("login");
                notify("Пароль изменён. Войдите с новым паролем.");
              } else if (res.ok) {
                if (coded) setMode("live");
                enter(result);
              } else
                fail(
                  typeof result.detail === "string"
                    ? result.detail
                    : "Проверьте логин и длину пароля.",
                );
            } catch {
              fail("Сервер недоступен. Повторите попытку.");
            } finally {
              lock(false);
            }
          }}
        >
          <h1>
            {
              {
                login: "Вход в LogVision",
                register: "Регистрация",
                setup: "Первый администратор",
                join: "Вход по приглашению",
                reset: "Новый пароль",
              }[page]
            }
          </h1>
          {notice && <p role="status">{notice}</p>}
          {page === "setup" && (
            <div className="access-help">
              Придумайте логин и пароль. Код владельца находится на сервере в{" "}
              <code>.local/first-admin.txt</code>. После входа удалите файл.
              <details>
                <summary>Нет файла или код истёк?</summary>На сервере из папки
                проекта выполните{" "}
                <code>docker compose exec backend python -m app.owner</code>.
                Новый код действует 24 часа.
              </details>
            </div>
          )}
          {page === "join" && (
            <div className="access-help">
              Введите логин и код, полученные от администратора. Пароль задайте
              сами.
            </div>
          )}
          {page === "reset" && (
            <div className="access-help">
              Получите у администратора код на 15 минут. После смены пароля все
              прежние сеансы завершатся.
              <details>
                <summary>Вы администратор?</summary>В консоли сервера выполните{" "}
                <code>
                  docker compose exec backend python -m app.owner --reset LOGIN
                </code>
                , заменив LOGIN своим логином.
              </details>
            </div>
          )}
          {coded && (
            <label>
              Одноразовый код
              <input
                name="code"
                type="password"
                autoComplete="one-time-code"
                required
                maxLength={64}
              />
            </label>
          )}
          <label>
            Логин
            <input
              name="username"
              required
              autoComplete="username"
              pattern="[A-Za-z0-9._\-]{3,32}"
              maxLength={32}
              title="От 3 до 32 символов · латиница, цифры, точка, дефис или подчёркивание"
            />
          </label>
          {(page === "register" || page === "setup") && (
            <small>
              3–32 символа · латиница, цифры, точка, дефис или подчёркивание. По
              этому логину вам смогут открыть доступ.
            </small>
          )}
          <label>
            Пароль
            <span>
              <input
                name="password"
                type={visible ? "text" : "password"}
                required
                minLength={coded ? 15 : 10}
                maxLength={128}
                autoComplete={register ? "new-password" : "current-password"}
              />
              <button
                type="button"
                aria-label={visible ? "Скрыть пароль" : "Показать пароль"}
                onClick={() => show(!visible)}
              >
                {visible ? <EyeOff /> : <Eye />}
              </button>
            </span>
          </label>
          {register && <small>От {coded ? 15 : 10} до 128 символов</small>}
          {coded && (
            <label>
              Повторите пароль
              <input
                name="repeat"
                type="password"
                required
                maxLength={128}
                autoComplete="new-password"
              />
            </label>
          )}
          {error && <p role="alert">{error}</p>}
          <button className="db-primary control" disabled={busy}>
            {
              {
                login: "Войти",
                register: "Создать аккаунт",
                setup: "Создать администратора",
                join: "Активировать аккаунт",
                reset: "Сохранить пароль",
              }[page]
            }
            <ArrowRight />
          </button>
          {(["login", "setup", "register", "join", "reset"] as Page[])
            .filter(
              (next) =>
                next !== page &&
                (next === "login" ||
                  (page === "login" &&
                    (next === "setup"
                      ? mode === "first"
                      : next === "register"
                        ? mode === "demo"
                        : mode === "live"))),
            )
            .map((next) => (
              <button
                key={next}
                type="button"
                disabled={busy}
                onClick={() => switchPage(next)}
              >
                {
                  {
                    login: "Вернуться ко входу",
                    setup: "Создать администратора",
                    register: "Зарегистрироваться",
                    join: "У меня есть приглашение",
                    reset: "Забыли пароль?",
                  }[next]
                }
              </button>
            ))}
        </form>
      </div>
    </div>
  );
}
