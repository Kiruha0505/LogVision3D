import { useEffect, useState } from "react";
import { api, num, type Account, type Cluster } from "./api";
import "./incidents.css";

type Source = { stamp:number; mode:string; minutes:number; level:string; service:string; gid:string };
type Case = {
  id:string; source:Source; summary:Pick<Cluster,"priority"|"title"|"count"|"services">;
  revision:number; assignee:string|null; responsible:string|null; resolved:boolean; note:string;
};

export function StartCase({source,done}:{source:Source;done:()=>void}) {
  const [sending,send]=useState(false);
  const [error,warn]=useState(false);
  return <>
    <button className="control" disabled={sending} onClick={async()=>{
      send(true);
      try { await api("/incidents",source); done(); }
      catch { warn(true); send(false); }
    }}>Создать инцидент</button>
    {error&&<p role="alert">Не удалось сохранить разбор. Проверьте доступность снимка и права.</p>}
  </>;
}

export function Incidents({account,open}:{account:Account;open:(s:Source)=>void}) {
  const [rows,set]=useState<Case[]>([]);
  const [offset,page]=useState(0);
  const [tick,refresh]=useState(0);
  const [error,warn]=useState("");
  const [busy,wait]=useState(true);
  const [drafts,draft]=useState<Record<string,string>>({});
  useEffect(()=>{
    let active=true;
    wait(true);
    api<Case[]>("/incidents?offset="+offset)
      .then(data=>{if(active){set(data);warn("");}})
      .catch(()=>{if(active)warn("Список недоступен. Повторите загрузку.");})
      .finally(()=>{if(active)wait(false);});
    return ()=>{active=false;};
  },[offset,tick]);
  async function act(row:Case,action:string){
    wait(true);
    try {
      await api("/incidents/"+row.id,{action,revision:row.revision,note:drafts[row.id]??row.note});
      draft(old=>{const next={...old};delete next[row.id];return next;});
      page(0);refresh(n=>n+1);
    } catch(e) {
      warn(String(e).endsWith("409")?"Карточка изменилась. Обновите список и сверьте заметку.":"Действие недоступно. Проверьте права и подключение.");
      wait(false);
    }
  }
  return <section className="case-list">
    <div className="tools">
      <h2>Инциденты команды</h2>
      <button className="control" disabled={busy} onClick={()=>refresh(n=>n+1)}>Обновить список</button>
      {offset>0&&<button disabled={busy} onClick={()=>page(offset-20)}>Назад</button>}
      {rows.length>20&&<button disabled={busy} onClick={()=>page(offset+20)}>Далее</button>}
    </div>
    {error&&<p role="alert">{error}</p>}
    {!rows.length&&!busy&&!error&&<p>Пока нет инцидентов. Создать карточку можно из кластера на карте.</p>}
    {rows.slice(0,20).map(row=>{
      const s=row.source,c=row.summary,mine=row.assignee===account.id;
      const note=drafts[row.id]??row.note;
      const action=(key:string,label:string,disabled=false)=>
        <button className="control" disabled={busy||disabled} onClick={()=>act(row,key)}>{label}</button>;
      return <article className="card" data-resolved={row.resolved} key={row.id}>
        <small>{row.resolved?"Решён":row.assignee?"В работе":"Открыт"} · {row.responsible||"Без исполнителя"} · {new Date(s.stamp).toLocaleString("ru-RU")} · {s.minutes} мин · {s.mode==="semantic"?"SBERT":"t-SNE"} · {s.level||"WARN и выше"}</small>
        <h3>P{c.priority} · {c.title} · {num(c.count)} событий</h3>
        <p>{Object.entries(c.services).map(([k,v])=>k+" ("+num(v)+")").join(", ")}</p>
        {row.note&&<p className="case-note">{row.note}</p>}
        {mine&&!row.resolved&&account.role!=="observer"&&<textarea
          aria-label="Заметка команды" maxLength={1000} disabled={busy}
          value={note} placeholder="Что проверили и чем закончился разбор? Не вводите секреты."
          onChange={e=>draft({...drafts,[row.id]:e.target.value})}/>}
        <div className="tools">
          <button className="control" onClick={()=>open(s)}>Открыть снимок</button>
          {account.role!=="observer"&&(row.resolved?action("reopen","Вернуть в работу"):
            !row.assignee?action("take","Взять в работу"):<>
              {mine&&action("save","Сохранить заметку",row.note===note)}
              {mine&&action("resolve","Завершить",!note.trim())}
              {(mine||account.role==="admin")&&action("release","Снять исполнителя",mine&&note!==row.note)}
            </>)}
        </div>
      </article>;
    })}
  </section>;
}
