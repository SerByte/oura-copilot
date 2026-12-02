from __future__ import annotations

import json
import os
import re
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from shutil import which
from typing import Any

from .ask import ask_markdown
from .briefing import briefing_text, strip_markdown
from .coach import build_plan, coach_markdown
from .config import (
    data_dir,
    telegram_chat_path,
    telegram_token_path,
)
from .db import Store
from .detective import detective_markdown
from .evening import evening_markdown
from .experiments import (
    experiment_markdown,
    experiments_markdown,
    log_experiment,
    start_experiment,
)
from .health import health_markdown
from .breakdown import breakdown_markdown
from .hypnogram import hypnogram_markdown
from .i18n import localize, localize_data
from .insights import forecast_markdown, radar_markdown
from .pulse import pulse_markdown
from .report import report_markdown, today_summary, week_summary
from .server import summary_payload
from .syncer import build_client, sync_all
from .tags import add_tag, tags_markdown
from .weekly import weekly_markdown
from .wrapped import build_wrapped, wrapped_caption, wrapped_html
from .util import format_date_long, local_now, parse_date


API_BASE = "https://api.telegram.org/bot{token}/{method}"
MAX_MESSAGE = 4000
RICH_COMMANDS = {
    "/start",
    "/help",
    "/today",
    "/evening",
    "/coach",
    "/plan",
    "/weekly",
    "/sick",
    "/week",
    "/radar",
    "/forecast",
    "/sleep",
    "/breakdown",
    "/pulse",
    "/health",
    "/brief",
    "/detective",
    "/report",
    "/experiments",
    "/experiment",
    "/tags",
    "/sync",
}
SLOW_COMMANDS = {"/detective", "/report", "/sync"}


class TelegramError(RuntimeError):
    pass


def _read_secret(path: Path) -> str | None:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return value or None


def resolve_token(token: str | None = None) -> str | None:
    return token or os.environ.get("OURA_TELEGRAM_TOKEN") or _read_secret(
        telegram_token_path()
    )


def resolve_chat_id(chat_id: str | None = None) -> str | None:
    return chat_id or os.environ.get("OURA_TELEGRAM_CHAT_ID") or _read_secret(
        telegram_chat_path()
    )


def save_token(token: str) -> None:
    path = telegram_token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token.strip(), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def save_chat_id(chat_id: str) -> None:
    path = telegram_chat_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(chat_id).strip(), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


class TelegramAPI:
    def __init__(self, token: str, timeout: int = 65) -> None:
        self.token = token
        self.timeout = timeout

    def call(self, method: str, **params: Any) -> dict[str, Any]:
        url = API_BASE.format(token=self.token, method=method)
        payload = json.dumps(params, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "oura-copilot/0.8",
            },
            method="POST",
        )
        context = ssl.create_default_context()
        try:
            import certifi

            context = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            pass
        body: dict[str, Any] | None = None
        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout, context=context
            ) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                error_body = json.loads(exc.read().decode("utf-8"))
                description = error_body.get("description") or str(exc)
            except (json.JSONDecodeError, OSError):
                description = str(exc)
            raise TelegramError(f"Telegram: {description}") from exc
        except (urllib.error.URLError, TimeoutError, OSError, ssl.SSLError):
            body = self._call_curl(url, payload)
        if body is None:
            raise TelegramError("Telegram недоступен: нет ответа")
        if not body.get("ok"):
            raise TelegramError(f"Telegram: {body.get('description') or 'ошибка API'}")
        return body.get("result") or {}

    def _call_curl(self, url: str, payload: bytes) -> dict[str, Any] | None:
        if not which("curl"):
            return None
        try:
            result = subprocess.run(
                [
                    "curl",
                    "-sS",
                    "--max-time",
                    str(max(5, self.timeout)),
                    "-H",
                    "Content-Type: application/json",
                    "-d",
                    payload.decode("utf-8"),
                    url,
                ],
                capture_output=True,
                text=True,
                timeout=max(5, self.timeout) + 3,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode != 0:
            return None
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None

    def get_updates(self, offset: int | None = None, timeout: int = 50) -> list[dict]:
        params: dict[str, Any] = {
            "timeout": timeout,
            "allowed_updates": [
                "message",
                "callback_query",
                "widget_query",
                "shared_widget_query",
            ],
        }
        if offset is not None:
            params["offset"] = offset
        result = self.call("getUpdates", **params)
        return result if isinstance(result, list) else []

    def send_message(
        self,
        chat_id: str | int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
        ephemeral_message_parameters: dict[str, Any] | None = None,
        disable_notification: bool = False,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "text": localize(text),
            "disable_web_page_preview": True,
            "disable_notification": disable_notification,
        }
        if reply_markup:
            params["reply_markup"] = localize_data(reply_markup)
        if ephemeral_message_parameters:
            params["ephemeral_message_parameters"] = ephemeral_message_parameters
        return self.call("sendMessage", **params)

    def send_rich_message(
        self,
        chat_id: str | int,
        markdown: str,
        reply_markup: dict[str, Any] | None = None,
        ephemeral_message_parameters: dict[str, Any] | None = None,
        disable_notification: bool = False,
    ) -> dict[str, Any]:
        markdown = localize(markdown)
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "rich_message": {"markdown": markdown},
            "disable_notification": disable_notification,
        }
        if reply_markup:
            params["reply_markup"] = localize_data(reply_markup)
        if ephemeral_message_parameters:
            params["ephemeral_message_parameters"] = ephemeral_message_parameters
        try:
            return self.call("sendRichMessage", **params)
        except TelegramError as exc:
            if "not modified" in str(exc).lower():
                return {}
            self.send_message(
                chat_id,
                telegram_text(markdown),
                reply_markup=reply_markup,
                ephemeral_message_parameters=ephemeral_message_parameters,
                disable_notification=disable_notification,
            )
            return {}

    def send_rich_draft(
        self, chat_id: str | int, draft_id: int, markdown: str
    ) -> None:
        self.call(
            "sendRichMessageDraft",
            chat_id=chat_id,
            draft_id=draft_id,
            rich_message={"markdown": localize(markdown)},
        )

    def edit_rich_message(
        self,
        chat_id: str | int,
        message_id: int,
        markdown: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        markdown = localize(markdown)
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "rich_message": {"markdown": markdown},
        }
        if reply_markup:
            params["reply_markup"] = localize_data(reply_markup)
        try:
            return self.call("editMessageText", **params)
        except TelegramError as exc:
            if "not modified" in str(exc).lower():
                return {}
            self.send_rich_message(chat_id, markdown, reply_markup=reply_markup)
            return {}

    def send_widget(
        self,
        chat_id: str | int,
        html: str,
        chat_data: str,
        caption: str,
        allow_queries: bool = True,
    ) -> dict[str, Any]:
        return self.call(
            "sendWidget",
            chat_id=chat_id,
            html=localize(html),
            chat_data=chat_data,
            caption=localize(caption),
            allow_queries=allow_queries,
            disable_notification=True,
        )

    def answer_widget_query(self, query_id: str, data: str | None = None) -> None:
        params: dict[str, Any] = {"widget_query_id": query_id}
        if data is not None:
            params["data"] = data
        self.call("answerWidgetQuery", **params)

    def edit_message_widget_data(
        self,
        chat_id: str | int,
        message_id: int,
        chat_data: str,
    ) -> None:
        self.call(
            "editMessageWidgetData",
            chat_id=chat_id,
            message_id=message_id,
            chat_data=chat_data,
        )

    def answer_callback_query(
        self, callback_query_id: str, text: str | None = None
    ) -> None:
        params: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            params["text"] = localize(text)
        self.call("answerCallbackQuery", **params)

    def send_chat_action(self, chat_id: str | int, action: str = "typing") -> None:
        self.call("sendChatAction", chat_id=chat_id, action=action)

    def set_my_commands(self) -> None:
        commands = [
            ("today", "Сводка за день"),
            ("coach", "План дня"),
            ("ask", "Спросить данные"),
            ("weekly", "Недельный разбор"),
            ("sick", "Sick day"),
            ("wrapped", "Oura Wrapped"),
            ("widget", "Живой кокпит"),
            ("week", "Неделя"),
            ("radar", "Отклонения от нормы"),
            ("forecast", "Прогноз сна"),
            ("detective", "Что на меня влияет"),
            ("report", "Полный отчёт"),
            ("health", "Apple Health"),
            ("brief", "Утренний брифинг"),
            ("tag", "Добавить тег"),
            ("experiments", "Эксперименты"),
            ("help", "Все команды"),
        ]
        self.call(
            "setMyCommands",
            commands=[
                {"command": command, "description": localize(description)}
                for command, description in commands
            ],
        )


def split_message(text: str, limit: int = MAX_MESSAGE) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        if len(current) + len(line) > limit and current:
            chunks.append(current.rstrip())
            current = ""
        while len(line) > limit:
            chunks.append(line[:limit].rstrip())
            line = line[limit:]
        current += line
    if current.strip():
        chunks.append(current.rstrip())
    return chunks or [text[:limit]]


def telegram_text(text: str) -> str:
    text = text.replace("</tg-button>", " · ")
    text = re.sub(r"<[^>]+>", "", text)
    text = strip_markdown(text)
    lines = [
        line.rstrip()
        for line in text.splitlines()
        if not re.fullmatch(r"[\s|:\-]+", line)
    ]
    text = "\n".join(lines)
    text = text.replace(" | ", " · ").replace("|", " ")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


REPLY_KEYBOARD = {
    "inline_keyboard": [
        [
            {"text": "Сегодня", "callback_data": "r:today"},
            {"text": "План", "callback_data": "r:coach"},
        ],
        [
            {"text": "Радар", "callback_data": "r:radar"},
            {"text": "Прогноз", "callback_data": "r:forecast"},
        ],
        [
            {"text": "Кокпит", "callback_data": "r:widget"},
        ],
    ]
}


WIDGET_HTML = """<style>
body{margin:0;padding:10px 12px;font:13px/1.35 system-ui,sans-serif;color:var(--tg-theme-text-color);background:transparent}
.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:7px}
.brand{font:700 10px system-ui;letter-spacing:.16em;color:var(--tg-theme-button-color)}
.hint{font-size:10px;color:var(--tg-theme-hint-color)}
.hero{display:flex;gap:13px;align-items:center}
.gauge{position:relative;width:96px;height:96px;flex:0 0 96px}
.gauge svg{width:100%;height:100%;transform:rotate(-90deg)}
.track{fill:none;stroke:var(--tg-theme-secondary-bg-color);stroke-width:8}
.fill{fill:none;stroke:var(--tg-theme-button-color);stroke-width:8;stroke-linecap:round;stroke-dasharray:263.9;stroke-dashoffset:263.9;transition:stroke-dashoffset .55s ease}
.gv{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center}
.gv b{font:700 29px/1 system-ui;letter-spacing:-.06em}
.gv span{font:8px system-ui;letter-spacing:.14em;color:var(--tg-theme-hint-color);text-transform:uppercase;margin-top:3px}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:5px 12px;flex:1}
.stats div{display:flex;justify-content:space-between;gap:5px;font-size:11px;min-width:0}
.stats b{font-weight:650;font-variant-numeric:tabular-nums}
.stats span{color:var(--tg-theme-hint-color)}
.spark{margin-top:6px;height:26px}
.spark svg{width:100%;height:26px;display:block;color:var(--tg-theme-button-color)}
.row{display:flex;justify-content:space-between;align-items:center;margin-top:7px;padding-top:7px;border-top:1px solid var(--tg-theme-section-separator-color);font-size:11px}
.badge{font-size:10px;padding:2px 7px;border-radius:999px;background:var(--tg-theme-secondary-bg-color);white-space:nowrap}
.ok{color:#2dd4bf}.watch{color:#f59e0b}.alert{color:#fb7185}.unknown{color:var(--tg-theme-hint-color)}
.nav{display:flex;gap:5px;margin-top:8px}
button{font:600 10px system-ui;color:var(--tg-theme-text-color);background:var(--tg-theme-secondary-bg-color);border:0;border-radius:8px;padding:7px 6px;flex:1;touch-action:manipulation;transition:background .2s,color .2s,transform .1s}
button:active{transform:scale(.97)}
button.active{color:var(--tg-theme-button-text-color);background:var(--tg-theme-button-color)}
button:disabled{opacity:.55}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:7px}
.cell{background:var(--tg-theme-secondary-bg-color);border-radius:9px;padding:8px}
.cell b{font-size:17px;display:block;letter-spacing:-.03em}
.cell span{font-size:9px;color:var(--tg-theme-hint-color)}
.msg{font-size:11px;color:var(--tg-theme-hint-color);line-height:1.4;margin-top:7px}
.bars{display:flex;gap:5px;align-items:flex-end;height:74px;margin-top:7px}
.bar{flex:1;display:flex;flex-direction:column;align-items:center;gap:4px;height:100%;justify-content:flex-end}
.bar i{width:100%;max-width:26px;border-radius:5px 5px 2px 2px;background:var(--tg-theme-button-color);display:block;min-height:3px}
.bar span{font-size:8px;color:var(--tg-theme-hint-color)}
.hyp{margin-top:7px}
.hyp svg{width:100%;height:auto;display:block}
.rhythm{display:flex;justify-content:space-between;gap:6px;margin-top:7px;padding-top:7px;border-top:1px solid var(--tg-theme-section-separator-color);font-size:10px;color:var(--tg-theme-hint-color)}
</style>
<div class=top><span class=brand>OURA COPILOT</span><span class=hint id=t></span></div>
<div id=a></div>
<div class=nav id=n></div>
<div class=hint id=s style="margin-top:5px;text-align:center"></div>
<script>
const W=TelegramWidget,A=document.getElementById("a"),N=document.getElementById("n"),S=document.getElementById("s"),T=document.getElementById("t");
let st={};try{st=JSON.parse(W.chatData||"{}")}catch(e){}
const n=(v,d=0)=>v==null?"—":Number(v).toFixed(d);
const esc=v=>String(v==null?"—":v).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const sl={ok:"норма",watch:"внимание",alert:"тревога",insufficient:"мало данных"};
function spark(){
  const vals=(st.w||[]).map(d=>d[1]).filter(v=>typeof v==="number");
  if(vals.length<2)return "";
  const lo=Math.min(...vals),hi=Math.max(...vals),span=hi-lo||1;
  const pts=vals.map((v,i)=>`${i*(260/(vals.length-1))},${26-((v-lo)/span)*21}`);
  return `<div class=spark><svg viewBox="0 0 260 30" preserveAspectRatio="none"><polyline points="${pts.join(" ")}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></div>`;
}
function main(){
  const p=Math.max(0,Math.min(100,Number(st.r)||0)),off=263.9*(1-p/100);
  return `<div class=hero><div class=gauge><svg viewBox="0 0 100 100"><circle class="track" cx="50" cy="50" r="42"/><circle class="fill" id="gf" cx="50" cy="50" r="42" style="stroke-dashoffset:${off}"/></svg><div class=gv><b>${n(st.r)}</b><span>readiness</span></div></div><div class=stats><div><span>сон</span><b>${n(st.sh,1)} ч</b></div><div><span>HRV</span><b>${n(st.h)} мс</b></div><div><span>пульс</span><b>${n(st.p)}</b></div><div><span>батарея</span><b>${n(st.b)}%</b></div></div></div>${spark()}<div class=row><span>Радар</span><span class="badge ${esc(st.rad)}">${esc(sl[st.rad]||st.rad)}</span></div><div class=rhythm><span>☕ ${esc(st.cc||"—")}</span><span>☀️ ${esc(st.lw||"—")}</span><span>±${n(st.rg)} мин</span></div>`;
}
function radar(){return `<div class=grid><div class=cell><b class=${esc(st.rad)}>${esc(sl[st.rad]||"—")}</b><span>радар</span></div><div class=cell><b>${n(st.rs)}</b><span>score / 100</span></div></div><div class=msg>${esc(st.rads||"Сигналов нет.")}</div>`}
function forecast(){return `<div class=grid><div class=cell><b>${n(st.f)}</b><span>сон, прогноз</span></div><div class=cell><b>${n(st.fr)}</b><span>readiness</span></div><div class=cell><b>${n(st.fd,1)} ч</b><span>сон-долг</span></div><div class=cell><b>${esc(st.fb)}–${esc(st.fw)}</b><span>окно сна</span></div></div>`}
function week(){return `<div class=bars>${(st.w||[]).map(d=>`<div class=bar><i style="height:${Math.max(4,d[1]||0)}%"></i><span>${esc(d[0])}</span></div>`).join("")}</div>`}
const HM={a:["Бодр","#fb7185",0],r:["REM","#c4b5fd",1],l:["Лёгкий","#2dd4bf",2],d:["Глубокий","#818cf8",3]};
function hypno(){
  const s=st.hy||"";
  if(!s)return `<div class=msg>Фазы сна не пришли. Проверь sync.</div>`;
  const W=260,H=88,L=46,R=3,T=3,B=10,rows=4,rh=(H-T-B)/rows,bw=(W-L-R)/s.length;
  let bars="";
  for(let i=0;i<s.length;i++){
    const m=HM[s[i]];if(!m)continue;
    bars+=`<rect x="${(L+i*bw).toFixed(1)}" y="${(T+m[2]*rh+1.5).toFixed(1)}" width="${Math.max(1,bw-.35).toFixed(1)}" height="${(rh-3).toFixed(1)}" fill="${m[1]}" opacity=".85"/>`;
  }
  const labels=Object.values(HM).map((m,i)=>`<text x="${L-3}" y="${(T+i*rh+rh/2+2).toFixed(1)}" text-anchor="end" font-size="5.6" fill="#8b9aae">${m[0]}</text>`).join("");
  return `<div class=hyp><svg viewBox="0 0 ${W} ${H}">${bars}${labels}</svg></div><div class=grid><div class=cell><b>${n(st.hd)} мин</b><span>глубокий</span></div><div class=cell><b>${n(st.ha)}</b><span>пробуждений</span></div><div class=cell><b>${esc(st.sb||"—")}–${esc(st.sw||"—")}</b><span>окно сна</span></div><div class=cell><b>${n(st.sd,1)} ч</b><span>сон</span></div></div>`;
}
const views={main,radar,forecast,week,sleep:hypno};
function render(){
  T.textContent=st.ts||"";
  if(st.e){A.innerHTML='<div class=msg>Нет данных. Запусти oura-copilot sync.</div>';N.innerHTML="";return}
  const v=views[st.view]?st.view:"main";
  A.innerHTML=views[v]();
  const tab=(q,label)=>`<button class="${q==="view:"+v?"active":""}" data-q="${q}">${label}</button>`;
  N.innerHTML=v==="main"
    ? `${tab("view:sleep","Сон")}${tab("view:radar","Радар")}${tab("view:forecast","Прогноз")}${tab("view:week","Неделя")}`
    : `<button data-q="refresh:${v}">Обновить</button><button data-q="view:main">Назад</button>`;
}
function ask(q){
  S.textContent="Обновляю…";
  return W.request(q).then(a=>{
    if(a&&a.result){try{st=JSON.parse(a.result)}catch(e){}}
    S.textContent="";render();
  }).catch(e=>{S.textContent=e.code||"ошибка";});
}
document.addEventListener("click",e=>{
  const b=e.target.closest("[data-q]");
  if(!b)return;
  b.disabled=true;
  ask(b.dataset.q).finally(()=>{b.disabled=false});
});
W.onEvent("chatDataChanged",()=>{try{st=JSON.parse(W.chatData||"{}")}catch(e){}render()});
render();
ask("refresh:"+(st.view||"main"));
</script>
"""


def _compact_hypnogram(data: dict[str, Any] | None) -> str:
    if not data or not data.get("segments"):
        return ""
    letters = {1: "a", 2: "r", 3: "l", 4: "d"}
    total = int(data.get("total_min") or 0)
    segments = data["segments"]
    result: list[str] = []
    index = 0
    position = 0.0
    while position < total:
        while (
            index + 1 < len(segments)
            and segments[index][1] + segments[index][2] <= position
        ):
            index += 1
        phase, start, duration = segments[index]
        inside = start <= position < start + duration
        result.append(letters.get(phase, "l") if inside else "l")
        position += 5
    return "".join(result)


def widget_state(store: Store, view: str = "main") -> dict[str, Any]:
    payload = summary_payload(store)
    timestamp = local_now().strftime("%H:%M")
    if payload.get("empty"):
        return {"v": 1, "view": view, "e": 1, "ts": timestamp}
    radar_data = payload["radar"]
    forecast = payload["forecast"]
    circadian = payload.get("circadian") or {}
    hypnogram = payload.get("hypnogram")
    return {
        "v": 1,
        "view": view if view in {"main", "radar", "forecast", "week", "sleep"} else "main",
        "e": 0,
        "r": payload["scores"]["readiness"],
        "s": payload["scores"]["sleep"],
        "sh": payload["sleep"]["hours"],
        "h": payload["vitals"]["hrv"],
        "p": payload["vitals"]["rhr"],
        "b": payload["battery"]["level"],
        "rad": radar_data["status"],
        "rs": radar_data["score"],
        "rads": (radar_data["summary"] or "")[:70],
        "f": forecast["sleep_score"],
        "fr": forecast["readiness_score"],
        "fd": round(float(forecast["sleep_debt_hours"] or 0), 1),
        "fb": forecast["bedtime"],
        "fw": forecast["wake"],
        "hy": _compact_hypnogram(hypnogram),
        "ha": hypnogram.get("awakenings") if hypnogram else None,
        "hd": hypnogram.get("counts", {}).get("deep") if hypnogram else None,
        "sb": (payload["sleep"].get("structure") or {}).get("bedtime"),
        "sw": (payload["sleep"].get("structure") or {}).get("wake"),
        "sd": (payload["sleep"].get("structure") or {}).get("hours"),
        "cc": circadian.get("caffeine_cutoff"),
        "lw": circadian.get("light_window"),
        "rg": circadian.get("regularity_min"),
        "w": [
            [str(row.get("day"))[-2:], row.get("readiness"), row.get("sleep")]
            for row in payload["week"][-7:]
        ],
        "tg": payload["tags"][:3],
        "ts": timestamp,
    }


def widget_payload(state: dict[str, Any]) -> str:
    return json.dumps(state, ensure_ascii=False, separators=(",", ":"))


def widget_caption(state: dict[str, Any]) -> str:
    if state.get("e"):
        return "Oura Copilot: нет данных"
    status = {"ok": "норма", "watch": "внимание", "alert": "тревога"}.get(
        str(state.get("rad")), "мало данных"
    )
    sleep_hours = state.get("sh")
    sleep_text = (
        f"{float(sleep_hours):.1f}" if isinstance(sleep_hours, (int, float)) else "—"
    )
    return (
        f"Oura: readiness {state.get('r') or '—'} · сон {sleep_text} ч · "
        f"HRV {state.get('h') or '—'} · радар: {status}"
    )


def handle_widget_query(
    store: Store, data: str
) -> tuple[str, dict[str, Any]]:
    action, _, argument = (data or "").partition(":")
    view = argument if action in {"refresh", "view"} else "main"
    state = widget_state(store, view=view)
    return widget_payload(state), state


def _value(value: Any, digits: int = 0, suffix: str = "") -> str:
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        return f"{float(value):.{digits}f}{suffix}"
    return f"{value}{suffix}"


def rich_today(store: Store) -> str:
    data = summary_payload(store, include_weather=False)
    if data.get("empty"):
        return today_summary(store)
    scores = data["scores"]
    sleep = data["sleep"]
    vitals = data["vitals"]
    radar = data["radar"]
    forecast = data["forecast"]
    status_emoji = {
        "ok": "🟢",
        "watch": "🟡",
        "alert": "🔴",
        "insufficient": "⚪",
    }.get(str(radar.get("status")), "⚪")
    status_text = {
        "ok": "норма",
        "watch": "внимание",
        "alert": "тревога",
        "insufficient": "мало данных",
    }.get(str(radar.get("status")), "мало данных")

    battery_text = _value(data["battery"].get("level"), 0, "%")
    battery_days = data["battery"].get("days_left")
    if isinstance(battery_days, (int, float)):
        battery_text += (
            f" · ≈{battery_days:.0f} дн"
            if battery_days >= 2
            else f" · ≈{battery_days:.1f} дн"
        )

    lines = [
        "# ☀️ Сегодня",
        f"**{format_date_long(parse_date(str(data['day'])))}**",
        "",
        "| Показатель | Значение |",
        "|:--|--:|",
        f"| **Readiness** | **{_value(scores.get('readiness'))}** |",
        f"| **Сон** | **{_value(scores.get('sleep'))}** · {_value(sleep.get('hours'), 1)} ч |",
        f"| HRV | {_value(vitals.get('hrv'), 0, ' мс')} |",
        f"| Пульс сна | {_value(vitals.get('rhr'), 0, ' уд/мин')} |",
        f"| SpO2 | {_value(vitals.get('spo2'), 1, '%')} |",
        f"| Батарея | {battery_text} |",
    ]
    if scores.get("activity") is not None:
        lines.append(f"| Activity | {_value(scores.get('activity'))} |")

    lines += [
        "",
        "### 🌙 Ночь",
        f"**{_value(sleep.get('hours'), 1)} ч** · {_value(sleep.get('bedtime'))} → "
        f"{_value(sleep.get('wake'))} · эффективность {_value(sleep.get('efficiency'), 0, '%')}",
    ]
    phases = []
    if sleep.get("deep_hours") is not None:
        phases.append(f"глубокий {_value(sleep.get('deep_hours'), 1)} ч")
    if sleep.get("rem_hours") is not None:
        phases.append(f"REM {_value(sleep.get('rem_hours'), 1)} ч")
    if phases:
        lines.append(" · ".join(phases))
    if sleep.get("latency_min") is not None:
        lines.append(f"Засыпание: {_value(sleep.get('latency_min'), 0, ' мин')}")
    if sleep.get("awakenings") is not None:
        lines.append(
            f"Пробуждений: {_value(sleep.get('awakenings'), 0)} · "
            f"самый длинный deep: {_value(sleep.get('longest_deep_min'), 0, ' мин')}"
        )

    highlights = data.get("highlights") or []
    if highlights:
        lines += ["", "### 🎯 Что важно"]
        lines += [
            f"- {highlight['icon']} **{highlight['title']}** — {highlight['detail']}"
            for highlight in highlights[:3]
        ]

    lines += [
        "",
        "### 📡 Радар",
        f"{status_emoji} **{status_text}** · score {_value(radar.get('score'))}/100 · "
        f"база {_value(radar.get('baseline_days'))} дн.",
    ]
    if radar.get("summary"):
        lines.append(str(radar["summary"]))

    lines += [
        "",
        "### 🔮 Прогноз",
        f"Сон **{_value(forecast.get('sleep_score'))}** · readiness "
        f"**{_value(forecast.get('readiness_score'))}** · окно "
        f"**{_value(forecast.get('bedtime'))} → {_value(forecast.get('wake'))}** · "
        f"долг {_value(forecast.get('sleep_debt_hours'), 1)} ч",
    ]

    health = data.get("health") or {}
    if health.get("steps") is not None:
        lines += [
            "",
            "### 🚶 Apple Health",
            f"Шаги **{int(health['steps']):,}**".replace(",", " ")
            + f" · дистанция {_value(health.get('distance_km'), 1)} км"
            + f" · упражнения {_value(health.get('exercise_min'))} мин",
        ]

    if data.get("tags"):
        lines += ["", "🏷 " + " · ".join(f"#{tag}" for tag in data["tags"])]

    lines += ["", "_Oura Copilot · данные локально · не медицинская рекомендация._"]
    return "\n".join(lines)


def _help() -> str:
    return (
        "# Oura Copilot\n"
        "**Локальный слой над кольцом. Данные не уходят в облако, кроме Telegram.**\n\n"
        "### Сегодня\n"
        "- `/today` — сводка и фазы сна\n"
        "- `/evening` — итоги дня и план на завтра\n"
        "- `/sync` — подтянуть свежие данные Oura\n"
        "- `/coach` — план дня: тренировка, сон, причины\n"
        "- `/ask <вопрос>` — спросить свои данные по-русски\n"
        "- `/weekly` — недельный разбор и фокус\n"
        "- `/sleep` — гипнограмма ночи\n"
        "- `/breakdown` — из чего сложились readiness и сон\n"
        "- `/pulse` — сырой пульс и ночной покой\n"
        "- `/sick` — режим восстановления на день\n"
        "- `/wrapped [N]` — красивый итог за период\n"
        "- `/widget` — живой кокпит с кнопками\n"
        "- `/brief` — утренний брифинг\n"
        "- `/week [N]` — неделя\n"
        "- `/radar [N]` — отклонения от личной нормы\n"
        "- `/forecast [23:00 07:00]` — прогноз сна\n"
        "- `/report [N]` — полный отчёт\n\n"
        "### Разобраться\n"
        "- `/detective [N]` — что на тебя влияет\n"
        "- `/health [N]` — Apple Health\n"
        "- `/tag <тег> [заметка]` — отметить день\n"
        "- `/tags [N]` — локальные теги\n\n"
        "### Эксперименты\n"
        "- `/experiments` — список\n"
        "- `/experiment <название>` — отчёт\n"
        "- `/start_experiment <название>` — новый на 21 день\n"
        "- `/done <название>` / `/skip <название>` — отметка дня"
    )


def _parse_days(text: str, default: int) -> int:
    parts = text.split()
    if len(parts) < 2:
        return default
    try:
        return max(1, min(365, int(parts[1])))
    except ValueError:
        return default


def handle_command(store: Store, text: str) -> str | None:
    try:
        return _handle_command(store, text)
    except (ValueError, OSError) as exc:
        return f"Ошибка: {exc}"


def _handle_command(store: Store, text: str) -> str | None:
    text = (text or "").strip()
    if not text:
        return None
    if not text.startswith("/"):
        return "Не понял. Список команд: /help"

    command, _, rest = text.partition(" ")
    command = command.split("@", 1)[0].lower()
    rest = rest.strip()

    if command in {"/start", "/help"}:
        return _help()
    if command == "/today":
        return rich_today(store)
    if command == "/evening":
        return evening_markdown(store)
    if command in {"/coach", "/plan"}:
        return coach_markdown(build_plan(store))
    if command == "/weekly":
        return weekly_markdown(store, days=_parse_days(text, 7))
    if command == "/sleep":
        return hypnogram_markdown(store)
    if command == "/breakdown":
        return breakdown_markdown(store)
    if command == "/pulse":
        match = re.search(r"\d+", text)
        hours = int(match.group()) if match else 36
        return pulse_markdown(store, hours=max(2, min(24 * 7, hours)))
    if command == "/sick":
        add_tag(store, "sick")
        return coach_markdown(build_plan(store, sick=True))
    if command in {"/widget", "/dashboard"}:
        return None
    if command == "/report":
        return report_markdown(store, days=_parse_days(text, 30))
    if command == "/week":
        return week_summary(store, days=_parse_days(text, 7))
    if command == "/radar":
        return radar_markdown(store, days=_parse_days(text, 21))
    if command == "/forecast":
        parts = rest.split()
        bedtime = parts[0] if parts else None
        wake = parts[1] if len(parts) > 1 else None
        return forecast_markdown(store, bedtime=bedtime, wake=wake)
    if command == "/sync":
        try:
            client = build_client()
            results = sync_all(
                store,
                client,
                days=_parse_days(text, 7),
                include_heart_rate=True,
                hr_days=7,
            )
        except Exception as exc:  # noqa: BLE001
            return f"Синк не удался: {exc}"
        ok = sum(1 for result in results if result.ok)
        documents = sum(result.documents for result in results if result.ok)
        latest = store.latest_day() or "—"
        return (
            f"**Синк готов.** {ok}/{len(results)} эндпоинтов, "
            f"{documents} документов. Последний день: {latest}."
        )
    if command == "/health":
        return health_markdown(store, days=_parse_days(text, 7))
    if command == "/brief":
        return briefing_text(store, include_calendar=False)
    if command == "/detective":
        return detective_markdown(
            store,
            days=_parse_days(text, 60),
            include_calendar=False,
        )
    if command == "/tag":
        if not rest:
            return "Формат: /tag кофеин 2 чашки"
        tag, _, note = rest.partition(" ")
        document = add_tag(store, tag, note=note)
        suffix = f" ({note})" if note else ""
        return f"Тег «{document['tag']}» добавлен на {document['day']}{suffix}."
    if command == "/tags":
        return tags_markdown(store, days=_parse_days(text, 14))
    if command in {"/done", "/skip"}:
        if not rest:
            return f"Формат: {command} <название или ID эксперимента>"
        log = log_experiment(store, rest, adhered=command == "/done")
        mark = "соблюдено" if log["adhered"] else "пропущено"
        return f"{log['day']}: {mark}."
    if command == "/experiments":
        return experiments_markdown(store)
    if command == "/experiment":
        if not rest:
            return experiments_markdown(store)
        return experiment_markdown(store, rest)
    if command == "/start_experiment":
        if not rest:
            return (
                "Формат: /start_experiment без кофе после 14:00 "
                "(метрика readiness, 21 день)"
            )
        document = start_experiment(store, rest)
        return (
            f"Эксперимент `{document['id']}` запущен: "
            f"{document['start']} — {document['end']}."
        )
    return f"Неизвестная команда: {command}\n\n{_help()}"


def _offset_path() -> Path:
    return data_dir() / "telegram_offset"


def load_offset() -> int | None:
    path = _offset_path()
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def save_offset(offset: int) -> None:
    path = _offset_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(offset), encoding="utf-8")


def _send_reply(
    api: TelegramAPI,
    chat_id: str,
    reply: str,
    rich: bool = False,
    ephemeral: dict[str, Any] | None = None,
    disable_notification: bool = False,
) -> None:
    if rich:
        api.send_rich_message(
            chat_id,
            reply,
            reply_markup=REPLY_KEYBOARD,
            ephemeral_message_parameters=ephemeral,
            disable_notification=disable_notification,
        )
        return
    for chunk in split_message(telegram_text(reply)):
        api.send_message(
            chat_id,
            chunk,
            ephemeral_message_parameters=ephemeral,
            disable_notification=disable_notification,
        )


def _from_owner(
    chat: dict[str, Any], sender: dict[str, Any], chat_id: str
) -> bool:
    return str(sender.get("id") or "") == str(chat_id) or str(
        chat.get("id") or ""
    ) == str(chat_id)


def _send_dashboard(api: TelegramAPI, chat_id: str, store: Store) -> None:
    state = widget_state(store)
    try:
        api.send_widget(
            chat_id,
            WIDGET_HTML,
            widget_payload(state),
            widget_caption(state),
        )
    except TelegramError as exc:
        api.send_message(
            chat_id,
            "Живой виджет работает только в личном чате с ботом. "
            f"Telegram ответил: {exc}",
        )


def _process_message(
    api: TelegramAPI, chat_id: str, message: dict[str, Any], update_id: int | None
) -> None:
    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    if not _from_owner(chat, sender, chat_id):
        return
    text = (message.get("text") or "").strip()
    if not text:
        return
    target = str(chat.get("id") or chat_id)
    command = text.split()[0].split("@", 1)[0].lower()

    if command in {"/widget", "/dashboard"}:
        with Store() as store:
            _send_dashboard(api, target, store)
        return

    if command == "/wrapped":
        with Store() as store:
            stats = build_wrapped(store, days=_parse_days(text, 30))
        api.send_widget(
            target,
            wrapped_html(stats),
            "",
            wrapped_caption(stats),
            allow_queries=False,
        )
        return

    if command == "/ask":
        question = text.partition(" ")[2].strip()
        if not question:
            api.send_message(target, "Формат: /ask почему я разбитый третий день?")
            return
        try:
            api.send_rich_draft(
                target,
                int(update_id or 1) % 2_000_000_000 or 1,
                "# 🧠 Oura Ask\n<tg-thinking>Смотрю твои данные…</tg-thinking>",
            )
        except TelegramError:
            pass
        try:
            api.send_chat_action(target, "typing")
        except TelegramError:
            pass
        with Store() as store:
            reply = ask_markdown(store, question)
        _send_reply(api, target, reply, rich=True)
        return

    try:
        api.send_chat_action(target)
    except TelegramError:
        pass

    if command in SLOW_COMMANDS:
        draft_id = int(update_id or 1) % 2_000_000_000 or 1
        try:
            api.send_rich_draft(
                target,
                draft_id,
                f"# {command.lstrip('/').title()}\n<tg-thinking>Считаю…</tg-thinking>",
            )
        except TelegramError:
            pass

    with Store() as store:
        reply = handle_command(store, text)
    if reply:
        _send_reply(api, target, reply, rich=command in RICH_COMMANDS)


CALLBACK_COMMANDS = {
    "r:today": "/today",
    "r:coach": "/coach",
    "r:week": "/week",
    "r:radar": "/radar",
    "r:forecast": "/forecast",
    "r:detective": "/detective",
}


def _process_callback(
    api: TelegramAPI, chat_id: str, callback: dict[str, Any]
) -> None:
    message = callback.get("message") or {}
    chat = message.get("chat") or callback.get("chat") or {}
    sender = callback.get("from") or {}
    if not _from_owner(chat, sender, chat_id):
        return
    query_id = str(callback.get("id") or "")
    data = str(callback.get("data") or "")
    try:
        api.answer_callback_query(query_id)
    except TelegramError as exc:
        print(f"Callback: {exc}")

    if data == "r:widget":
        with Store() as store:
            _send_dashboard(api, str(chat.get("id") or chat_id), store)
        return

    command = CALLBACK_COMMANDS.get(data)
    if not command:
        return
    target = str(chat.get("id") or chat_id)
    with Store() as store:
        reply = handle_command(store, command)
    if not reply:
        return
    ephemeral = (
        {"callback_query_id": query_id}
        if str(chat.get("type") or "") in {"group", "supergroup"}
        else None
    )
    message_id = message.get("message_id")
    if ephemeral is None and message_id is not None:
        try:
            api.edit_rich_message(
                target, int(message_id), reply, reply_markup=REPLY_KEYBOARD
            )
            return
        except TelegramError as exc:
            print(f"Не удалось обновить сообщение: {exc}")
    try:
        _send_reply(
            api,
            target,
            reply,
            rich=True,
            ephemeral=ephemeral,
            disable_notification=True,
        )
    except TelegramError as exc:
        print(f"Не удалось отправить: {exc}")


def _process_widget(
    api: TelegramAPI, chat_id: str, query: dict[str, Any]
) -> None:
    sender = str((query.get("from") or {}).get("id") or "")
    if sender != str(chat_id):
        return
    query_id = str(query.get("id") or "")
    data = str(query.get("data") or "")
    with Store() as store:
        answer, state = handle_widget_query(store, data)
    answer_data = answer if len(answer.encode("utf-8")) <= 1024 else '{"ok":1}'
    try:
        api.answer_widget_query(query_id, data=answer_data)
    except TelegramError as exc:
        print(f"Widget answer: {exc}")
    chat = query.get("chat") or {}
    message_id = query.get("message_id")
    if chat.get("id") is not None and message_id is not None:
        payload = widget_payload(state)
        if len(payload.encode("utf-8")) > 1024:
            payload = '{"v":1,"e":1,"ts":"—"}'
        try:
            api.edit_message_widget_data(chat["id"], int(message_id), payload)
        except TelegramError as exc:
            if "not modified" not in str(exc).lower():
                print(f"Widget edit: {exc}")


def run_bot(token: str, chat_id: str, once: bool = False) -> int:
    api = TelegramAPI(token)
    offset = load_offset()
    print(f"[{local_now().strftime('%H:%M:%S')}] Telegram-бот запущен. Ctrl+C — остановить.", flush=True)
    while True:
        try:
            updates = api.get_updates(offset=offset, timeout=0 if once else 50)
        except TelegramError as exc:
            print(f"[{local_now().strftime('%H:%M:%S')}] Ошибка: {exc}", flush=True)
            if once:
                return 1
            time.sleep(5)
            continue

        for update in updates:
            update_id = update.get("update_id")
            if isinstance(update_id, int):
                offset = update_id + 1
                save_offset(offset)
            try:
                if "message" in update:
                    _process_message(api, chat_id, update["message"], update_id)
                elif "callback_query" in update:
                    _process_callback(api, chat_id, update["callback_query"])
                elif "widget_query" in update:
                    _process_widget(api, chat_id, update["widget_query"])
                elif "shared_widget_query" in update:
                    query = update["shared_widget_query"]
                    with Store() as store:
                        answer, _ = handle_widget_query(
                            store, str(query.get("data") or "")
                        )
                    api.answer_widget_query(
                        str(query.get("id") or ""),
                        data=answer if len(answer.encode("utf-8")) <= 1024 else None,
                    )
            except TelegramError as exc:
                print(f"Ошибка обработки: {exc}")
            except Exception as exc:  # noqa: BLE001 - bot must survive bad updates
                print(f"Ошибка обработки update: {exc}")
        if once:
            return 0


def whoami(token: str) -> str:
    api = TelegramAPI(token, timeout=20)
    updates = api.get_updates(offset=None, timeout=0)
    chats: dict[str, str] = {}
    for update in updates:
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = str(chat.get("id") or "")
        if not chat_id:
            continue
        name = " ".join(
            str(part)
            for part in (chat.get("first_name"), chat.get("last_name"), chat.get("username"))
            if part
        )
        chats[chat_id] = name or chat.get("type") or "chat"
    if not chats:
        return (
            "Не вижу сообщений. Напиши боту /start в Telegram и повтори "
            "`oura-copilot telegram id`."
        )
    lines = ["Найденные чаты:", ""]
    lines += [f"{chat_id} — {name}" for chat_id, name in chats.items()]
    lines += ["", "Сохрани ID: `oura-copilot telegram setup <token> <chat_id>`"]
    return "\n".join(lines)
