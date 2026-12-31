import { useState, useEffect } from "react";
import { request } from "./api";

type Source = {
  id: string;
  label: string;
  services: string[];
  last: number | null;
  revoked: string | null;
};

async function send<T>(suffix = "", options?: RequestInit): Promise<T> {
  const response = await request("/api/v1/admin/sources" + suffix, options);
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Проверьте поля");
  return data;
}

export default function Sources() {
  const [rows, setRows] = useState<Source[]>([]);
  const [busy, lock] = useState(false);
  const [token, reveal] = useState("");
  const [error, fail] = useState("");
  async function refresh() {
    try { setRows(await send<Source[]>()); fail(""); }
    catch (e) { fail((e as Error).message); }
  }
  useEffect(() => { void refresh(); }, []);
  return <section className="card report">
    <h2>Ключи для приёма логов</h2>
    <p>Один ключ на источник. Для ротации создайте новый, переключите отправителя, проверьте приём и отзовите старый.</p>
    <p>Список ограничивает запись. Все участники установки по-прежнему видят общий журнал. Общий ключ из настроек сервера управляется отдельно.</p>
    {token ? <div className="issued-source">
      <strong>Сохраните ключ сейчас. Повторно показать его нельзя.</strong>
      <input aria-label="Новый ключ источника" readOnly value={token} onFocus={e => e.currentTarget.select()} />
      <button className="control" onClick={() => reveal("")}>Ключ сохранён, скрыть</button>
    </div> : <form className="source-create" onSubmit={async e => {
      e.preventDefault();
      const form = e.currentTarget;
      const fields = new FormData(form);
      const body = JSON.stringify({
        label: String(fields.get("label")).trim(),
        services: String(fields.get("services")).trim().split(/[,\s]+/),
        confirmation: fields.get("password")
      });
      lock(true);
      fail("");
      (form.elements.namedItem("password") as HTMLInputElement).value = "";
      try {
        const created = await send<{token:string}>("", {method:"POST", headers:{"Content-Type":"application/json"}, body});
        form.reset();
        reveal(created.token);
        await refresh();
      } catch(e) { fail((e as Error).message); }
      finally { lock(false); }
    }}>
      <label>Имя источника<input name="label" placeholder="Например, collector-1" required maxLength={60}/></label>
      <label>Сервисы через запятую<input name="services" required placeholder="billing, mail"/></label>
      <label>Пароль администратора<input type="password" autoComplete="current-password" name="password" required/></label>
      <button className="control db-primary" disabled={busy}>Создать ключ</button>
    </form>}
    {error && <p role="alert">{error}</p>}
    <div className="ar-line"><h3>Источники · {rows.length}</h3>
      <button className="control" disabled={busy} onClick={refresh}>Обновить</button>
    </div>
    {rows.map(row => <div key={row.id} className="source-item">
      <div><strong>{row.label}</strong> · {row.id.slice(0,8)}<p>{row.services.join(", ")}</p></div>
      <span>{row.last ? "Приём " + new Date(row.last).toLocaleString("ru-RU") : "Нет событий"}</span>
      {row.revoked ? <span>Отозван</span> : <button className="control" disabled={busy} onClick={async () => {
        if (!confirm("Отозвать ключ " + row.label + " · " + row.id.slice(0,8) + "? Приём по этому ключу остановится.")) return;
        lock(true);
        try {
          await send("/"+row.id,{method:"DELETE"});
          await refresh();
        } catch(e) { fail((e as Error).message); }
        finally { lock(false); }
      }}>Отозвать</button>}
    </div>)}
  </section>;
}
