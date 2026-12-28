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
  const [allow, setAllow] = useState(false);
  useEffect(() => {
    fetch("/api/v1/demo")
      .then((r) => r.json())
      .then((d) => setAllow(!d.live && !!d.scenarios))
      .catch(() => setAllow(false))
  }, []);
  const [register, toggle] = useState(false),
    [busy, lock] = useState(false),
    [visible, show] = useState(false);
  const [error, fail] = useState("");
  function enter(user: Account | null) {
    identify(user?.id ?? "");
    set(user);
    show(false);
    toggle(false);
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
          onSubmit={async (e) => {
            e.preventDefault();
            lock(true);
            fail("");
            const data = new FormData(e.currentTarget);
            try {
              const res = await request(
                "/api/v1/auth/" + (register ? "register" : "login"),
                {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({
                    username: data.get("username"),
                    password: data.get("password"),
                  }),
                },
              );
              const result = await res.json();
              if (res.ok) enter(result);
              else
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
          <h1>{register ? "Регистрация" : "Вход в LogVision"}</h1>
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
          {register && (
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
                minLength={10}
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
          {register && <small>От 10 до 128 символов</small>}
          {error && <p role="alert">{error}</p>}
          <button className="db-primary control" disabled={busy}>
            {register ? "Создать аккаунт" : "Войти"}
            <ArrowRight />
          </button>
          {allow && <button
            type="button"
            disabled={busy}
            onClick={() => {
              toggle(!register);
              fail("");
              show(false);
            }}
          >
            {register ? "Уже есть аккаунт? Войти" : "Зарегистрироваться"}
          </button>}
        </form>
      </div>
    </div>
  );
}
