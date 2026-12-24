/* 75 streams of music — 화면 */
"use strict";

/* ================================================================ 아이콘 (직접 그린 선 아이콘) */
const P = (d, extra = "") => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" ${extra}>${d}</svg>`;
const ICONS = {
  story: P('<path d="M5 4.5h8.5A5.5 5.5 0 0 1 19 10v9.5H10.5A5.5 5.5 0 0 1 5 14z"/><path d="M9 9.5h6M9 13.5h4"/>'),
  menu: P('<path d="M4 7h16M4 12h16M4 17h16"/>'),
  back: P('<path d="M15 5l-7 7 7 7"/>'),
  fwd: P('<path d="M9 5l7 7-7 7"/>'),
  search: P('<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>'),
  gear: P('<circle cx="12" cy="12" r="3"/><path d="M12 2.8v2.4M12 18.8v2.4M4.2 7.5l2.1 1.2M17.7 15.3l2.1 1.2M4.2 16.5l2.1-1.2M17.7 8.7l2.1-1.2"/><circle cx="12" cy="12" r="7"/>'),
  home: P('<path d="M4 11l8-6.5 8 6.5V20h-5.5v-5.5h-5V20H4z"/>'),
  genre: P('<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M9 9h6M9 13h6M9 17h3"/>'),
  history: P('<path d="M4 12a8 8 0 1 0 2.4-5.7"/><path d="M4 4v4h4"/><path d="M12 8v4.5l3 2"/>'),
  spark: P('<path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1L5 10.5l5.1-1.9z"/><path d="M18.5 15.5l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>'),   // 추천(0.5.14)
  album: P('<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="2.4"/><path d="M12 5.5a6.5 6.5 0 0 1 6.5 6.5"/>'),
  artist: P('<circle cx="10" cy="8" r="4"/><path d="M3.5 20c.8-3.6 3.4-5.5 6.5-5.5 1.6 0 3 .5 4.1 1.4"/><path d="M18 12v7"/><circle cx="16.3" cy="19" r="1.7"/>'),
  track: P('<path d="M9 18V6l10-2v12"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="16" r="2"/>'),
  composer: P('<path d="M5 4v16M9 4v16"/><path d="M13 6c3 0 6 1.5 6 4s-3 3-6 3"/><path d="M13 13c3 0 6 1 6 3.5S16 20 13 20"/>'),
  queue: P('<path d="M4 6h11M4 11h11M4 16h7"/><path d="M16 14v6l4.5-3z"/>'),
  list: P('<path d="M4 6h12M4 11h9M4 16h6"/><path d="M18.5 9v8.2"/><circle cx="16.3" cy="17.3" r="2.2"/><path d="M18.5 9l2.5 1.4"/>'),
  note: P('<path d="M6 3.5h8l4 4V20.5H6z"/><path d="M14 3.5v4h4M9 12h6M9 15.5h6"/>'),
  play: P('<path d="M7 4.5v15l13-7.5z" fill="currentColor" stroke="none"/>'),
  pause: P('<path d="M7 4.5h3.5v15H7zM13.5 4.5H17v15h-3.5z" fill="currentColor" stroke="none"/>'),
  prev: P('<path d="M6 5v14" stroke-width="2"/><path d="M19 5v14L8.5 12z" fill="currentColor" stroke="none"/>'),
  next: P('<path d="M18 5v14" stroke-width="2"/><path d="M5 5v14l10.5-7z" fill="currentColor" stroke="none"/>'),
  caret: P('<path d="M7 10l5 5 5-5" fill="currentColor"/>'),
  more: P('<circle cx="5.5" cy="12" r="1.3" fill="currentColor"/><circle cx="12" cy="12" r="1.3" fill="currentColor"/><circle cx="18.5" cy="12" r="1.3" fill="currentColor"/>'),
  speaker: P('<rect x="6" y="3" width="12" height="18" rx="2"/><circle cx="12" cy="14.5" r="3.2"/><circle cx="12" cy="7.5" r="1.1"/>'),
  vol: P('<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/>'),
  volmute: P('<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M16 9.5l5 5M21 9.5l-5 5"/>'),
  shuffle: P('<path d="M4 7h3c4 0 6 10 10 10h3M4 17h3c1.6 0 2.8-1.6 3.9-3.5M13.1 9.5C14.2 8 15.4 7 17 7h3"/><path d="M18 4.5L20.5 7 18 9.5M18 14.5l2.5 2.5-2.5 2.5"/>'),
  plus: P('<path d="M12 5v14M5 12h14"/>'),
  star: P('<path d="M12 3.8l2.5 5.2 5.7.8-4.1 4 1 5.7L12 16.8l-5.1 2.7 1-5.7-4.1-4 5.7-.8z"/>'),
  nextup: P('<path d="M4 6h9M4 11h9M4 16h6"/><path d="M17 10v8M13 14h8"/>'),
  obsidian: P('<path d="M9 3l6 2 3 7-4 9-6-3-3-7z"/><path d="M9 3l2 8 3 10M15 5l-4 6-6 2"/>'),
  disc: P('<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="1.6"/>'),
  refresh: P('<path d="M20 12a8 8 0 1 1-2.4-5.7"/><path d="M20 4v4h-4"/>'),
  eq: P('<path d="M5 4v16M12 4v16M19 4v16"/><circle cx="5" cy="14" r="2.2" fill="currentColor"/><circle cx="12" cy="8" r="2.2" fill="currentColor"/><circle cx="19" cy="15.5" r="2.2" fill="currentColor"/>'),
  close: P('<path d="M6 6l12 12M18 6L6 18"/>'),
  up: P('<path d="M6 15l6-6 6 6"/>'),
  down: P('<path d="M6 9l6 6 6-6"/>'),
  folder: P('<path d="M3.5 6.5a1.5 1.5 0 0 1 1.5-1.5h4.5l2 2.5H19a1.5 1.5 0 0 1 1.5 1.5v8.5A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z"/>'),
  expand: P('<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>'),        // 재생 확대(0.5.5): 네 귀퉁이가 밖으로
  shrink: P('<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>'),        // 확대 끝: 네 귀퉁이가 안으로
};
function applyIcons(root = document) {
  root.querySelectorAll("[data-icon]").forEach(el => {
    if (el.dataset.iconDone === el.dataset.icon) return;
    const svg = ICONS[el.dataset.icon];
    if (!svg) return;
    const old = el.querySelector(":scope > svg");
    if (old) old.remove();
    el.insertAdjacentHTML("afterbegin", svg);
    el.dataset.iconDone = el.dataset.icon;
  });
}
const ic = name => ICONS[name] || "";

/* ================================================================ 도우미 */
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const view = $("#view");
// 이 판에서 못 트는 곡(형식·파일 없음·디스크 없음): 줄에 까닭을 달아 두고, 누르면 틀지 않고 까닭을 알린다
const offAttr = t => t.why ? ` data-why="${esc(t.why)}"` : "";

// 접속 비밀번호: 로그인 쿠키가 없거나 낡으면 서버가 401 과 x-75-login 머리를 준다.
// 그러면 보던 화면(#/…)을 기억한 채 로그인 화면으로 간다. 비밀번호가 없으면 401 이 오지 않아 아무 일도 없다.
{
  const raw = window.fetch.bind(window);
  let away = false;
  window.fetch = async (...a) => {
    const r = await raw(...a);
    if (r.status === 401 && r.headers.get("x-75-login") && !away) { away = true; location.href = "/login" + location.hash; }
    return r;
  };
}

// 느린 줄(0.5.7, 2026-12-20): 사파리 웹 앱은 한 주소에 연결을 6개까지만 연다(HTTP/1.1).
// 곡 이야기(/api/story…)는 위키백과 글을 한국어로 옮기느라 요청 하나가 몇 분씩 걸린다. 서버는 옮기기를 하나씩만 한다.
// 그런 요청이 연결 여섯을 다 잡자 «바로 재생»·조작·/api/now 가 브라우저 안에서 줄을 섰다(12-20 11:22: 누른 지 1~2분 뒤 play 세 번이 한꺼번에 나감).
// 그래서 오래 걸릴 수 있는 요청은 이 줄을 지난다. 한 번에 2개까지만 나가고, 나머지는 JS 안에서 기다린다(연결을 잡지 않는다).
// 위키백과 글(아티스트·작곡가·앨범, 묶음 wiki)은 서버가 하나씩만 하므로 그 가운데 1개만 내보낸다. 남은 자리는 곡 이야기 첫 답 등이 쓴다.
// opt.still: 차례가 왔을 때 아직 필요한지. 거짓이면 보내지 않고 dropped 오류로 끝낸다(곡이 바뀌었다 등).
// tests/slowlane_check.cjs 가 «느린 줄 시작»~«느린 줄 끝» 사이를 떼어 node 로 시험한다. 그 사이에서는 fetch 말고 화면·window 를 쓰지 않는다.
// ── 느린 줄 시작
function makeLane(limit, groupLimit = {}) {
  const wait = [], busy = {};
  let running = 0;
  const room = g => (busy[g] || 0) < (groupLimit[g] ?? limit);
  const pump = () => {
    while (running < limit) {
      const i = wait.findIndex(x => room(x.group));
      if (i < 0) return;
      const [x] = wait.splice(i, 1);
      let need = true;
      try { need = !x.still || !!x.still(); } catch { /* 알 수 없으면 보낸다 */ }
      if (!need) { x.reject(Object.assign(new Error("필요 없어져 보내지 않았습니다"), { dropped: true })); continue; }
      running++; busy[x.group] = (busy[x.group] || 0) + 1;
      const done = () => { running--; busy[x.group]--; pump(); };
      let p;
      try { p = Promise.resolve(x.job()); } catch (e) { p = Promise.reject(e); }
      p.then(v => { done(); x.resolve(v); }, e => { done(); x.reject(e); });     // 실패해도 자리를 푼다
    }
  };
  return (job, opt = {}) => new Promise((resolve, reject) => {
    wait.push({ job, resolve, reject, group: opt.group || "", still: opt.still });
    pump();
  });
}
// 이 줄을 지나는 요청: /api/story 로 시작하는 것 전부(GET, 그리고 사람이 누르는 AI 해설 POST /api/story/write).
// 그 밖의 요청(재생·조작·대기열·설정·볼륨·Apple Music·/api/now·화면 목록·표지)은 언제나 곧바로 나간다.
const laneOf = path => !/^\/api\/story(?:[/?]|$)/.test(path) ? null
  : /^\/api\/story\/(?:artist|composer|album)(?:[/?]|$)/.test(path) ? "wiki" : "story";
const slowLane = makeLane(2, { wiki: 1 });
async function api(path, body, opt) {
  const g = laneOf(path);
  return g ? slowLane(() => apiNow(path, body), { group: g, still: opt && opt.still }) : apiNow(path, body);
}
async function apiNow(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  let data = null;
  try { data = await r.json(); } catch { /* 빈 응답 */ }
  if (!r.ok) {
    const det = data && data.detail;
    const msg = typeof det === "string" ? det : det && typeof det.text === "string" ? det.text : det ? JSON.stringify(det) : "";
    throw Object.assign(new Error(msg || `오류 ${r.status}`), { status: r.status, detail: det && typeof det === "object" ? det : null });
  }
  return data;
}
// ── 느린 줄 끝
function fmtTime(s) {
  if (s == null || isNaN(s)) return "0:00";
  s = Math.max(0, Math.floor(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}
function fmtLong(s) {
  s = Math.round(s || 0);
  const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
  return h ? `${h}시간 ${m}분` : `${m}분`;
}
function fmtDate(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
function ago(ts) {
  if (!ts) return "";
  const days = Math.floor((Date.now() / 1000 - ts) / 86400);
  if (days <= 0) return "오늘";
  if (days === 1) return "어제";
  if (days < 30) return `${days}일 전`;
  if (days < 365) return `${Math.floor(days / 30)}개월 전`;
  return `${Math.floor(days / 365)}년 전`;
}
const artUrl = (id, size = 400) => `/api/art/album/${id}?size=${size}`;
const initials = s => esc((s || "?").trim().charAt(0).toUpperCase());

// 알림(0.5.9): 여러 개가 겹치면 덮어쓰지 않고 차례로 보인다. 누르면 닫히고 다음 것이 나온다. 화면 읽기 프로그램은 aria-live 로 읽는다.
// 진행 중 알림(사라지지 않는 것·도는 표시·«…»로 끝나는 것)은 기다리게 하지 않는다: 다음 알림이 오면 그 자리에서 바뀐다.
// 같은 글이 이미 보이거나 줄에 있으면 또 넣지 않는다(보이는 것은 시간만 새로 센다). 줄은 4개까지(넘으면 오래된 것부터 버린다).
const toastQ = { cur: null, list: [], t: 0 };
function toast(msg, err = false, ms = 3200) {
  const q = toastQ, busy = !ms || String(msg).includes('class="spin"') || /…\s*$/.test(String(msg));
  const item = { msg, err, ms, busy };
  if (q.cur && q.cur.msg === msg && q.cur.err === err) { toastShow({ ...q.cur, ms }); return; }
  if (q.list.some(x => x.msg === msg && x.err === err)) return;
  if (!q.cur || q.cur.busy) { toastShow(item); return; }
  q.list = q.list.filter(x => !x.busy);        // 줄에서 기다리던 진행 중 알림은 이 알림이 대신한다
  q.list.push(item);
  if (q.list.length > 4) q.list.shift();
}
function toastShow(item) {
  const t = $("#toast"), q = toastQ;
  q.cur = item;
  clearTimeout(q.t);
  t.innerHTML = item.msg;
  t.className = item.err ? "err" : "";
  t.hidden = false;
  // 진행 중 알림 뒤에 기다리는 알림이 있으면 오래 붙잡지 않는다
  const ms = item.busy && q.list.length ? 1200 : item.ms;
  if (ms) q.t = setTimeout(toastNext, ms);
}
function toastNext() {
  const q = toastQ, item = q.list.shift();
  clearTimeout(q.t);
  if (item) toastShow(item);
  else { q.cur = null; $("#toast").hidden = true; }
}
$("#toast").addEventListener("click", toastNext);

/* ================================================================ 조각 */
function coverHTML(albumId, title, size = 400, badge = "", extra = "") {
  return `<div class="cover">${extra}<div class="noart">${initials(title)}</div>` +
    (albumId ? `<img loading="lazy" src="${artUrl(albumId, size)}" alt="" onerror="this.remove()">` : "") +
    (badge ? `<span class="badge">${esc(badge)}</span>` : "") + `</div>`;
}
function badgeOf(fmt) {
  if (!fmt) return "";
  if (fmt.startsWith("DSD")) return fmt;
  const m = fmt.match(/(\d+(?:\.\d+)?)kHz (\d+)bit/);
  if (m && (parseFloat(m[1]) > 48 || +m[2] > 16)) return `${m[2]}/${m[1]}`;
  return "";
}
function albumCard(a, kicker = "") {
  const btn = `<button class="hover-play" data-play-album="${a.id}" title="바로 재생">${ic("play")}</button>`;
  return `<div class="card" data-href="#/album/${a.id}">
    ${coverHTML(a.id, a.title, 400, badgeOf(a.format), btn)}
    ${kicker ? `<div class="kicker">${esc(kicker)}</div>` : ""}
    <div class="t" title="${esc(a.title)}">${esc(a.title)}</div>
    <div class="a">${esc(a.artist || "")}</div>
  </div>`;
}
// sub: 이름 밑 줄을 따로 정할 때(함께한 사람의 «함께 3장»). 같은 사람의 다른 표기(names)는 그 줄 끝에 작게(0.5.0).
// 보관함 태그에 없는 사람(Discogs·MusicBrainz 참여만, id 없음)은 이름으로 찾는 화면(#/who)으로 간다.
function personCard(p, sub) {
  const img = p.has_photo && p.id ? `/api/art/person/${p.id}?size=400` : (p.cover_album ? artUrl(p.cover_album, 400) : "");
  // list.map(personCard) 는 둘째 인자로 차례 번호를 넘긴다: 글일 때만 sub 로 쓴다
  const line = typeof sub === "string" ? sub : p.albums != null ? `앨범 ${p.albums}장` : (p.roles_ko || []).join(" · ");
  const alt = (p.names || []).length ? ` · ${p.names.join(" · ")}` : "";
  return `<div class="card round" data-href="${personHref(p)}">
    <div class="cover"><div class="noart">${initials(p.name)}</div>${img ? `<img loading="lazy" src="${img}" alt="" onerror="this.remove()">` : ""}</div>
    <div class="t">${esc(p.name)}</div>
    <div class="a">${esc(line + alt)}</div>
  </div>`;
}
/* 이름 링크(0.5.0) — 사람 이름은 이 부품으로 그린다. 보관함의 사람(번호가 있다)은 #/person/번호,
   아니면 #/who?name=이름(서버가 다른 표기·Discogs·MusicBrainz 참여까지 찾고, 보관함 사람이면 그 화면으로 바꿔 연다).
   여러 사람(«A, B & C»)은 사람마다 따로 눌린다. parts: 서버가 나눈 조각([{text, sep, pid}] — /api/people/links·음반 답의 *_parts).
   없으면 태그를 나눌 때와 같은 «;»·« / »로만 나눈다(«Simon & Garfunkel» 같은 이름을 함부로 쪼개지 않게). */
const whoHref = name => `#/who?name=${encodeURIComponent(name)}`;
const personHref = p => (p.pid || p.id) ? `#/person/${p.pid || p.id}` : whoHref(p.text || p.name || "");
function nameParts(text) {
  const bits = String(text || "").split(/(\s*;\s*|\s+\/\s+)/);
  const out = [];
  for (let i = 0; i < bits.length; i += 2) if (bits[i].trim()) out.push({ text: bits[i].trim(), sep: bits[i + 1] ? (bits[i + 1].includes(";") ? ", " : " / ") : "" });
  if (out.length) out[out.length - 1].sep = "";
  return out;
}
function nameLinks(text, parts) {
  const ps = parts && parts.length ? parts : nameParts(text);
  // 태그의 «; »(여러 사람을 적는 칸 나눔)는 글로 보일 때 «, »로
  return ps.map(x => `<a href="${personHref(x)}">${esc(x.text)}</a>${esc(/;/.test(x.sep || "") ? ", " : x.sep || "")}`).join("");
}
// 사람 «바로 재생»·셔플·메뉴(0.5.0): 지금 연 사람 화면이면 서버가 고른 곡(play_ids — 같은 사람의 모든 표기, 태그가 없으면 참여한 음반)을
// 곡 번호로 보낸다(재생 쪽은 그대로). 그 화면이 아니거나 옛 서버(play_ids 없음)면 예전처럼 person_id.
const personNow = { id: "", ids: [] };
const personBody = id => personNow.id === String(id) && personNow.ids.length ? { track_ids: personNow.ids } : { person_id: +id };
function sectionRow(title, items, html, moreHref) {
  if (!items || !items.length) return "";
  return `<div class="section-title">${esc(title)}${moreHref ? `<a class="btn small more" href="${moreHref}">더 보기</a>` : ""}</div>
    <div class="row-scroll">${items.map(html).join("")}</div>`;
}

/* ================================================================ 화면들 */
const routes = {};
// 화면 순번(2026-12-14): 화면을 빠르게 옮겨 다니면 앞 화면의 늦은 답이 지금 화면을 덮었다.
// render() 가 화면을 열 때마다 순번을 올린다. 각 화면은 시작할 때(첫 await 전에) routeMark() 로 표를 받고,
// 답을 기다린 뒤에는 here() 가 참일 때(그 화면이 아직 지금 화면일 때)만 그린다. 곡 이야기는 story.seq 로 따로 한다.
const nav = { seq: 0 };
function routeMark() { const s = nav.seq; return () => s === nav.seq; }
// 목록 화면의 직전 답(0.5.9): 뒤로·앞으로 와서 목록(앨범·아티스트·트랙)을 다시 열면 받아 둔 답으로 곧바로 그리고
// 스크롤 자리를 되살린다(받는 동안 빈 화면·맨 위로 튀지 않게). 그다음 새로 받아, 달라졌으면 보던 자리 그대로 다시 그린다.
// 링크·메뉴로 새로 연 목록은 예전처럼 받은 뒤에 그린다. 주소마다 하나, 최근 24개만 둔다.
const listCache = new Map();
function cacheKeep(url, d) {
  listCache.delete(url);
  listCache.set(url, d);
  if (listCache.size > 24) listCache.delete(listCache.keys().next().value);
}
const cacheBack = url => (nav.pop ? listCache.get(url) : undefined);
// 직전 답으로 그린 뒤 곧바로: 아이콘을 넣고 스크롤 자리를 되살린다. render() 는 끝에 스크롤을 다시 건드리지 않는다.
function listEarly() { applyIcons(view); view.scrollTop = nav.backY || 0; nav.early = true; }
const sameData = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// 주소들의 답으로 draw(답…)를 그린다. 뒤로 온 때는 직전 답으로 먼저 그리고, 새 답이 다르면 스크롤 자리를 지키며 다시 그린다.
async function listRoute(urls, draw, here) {
  const key = urls.join(" "), old = cacheBack(key);
  if (old) { draw(...old); listEarly(); }
  const fresh = await Promise.all(urls.map(u => api(u)));
  if (!here()) return;
  cacheKeep(key, fresh);
  if (old && sameData(old, fresh)) return;
  const y = view.scrollTop;
  draw(...fresh);
  if (old) { applyIcons(view); view.scrollTop = y; }
}

// 홈의 «최근 활동» 칸(실행함·추가됨).
function activityHTML(more) {
  return `<div class="activity">
      <div class="activity-head">
        <h3>최근 활동</h3>
        <button class="tab" data-tab="played">실행함</button>
        <button class="tab" data-tab="added">추가됨</button>
        <div class="nav">
          <button class="circle-btn" data-scroll="-1">${ic("back")}</button>
          <button class="circle-btn" data-scroll="1">${ic("fwd")}</button>
          <a class="btn small" href="${more}">더 보기</a>
        </div>
      </div>
      <div class="row-scroll act-row"></div>
    </div>`;
}
function wireActivity(act, tabs, card, empty, after) {
  const row = act.querySelector(".act-row");
  let tab = tabs.played.length ? "played" : "added";
  const kickerOf = (a, t) => t === "added" ? `${ago(a.added_at)} 추가한 음악` : "최근 들은 음악";
  const draw = () => {
    act.querySelectorAll(".tab").forEach(b => b.classList.toggle("on", b.dataset.tab === tab));
    const items = tabs[tab];
    row.innerHTML = items.length ? items.map(a => card(a, kickerOf(a, tab))).join("")
      : `<div class="empty-state" style="grid-column:1/-1">${empty}</div>`;
    if (after) after(row);
  };
  act.querySelectorAll(".tab").forEach(b => b.onclick = () => { tab = b.dataset.tab; draw(); });
  act.querySelectorAll("[data-scroll]").forEach(b => b.onclick = () => row.scrollBy({ left: row.clientWidth * +b.dataset.scroll, behavior: "smooth" }));
  draw();
}
routes.home = async () => {
  const here = routeMark();
  const d = await api("/api/home");
  if (!here()) return;
  view.innerHTML = `<div class="page">
    <h1 class="greet"><span class="greet-num">75</span><span class="greet-word">streams<br>of music</span></h1>
    <h2 class="home-src">내 음반</h2>
    <div class="stats">
      <a class="stat" href="#/artists">${ic("artist")}<div><b>${d.stats.artists}</b><span>아티스트</span></div></a>
      <a class="stat" href="#/albums">${ic("album")}<div><b>${d.stats.albums}</b><span>앨범</span></div></a>
      <a class="stat" href="#/tracks">${ic("track")}<div><b>${d.stats.tracks}</b><span>트랙</span></div></a>
      <a class="stat" href="#/composers">${ic("composer")}<div><b>${d.stats.composers}</b><span>작곡가</span></div></a>
    </div>
    <div id="lib-act">${activityHTML("#/albums")}</div>
    <div class="banner" id="log-banner">
      <div class="big">Listening<br>Log</div>
      <div class="copy"><div class="serif">Your music, written down</div>
        <div>30초 넘게 들은 곡은 옵시디언 «청취 기록»에 한 줄씩 남습니다. 내 CD 노트와도 이어집니다.</div></div>
    </div>
    <div class="home-am" id="am-home"></div>
    ${sectionRow("오늘 다시 꺼내 볼 앨범", d.picks, a => albumCard(a))}
    ${sectionRow("자주 들은 앨범", d.most_played, a => albumCard(a))}
  </div>`;
  wireActivity($("#lib-act .activity"), { played: d.recent_played, added: d.recent_added },
    (a, k) => albumCard(a, k), "아직 들은 앨범이 없습니다. 앨범을 하나 틀어 보세요.");
  amHome($("#am-home"));
  $("#log-banner").onclick = () => {
    if (system && system.listening_log_url) location.href = system.listening_log_url;
    else if (system && !system.listening_log_dir) toast("옵시디언 청취 기록이 꺼져 있습니다. 설정 › 옵시디언에서 켭니다.");
    else toast("아직 이번 달 청취 기록이 없습니다. 곡을 30초 넘게 들으면 생깁니다.");
  };
};

/* ================================================================ Apple Music 직결 (0.2.0)
   소리: 이 맥의 Music 앱 → macOS 기본 출력(설정 › 오디오의 출력 장치) → DAC. 75 는 소리를 만지지 않고, 장치 레이트를 곡에 맞추고
   비트 퍼펙트 조건을 검사한다(app/amdirect.py). 플레이리스트·보관함 앨범을 골라 틀고, 재생 막대·재생 화면은 내장 음원과 같은 틀이다.
   설정 › 서비스에서 «Apple Music 앱»을 켠 설치에만 메뉴가 보인다. */
const serverName = () => (system && system.server_name) || "이 맥";
// 지금 Apple Music 이 소스인가, 그 곡의 앱 정보(셔플·반복·즐겨찾기·플레이리스트·표지)
const isAM = n => !!n && n.source === "applemusic";
const amOf = n => (isAM(n) && n.am) || null;
// 홈의 Apple Music 칸: 내 음반 칸 아래, 같은 모양(숫자 넷 + 최근 활동). 저장본을 바로 그리고, 뒤 확인으로 달라지면(am_list_rev) 다시 그린다.
async function amHome(box, again = false) {
  if (!box) return;
  const head = `<h2 class="home-src">Apple Music</h2>`;
  if (!again) box.innerHTML = `${head}<div class="muted home-wait">Apple Music 보관함을 읽는 중…</div>`;
  let d;
  try { d = await api("/api/applemusic/overview"); } catch (e) { d = { ready: true, ok: false, why: e.message }; }
  if (!box.isConnected) return;
  if (d.rev !== undefined) amLib.rev = d.rev;
  amLib.redraw = () => box.isConnected && amHome(box, true);
  if (!d.ready) { box.remove(); return; }
  if (!d.ok) { box.innerHTML = `${head}<div class="muted home-wait">${esc(d.why || "보관함을 읽지 못했습니다")}</div>`; return; }
  box.innerHTML = `${head}
    <div class="stats">
      <a class="stat" href="#/applemusic?albums=1">${ic("artist")}<div><b>${d.stats.artists}</b><span>아티스트</span></div></a>
      <a class="stat" href="#/applemusic?albums=1">${ic("album")}<div><b>${d.stats.albums}</b><span>앨범</span></div></a>
      <a class="stat" href="#/applemusic?albums=1">${ic("track")}<div><b>${d.stats.tracks}</b><span>트랙</span></div></a>
      <a class="stat" href="#/applemusic">${ic("queue")}<div><b>${d.stats.playlists}</b><span>플레이리스트</span></div></a>
    </div>
    ${activityHTML("#/applemusic?albums=1")}`;
  wireActivity(box.querySelector(".activity"), { played: d.recent_played, added: d.recent_added },
    (a, k) => amAlbumCard(a, k), "아직 Apple Music 으로 들은 앨범이 없습니다.", amArtWatch);
}
const amRow = (t, pid, showAlbum = true) => `<div class="lrow am-row" data-am-play='${esc(JSON.stringify(pid ? { playlist: pid, track: t.id } : { track: t.id }))}' data-am-id="${t.id}">
    <div class="thumb round radio-thumb">${ic("play")}</div>
    <div><div class="l1">${esc(t.title)}</div><div class="l2">${amHeardHTML(t)}${esc(t.artist || t.album_artist || "")}${showAlbum && t.album ? ` · <a href="#/applemusic?album=${encodeURIComponent(t.album)}">${esc(t.album)}</a>` : ""}</div></div>
    <div class="r radd">${t.length ? fmtTime(t.length) : ""}${listAddBtn({ am_tracks: [t.id] })}</div></div>`;
// Apple Music 보관함의 한 음반 곡 목록. 앨범 아티스트를 알면 이름이 같은 다른 음반은 뺀다
const amAlbumHref = (name, aa) => {
  const a = String(aa || "").trim();
  return `#/applemusic?album=${encodeURIComponent(name)}${a && a !== "missing value" ? `&aa=${encodeURIComponent(a)}` : ""}`;
};
const amMins = sec => { const m = Math.round(sec / 60); return m >= 60 ? `${Math.floor(m / 60)}시간 ${m % 60}분` : `${m}분`; };
const amModes = n => {
  const a = amOf(n);
  if (!a) return "";
  const rep = { off: "반복 끔", all: "전체 반복", one: "한 곡 반복" }[a.repeat] || "반복";
  return `<button class="btn small${a.shuffle ? " on" : ""}" data-am-mode='{"shuffle":${!a.shuffle}}'>${ic("shuffle")} 셔플 ${a.shuffle ? "켬" : "끔"}</button>
    <button class="btn small${a.repeat && a.repeat !== "off" ? " on" : ""}" data-am-mode='{"repeat":"${{ off: "all", all: "one", one: "off" }[a.repeat] || "all"}"}'>${ic("refresh")} ${rep}</button>
    ${a.favorite == null ? "" : `<button class="btn small${a.favorite ? " on" : ""}" data-am-fav='{"track":"${a.id}","on":${!a.favorite}}' title="지금 곡을 Apple Music 즐겨찾기에 ${a.favorite ? "서 뺍니다" : "넣습니다"}">${a.favorite ? "★ 즐겨찾는 곡" : "☆ 즐겨찾기"}</button>`}`;
};
const amSearchBar = (q, lead = "") => `<div class="toolbar">${lead}<label class="filter" style="flex:1;max-width:520px">${ic("search")}<input id="am-q" placeholder="Apple Music 보관함에서 찾기 (제목·아티스트·음반·작곡가)" value="${esc(q || "")}"></label>
    <div class="grow"></div><span id="am-modes" class="am-modes">${amModes(now)}</span></div>`;
function amWire() {
  const f = $("#am-q");
  if (f) f.onkeydown = e => { if (e.key === "Enter" && f.value.trim()) go(`#/applemusic?q=${encodeURIComponent(f.value.trim())}`); };
  amMark();
  amBoxLoad();
}
function amMark() {
  const a = amOf(now);
  document.querySelectorAll(".am-row").forEach(r => r.classList.toggle("current", !!a && r.dataset.amId === String(a.id)));
  const m = $("#am-modes");
  if (m) { const h = amModes(now); if (m.dataset.h !== h) { m.dataset.h = h; m.innerHTML = h; applyIcons(m); } }
  // Apple Music 앨범 화면: 대기열 단추는 «75 이어 듣기»로 이어 듣는 동안만, 곡 이야기 길은 이 음반의 곡이 나오는 동안만
  const q = amInQueue(now), mine = !!a && amAlb.items.some(t => t.id === String(a.id));
  document.querySelectorAll("[data-am-qbtn]").forEach(b => { b.hidden = !q; });
  document.querySelectorAll("[data-am-story]").forEach(b => { b.hidden = !mine; });
  if (mine && a.favorite != null) {             // 지금 곡의 즐겨찾기를 막대·다른 화면에서 바꿨으면 곡 줄의 ★도 따른다
    const t = amAlb.items.find(x => x.id === String(a.id));
    if (t && t.favorite !== a.favorite) { t.favorite = a.favorite; amAlbMarks(); }
  }
  amBoxPaint();
}
// ---------- 기본 출력 안내와 비트 퍼펙트 검사 칸 (Apple Music 화면 위 · 신호 경로 팝오버) ----------
// Music 앱은 macOS 기본 출력으로만 소리를 낸다. 기본 출력이 75 설정의 출력 장치가 아니면 틀지 않고(서버가 409) 여기서 안내한다.
// 기본 출력은 사람이 «기본 출력을 이 장치로 바꾸기»를 누를 때만 바꾼다.
const amBox = { def: null, checks: null };
function amDefaultHTML(ds) {
  if (!ds) return "";
  if (ds.ok === true) return "";
  const can = !!ds.target;
  return `<div class="am-note am-default" id="am-default"><span>${esc(ds.text || "macOS 기본 출력을 확인하지 못했습니다")}</span>
    ${can ? `<button class="btn small" type="button" data-am-default="1">기본 출력을 이 장치로 바꾸기</button>` : `<a class="btn small" href="#/settings/audio">설정 › 오디오</a>`}</div>`;
}
const CHK_MARK = { true: "✓", false: "✗", null: "?", warn: "⚠" };
const chkCls = ok => ok === true ? "ok" : ok === false ? "bad" : ok === "warn" ? "warn" : "unknown";
function amChecksHTML(c, open = false) {
  if (!c || !c.items) return "";
  const list = c.items.map(i => `<div class="chk ${chkCls(i.ok)}"><span class="chk-mark">${CHK_MARK[String(i.ok)] || "?"}</span>
      <div><b>${i.n}. ${esc(i.label)}</b> <span class="chk-val">— ${esc(i.ok === null && !/알 수 없음/.test(i.value) ? `알 수 없음 · ${i.value}` : i.value)}</span>
      ${i.ok !== true && i.fix ? `<div class="chk-fix">${esc(i.fix)}</div>` : ""}</div></div>`).join("");
  return `<details class="am-checks"${open ? " open" : ""}><summary><span class="qual ${esc(c.kind || "")}">${esc(c.line || "")}</span> · 검사 칸 10가지</summary>
    <div class="chk-list">${list}</div>
    <div class="chk-note">Music 앱은 장치를 혼자 쓰지 못합니다(공유 모드). ✓ 가 다 떠도 «비트 퍼펙트»라고 하지 않고 «조건 충족»이라고만 합니다.
      ? 는 75 가 읽을 수 없는 것입니다.</div></details>`;
}
// Apple Music 화면 위의 칸(#am-box): 기본 출력 안내 + 검사 칸. 지금 상태(now)가 바뀔 때마다 다시 그린다(열어 둔 검사 칸은 열린 채로).
function amBoxPaint() {
  const box = $("#am-box"); if (!box) return;
  const ds = (isAM(now) && now.am_default) || amBox.def, c = (isAM(now) && now.am_checks) || amBox.checks;
  const open = !!box.querySelector("details[open]");
  const h = amDefaultHTML(ds) + (c && (isAM(now) || c.kind !== "idle") ? amChecksHTML(c, open) : "");
  if (box.dataset.h !== h) { box.dataset.h = h; box.innerHTML = h; }
}
// Apple Music 화면을 열 때: 내장 음원을 듣는 중이면(now 에 Apple Music 검사가 없다) 기본 출력·검사 칸을 따로 물어 그린다.
// 사이에 기본 출력이 바뀌었을 수 있다(내장 음원을 틀면 원래 기본 출력으로 되돌린다)
function amBoxLoad() {
  if (isAM(now) || !$("#am-box")) return;
  api("/api/applemusic/checks").then(c => { amBox.def = c.default; amBox.checks = c.checks; amBoxPaint(); }).catch(() => {});
}
let amRetry = null;          // 기본 출력을 바꾼 뒤 다시 할 일(막혔던 재생)
async function amMakeDefault(btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await api("/api/applemusic/default-output", {});
    amBox.def = r.default;
    toast(`${r.note ? `${esc(r.note)}<br>` : ""}macOS 기본 출력을 «${esc((r.default.target || {}).name || "출력 장치")}»(으)로 바꿨습니다`);
    if (isAM(now)) now.am_default = r.default;
    amBoxPaint();
    const again = amRetry; amRetry = null;
    if (again) again();
  } catch (e) { toast(esc(e.message), true, 7000); }
  finally { if (btn && btn.isConnected) btn.disabled = false; }
}
// 서버가 «기본 출력이 다름»(409 need_default)으로 거절했다: 안내와 바꾸기 단추를 알림으로 띄우고, 바꾸면 retry 를 다시 한다
function amNeedDefault(err, retry) {
  const ds = err.detail && err.detail.need_default;
  if (!ds) return false;
  amBox.def = ds; amRetry = retry || null;
  amBoxPaint();
  toast(`${esc(ds.text)}${ds.target ? `<br><button class="btn small" type="button" data-am-default="1" style="margin-top:8px">기본 출력을 이 장치로 바꾸기</button>` : ""}`, true, 15000);
  return true;
}
routes.applemusic = async (q, pid) => {
  const term = q.get("q"), alb = q.get("album");
  if (q.get("albums")) return amAlbums(q.get("f") || "");
  const here = routeMark();
  if (pid) return amPlaylist(pid, here);
  if (alb) return amAlbum(alb, q.get("aa"), here);     // aa: 앨범 목록에서 왔으면 이름이 같은 다른 음반은 뺀다
  if (term) {
    const d = await api(`/api/applemusic/search?q=${encodeURIComponent(term)}`);
    if (!here()) return;
    view.innerHTML = `<div class="page"><h1 class="page-title">Apple Music 찾기</h1>
      <div class="page-sub"><a href="#/applemusic">Apple Music</a> · «${esc(d.q)}» ${d.total}곡 · 보관함 안에서만 찾습니다</div>
      <div id="am-box"></div>
      ${amSearchBar(d.q)}
      <div class="list">${d.too_many ? `<div class="empty-state">${d.total}곡이 나와 목록을 줄였습니다. 낱말을 더 길게 넣어 주세요.</div>`
        : d.items.map(t => amRow(t, "")).join("") || `<div class="empty-state">${d.q.length < 2 ? "두 글자 이상 넣어 주세요." : "보관함에서 찾지 못했습니다. 보관함에 없는 곡은 Apple Music 앱에서 먼저 추가해야 합니다."}</div>`}</div></div>`;
    amWire();
    return;
  }
  return amPlaylists(here);
};
// ---------- Apple Music 플레이리스트 ----------
// 목록과 곡 목록 모두 서버의 저장본을 바로 그린다. 뒤 확인으로 달라지면(목록 am_list_rev · 곡 목록 am_album_rev) 열려 있는 화면을
// 스스로 다시 그린다(again: 스크롤 자리·찾기 칸의 글자·더 본 만큼은 그대로). «새로 고침»은 앱에서 바로 읽고 달라진 것을 알린다.
const amRefreshBtn = `<button class="btn small" type="button" id="am-refresh">${ic("refresh")}새로 고침</button>`;
const amSay = (parts, none = "달라진 것이 없습니다") => { const t = parts.filter(Boolean); return t.length ? t.join(", ") : none; };
async function amPlaylists(here, again = false, pre = null) {
  const old = !again && !pre ? cacheBack("/api/applemusic") : null;
  if (old) {                      // 뒤로 왔다: 직전 목록으로 곧바로 그리고, 새 목록이 다르면 제자리에서 다시 그린다
    amPlaylists(here, false, old);
    listEarly();
    const x = await api("/api/applemusic");
    if (!here() || sameData(x, old)) return;
    return amPlaylists(here, true, x);
  }
  const y = view.scrollTop, qv = again && $("#am-q") ? $("#am-q").value : "";
  const d = pre || await api("/api/applemusic");
  if (!here()) return;
  if (d.ready) cacheKeep("/api/applemusic", d);
  if (d.default) amBox.def = d.default;
  if (!d.ready) {
    if (again) return;           // 다시 그리기·새로 고침에서는 보던 목록을 그대로 둔다
    view.innerHTML = `<div class="page"><h1 class="page-title">Apple Music</h1><div class="empty-state">${esc(d.why || "쓸 수 없습니다")}<br><br><a class="btn small" href="#/settings/services">설정 › 서비스</a></div></div>`;
    return;
  }
  amLib.rev = d.rev;
  amLib.redraw = () => here() && amPlaylists(here, true).catch(() => {});
  const row = p => `<div class="lrow" data-href="#/applemusic/${p.id}">
      <div class="thumb round radio-thumb">${ic(p.mine ? "queue" : "album")}</div>
      <div><div class="l1">${esc(p.name)}</div><div class="l2">${p.mine ? "내 플레이리스트" : "Apple Music 플레이리스트"}${p.count != null ? ` · ${p.count}곡` : ""}${p.seconds ? ` · ${amMins(p.seconds)}` : ""}</div></div>
      <div class="r">${ic("fwd")}</div></div>`;
  const mine = d.playlists.filter(p => p.mine), theirs = d.playlists.filter(p => !p.mine);
  view.innerHTML = `<div class="page"><h1 class="page-title">Apple Music</h1>${amTabs("list")}
    <div class="page-sub">${esc(serverName())}의 Apple Music 앱 → macOS 기본 출력 → 출력 장치 · 플레이리스트 ${d.playlists.length}개${d.now ? ` · 지금 «${esc(d.now.title)}»` : ""}</div>
    <div id="am-box"></div>
    ${amSearchBar("", amRefreshBtn)}
    ${mine.length ? `<h2 class="am-h">내 플레이리스트</h2><div class="list">${mine.map(row).join("")}</div>` : ""}
    ${theirs.length ? `<h2 class="am-h">추가한 Apple Music 플레이리스트</h2><div class="list">${theirs.map(row).join("")}</div>` : ""}
    ${d.playlists.length ? "" : `<div class="empty-state">플레이리스트가 없습니다.</div>`}</div>`;
  amWire();
  if (again) { applyIcons(view); if (qv) $("#am-q").value = qv; view.scrollTop = y; }
  $("#am-refresh").onclick = async e => {
    const b = e.currentTarget;
    b.disabled = true;
    try {
      const x = await api("/api/applemusic?fresh=1");
      if (!x.ready) { toast(esc(x.why || "읽지 못했습니다"), true); return; }
      await amPlaylists(here, true, x);
      const f = x.diff || {};
      const ar = [f.added ? `${f.added}개 추가` : "", f.removed ? `${f.removed}개 삭제` : ""].filter(Boolean).join(", ");
      toast(amSay([ar ? `플레이리스트 ${ar}` : "", f.changed ? `곡 수가 바뀐 플레이리스트 ${f.changed}개` : ""]));
    } catch (err) { toast(esc(err.message), true); }
    finally { b.disabled = false; }
  };
}
const amPl = { rev: undefined, redraw: null };
async function amPlaylist(pid, here, again = false, pre = null) {
  const url = o => `/api/applemusic/playlist?id=${encodeURIComponent(pid)}&offset=${o}&limit=200`;
  // 뒤로 왔다: 직전에 본 곡 목록(«더 보기»로 받은 곡까지)으로 곧바로 그리고, 첫 쪽을 새로 받아 다르면 제자리에서 다시 그린다
  const old = !again && !pre ? cacheBack(url(0)) : null;
  if (old) {
    amPlaylist(pid, here, false, old);
    listEarly();
    const x = await api(url(0));
    if (!here() || sameData(x, { ...old, items: old.items.slice(0, x.items.length) })) return;
    return amPlaylist(pid, here, true, x);
  }
  const y = view.scrollTop, had = again ? document.querySelectorAll("#am-list .am-row").length : 0;
  let d;
  try { d = pre || await api(url(0)); } catch (e) {
    if (!again) throw e;            // 처음 열 때는 render() 가 «불러오지 못했습니다»를 그린다
    if (e.status === 404 && here()) view.innerHTML = `<div class="page"><div class="empty-state">불러오지 못했습니다.<br>${esc(e.message)}</div></div>`;
    throw e;
  }
  if (!here()) return;
  amPl.rev = d.rev;
  // 저장본이 있는 플레이리스트만 스스로 다시 그린다. «75 이어 듣기»(목록에 없음)는 열 때마다 앱에서 새로 읽으므로 가만둔다.
  amPl.redraw = d.playlist ? () => here() && amPlaylist(pid, here, true).catch(() => {}) : null;
  let items = d.items;
  cacheKeep(url(0), d);
  const cur = amOf(now) && amOf(now).playlist;
  const pl = d.playlist || { name: cur && cur.id === pid ? cur.name : "플레이리스트", seconds: 0 };    // «75 이어 듣기»는 목록에 없다
  view.innerHTML = `<div class="page"><h1 class="page-title">${esc(pl.name)}</h1>
    <div class="page-sub"><a href="#/applemusic">Apple Music</a> · ${d.total}곡${pl.seconds ? ` · ${amMins(pl.seconds)}` : ""} · 곡을 누르면 그 곡부터 이어서 재생합니다</div>
    <div id="am-box"></div>
    <div class="toolbar"><button class="btn primary" data-am-play='${esc(JSON.stringify({ playlist: pid, shuffle: false }))}'>${ic("play")} 처음부터 재생</button>
      <button class="btn" data-am-play='${esc(JSON.stringify({ playlist: pid, shuffle: true }))}'>${ic("shuffle")} 셔플 재생</button>
      ${amRefreshBtn}
      <div class="grow"></div><span id="am-modes" class="am-modes">${amModes(now)}</span></div>
    <div class="list" id="am-list">${d.items.map(t => amRow(t, pid)).join("") || `<div class="empty-state">곡이 없습니다.</div>`}</div>
    <div style="text-align:center;margin-top:20px">${d.total > items.length ? `<button class="btn" id="more">더 보기</button>` : ""}</div></div>`;
  const more = $("#more");
  const page = async () => {
    const x = await api(url(items.length));
    if (!here()) return false;
    $("#am-list").insertAdjacentHTML("beforeend", x.items.map(t => amRow(t, pid)).join(""));
    applyIcons($("#am-list")); amMark();
    items = items.concat(x.items);
    cacheKeep(url(0), { ...d, items });
    if (!x.items.length || items.length >= x.total) more.remove();
    return true;
  };
  if (more) more.onclick = page;
  amWire();
  if (again) {
    applyIcons(view);
    while (more && more.isConnected && items.length < Math.min(had, d.total)) if (!await page()) return;
    view.scrollTop = y;
  }
  $("#am-refresh").onclick = async e => {
    const b = e.currentTarget;
    b.disabled = true;
    try {
      const x = await api(`${url(0)}&fresh=1`);
      await amPlaylist(pid, here, true, x);
      const f = x.diff;
      toast(!f ? "새로 읽었습니다" : amSay([f.added ? `${f.added}곡 추가` : "", f.removed ? `${f.removed}곡 삭제` : "", f.moved ? "차례가 바뀌었습니다" : ""]));
    } catch (err) {
      toast(esc(err.message), true);
      if (err.status === 404 && here()) view.innerHTML = `<div class="page"><div class="empty-state">불러오지 못했습니다.<br>${esc(err.message)}</div></div>`;
    } finally { if (b.isConnected) b.disabled = false; }
  };
}
// Apple Music 화면 위의 «플레이리스트 | 앨범» 탭. 두 화면이 한 쪽처럼 제목은 «Apple Music» 하나다.
const amTabs = on => `<div class="tabs am-tabs">${[["list", "플레이리스트", "#/applemusic"], ["albums", "앨범", "#/applemusic?albums=1"]]
  .map(([k, v, h]) => `<a class="tab${k === on ? " on" : ""}" href="${h}">${v}</a>`).join("")}</div>`;
// ---------- Apple Music 보관함 앨범 ----------
// 한 번에 받아 화면에서 거른다. 표지는 보이는 것만, 두 장씩 차례로 받는다(Music 앱에 한꺼번에 묻지 않게).
const amArt = { queue: [], busy: 0, io: null };
function amArtLoad() {
  while (amArt.busy < 2 && amArt.queue.length) {
    const img = amArt.queue.shift();
    if (!img.isConnected || !img.dataset.src) continue;
    amArt.busy++;
    const done = () => { amArt.busy--; amArtLoad(); };
    img.onload = () => { img.classList.add("on"); done(); };
    img.onerror = () => { img.remove(); done(); };
    img.src = img.dataset.src; delete img.dataset.src;
  }
}
function amArtWatch(root) {
  if (!amArt.io) amArt.io = new IntersectionObserver(es => {
    es.forEach(e => { if (e.isIntersecting) { amArt.io.unobserve(e.target); amArt.queue.push(e.target); } });
    amArtLoad();
  }, { rootMargin: "300px" });
  root.querySelectorAll("img[data-src]").forEach(i => amArt.io.observe(i));
}
function amAlbumCard(a, kicker = "") {
  return `<div class="card" data-href="#/applemusic?album=${encodeURIComponent(a.name)}&aa=${encodeURIComponent(a.aa || "")}">
    <div class="cover"><div class="noart">${initials(a.name)}</div><img class="am-art" alt="" data-src="/api/applemusic/art?id=${a.cover}"></div>
    ${kicker ? `<div class="kicker">${esc(kicker)}</div>` : ""}
    <div class="t" title="${esc(a.name)}">${esc(a.name)}</div>
    <div class="a">${esc(a.artist || "")}${a.year ? ` · ${a.year}` : ""}</div>
  </div>`;
}
// 앨범 목록이 뒤 확인으로 달라지면(am_list_rev) 열려 있는 화면을 스스로 고친다. redraw 는 지금 열린 목록·홈 칸이 건다.
const amLib = { rev: undefined, redraw: null };
async function amAlbums(filt) {
  // 뒤로 왔다: 직전에 받은 목록으로 곧바로 그리고 보던 만큼(history.state.n)·스크롤 자리를 되살린다. 새 목록은 뒤에서 받는다.
  const old = cacheBack("/api/applemusic/albums"), backN = nav.pop ? +(history.state && history.state.n) || 0 : 0;
  if (!old) view.innerHTML = `<div class="page"><h1 class="page-title">Apple Music</h1>${amTabs("albums")}<div class="page-sub">보관함을 읽는 중…</div></div>`;
  const here = routeMark();      // routes.applemusic 에서 곧바로(첫 await 전에) 불린다
  const d = old || await api("/api/applemusic/albums");
  if (!here()) return;
  cacheKeep("/api/applemusic/albums", d);
  let all = d.items;
  const STEP = 120;
  amLib.rev = d.rev;
  const match = f => { const k = f.trim().toLowerCase(); return k ? all.filter(a => (a.name + " " + a.artist).toLowerCase().includes(k)) : all; };
  view.innerHTML = `<div class="page"><h1 class="page-title">Apple Music</h1>${amTabs("albums")}
    <div class="page-sub">보관함 앨범 <span id="am-n">${all.length}</span>장 · 아티스트 차례 · 누르면 그 음반의 곡이 나옵니다</div>
    <div class="toolbar"><button class="btn small" type="button" id="am-refresh">${ic("refresh")}새로 고침</button><div class="grow"></div><label class="filter">${ic("search")}<input id="am-f" placeholder="앨범·아티스트 찾기" value="${esc(filt)}"></label></div>
    <div class="grid" id="am-grid"></div>
    <div style="text-align:center;margin-top:24px"><button class="btn" id="more" hidden>더 보기</button></div></div>`;
  applyIcons(view);
  let list = [], shown = 0;
  const grid = $("#am-grid"), more = $("#more");
  const page = () => {
    grid.insertAdjacentHTML("beforeend", list.slice(shown, shown + STEP).map(a => amAlbumCard(a)).join(""));
    shown = Math.min(shown + STEP, list.length);
    more.hidden = shown >= list.length;
    amArtWatch(grid);
    if (history.state && history.state.h === location.hash) history.replaceState({ ...history.state, n: shown }, "");
  };
  const apply = f => {
    list = match(f); shown = 0; grid.innerHTML = list.length ? "" : `<div class="empty-state">맞는 앨범이 없습니다.</div>`;
    $("#am-n").textContent = f.trim() ? `${list.length} / ${all.length}` : all.length;
    if (list.length) page();
  };
  more.onclick = page;
  let t = 0;
  $("#am-f").oninput = e => { clearTimeout(t); t = setTimeout(() => {
    const h = `#/applemusic?albums=1${e.target.value.trim() ? `&f=${encodeURIComponent(e.target.value.trim())}` : ""}`;
    history.replaceState(history.state ? { ...history.state, h, y: 0 } : null, "", h);
    apply(e.target.value);
  }, 200); };
  apply(filt);
  const reload = d2 => {
    if (!here()) return;
    const y = view.scrollTop, had = shown;
    all = d2.items;
    apply($("#am-f").value);
    while (shown < Math.min(had, list.length)) page();
    view.scrollTop = y;
  };
  while (shown < Math.min(backN, list.length)) page();
  if (old) {
    listEarly();
    api("/api/applemusic/albums").then(d2 => { if (!here()) return; cacheKeep("/api/applemusic/albums", d2); if (!sameData(d2, old)) { amLib.rev = d2.rev; reload(d2); } }).catch(() => {});
  }
  amLib.redraw = () => here() && api("/api/applemusic/albums").then(d2 => { amLib.rev = d2.rev; cacheKeep("/api/applemusic/albums", d2); reload(d2); }).catch(() => {});
  $("#am-refresh").onclick = async e => {
    const b = e.currentTarget;
    b.disabled = true;
    try {
      const d2 = await api("/api/applemusic/albums?fresh=1");
      amLib.rev = d2.rev;
      reload(d2);
      const x = d2.diff || {};
      const ar = [x.added ? `${x.added}장 추가` : "", x.removed ? `${x.removed}장 삭제` : ""].filter(Boolean).join(", ");
      const say = [ar ? `앨범 ${ar}` : "", x.changed ? `곡 수가 바뀐 앨범 ${x.changed}장` : ""].filter(Boolean);
      toast(say.length ? say.join(", ") : "달라진 것이 없습니다");
    } catch (err) { toast(esc(err.message), true); }
    finally { b.disabled = false; }
  };
}
// ---------- Apple Music 앨범 화면 ----------
// 75 앨범 화면(routes.album)과 같은 틀: 표지·연도·제목·앨범 아티스트, 단추 줄, 정보 표, 트랙/크레딧, 곡 줄.
// 단추는 Apple Music 에서 실제로 되는 것만 둔다. «다음에 재생»·«대기열에 추가»는 앱이 «75 이어 듣기»로 이어 듣는 동안만 보인다(amMark).
const amAlb = { name: "", aa: null, items: [], fav: null, rev: undefined };
const amAlbBody = (x = {}) => ({ album: amAlb.name, aa: amAlb.aa, ...x });
const amJ = x => esc(JSON.stringify(x));
const amInQueue = n => { const a = amOf(n); return !!(a && a.playlist && a.playlist.from === "queue"); };
// 형식: 앱이 보관함에 적어 둔 종류·레이트·비트레이트만(비트 수는 앱이 알려 주지 않는다)
const amFmt = t => [t.kind, t.rate ? `${t.rate / 1000}kHz` : "", t.kbps ? `${t.kbps.toLocaleString()}kbps` : ""].filter(Boolean).join(" · ");
// 들어 본 형식(0.5.0): 75 로 10초 넘게 튼 곡에 Music 이 실제로 내보낸 형식(서버의 heard — Music 기록 줄). 앱의 보관함 값(amFmt)과 다를 수 있다.
// 옛 서버이거나 아직 안 들은 곡은 heard 가 없다: 아무것도 그리지 않는다
const amHeardText = h => !h || !h.rate ? "" : [h.lossless === true ? "무손실" : h.lossless === false ? "손실 압축" : "",
  `${h.bits && h.lossless !== false ? `${h.bits}/` : ""}${+(h.rate / 1000).toFixed(1)}k`].filter(Boolean).join(" ");
const amHeardHTML = t => { const x = amHeardText(t.heard); return x ? `<span class="am-heard${t.heard.lossless === true ? " ll" : ""}" title="75 로 들을 때 Apple Music 앱이 실제로 내보낸 형식(Music 기록)">${esc(x)}</span>` : ""; };
const amMost = xs => { const c = {}; xs.filter(Boolean).forEach(x => { c[x] = (c[x] || 0) + 1; }); return Object.keys(c).sort((a, b) => c[b] - c[a]); };
async function amAlbum(alb, aa, here) {
  const d = await api(`/api/applemusic/album?name=${encodeURIComponent(alb)}${aa ? `&aa=${encodeURIComponent(aa)}` : ""}`);
  if (!here()) return;
  const items = aa !== null ? d.items.filter(t => (t.album_artist || "") === aa) : d.items;
  const favs = items.map(t => t.album_favorite).filter(x => x != null);
  Object.assign(amAlb, { name: alb, aa, items, fav: favs.length ? favs.some(Boolean) : null, rev: d.rev });
  if (!items.length) {
    view.innerHTML = `<div class="page"><h1 class="page-title">${esc(alb)}</h1><div class="empty-state">보관함에 이 음반의 곡이 없습니다.</div></div>`;
    return;
  }
  const who = aa || [...new Set(items.map(t => t.album_artist || t.artist).filter(Boolean))].slice(0, 3).join(", ");
  const year = Math.max(0, ...items.map(t => t.year || 0)) || "";
  const fmts = amMost(items.map(amFmt)), fmt = fmts[0] || "";
  const heard = items.map(t => amHeardText(t.heard)).filter(Boolean);
  const nDisc = new Set(items.map(t => t.disc)).size;
  const secs = items.reduce((s, t) => s + (t.length || 0), 0);
  const row = t => {
    const sub = amHeardHTML(t) + [t.composer && `작곡가 ${esc(t.composer)}`, t.artist && t.artist !== who && esc(t.artist)].filter(Boolean).join(" · ");
    const f = amFmt(t);
    return `<div class="trow am-row" data-am-id="${t.id}" data-am-play='${amJ(amAlbBody({ track: t.id }))}' title="이 곡부터 앨범 끝까지 이어서 재생">
      <button class="tplay" title="여기서부터 재생">${ic("play")}</button>
      <div><div class="tt">${t.no ? `<span class="tno">${t.no}</span>` : ""}${esc(t.title)}<span class="am-star" title="Apple Music 즐겨찾는 곡"${t.favorite ? "" : " hidden"}>★</span></div>${sub ? `<div class="tsub">${sub}</div>` : ""}</div>
      <div class="tfmt">${f !== fmt ? esc(f) : ""}</div>
      <div class="tdur">${t.length ? fmtTime(t.length) : ""}</div>
      <div class="tcount"></div>
      <button class="tmore icon-btn" data-am-tmenu="${t.id}" title="더 보기">${ic("more")}</button>
    </div>`;
  };
  // 디스크 머리: 곡 차례(서버가 트는 차례)를 바꾸지 않게 이어진 디스크끼리만 묶는다
  const runs = [];
  items.forEach(t => { const r = runs[runs.length - 1]; if (r && r.disc === t.disc) r.items.push(t); else runs.push({ disc: t.disc, items: [t] }); });
  const tracksHTML = runs.map(r => `${nDisc > 1 ? `<div class="disc-head">디스크 ${r.disc || "?"}</div>` : ""}
    <div class="tracks">${r.items.map(row).join("")}</div>`).join("");
  // 크레딧: 보관함 곡 정보의 작곡가·아티스트(이름을 누르면 Apple Music 보관함 찾기)
  const groups = { 작곡가: {}, 아티스트: {} };
  items.forEach(t => {
    (t.composer || "").split(/\s*[/;]\s*/).filter(Boolean).forEach(n => { groups.작곡가[n] = (groups.작곡가[n] || 0) + 1; });
    if (t.artist) groups.아티스트[t.artist] = (groups.아티스트[t.artist] || 0) + 1;
  });
  const credits = Object.entries(groups).filter(([, ps]) => Object.keys(ps).length);
  const creditsHTML = `<div class="credits">${credits.map(([role, ps]) => `
      <div class="credit-group"><h4>${role}</h4>${Object.entries(ps).sort((a, b) => b[1] - a[1]).map(([n, k]) =>
        `<div class="credit"><a href="#/applemusic?q=${encodeURIComponent(n)}">${esc(n)}</a><span class="muted">${k}곡</span></div>`).join("")}</div>`).join("")}</div>`;
  const note = d.cd_note;
  const noteHTML = note ? `<div class="note-card"><div class="note-ico">${ic("obsidian")}</div><div>
      <h4>내 CD 노트</h4><p>${esc(note.title)}${note.shelf ? `<br>서가: ${esc(note.shelf)}` : ""}${note.label ? `<br>${esc(note.label)}` : ""}</p>
      <a class="btn small" href="${note.url}">옵시디언에서 열기</a></div></div>` : "";
  const facts = [
    ["길이", `${fmtLong(secs)} · ${items.length}곡${nDisc > 1 ? ` · 디스크 ${nDisc}장` : ""}`],
    fmt && ["형식", `${fmt}${fmts.length > 1 ? " 외" : ""}`, "Apple Music 앱이 보관함에 적어 둔 값입니다(스트리밍으로 받는 형식과 다를 수 있습니다)"],
    heard.length && ["들어 본 형식", `${amMost(heard)[0]}${new Set(heard).size > 1 ? " 외" : ""} · ${items.length}곡 중 ${heard.length}곡`,
      "75 로 10초 넘게 들은 곡에 Apple Music 앱이 실제로 내보낸 형식입니다(Music 기록). 들어 보지 않은 곡은 세지 않습니다"],
    ["출처", "Apple Music 보관함"],
  ].filter(Boolean);
  view.innerHTML = `<div class="page">
    <div id="am-box"></div>
    <div class="album-hero">
      ${coverSrcHTML(`/api/applemusic/art?id=${items[0].id}&size=800`, alb)}
      <div class="hero-meta">
        <div class="date">${[year, "Apple Music"].filter(Boolean).map(esc).join(" · ")}</div>
        <h1 class="hero-title">${esc(alb)}</h1>
        ${who ? `<a class="hero-artist" href="#/applemusic?albums=1&f=${encodeURIComponent(who)}" title="Apple Music 보관함에서 이 아티스트의 앨범">${esc(who)}</a>` : ""}
        <div class="actions">
          <div class="play-group"><button class="pg-main" data-am-play='${amJ(amAlbBody({ track: items[0].id }))}'>${ic("play")}바로 재생</button>
            <button class="pg-caret" data-am-menu="1" title="더 보기">${ic("caret")}</button></div>
          <button class="round-btn" title="셔플 (Apple Music 셔플을 켜고 앨범 전체)" data-am-play='${amJ(amAlbBody({ shuffle: true }))}'>${ic("shuffle")}</button>
          <button class="round-btn" title="대기열 끝에 추가 («75 이어 듣기» 끝에)" data-am-qbtn data-am-queue='${amJ(amAlbBody({ next: false }))}'${amInQueue(now) ? "" : " hidden"}>${ic("plus")}</button>
          ${amAlb.fav == null ? "" : `<button class="round-btn" id="am-alb-fav">${ic("star")}</button>`}
        </div>
      </div>
    </div>
    ${amMost(items.map(t => t.genre)).length ? `<div class="pills-center">${amMost(items.map(t => t.genre)).map(g => `<span class="chip">${esc(g)}</span>`).join("")}</div>` : ""}
    <div class="album-info${note ? "" : " solo"}">${noteHTML}<dl class="facts">${facts.map(([k, v, tip]) => `<dt>${k}</dt><dd${tip ? ` title="${esc(tip)}"` : ""}>${esc(v)}</dd>`).join("")}
      <dt data-am-story hidden>곡 이야기</dt><dd data-am-story hidden><a href="#/story" id="am-story">지금 나오는 곡의 이야기·앨범 정보</a></dd></dl></div>
    ${ecmHTML(d.ecm)}
    ${credits.length ? `<div class="tabs"><button class="tab on" data-pane="tracks">트랙</button><button class="tab" data-pane="credits">크레딧</button></div>` : ""}
    <div id="pane-tracks">${tracksHTML}</div>
    ${credits.length ? `<div id="pane-credits" hidden>${creditsHTML}</div>` : ""}
  </div>`;
  view.querySelectorAll(".tabs .tab").forEach(b => b.onclick = () => {
    view.querySelectorAll(".tabs .tab").forEach(x => x.classList.toggle("on", x === b));
    $("#pane-tracks").hidden = b.dataset.pane !== "tracks";
    $("#pane-credits").hidden = b.dataset.pane !== "credits";
  });
  $("#am-story").onclick = () => { story.pref = "album"; };      // 곡 이야기 화면을 «앨범 정보» 탭으로 연다
  amAlbMarks();
  amMark();
  amBoxLoad();
}
// 앨범 화면의 즐겨찾기 표시(앨범 ★ 단추·곡 줄의 ★)를 amAlb 에 맞춘다
function amAlbMarks() {
  const b = $("#am-alb-fav");
  if (b && amAlb.fav != null) {
    b.classList.toggle("on", amAlb.fav);
    b.title = amAlb.fav ? "Apple Music 즐겨찾는 앨범 — 누르면 뺍니다" : "Apple Music 앨범 즐겨찾기에 넣기";
    b.dataset.amFav = JSON.stringify(amAlbBody({ on: !amAlb.fav }));
  }
  document.querySelectorAll(".trow.am-row").forEach(r => {
    const t = amAlb.items.find(x => x.id === r.dataset.amId), s = r.querySelector(".am-star");
    if (t && s) s.hidden = !t.favorite;
  });
}
function amAlbumMenu() {
  return menuItem("shuffle", "셔플 재생", `data-am-play='${amJ(amAlbBody({ shuffle: true }))}'`) +
    (amInQueue(now) ? menuItem("nextup", "다음에 재생", `data-am-queue='${amJ(amAlbBody({ next: true }))}'`) +
      menuItem("plus", "대기열 끝에 추가", `data-am-queue='${amJ(amAlbBody({ next: false }))}'`) : "") +
    listAddItem({ am_album: amAlbBody() });
}
function amTrackMenu(id) {
  const t = amAlb.items.find(x => x.id === id);
  if (!t) return "";
  return menuItem("play", "여기서부터 재생", `data-am-play='${amJ(amAlbBody({ track: id }))}'`) +
    menuItem("play", "이 곡만 재생", `data-am-play='${amJ({ track: id })}'`) +
    (amInQueue(now) ? menuItem("nextup", "다음에 재생", `data-am-queue='${amJ(amAlbBody({ track: id, next: true }))}'`) +
      menuItem("plus", "대기열 끝에 추가", `data-am-queue='${amJ(amAlbBody({ track: id, next: false }))}'`) : "") + listAddItem({ am_tracks: [id] }) +
    (t.favorite == null ? "" : menuItem("star", t.favorite ? "즐겨찾기에서 빼기" : "즐겨찾기에 넣기", `data-am-fav='${amJ({ track: id, on: !t.favorite, any: true })}'`));
}
async function amQueue(body) {
  closePopover();
  try {
    const n = await api("/api/applemusic/enqueue", body);
    updateNow(n); amMark();
    toast(esc(n.note), !!n.warn, n.warn ? 7000 : 3200);
  } catch (e) { toast(esc(e.message), true, 7000); }
}
async function amFav(body) {
  closePopover();
  try {
    updateNow(await api("/api/applemusic/favorite", body));
    if (body.album) amAlb.fav = body.on;
    if (body.any) { const t = amAlb.items.find(x => x.id === body.track); if (t) t.favorite = body.on; }
    amAlbMarks(); amMark();
    if (body.album || body.any) toast(body.on ? "Apple Music 즐겨찾기에 넣었습니다" : "Apple Music 즐겨찾기에서 뺐습니다");
  } catch (e) { toast(esc(e.message), true, 6000); }
}
// Apple Music 에서 곡을 튼다. 서버가 재생 엔진을 멈춰 장치를 놓고(내장 음원을 틀고 있었으면) Music 앱에 시킨다.
// macOS 기본 출력이 설정 장치가 아니면 서버가 거절하고(409) 안내·«기본 출력을 이 장치로 바꾸기»를 띄운다 — 바꾸면 이어서 다시 튼다.
let amBusy = false;
async function amPlay(body) {
  if (amBusy) return;
  amBusy = true;
  toast(body.album ? "앨범을 그 곡부터 트는 중…" : body.track ? "Apple Music에서 곡을 트는 중…" : body.shuffle ? "셔플로 트는 중…" : "플레이리스트를 트는 중…");
  try {
    const n = await api("/api/applemusic/play", body);
    updateNow(n);
    if (n.note) toast(esc(n.note), true, 9000);
    else toast(n.track ? `재생: ${esc(n.track.title)}` : "Apple Music에 보냈습니다");
    amMark();
  } catch (e) {
    if (!amNeedDefault(e, () => amPlay(body))) toast(esc(e.message), true, 7000);
  } finally { amBusy = false; }
}
async function amSend(path, body) {
  try { updateNow(await api(path, body)); amMark(); } catch (e) { toast(esc(e.message), true, 6000); }
}
// 재생 막대·재생 화면의 대기열 단추가 Apple Music 곡일 때 갈 곳: 플레이리스트면 그 플레이리스트, «75 이어 듣기»·보관함이면
// 그 음반, 모르면 Apple Music 첫 화면. Apple Music 곡이 아니면 null(75 재생 대기열).
function amListHref(n) {
  const a = amOf(n);
  if (!a || !n.track) return null;
  const pl = a.playlist || {};
  if ((pl.from === "playlist" || pl.from === "queue") && /^[0-9A-F]{16}$/.test(pl.id || "")) return `#/applemusic/${pl.id}`;
  if (pl.from === "library" && a.album) return amAlbumHref(a.album, a.album_artist);
  return "#/applemusic";
}

routes.albums = async (q) => {
  const genre = q.get("genre") || "", sort = q.get("sort") || "added", filt = q.get("q") || "";
  const qual = q.get("quality") || "";      // 음질별 보기에서 온 때(2026-12-14): 그 음질의 앨범만
  // 음반 화면의 레이블·장르·연도를 누르고 온 때(0.5.0): 그 조건의 음반만. 장르 칩·정렬·찾기를 바꿔도 이어 간다
  const XF = [["label", "레이블"], ["genre_tag", "장르"], ["year", "연도"], ["decade", "연대"]].filter(([k]) => q.get(k));
  const qa = (qual ? `&quality=${encodeURIComponent(qual)}` : "") + XF.map(([k]) => `&${k}=${encodeURIComponent(q.get(k))}`).join("");
  const xfText = XF.map(([k, n]) => `${n} ${q.get(k)}`).join(" · ");
  const here = routeMark();
  const link = (g, s = sort) => `#/albums?genre=${encodeURIComponent(g)}&sort=${s}${qa}`;
  await listRoute([`/api/albums?sort=${sort}&genre=${encodeURIComponent(genre)}&q=${encodeURIComponent(filt)}${qa}`, "/api/genres"], (list, genres) => {
  const mixed = list.filter(a => a.mixed).length;
  view.innerHTML = `<div class="page">
    <h1 class="page-title">앨범</h1><div class="page-sub">${list.length}장${genre ? ` · ${esc(genre)}` : ""}${xfText
      ? ` · ${esc(xfText)} · <a href="#/albums?genre=${encodeURIComponent(genre)}&sort=${sort}${qual ? `&quality=${encodeURIComponent(qual)}` : ""}">거르기 끄기</a>` : ""}${qual
      ? ` · 음질 ${esc(qual)}${mixed ? ` (섞임 ${mixed}장)` : ""} · <a href="#/quality">음질별 보기</a> · <a href="#/albums?genre=${encodeURIComponent(genre)}&sort=${sort}">음질 거르기 끄기</a>` : ""}</div>
    <div class="toolbar">
      <div class="chips"><a class="chip ${genre ? "" : "on"}" href="${link("")}">전체</a>
        ${genres.map(g => `<a class="chip ${g.name === genre ? "on" : ""}" href="${link(g.name)}">${esc(g.name)}</a>`).join("")}</div>
      <div class="grow"></div>
      <select class="sort" id="sort">
        ${[["added", "추가한 날짜"], ["title", "제목"], ["artist", "아티스트"], ["year", "발매 연도"]].map(([k, v]) => `<option value="${k}" ${k === sort ? "selected" : ""}>${v}</option>`).join("")}
      </select>
      <label class="filter">${ic("search")}<input id="filter" placeholder="앨범·아티스트 찾기" value="${esc(filt)}"></label>
    </div>
    <div class="grid">${list.map(a => albumCard(a, a.mixed ? "섞임" : "")).join("") || `<div class="empty-state">앨범이 없습니다.</div>`}</div>
  </div>`;
  $("#sort").onchange = e => go(`#/albums?genre=${encodeURIComponent(genre)}&sort=${e.target.value}&q=${encodeURIComponent(filt)}${qa}`, true);
  const f = $("#filter");
  f.onkeydown = e => { if (e.key === "Enter") go(`#/albums?genre=${encodeURIComponent(genre)}&sort=${sort}&q=${encodeURIComponent(f.value)}${qa}`, true); };
  }, here);
};

// 음질별 라이브러리(2026-12-14). 앨범마다 가장 많은 곡의 음질로 묶는다. 음질을 누르면 앨범 화면이 그 음질만 보여 준다.
// 같은 앨범이 여러 음질로 있으면 좋은 음질부터 나란히 보여 준다(지우는 단추는 없다).
routes.quality = async () => {
  const here = routeMark();
  const d = await api("/api/quality");
  if (!here()) return;
  const total = d.groups.reduce((n, g) => n + g.albums, 0);
  const rows = d.groups.map(g => `<div class="lrow" data-href="#/albums?quality=${encodeURIComponent(g.label)}">
      <div class="thumb">${coverHTML(g.covers[0], g.label, 120)}</div>
      <div><div class="l1">${esc(g.label)} — ${g.albums.toLocaleString()}장</div>
        <div class="l2">${g.mixed ? `곡 음질이 섞인 앨범 ${g.mixed.toLocaleString()}장 포함` : "모든 곡이 같은 음질"}</div></div>
      <div class="r">${total ? Math.round(g.albums / total * 100) : 0}%</div></div>`).join("");
  const dups = d.duplicates.map(x => `<div class="disc-head">${esc(x.artist)} — ${esc(x.title)} · ${x.items.length}벌</div>
      <div class="row-scroll">${x.items.map(a => albumCard(a, a.quality + (a.mixed ? " · 섞임" : ""))).join("")}</div>`).join("");
  view.innerHTML = `<div class="page"><h1 class="page-title">음질</h1>
    <div class="page-sub">앨범 ${total.toLocaleString()}장 · 앨범마다 가장 많은 곡의 음질로 묶었습니다. 곡 음질이 섞인 앨범은 «섞임»으로 표시합니다.</div>
    ${rows ? `<div class="list">${rows}</div>` : `<div class="empty-state">아직 읽은 앨범이 없습니다.</div>`}
    <div class="section-title" style="margin-bottom:4px">같은 앨범, 다른 음질</div>
    <div class="page-sub">아티스트와 제목이 같은 앨범을 좋은 음질부터 나란히 보여 줍니다. 지우지는 않습니다.</div>
    ${dups || `<div class="muted">없습니다.</div>`}</div>`;
};

routes.album = async (q, id) => {
  const here = routeMark();
  const a = await api(`/api/album/${id}`);
  if (!here()) return;
  const discs = [...new Set(a.tracks.map(t => t.disc))];
  const curId = now && now.current_track_id;
  const trackRow = t => {
    const comp = t.composers.map(c => `<a href="#/person/${c.id}">${esc(c.name)}</a>`).join(", ");
    // 곡별 아티스트가 앨범 아티스트와 다르면 그 줄을 사람마다 링크로(0.5.0, artist_parts). 그 밖의 연주 역할(독주·지휘·악단)은 예전처럼 3명까지
    const inArtist = new Set((t.artist_parts || []).map(x => x.text));
    const extra = t.performers.filter(p => p.name !== a.artist && !inArtist.has(p.name) && (!t.artist_parts || p.role !== "artist"))
      .slice(0, 3).map(c => `<a href="#/person/${c.id}">${esc(c.name)}</a>`).join(", ");
    const perf = [t.artist_parts ? nameLinks(t.artist, t.artist_parts) : "", extra].filter(Boolean).join(", ");
    const sub = [comp && `작곡가 ${comp}`, perf].filter(Boolean).join(" · ");
    // 줄 어디를 눌러도 그 곡부터 재생(0.5.9). 줄 안의 링크(작곡가·연주자)·▶·••• 는 따로 동작한다(전역 클릭의 data-row-play)
    // 이 판에서 못 트는 곡(형식·파일 없음·디스크 없음): 흐리게 두고 누르면 까닭을 알린다(앨범 재생은 건너뛴다)
    return `<div class="trow ${t.id === curId ? "current" : ""}${t.why ? " off" : ""}" data-track="${t.id}" data-row-play="${t.id}"${offAttr(t)}>
      <button class="tplay" data-play-from="${t.id}" title="여기서부터 재생">${ic("play")}</button>
      <div><div class="tt">${esc(t.title)}</div>${t.why ? `<div class="tsub off-why">${esc(t.why)}</div>` : ""}${sub ? `<div class="tsub">${sub}</div>` : ""}${t.loudness
        ? `<div class="tsub tloud"${peakOver(t.loudness) ? ` title="DAC 필터에서 넘칠 수 있음"` : ""}>${esc(loudLine(t.loudness, false))}</div>` : ""}</div>
      <div class="tfmt">${t.format !== a.format ? esc(t.format) : ""}</div>
      <div class="tdur">${fmtTime(t.duration)}</div>
      <div class="tcount" title="들은 횟수">${ic("play")}${t.play_count}</div>
      <button class="tmore icon-btn" data-track-menu="${t.id}">${ic("more")}</button>
    </div>`;
  };
  const tracksHTML = discs.map(d => `${discs.length > 1 ? `<div class="disc-head">디스크 ${d}</div>` : ""}
    <div class="tracks">${a.tracks.filter(t => t.disc === d).map(trackRow).join("")}</div>`).join("");
  // 참여자(0.5.0): 태그 + Discogs·MusicBrainz, 역할별. 악기·세부는 작은 글씨, 태그가 아닌 줄에는 출처. 앨범 아티스트는 머리에 있어 뺀다.
  // 옛 서버(participants 없음)면 예전처럼 태그의 크레딧만
  const groups = {};
  (a.participants || a.credits).filter(c => c.role !== "albumartist").forEach(c => (groups[c.role_ko] = groups[c.role_ko] || []).push(c));
  const crCount = c => c.album_level && !c.tracks ? "음반 전체" : c.tracks === a.track_count && a.track_count > 1 ? "모든 곡" : `${c.tracks}곡`;
  const creditsHTML = Object.keys(groups).length ? `<div class="credits">${Object.entries(groups).map(([role, ps]) => `
      <div class="credit-group"><h4>${esc(role)}</h4>${ps.map(c => `<div class="credit"><span><a href="${personHref(c)}">${esc(c.name)}</a>${(c.details || []).length ? ` <span class="muted sp-small">${esc(c.details.join(", "))}</span>` : ""}${c.source ? ` ${srcTag(c.source === "mb" ? "MusicBrainz" : "Discogs")}` : ""}</span><span class="muted">${esc(crCount(c))}</span></div>`).join("")}</div>`).join("")}</div>
      ${(a.participants || []).some(c => c.source) ? `<p class="muted sp-small" style="margin-top:14px">이름 옆 작은 글자가 출처입니다(없으면 파일 태그). Discogs 의 음반 크레딧은 곡마다 다를 수 있습니다.</p>` : ""}`
    : a.participants ? `<div class="empty-state">태그·Discogs·MusicBrainz 어디에도 참여 정보가 없습니다.<br><span class="muted sp-small">설정 › 라이브러리의 «보관함 참여자 채우기»로 받아 올 수 있습니다.</span></div>`
    : `<div class="empty-state">태그에 크레딧 정보가 없습니다.</div>`;
  const note = a.cd_note;
  const noteHTML = note ? `<div class="note-card"><div class="note-ico">${ic("obsidian")}</div><div>
      <h4>내 CD 노트</h4><p>${esc(note.title)}${note.shelf ? `<br>서가: ${esc(note.shelf)}` : ""}${note.label ? `<br>${esc(note.label)}` : ""}</p>
      <a class="btn small" href="${note.url}">옵시디언에서 열기</a></div></div>`
    : `<div class="note-card empty"><div class="note-ico">${ic("obsidian")}</div><div><h4>내 CD 노트 없음</h4>
      <p>${system && !system.cd_notes_dir ? "옵시디언 CD 노트 연결이 꺼져 있습니다(설정 › 옵시디언)."
        : `볼트 <code>${esc((system && system.cd_notes_dir) || "CD 노트 폴더")}/</code>에 이 음반 노트가 없습니다.`}</p></div></div>`;
  const facts = [
    ["길이", `${fmtLong(a.duration)} · ${a.track_count}곡${a.disc_count > 1 ? ` · ${a.disc_count}CD` : ""}`],
    ["형식", a.format], a.label && ["레이블", a.label], a.catalog && ["번호", a.catalog], a.dr && ["다이내믹", a.dr],
    a.loudness && ["음량", loudLine(a.loudness)],      // 모든 곡을 쟀을 때만(0.5.15)
    ["들은 횟수", a.plays ? `${a.plays}번 · 마지막 ${fmtDate(a.last_played)}` : "아직 없음"],
    ["폴더", a.folder],
  ].filter(Boolean);
  view.innerHTML = `<div class="page">
    <div class="album-hero">
      ${coverHTML(a.id, a.title, 800)}
      <div class="hero-meta">
        <div class="date">${a.participants ? [a.year && `<a href="#/albums?year=${encodeURIComponent(a.year.slice(0, 4))}" title="${esc(a.year.slice(0, 4))}년 음반">${esc(a.year)}</a>`,
          a.label && `<a href="#/albums?label=${encodeURIComponent(a.label.split(";")[0].trim())}" title="이 레이블의 음반">${esc(a.label)}</a>`].filter(Boolean).join(" · ")
          : `${esc(a.year || "")}${a.label ? ` · ${esc(a.label)}` : ""}`}</div>
        <h1 class="hero-title">${esc(a.title)}</h1>
        ${(a.artist_parts || []).length > 1 ? `<div class="hero-artist">${nameLinks(a.artist, a.artist_parts)}</div>`
          : a.artist_id || (a.artist_parts || []).length ? `<a class="hero-artist" href="${a.artist_id ? `#/person/${a.artist_id}` : personHref(a.artist_parts[0])}">${esc(a.artist)}</a>` : `<div class="hero-artist">${esc(a.artist)}</div>`}
        <div class="actions">
          <div class="play-group"><button class="pg-main" data-play-album="${a.id}">${ic("play")}바로 재생</button>
            <button class="pg-caret" data-album-menu="${a.id}">${ic("caret")}</button></div>
          <button class="round-btn" title="셔플" data-shuffle-album="${a.id}">${ic("shuffle")}</button>
          <button class="round-btn" title="대기열에 추가" data-queue-album="${a.id}">${ic("plus")}</button>
        </div>
      </div>
    </div>
    ${a.genres.length ? `<div class="pills-center">${a.genres.map(g => a.participants ? `<a class="chip" href="#/albums?genre_tag=${encodeURIComponent(g)}" title="이 장르의 음반">${esc(g)}</a>` : `<span class="chip">${esc(g)}</span>`).join("")}</div>` : ""}
    <div class="album-info">${noteHTML}<dl class="facts">${facts.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl></div>
    ${ecmHTML(a.ecm)}
    <div class="tabs"><button class="tab on" data-pane="tracks">트랙</button><button class="tab" data-pane="credits">${a.participants ? "참여자" : "크레딧"}</button></div>
    <div id="pane-tracks">${tracksHTML}</div>
    <div id="pane-credits" hidden>${creditsHTML}</div>
    ${sectionRow(`${a.artist}의 다른 앨범`, a.more_by_artist, x => albumCard(x))}
  </div>`;
  view.querySelectorAll(".tabs .tab").forEach(b => b.onclick = () => {
    view.querySelectorAll(".tabs .tab").forEach(x => x.classList.toggle("on", x === b));
    $("#pane-tracks").hidden = b.dataset.pane !== "tracks";
    $("#pane-credits").hidden = b.dataset.pane !== "credits";
  });
  view.dataset.albumTracks = JSON.stringify(a.tracks.map(t => t.id));
};

routes.artists = async (q) => {
  const filt = q.get("q") || "";
  const here = routeMark();
  await listRoute([`/api/artists?q=${encodeURIComponent(filt)}`], list => {
  view.innerHTML = `<div class="page"><h1 class="page-title">아티스트</h1><div class="page-sub">${list.length}명</div>
    <div class="toolbar"><div class="grow"></div><label class="filter">${ic("search")}<input id="filter" placeholder="아티스트 찾기" value="${esc(filt)}"></label></div>
    <div class="grid">${list.map(personCard).join("")}</div></div>`;
  const f = $("#filter");
  f.onkeydown = e => { if (e.key === "Enter") go(`#/artists?q=${encodeURIComponent(f.value)}`, true); };
  }, here);
};

// 사람 화면(0.5.0): 사진·이름(같은 사람의 다른 표기)·역할 요약·약력(받아 둔 것, 접기)·
// 섹션(리더 음반·참여 음반·작곡·지휘·앙상블·제작 — 역할·악기, 태그가 아니면 출처)·함께한 사람·작품(작곡가: 작품을 누르면 연주들).
// ••• 에 «같은 사람으로 묶기…»·«묶음 풀기…». 보관함 태그에 없는 사람(Discogs·MusicBrainz 참여만, #/who)도 같은 화면이다.
const srcName = x => x === "mb" ? "MusicBrainz" : x === "discogs" ? "Discogs" : x;
const roleKicker = a => [(a.credits || []).map(c => c.role_ko + ((c.details || []).length ? ` ${c.details.slice(0, 2).join(", ")}` : "")).join(" · "),
  (a.sources || []).map(srcName).join("·")].filter(Boolean).join(" · ");
// 옛 서버(0.4.0)의 답(albums·appears_on·roles·compositions)을 새 꼴로 옮긴다. 서버를 다시 켜기 전에도 화면이 깨지지 않게
function personCompat(p) {
  if (p.sections) return p;
  const sections = [];
  if ((p.albums || []).length) sections.push({ id: "leader", title: "앨범", albums: p.albums });
  if ((p.appears_on || []).length) sections.push({ id: "appears", title: "참여한 앨범",
    albums: p.appears_on.map(a => ({ ...a, credits: (a.roles || []).map(r => ({ role_ko: r, details: [] })) })) });
  const works = (p.compositions || []).map(t => ({ title: t.title, tracks: 1, grouped: false,
    performances: [{ album_id: t.album_id, album: t.album, artist: t.artist, year: "", parts: [t], track_ids: [t.id], duration: t.duration }] }));
  return { ...p, sections, works, role_summary: (p.roles || []).map(r => ({ ...r, details: [], tracks: r.count })), old: true };
}
function personRoleLine(p) {
  return (p.role_summary || []).filter(r => r.role !== "albumartist")
    .map(r => `${r.role_ko}${(r.details || []).length ? `(${r.details.slice(0, 2).join(", ")})` : ""} ${r.albums != null ? `${r.albums}장` : `${r.tracks}곡`}`).join(" · ");
}
const personNotesHTML = notes => notes && notes.length ? `<div class="section-title">내 노트 · 책에서</div><div class="box">${notesHTML(notes, true)}</div>` : "";
function personBioHTML(b) {
  if (!b || !b.text) return "";
  const lines = b.text.split(/\n+/).map(x => x.trim()).filter(Boolean);
  const at = Math.max(0, lines.findIndex(x => !/^={2,}/.test(x))), rest = lines.slice(at + 1).join("\n");
  return `<div class="section-title">약력</div><div class="box">
    <div class="story-text wiki-text"><p>${esc(lines[at] || "")}</p></div>
    ${rest ? `<details class="wo-more"><summary>전체 보기</summary><div class="story-text wiki-text">${wikiHTML(rest)}</div></details>` : ""}
    <div class="muted sp-foot">${WIKI_NOTE(b.lang || "ko")}${b.translated ? " · 한국어로 옮김" : ""}${b.url ? ` · 글 «<a href="${esc(b.url)}" target="_blank" rel="noopener">${esc(b.title || "원문")}</a>»` : ""}</div></div>`;
}
function personWorksHTML(p) {
  return `<div class="list">${p.works.map((w, i) => {
    const f = w.performances[0];
    return `<div class="lrow" data-work="${i}" title="누르면 연주들을 펼칩니다">
      <div class="thumb">${coverHTML(f.album_id, f.album, 120)}</div>
      <div><div class="l1">${esc(w.title)}</div><div class="l2">연주 ${w.performances.length}${w.grouped ? ` · 악장·곡 ${w.tracks}` : ""}</div></div>
      <div class="r">${ic("caret")}</div></div>
    <div class="list" data-work-list="${i}" style="padding-left:16px" hidden>${w.performances.map(pf => `<div class="lrow" data-href="#/album/${pf.album_id}">
      <div class="thumb">${coverHTML(pf.album_id, pf.album, 120)}</div>
      <div><div class="l1">${esc(pf.album)}</div><div class="l2">${nameLinks(pf.artist)}${pf.year ? ` · ${esc(pf.year)}` : ""}${pf.parts.length > 1 ? ` · ${pf.parts.length}곡` : ""}</div></div>
      <div class="r"><button class="icon-btn" data-play-tracks="${pf.track_ids.join(",")}" title="이 연주 재생">${ic("play")}</button>${fmtTime(pf.duration)}</div></div>`).join("")}</div>`;
  }).join("")}</div>`;
}
function personPage(p, tab, tabBase, playId) {
  p = personCompat(p);
  personNow.id = playId; personNow.ids = p.play_ids || [];
  const secs = p.sections || [], seen = new Set(), all = [];
  secs.forEach(sec => sec.albums.forEach(a => { if (!seen.has(a.id)) { seen.add(a.id); all.push(a); } }));
  const covers = all.slice(0, 12);
  const hero = p.has_photo && p.id
    ? `<div class="person-hero" style="background-image:url('/api/art/person/${p.id}?size=1600')">`
    : `<div class="person-hero mosaic"><div class="mosaic-tiles">${covers.concat(covers).slice(0, 12).map(a => `<img src="${artUrl(a.id, 200)}" alt="" onerror="this.remove()">`).join("")}</div>`;
  const roles = personRoleLine(p);
  const works = p.works || [];
  if (tab === "works" && !works.length) tab = "overview";
  let body = "";
  if (tab === "overview") {
    body = `${personNotesHTML(p.notes)}${personBioHTML(p.bio)}
      ${secs.map(sec => sectionRow(sec.title, sec.albums, a => albumCard(a, sec.id === "leader" ? a.year || "" : roleKicker(a)),
        sec.albums.length > 5 ? `${tabBase}discography` : "")).join("")}
      ${sectionRow("함께한 사람", p.collaborators, c => personCard(c, `함께 ${c.albums}장`))}
      ${!secs.length ? `<div class="empty-state">앨범이 없습니다.</div>` : ""}`;
  } else if (tab === "discography") {
    body = `<div class="grid" style="margin-top:10px">${all.map(a => albumCard(a, a.year || "")).join("")}</div>`;
  } else {
    body = personWorksHTML(p);
  }
  const tabs = [["overview", "둘러보기"], ["discography", "디스코그래피"]].concat(works.length ? [["works", `작품 ${works.length}`]] : []);
  const canPlay = (p.play_ids || []).length > 0 || (p.old && p.id);
  view.innerHTML = `<div class="page">${hero}<div class="inner">
      <h1 class="person-name">${esc(p.name)}</h1>
      ${(p.names || []).length ? `<div class="person-roles">${esc(p.names.join(" · "))}</div>` : ""}
      ${roles || p.plays ? `<div class="person-roles">${esc(roles)}${p.plays ? `${roles ? " · " : ""}들은 횟수 ${p.plays}번` : ""}</div>` : ""}
      <div class="actions">${canPlay ? `<div class="play-group"><button class="pg-main" data-play-person="${playId}">${ic("play")}바로 재생</button>
        <button class="pg-caret" data-person-menu="${playId}">${ic("caret")}</button></div>
        <button class="round-btn" title="셔플" data-shuffle-person="${playId}">${ic("shuffle")}</button>` : ""}
        ${p.key ? `<button class="round-btn" id="p-more" title="같은 사람 묶기·풀기">${ic("more")}</button>` : ""}</div>
    </div></div>
    <div class="tabs" style="margin-top:28px">${tabs.map(([k, v]) => `<a class="tab ${k === tab ? "on" : ""}" href="${tabBase}${k}">${v}</a>`).join("")}</div>
    ${body}</div>`;
  // 전역 클릭(아무 data- 도 없는 곳을 누르면 메뉴를 닫는다)까지 올라가지 않게 여기서 멈춘다
  const more = $("#p-more"); if (more) more.onclick = e => { e.stopPropagation(); personMoreMenu(e.currentTarget, p); };
  view.querySelectorAll("[data-work]").forEach(r => r.onclick = ev => {
    if (ev.target.closest("a,button")) return;
    const box = view.querySelector(`[data-work-list="${r.dataset.work}"]`);
    if (box) box.hidden = !box.hidden;
  });
}
routes.person = async (q, id) => {
  const here = routeMark();
  const p = await api(`/api/person/${id}`);
  if (!here()) return;
  personPage(p, q.get("tab") || "overview", `#/person/${p.id}?tab=`, String(p.id));
};
// 이름으로 여는 사람 화면(0.5.0): 곡 이야기·참여자의 이름 링크가 온다. 보관함 태그의 사람이면 그 사람 화면으로 바꿔 연다
// (기록 칸을 바꿔 쓰므로 «뒤로»는 온 곳으로 간다). Discogs·MusicBrainz 참여만 있는 사람은 같은 모양의 화면, 보관함에 없으면 이름과
// 받아 둔 약력만. 옛 서버(이 API 가 없다)면 보관함 찾기로 넘긴다.
routes.who = async (q) => {
  const name = q.get("name") || "", tab = q.get("tab") || "";
  const here = routeMark();
  let d;
  try { d = await api(`/api/person/by-name?name=${encodeURIComponent(name)}`); }
  catch (e) {        // 옛 서버: «by-name» 이 /api/person/{번호} 에 걸려 422(또는 404)
    if (!here()) return;
    if ([404, 405, 422].includes(e.status)) { go(`#/search?q=${encodeURIComponent(name)}`, true); return; }
    throw e;
  }
  if (!here()) return;
  if (d.pid) { go(`#/person/${d.pid}${tab ? `?tab=${tab}` : ""}`, true); return; }
  if (d.found && d.person) { personPage({ ...d.person, id: null, name: d.name }, tab || "overview", `#/who?name=${encodeURIComponent(name)}&tab=`, "who"); return; }
  view.innerHTML = `<div class="page"><h1 class="page-title">${esc(d.name)}</h1>
    <div class="page-sub">보관함에 이 사람의 음반·참여 정보가 없습니다.</div>
    ${personNotesHTML(d.notes)}${personBioHTML(d.bio)}
    <div class="actions" style="margin-top:18px"><a class="btn" href="#/search?q=${encodeURIComponent(d.name)}">${ic("search")}보관함에서 찾기</a></div></div>`;
};
// ••• : 같은 사람으로 묶기(이름을 찾아 고름)·묶음 풀기(묶인 표기를 하나씩 뗀다). 사람이 손으로 정한 것은 다시 훑어도 자동 묶기가 덮지 않는다
function personMoreMenu(anchor, p) {
  popover(anchor, menuItem("plus", "같은 사람으로 묶기…", `data-pmenu="merge"`) +
    ((p.members || []).length ? menuItem("refresh", "묶음 풀기…", `data-pmenu="unmerge"`) : ""));
  // 메뉴 안을 바꿔 그리면 누른 칸이 문서에서 빠져, 전역 클릭이 «메뉴 밖»으로 보고 닫는다: 여기서 멈춘다
  $("#popover").querySelectorAll("[data-pmenu]").forEach(el => el.onclick = ev => {
    ev.stopPropagation();
    if (el.dataset.pmenu === "merge") personMergeMenu(anchor, p); else personUnmergeMenu(anchor, p);
  });
}
function personMergeMenu(anchor, p) {
  popover(anchor, `<div class="muted sp-small" style="margin:4px 6px 8px">«${esc(p.name)}»와 같은 사람을 찾아 고르세요.<br>고른 사람의 표기가 이 이름으로 묶입니다.</div>
    <label class="filter">${ic("search")}<input id="pm-q" placeholder="이름 찾기" autocomplete="off"></label><div id="pm-list"></div>`);
  const inp = $("#pm-q"), list = $("#pm-list");
  let timer = 0, seq = 0;
  inp.focus();
  inp.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const v = inp.value.trim(), my = ++seq;
      if (!v) { list.innerHTML = ""; return; }
      const d = await api(`/api/search?q=${encodeURIComponent(v)}`).catch(() => ({ people: [] }));
      if (my !== seq || !list.isConnected) return;
      const hits = d.people.filter(x => x.key && x.key !== p.key).slice(0, 8);
      list.innerHTML = hits.length ? hits.map(x => menuItem("artist", `${x.name}${(x.names || []).length ? ` (${x.names.join(", ")})` : ""}`,
        `data-pm-key="${esc(x.key)}" data-pm-name="${esc(x.name)}"`)).join("") : `<div class="muted sp-small" style="margin:6px">찾은 사람이 없습니다.</div>`;
      applyIcons(list);
      list.querySelectorAll("[data-pm-key]").forEach(el => el.onclick = ev => { ev.stopPropagation(); personMerge(p, el.dataset.pmKey, el.dataset.pmName); });
    }, 250);
  };
}
async function personMerge(p, other, otherName) {
  if (!confirm(`«${otherName}»를 «${p.name}»와 같은 사람으로 묶을까요?\n대표 이름은 «${p.name}»입니다. 다시 읽어도 그대로 남고, ••• › 묶음 풀기로 되돌릴 수 있습니다.`)) return;
  closePopover();
  const r = await send("POST", "/api/people/merge", { key: p.key, other, other_name: otherName }).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (!r.ok) { toast(esc(r.data.detail || `묶지 못했습니다(오류 ${r.status})`), true, 6000); return; }
  toast(`«${esc(otherName)}»를 «${esc(r.data.name)}»로 묶었습니다`);
  render();
}
function personUnmergeMenu(anchor, p) {
  popover(anchor, `<div class="muted sp-small" style="margin:4px 6px 8px">떼어 낼 표기를 고르세요.<br>뗀 표기는 다시 저절로 묶이지 않습니다.</div>` +
    p.members.map(m => menuItem("artist", `${m.name}${m.manual ? " · 손으로 묶음" : ""}`, `data-pu-key="${esc(m.key)}" data-pu-name="${esc(m.name)}"`)).join(""));
  $("#popover").querySelectorAll("[data-pu-key]").forEach(el => el.onclick = async ev => {
    ev.stopPropagation();
    if (!confirm(`«${el.dataset.puName}»를 «${p.name}»에서 뗄까요?`)) return;
    closePopover();
    const r = await send("POST", "/api/people/unmerge", { key: el.dataset.puKey }).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
    if (!r.ok) { toast(esc(r.data.detail || `풀지 못했습니다(오류 ${r.status})`), true, 6000); return; }
    toast(`«${esc(el.dataset.puName)}»를 떼었습니다`);
    render();
  });
}

routes.composers = async () => {
  const here = routeMark();
  const list = await api("/api/composers");
  if (!here()) return;
  view.innerHTML = `<div class="page"><h1 class="page-title">작곡가</h1><div class="page-sub">${list.length}명</div>
    <div class="list">${list.map(c => `<div class="lrow" data-href="#/person/${c.id}?tab=works">
      <div class="thumb round">${coverHTML(c.cover_album, c.name, 120)}</div>
      <div><div class="l1">${esc(c.name)}</div><div class="l2">${c.tracks}곡 · 앨범 ${c.albums}장${(c.names || []).length ? ` · ${esc(c.names.join(" · "))}` : ""}</div></div><div class="r">${ic("fwd")}</div></div>`).join("")}</div></div>`;
};

routes.tracks = async (q) => {
  const filt = q.get("q") || "";
  const here = routeMark();
  // «더 보기»로 불러온 곡 수는 기록 칸(history.state.n)에 둔다: 뒤로 오면 그만큼 한 번에 받아 그린다(0.5.9)
  const want = Math.max(200, +(nav.pop && history.state && history.state.n) || 0);
  const url = n => `/api/tracks?q=${encodeURIComponent(filt)}&limit=${n}`;
  await listRoute([url(want)], first => {
  let shown = first.items.length;
  const rowHTML = t => `<div class="lrow${t.why ? " off" : ""}" data-play-track="${t.id}"${offAttr(t)}>
      <div class="thumb">${coverHTML(t.album_id, t.album, 120)}</div>
      <div><div class="l1">${esc(t.title)}</div><div class="l2">${t.why ? `<span class="off-why">${esc(t.why)}</span> · ` : ""}${esc(t.artist || t.album_artist)} · <a href="#/album/${t.album_id}">${esc(t.album)}</a></div></div>
      <div class="r radd">${fmtTime(t.duration)}${t.why ? "" : listAddBtn({ track_ids: [t.id] })}</div></div>`;
  view.innerHTML = `<div class="page"><h1 class="page-title">트랙</h1><div class="page-sub">${first.total}곡 · 누르면 그 곡만 재생합니다</div>
    <div class="toolbar"><button class="btn primary" type="button" id="tshuffle" title="보관함에서(찾기 칸에 글자가 있으면 그 찾기 결과에서) 무작위로 골라 대기열을 새로 채웁니다">${ic("shuffle")} 셔플 재생</button>
      <div class="grow"></div><label class="filter">${ic("search")}<input id="filter" placeholder="곡·아티스트·앨범 찾기" value="${esc(filt)}"></label></div>
    <div class="list" id="tlist">${first.items.map(rowHTML).join("")}</div>
    <div style="text-align:center;margin-top:20px">${first.total > shown ? `<button class="btn" id="more">더 보기</button>` : ""}</div></div>`;
  const f = $("#filter");
  f.onkeydown = e => { if (e.key === "Enter") go(`#/tracks?q=${encodeURIComponent(f.value)}`, true); };
  // 셔플 재생(0.5.7): 고르기는 서버가 한다(화면에는 200곡씩만 있다). 찾기 칸에 글자가 있으면 그 찾기 결과 안에서만 섞는다.
  $("#tshuffle").onclick = () => {
    const v = f.value.trim();
    play(v ? { library: true, q: v } : { library: true }, v ? `«${esc(v)}» 찾기 결과에서 섞는 중…` : "보관함 전체에서 섞는 중…");
  };
  const more = $("#more");
  if (more) more.onclick = async () => {
    const d = await api(`/api/tracks?q=${encodeURIComponent(filt)}&offset=${shown}&limit=200`);
    if (!here()) return;
    $("#tlist").insertAdjacentHTML("beforeend", d.items.map(rowHTML).join(""));
    first = { total: d.total, items: first.items.concat(d.items) };
    shown = first.items.length;
    if (shown >= d.total) more.remove();
    // 불러온 만큼을 기록 칸과 목록 캐시에 적어 둔다(뒤로 오면 이만큼 그린다)
    if (history.state && history.state.h === location.hash) history.replaceState({ ...history.state, n: shown }, "");
    cacheKeep(url(shown), [first]);
  };
  }, here);
};

routes.genres = async () => {
  const here = routeMark();
  const list = await api("/api/genres");
  if (!here()) return;
  view.innerHTML = `<div class="page"><h1 class="page-title">장르</h1><div class="page-sub">음원 폴더의 장르 분류</div>
    <div class="genre-tiles">${list.map(g => `<div class="genre-tile" data-href="#/albums?genre=${encodeURIComponent(g.name)}">
      <div class="tiles">${g.covers.map(id => `<img src="${artUrl(id, 300)}" alt="" onerror="this.remove()">`).join("")}</div>
      <div class="gname">${esc(g.name)}</div><div class="gcount">앨범 ${g.albums}장</div></div>`).join("")}</div></div>`;
};

routes.search = async (q) => {
  const term = q.get("q") || "";
  $("#search-input").value = term;
  if (!term) { view.innerHTML = `<div class="page"><div class="empty-state">검색어를 입력하세요.</div></div>`; return; }
  const here = routeMark();
  const d = await api(`/api/search?q=${encodeURIComponent(term)}`);
  if (!here()) return;
  view.innerHTML = `<div class="page"><h1 class="page-title">«${esc(term)}» 검색 결과</h1>
    <div class="page-sub">앨범 ${d.albums.length} · 사람 ${d.people.length} · 곡 ${d.tracks.length}</div>
    ${sectionRow("사람", d.people, personCard)}
    ${d.albums.length ? `<div class="section-title">앨범</div><div class="grid">${d.albums.map(a => albumCard(a)).join("")}</div>` : ""}
    ${d.tracks.length ? `<div class="section-title">곡</div><div class="list">${d.tracks.map(t => `<div class="lrow${t.why ? " off" : ""}" data-play-track="${t.id}"${offAttr(t)}>
      <div class="thumb">${coverHTML(t.album_id, t.album, 120)}</div>
      <div><div class="l1">${esc(t.title)}</div><div class="l2">${t.why ? `<span class="off-why">${esc(t.why)}</span> · ` : ""}${esc(t.artist || t.album_artist)} · ${esc(t.album)}</div></div>
      <div class="r radd">${fmtTime(t.duration)}${t.why ? "" : listAddBtn({ track_ids: [t.id] })}</div></div>`).join("")}</div>` : ""}
    ${!d.albums.length && !d.people.length && !d.tracks.length ? `<div class="empty-state">찾은 것이 없습니다.</div>` : ""}</div>`;
};

function coverSrcHTML(src, title) {
  return `<div class="cover"><div class="noart">${initials(title)}</div>` +
    (src ? `<img loading="lazy" src="${src}" alt="" onerror="this.remove()">` : "") + `</div>`;
}
// 대기열 화면: 지금 곡을 크게, 그 아래 «다가오는 곡», 지난 곡은 접어 둔다.
const qSum = rows => rows.reduce((a, t) => a + (t.duration || t.length || 0), 0);
const qSpan = secs => secs >= 3600 ? `${Math.floor(secs / 3600)}시간 ${Math.round(secs % 3600 / 60)}분` : `${Math.max(1, Math.round(secs / 60))}분`;
function qNow(cover, title, sub, fmt, state, href) {
  return `<div class="q-now">
    <a class="q-cover" href="${href}">${cover}</a>
    <div class="q-now-info">
      <div class="q-kicker">${esc(state)}</div>
      <a class="q-title" href="${href}">${esc(title || "")}</a>
      <div class="q-sub">${esc(sub)}</div>
      ${fmt ? `<div class="q-fmt">${esc(fmt)}</div>` : ""}
    </div></div>`;
}
// 대기열을 제자리에서 다시 그리기(2026-12-14): 스크롤하는 중에 곡이 바뀌면 화면을 통째로 새로 그려 위치가 튀었다.
// 그릴 글이 앞과 똑같으면 손대지 않는다(routes.queue). 바뀌었으면 화면 맨 위에 보이던 줄이 다시 그린 뒤에도
// 같은 자리에 오게 한다. 그 줄이 지금 곡이 되었거나 빠졌으면 스크롤 값을 그대로 두고, 맨 위를 보던 중이면 맨 위에 둔다.
// seq 는 부른 차례, drawn 은 마지막으로 그린 차례: 늦게 온 옛 답이 더 새 답으로 그린 화면을 덮지 않게 한다.
const qView = { seq: 0, drawn: 0, html: "" };
function qRedraw(html) {
  const top = view.scrollTop, box = view.getBoundingClientRect();
  let key = "", off = 0;
  if (top > 0 && view.querySelector(".q-page")) {
    for (const r of view.querySelectorAll(".lrow[data-jump]")) {
      const b = r.getBoundingClientRect();
      if (!b.height || b.bottom <= box.top) continue;      // 접힌 «지난 곡» 안의 줄, 화면 위로 지나간 줄
      key = `.lrow[data-jump="${r.dataset.jump}"]`;
      off = b.top - box.top;
      break;
    }
  }
  const openPast = [...document.querySelectorAll(".q-past")].map(x => x.open);
  view.innerHTML = html;
  document.querySelectorAll(".q-past").forEach((x, i) => { x.open = !!openPast[i]; });
  view.scrollTop = top;
  const el = key && view.querySelector(key), b = el && el.getBoundingClientRect();
  if (b && b.height) view.scrollTop += b.top - box.top - off;
}
// 대기열에서 곡을 빼거나 섞거나 건너뛴 뒤: 화면을 통째로 새로 열지 않고 제자리에서 다시 그린다(스크롤이 맨 위로 가지 않게, 12-14 검토)
function qAgain() { return parseHash().name === "queue" ? routes.queue().then(() => applyIcons(view)) : render(); }
routes.queue = async () => {
  const here = routeMark(), ticket = ++qView.seq;
  const n = now || await api("/api/now").catch(() => ({}));   // 화면을 막 연 때는 지금 재생 정보가 아직 없다
  const d = await api("/api/queue");
  if (!here() || ticket < qView.drawn) return;     // 다른 화면으로 갔거나, 더 늦게 부른 쪽이 이미 그렸다
  qView.drawn = ticket;
  const active = n.state === "playing" || n.state === "paused";
  const state = n.state === "paused" ? "일시정지" : n.state === "playing" ? "재생 중" : "멈춤 · 재생 단추를 누르면 이 곡부터";
  const head = (label, rows, tools = "") => `<div class="q-head"><span class="q-head-t">${label}</span>
    <span class="q-head-n">${rows.length}곡${qSum(rows) ? ` · ${qSpan(qSum(rows))}` : ""}</span><span class="q-tools">${tools}</span></div>`;
  // 못 트는 곡(엔진이 받지 않음·파일 없음·디스크 없음)은 흐리게 두고 까닭을 적는다. 다음 곡으로 넘길 때 건너뛴다.
  const row = (t, del) => `<div class="lrow ${del ? "q-row" : ""}${t.why ? " off" : ""}" data-jump="${t.index}"${offAttr(t)}>
      <div class="thumb">${coverHTML(t.album_id, t.album, 120)}</div>
      <div><div class="l1">${esc(t.title)}</div><div class="l2">${t.why ? `<span class="q-refused">${esc(t.why)} · 건너뜀</span> · ` : ""}${esc(t.artist || t.album_artist)} · ${esc(t.album)}</div></div>
      <div class="r">${fmtTime(t.duration)}</div>
      ${del ? `<button class="icon-btn q-del" title="대기열에서 빼기" data-qdel="${t.index}">×</button>` : ""}</div>`;
  const cur = d.current_index != null ? d.items.find(t => t.index === d.current_index) : null;
  const up = d.items.filter(t => d.current_index == null || t.index > d.current_index);
  const past = d.items.filter(t => d.current_index != null && t.index < d.current_index);
  const tools = up.length > 1 ? `<button class="btn small" data-qedit="shuffle">${ic("shuffle")}섞기</button>` : "";
  const clear = up.length ? `<button class="btn small" data-qedit="clear">다음 곡 모두 지우기</button>` : "";
  const mine = !d.items.length ? `<div class="empty-state">대기열이 비어 있습니다.<br>앨범이나 곡을 틀면 여기에 나옵니다.</div>`
    : `${cur ? qNow(coverHTML(cur.album_id, cur.album, 400), cur.title, `${cur.artist || cur.album_artist} · ${cur.album}`,
        n.track && n.track.id === cur.id ? n.track.format || "" : "", state, "#/story") : ""}
      ${head("다가오는 곡", up, tools + clear)}
      ${up.length ? `<div class="list">${up.map(t => row(t, true)).join("")}</div>` : `<div class="q-none">다음 곡이 없습니다.</div>`}
      ${past.length ? `<details class="q-past"><summary>지난 곡 ${past.length}곡</summary><div class="list">${past.map(t => row(t, !active)).join("")}</div></details>` : ""}`;
  const html = `<div class="page q-page"><h1 class="page-title">재생 대기열</h1>${mine}</div>`;
  if (html === qView.html && view.querySelector(".q-page")) return;   // 바뀐 것이 없다: 스크롤·펼침을 그대로 둔다
  qView.html = html;
  qRedraw(html);
};

// 곡 이야기(지금 재생 화면): 지금 재생 엔진에서 나오는 곡(75 대기열의 곡)의
// 큰 표지·조작·곡 정보·가사·AI 해설. 재생 막대의 곡을 누르면 여기로 온다. 서버 쪽은 app/story.py.
const story = { key: null, song: "", style: "guide", busy: false, tab: "artist", more: {}, wait: {}, early: {}, later: {} };
// 큰 재생 화면의 제목: 옆의 표지 높이를 넘지 않을 때까지 글자를 줄인다
// 긴 클래식 곡 제목이 표지보다 두 배로 길어져 조작 단추가 화면 아래로 밀리던 것을 막는다.
// 표지와 글이 위아래로 쌓이는 좁은 화면(휴대폰)은 fitStackedTitle 이 맡는다.
// 재생 확대(0.5.5) 중에는 확대 칸에 맞추는 zoomFit 이 맡는다(같은 규칙을 확대 칸의 크기로).
function fitStoryTitle() {
  const top = document.querySelector(".sp-top"); if (!top) return;
  if (zoomOn()) { zoomFit(top); return; }
  const title = top.querySelector(".sp-title"), info = top.querySelector(".sp-info"), cover = top.querySelector(".cover");
  if (!title || !info || !cover) return;
  titleStill(title);
  title.style.fontSize = "";
  const side = cover.getBoundingClientRect(), box = info.getBoundingClientRect();
  if (box.left < side.right || !side.height) { fitStackedTitle(top, title); return; }   // 한 줄로 쌓인 화면
  const limit = side.height, fits = () => info.getBoundingClientRect().height <= limit + 0.5;
  if (fits()) return;
  let lo = 16, hi = parseFloat(getComputedStyle(title).fontSize);
  const hi0 = hi;
  for (let i = 0; i < 12 && hi - lo > 0.25; i++) {
    const mid = (lo + hi) / 2;
    title.style.fontSize = mid + "px";
    if (fits()) lo = mid; else hi = mid;
  }
  title.style.fontSize = lo + "px";
  // 줄여도 30px 아래로 내려가야 들어가는 긴 제목은 읽기 어렵다: 한 줄로 두고 오른쪽에서 왼쪽으로 흘린다.
  if (lo < 30) titleFlow(title, Math.max(30, Math.min(44, hi0 * 0.6)));
}
// 긴 제목을 한 줄로 흘린다. 그 크기에서 한 줄에 다 들어가면 흘리지 않고 그대로 둔다.
// 글을 두 번 이어 붙여 끝과 처음이 끊김 없이 돌게 한다. 속도는 글자 크기에 맞춘다(1초에 글자 높이의 1.6배).
function titleFlow(title, px) {
  const full = title.dataset.full || title.textContent;
  title.dataset.full = full; title.title = full;
  title.style.fontSize = px + "px";
  title.classList.add("oneline");
  title.textContent = full;
  if (title.scrollWidth <= title.clientWidth + 1) return;
  const t = esc(full);
  title.innerHTML = `<span class="mq"><span>${t}</span><span aria-hidden="true">${t}</span></span>`;
  title.setAttribute("aria-label", full);
  const gap = px * 2, w = title.querySelector(".mq > span").getBoundingClientRect().width + gap;
  title.style.setProperty("--mq-gap", gap + "px");
  title.style.setProperty("--mq-w", w + "px");
  title.style.setProperty("--mq-dur", (w / (px * 1.6)).toFixed(1) + "s");
  title.classList.add("marquee");
}
function titleStill(title) {
  if (title.dataset.full) title.textContent = title.dataset.full;
  title.classList.remove("marquee", "oneline");
  title.removeAttribute("aria-label");
}
// 표지 아래에 글이 오는 휴대폰 화면: 재생 단추가 첫 화면(스크롤하기 전) 안에 들어올 때까지 제목 글자를 줄인다
// (긴 클래식 곡 제목이 여섯 줄이 되면 재생 단추가 화면 밖으로 밀린다). 가장 작게 20px.
// 20px 로도 안 들어오면(가로로 눕힌 휴대폰처럼 표지가 화면을 다 차지할 때) 줄여도 소용이 없으니 CSS 크기로 둔다.
function fitStackedTitle(top, title) {
  const ctl = top.querySelector(".sp-ctl"), v = document.getElementById("view");
  if (!ctl || !v) return;
  const room = v.getBoundingClientRect().bottom - safeBottom() - 12;
  const fits = () => ctl.getBoundingClientRect().bottom + v.scrollTop <= room;
  if (fits()) return;
  let lo = 20, hi = parseFloat(getComputedStyle(title).fontSize);
  // 26px 로도 재생 단추가 첫 화면에 안 들어오는 긴 제목은 28px 한 줄로 흘린다.
  title.style.fontSize = "26px";
  if (!fits()) { titleFlow(title, 28); return; }
  for (let i = 0; i < 12 && hi - lo > 0.25; i++) {
    const mid = (lo + hi) / 2;
    title.style.fontSize = mid + "px";
    if (fits()) lo = mid; else hi = mid;
  }
  title.style.fontSize = lo + "px";
}
// 아이폰 홈 막대 자리(safe-area-inset-bottom)의 높이. CSS 변수 --sab 를 잰다.
function safeBottom() {
  const p = document.createElement("div");
  p.style.cssText = "position:fixed;left:0;bottom:0;width:1px;height:var(--sab);visibility:hidden;pointer-events:none";
  document.body.appendChild(p);
  const h = p.getBoundingClientRect().height;
  p.remove();
  return h;
}

/* ---------- 재생 확대 (0.5.5, 2026-12-20) ----------
   재생 화면 윗부분(.sp-top: 표지·스펙트럼·곡 이름·위치 막대·조작·형식 줄·비트 퍼펙트 줄·도구 줄)만 창 가득 키운다.
   켜짐은 body.sp-zoom 하나다. 곡이 바뀌어 화면을 새로 그려도(view.innerHTML) 그대로고, 새로 고치면 꺼진다(어디에도 적지 않는다).
   켜기: 도구 줄의 «재생 확대» 단추 · F 키. 끄기: 같은 단추(«확대 끝») · Esc · 오른쪽 위 X · 뒤로(0.5.15) · 다른 화면으로 가기.
   모양은 app.css 맨 아래 0.5.5 묶음이 정한다. 여기서는 켜고 끄기, 크기 맞추기(zoomFit), 손을 떼면 X·마우스 숨기기만 한다. */
const zoom = { y: 0, idle: 0, inT: 0, outT: 0, x: -1, yy: -1 };
const zoomOn = () => document.body.classList.contains("sp-zoom");
const zoomStill = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
function zoomBtnHTML() {
  const on = zoomOn(), tip = on ? "확대 끝 (Esc)" : "재생 확대 (F)";
  return `<button class="sp-zoomb" id="sp-zoomb" type="button" data-zoom title="${tip}" aria-label="${tip}">${ic(on ? "shrink" : "expand")}<span>${on ? "확대 끝" : "재생 확대"}</span></button>`;
}
// 단추의 글·아이콘을 지금 상태로(누른 단추는 그대로 두어 초점이 떨어지지 않게 한다)
function zoomPaint() {
  const b = $("#sp-zoomb"); if (!b) return;
  const on = zoomOn(), tip = on ? "확대 끝 (Esc)" : "재생 확대 (F)";
  b.title = tip; b.setAttribute("aria-label", tip);
  const svg = b.querySelector("svg"); if (svg) svg.outerHTML = ic(on ? "shrink" : "expand");
  const sp = b.querySelector("span"); if (sp) sp.textContent = on ? "확대 끝" : "재생 확대";
}
function zoomEnter() {
  if (zoomOn() || parseHash().name !== "story" || !document.querySelector(".page.story .sp-top")) return;
  closePopover();
  zoom.y = view.scrollTop;                     // 끝낼 때 재생 화면의 스크롤 자리를 되살린다
  const b = document.body;
  b.classList.remove("drawer-open");           // 서랍을 연 채 F 를 눌렀다: 서랍의 표시 칸을 확대가 이어 쓴다(openMark)
  openMark("zoom");                            // 브라우저의 뒤로가 화면을 떠나지 않고 확대만 끝내게(0.5.15)
  b.classList.add("sp-zoom", "sp-zoom-in");
  clearTimeout(zoom.inT); zoom.inT = setTimeout(() => b.classList.remove("sp-zoom-in"), 220);
  zoomX(true);
  zoomPaint();
  zoomWake();
  fitStoryTitle();
}
// how: 없으면 짧게 사라지며 끝낸다. "now" 곧바로(곡 정보가 없는 화면으로 바뀜). "leave" 다른 화면으로 가는 중(그 화면이 스크롤을 정한다)
function zoomExit(how) {
  if (!zoomOn()) return;
  if (onMark() === "zoom") dropMark();         // X·Esc·단추로 끝냈다: 켤 때 넣은 표시 칸을 뺀다(0.5.15)
  const b = document.body;
  const done = () => {
    clearTimeout(zoom.outT); clearTimeout(zoom.inT); clearTimeout(zoom.idle);
    b.classList.remove("sp-zoom", "sp-zoom-in", "sp-zoom-out", "sp-zoom-idle");
    zoomX(false);
    if (how === "leave") return;
    const top = document.querySelector(".sp-top");
    if (top) { top.style.removeProperty("--zk"); top.style.removeProperty("--zm-c"); top.classList.remove("zm-tight"); }
    zoomPaint();
    view.scrollTop = zoom.y;
    fitStoryTitle();
    specRun();
  };
  if (how || zoomStill()) { done(); return; }
  if (b.classList.contains("sp-zoom-out")) return;
  b.classList.remove("sp-zoom-in");
  b.classList.add("sp-zoom-out");
  zoom.outT = setTimeout(done, 170);
}
const zoomToggle = () => (zoomOn() ? zoomExit() : zoomEnter());
// 다시 그린 뒤: 확대할 윗부분이 없어졌으면(곡 정보가 없는 화면) 확대를 끝낸다
function zoomSync() {
  if (zoomOn() && (parseHash().name !== "story" || !document.querySelector(".page.story .sp-top"))) zoomExit("now");
}
// 오른쪽 위 X: 문서 끝에 따로 붙인다(재생 화면을 새로 그려도 남는다)
function zoomX(on) {
  let x = $("#sp-zoom-x");
  if (!on) { if (x) x.remove(); return; }
  if (x) return;
  x = document.createElement("button");
  x.id = "sp-zoom-x"; x.type = "button"; x.dataset.zoom = "off";
  x.title = "확대 끝 (Esc)"; x.setAttribute("aria-label", "확대 끝 (Esc)");
  x.innerHTML = ic("close");
  document.body.appendChild(x);
}
document.addEventListener("click", e => {
  const z = e.target instanceof Element && e.target.closest("[data-zoom]");
  if (!z) return;
  e.preventDefault();
  if (z.dataset.zoom === "off") zoomExit(); else zoomToggle();
});
// F: 켜고 끄기, Esc: 끝내기. 글을 쓰는 칸·⌘/⌃/⌥/⇧ 를 누른 채·한글 조합 중에는 받지 않는다(한글 자판의 F 는 «ㄹ» — e.code 로 본다).
// Esc 를 먼저 쓰는 창이 열려 있으면 그 창이 먼저 닫힌다: 폴더·가져오기 창(.picker-wrap)·소리 처리 시트는 그쪽 처리에 맡기고,
// 떠 있는 창(#popover)은 확대 중이면 여기서 닫는다. 다른 처리보다 먼저 보려고 capture 로 받는다(시트가 먼저 닫힌 뒤 확대까지 끝나지 않게).
document.addEventListener("keydown", e => {
  const isF = e.code === "KeyF" || e.key === "f" || e.key === "F" || e.key === "ㄹ";
  if (e.key !== "Escape" && !isF) return;
  if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey || e.isComposing) return;
  if (e.key === "Escape" && !zoomOn()) return;
  if (isF && !zoomOn() && !(parseHash().name === "story" && document.querySelector(".page.story .sp-top"))) return;
  const el = document.activeElement;
  const typing = el && (el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable
    || (el.tagName === "INPUT" && !/^(range|checkbox|radio|button|submit|reset|color|file)$/i.test(el.type)));
  if (typing) return;
  if (document.querySelector(".picker-wrap") || dspS.sheet) return;
  if (!$("#popover").hidden) {
    if (e.key === "Escape") { e.preventDefault(); closePopover(); }
    return;
  }
  e.preventDefault();
  if (e.repeat) return;
  if (e.key === "Escape") zoomExit(); else zoomToggle();
}, true);
// 손을 떼고 3초: X 를 흐리게 감추고 마우스 화살표를 숨긴다. 움직이면 다시 보인다. 떠 있는 창·시트가 열려 있으면 기다린다.
function zoomWake(e) {
  if (!zoomOn()) return;
  if (e && e.type === "pointermove") {           // 화면이 바뀌어도 오는 같은 자리의 움직임은 건너뛴다
    if (e.clientX === zoom.x && e.clientY === zoom.yy) return;
    zoom.x = e.clientX; zoom.yy = e.clientY;
  }
  document.body.classList.remove("sp-zoom-idle");
  clearTimeout(zoom.idle);
  zoom.idle = setTimeout(function rest() {
    if (!zoomOn()) return;
    if (!$("#popover").hidden || dspS.sheet || document.querySelector(".picker-wrap")) { zoom.idle = setTimeout(rest, 3000); return; }
    document.body.classList.add("sp-zoom-idle");
  }, 3000);
}
for (const t of ["pointermove", "pointerdown", "keydown", "wheel"]) document.addEventListener(t, zoomWake, { capture: true, passive: true });
// 크기 맞추기: 확대 칸(.sp-top 의 여백 안쪽)에 표지·글·단추가 다 들어가고 스크롤이 생기지 않게 한다.
// 글자·단추 크기는 CSS 가 창 크기로 정하고(그 위에 배수 --zk), 넘치면 아래 차례로 줄인다.
// - 넓은 창(표지 왼쪽·글 오른쪽): 보통 화면의 fitStoryTitle 과 같은 규칙 — 글 칸이 표지 높이를 넘지 않을 때까지 제목을 줄인다.
//   제목이 30px(×배수) 아래로 내려가야 하면 표지 높이 대신 확대 칸 높이까지 글 칸을 늘려 다시 재고(표지는 위아래 가운데),
//   그래도 30px 아래면 한 줄로 흘린다.
// - 좁고 긴 창(표지 위·글 아래): 표지를 먼저 줄이고(칸 높이의 28%·120px 까지), 그래도 넘치면 fitStackedTitle 처럼 제목을 줄인다
//   (26px(×배수)로도 안 되면 28px(×배수) 한 줄로 흘림). 높이는 #view 가 아니라 확대 칸의 아래 끝(여백 뺌)에 잰다.
// 그래도 안 들어가면 배수를 한 단계 낮춰(0.92 … 0.6) 처음부터 다시 한다. 0.6 으로도 안 되는 아주 낮은 창(휴대폰 가로)은
// «75 STREAMS OF MUSIC» 줄·형식 줄·볼륨 막대를 빼고(.zm-tight) 한 번 더 한다.
const ZOOM_STEPS = [1, 0.92, 0.84, 0.76, 0.68, 0.6];
function zoomFit(top) {
  const title = top.querySelector(".sp-title"), info = top.querySelector(".sp-info"), cover = top.querySelector(".cover");
  if (!title || !info || !cover) return;
  const st = getComputedStyle(top);
  const room = top.clientHeight - parseFloat(st.paddingTop) - parseFloat(st.paddingBottom);
  const stacked = matchMedia("(orientation: portrait)").matches;      // app.css 의 쌓인 배치와 같은 조건
  const ctl = top.querySelector(".sp-ctl");
  const across = () => !ctl || ctl.scrollWidth <= ctl.clientWidth + 1;   // 조작 단추 줄이 옆으로 넘치지 않나
  let ok = false;
  for (const tight of [false, true]) {
    top.classList.toggle("zm-tight", tight);
    for (const k of ZOOM_STEPS) {
      top.style.setProperty("--zk", k);
      top.style.removeProperty("--zm-c");
      titleStill(title); title.style.fontSize = "";
      ok = across() && (stacked ? zoomFitStacked(top, title, info, cover, room, k) : zoomFitWide(title, info, cover, room, k));
      if (ok) break;
    }
    if (ok) break;
  }
  specRun();                                   // 스펙트럼 자리(표지·글 칸)가 바뀌었다
}
function zoomFitWide(title, info, cover, room, k) {
  const hi0 = parseFloat(getComputedStyle(title).fontSize);
  // limit 높이 안에 글 칸이 들어가는 가장 큰 제목 크기(16px×배수 ~ 처음 크기)
  const size = limit => {
    const fits = () => info.offsetHeight <= limit + 1;
    title.style.fontSize = "";
    if (fits()) return hi0;
    let lo = 16 * k, hi = hi0;
    for (let i = 0; i < 12 && hi - lo > 0.25; i++) {
      const mid = (lo + hi) / 2;
      title.style.fontSize = mid + "px";
      if (fits()) lo = mid; else hi = mid;
    }
    title.style.fontSize = lo + "px";
    return lo;
  };
  if (size(cover.offsetHeight) >= 30 * k) return true;
  if (room > cover.offsetHeight + 1 && size(room) >= 30 * k) return true;
  title.style.fontSize = "";
  titleFlow(title, Math.max(30 * k, Math.min(64 * k, hi0 * 0.6)));
  return info.offsetHeight <= room + 1;
}
function zoomFitStacked(top, title, info, cover, room, k) {
  const gap = parseFloat(getComputedStyle(top).rowGap) || 0;
  const c0 = cover.offsetWidth, cmin = Math.min(c0, Math.max(120, room * 0.28));
  // 표지를 남는 높이만큼(cmin~c0)으로. 글 칸 너비는 표지와 상관없어(app.css --zm-c0) 표지를 바꿔도 글 칸 높이는 그대로다
  const place = () => {
    const c = Math.max(cmin, Math.min(c0, Math.floor(room - gap - info.offsetHeight)));
    top.style.setProperty("--zm-c", c + "px");
    return c + gap + info.offsetHeight <= room + 1;
  };
  if (place()) return true;
  const fits = () => cmin + gap + info.offsetHeight <= room + 1;
  let lo = 20 * k, hi = parseFloat(getComputedStyle(title).fontSize);
  title.style.fontSize = 26 * k + "px";
  if (!fits()) { titleFlow(title, 28 * k); return place(); }
  for (let i = 0; i < 12 && hi - lo > 0.25; i++) {
    const mid = (lo + hi) / 2;
    title.style.fontSize = mid + "px";
    if (fits()) lo = mid; else hi = mid;
  }
  title.style.fontSize = lo + "px";
  return place();
}
window.addEventListener("resize", () => { clearTimeout(fitStoryTitle.t); fitStoryTitle.t = setTimeout(fitStoryTitle, 120); });
document.fonts && document.fonts.ready.then(fitStoryTitle);
const storyParas = t => t.split(/\n{2,}/).map(x => `<p>${esc(x).replace(/\n/g, "<br>")}</p>`).join("");
function storySongId(n) {
  return n && n.track ? (isAM(n) ? `a${n.track.am_id}` : `t${n.track.id}`) : "";
}
// Apple Music 을 듣는 동안은 엔진 연결과 상관없이 Music 앱의 상태다
function stateKo(n) {
  return !n || (!n.connected && !isAM(n)) ? "엔진 연결 안 됨" : n.state === "playing" ? "재생 중" : n.state === "paused" ? "일시정지" : "멈춤";
}
// «claude-sonnet-5-5» → «Claude Sonnet 5.5». 다른 회사 모델 이름(gpt-…·gemini-…)은 그대로, 없으면 «AI».
function modelName(m) {
  m = String(m || "");
  if (!m) return "AI";
  if (!m.startsWith("claude-")) return m;
  const p = m.replace(/^claude-/, "").split("-");
  return p[0] ? `Claude ${p[0][0].toUpperCase()}${p[0].slice(1)} ${p.slice(1).join(".")}`.trim() : "Claude";
}
// 재생 화면 배경: 앨범 표지를 크게 흐려서 화면 전체에 깐다. 다른 화면에서는 CSS 가 숨긴다.
function setBackdrop(src) {
  let bg = $("#sp-bg");
  if (!bg) {
    bg = document.createElement("div"); bg.id = "sp-bg";
    bg.innerHTML = `<div class="sp-bg-img"></div><div class="sp-bg-img"></div>`;
    $("#shell").prepend(bg);
  }
  if (bg.dataset.src === src) return;
  bg.dataset.src = src;
  // 두 장을 겹쳐 두고 번갈아 써서 곡이 바뀔 때 배경이 부드럽게 넘어간다. 표지를 다 받은 뒤에 바꾼다.
  const [a, b] = bg.children, next = a.classList.contains("on") ? b : a, prev = next === a ? b : a;
  const swap = () => { if (bg.dataset.src !== src) return; next.style.backgroundImage = src ? `url("${src}")` : ""; next.classList.toggle("on", !!src); prev.classList.remove("on"); };
  if (!src) return swap();
  const img = new Image(); img.onload = swap; img.onerror = () => { if (bg.dataset.src === src) { a.classList.remove("on"); b.classList.remove("on"); } }; img.src = src;
}
// 곡이 바뀐 직후: 서버가 새 곡 자료를 모으는 동안(처음 듣는 곡은 MusicBrainz 등에 묻느라 수십 초 걸릴 수 있다)
// 앞 곡의 화면이 그대로 남아 다른 곡 정보로 보였다.
// 제목·아티스트·음반·표지는 지금 곡(now)으로 바로 바꾸고, 아래 자료는 흐리게 해 «찾는 중»임을 보인다. 답이 오면 drawStory 가 새로 그린다.
function storyHeadNow() {
  const page = document.querySelector(".page.story"); if (!page || !now) return;
  const t = now.track, a = now.album, am = amOf(now);
  const title = t && t.title; if (!title) return;
  const h = page.querySelector(".sp-title");
  if (!h || (h.dataset.full || h.textContent) === title) return;
  titleStill(h); delete h.dataset.full; h.style.fontSize = ""; h.textContent = title;
  const set = (sel, v) => { const el = page.querySelector(sel); if (el) el.textContent = v || ""; };
  set(".sp-artist", t.artist || (a && a.artist));
  const comp = page.querySelector(".sp-comp"); if (comp) comp.remove();       // 앞 곡의 작곡가 줄(0.5.0)
  set(".sp-album", [a ? a.title : t.album, a && a.year].filter(Boolean).join(" · "));
  const src = a ? artUrl(a.id, 800) : am && am.cover ? am.cover : "";        // Apple Music 곡: 앱이 가진 지금 곡 표지
  const box = page.querySelector(".sp-top .cover");
  if (box) { const tmp = document.createElement("div"); tmp.innerHTML = coverSrcHTML(src, (a ? a.title : t.album) || title); box.replaceWith(tmp.firstChild); }
  setBackdrop(a ? artUrl(a.id, 400) : src);
  story.cover = am && am.cover || null;
  page.classList.add("stale");
  fitStoryTitle();
}
// 곡 이야기를 받아 그린다. 곡이 바뀌면 updateNow 가 다시 부른다.
// 예전에는 부르자마자 «이 곡을 그렸다»고 적어서, 서버가 그 순간 곡을 못 읽었거나(곡이 바뀌는 사이)
// 요청이 실패하면 빈 화면이나 옛 곡이 남은 채 다시 받지 않았다(예: 다른 기기에서 곡을 바꾸면 이 화면이 빈 채로 남았다).
// 이제는 받은 답이 지금 곡과 맞을 때만 «그렸다»고 적고, 아니면 2초 뒤 다시 받는다(곡마다 8번까지).
routes.story = async () => {
  const want = storySongId(now), seq = story.seq = (story.seq || 0) + 1;
  if (story.wantSong !== want) { story.wantSong = want; story.tries = 0; }
  story.tries++;
  const again = () => { story.song = story.tries < 8 ? null : want; story.retryAt = Date.now() + 2000; };
  story.song = want; story.loading = true; story.loadingAt = Date.now();
  storyHeadNow();
  let d;
  // auto: 곡이 시작하고 5초 동안은 받아 둔 것만 온다(storyLater). 느린 줄(0.5.7)에서 기다리는 사이 더 새 요청이 나왔으면 보내지 않는다
  try { d = await api("/api/story?auto=1", undefined, { still: () => seq === story.seq }); }
  catch (e) { if (e.dropped) return; if (seq === story.seq) { story.loading = false; again(); } throw e; }
  if (seq !== story.seq) return;                       // 더 새 요청이 나갔다
  story.loading = false;
  if (parseHash().name !== "story") { story.song = null; return; }   // 그사이 다른 화면으로 갔다: 그 화면을 덮지 않는다
  if (want && !d.song) again();          // 곡이 있는데 답에 없다: 일단 보여 주고 곧 다시 받는다
  await drawStory(d);
};
// 재생 화면의 위치 막대·조작 줄: 아이폰 폭에서는 조작 줄 양 끝에 신호 경로 점·대기열이 붙고(.sp-side),
// 그 아래 긴 비트 퍼펙트 줄(#sp-bp)과 출력 장치 이름(.sp-zone, 누르면 재생 엔진 상태판)이 온다. 761px 이상은 예전 그대로(.sp-side·.sp-zone 숨김).
// 형식 줄(#sp-fmt, 0.3.2): 이전·재생·다음 단추 바로 아래, 비트 퍼펙트 줄과 출력 장치 이름 위. 넓은 화면·아이폰 폭 모두 보인다.
// 글은 npFmt 한 값(fmtLine)이다. 아래 막대에는 형식 줄이 없어(막대 위 비트 퍼펙트 줄이 그 자리) 재생 화면에만 둔다 — 가릴 것도 없다.
// 비면 자리를 차지하지 않는다(:empty — 안에 빈칸도 넣지 않는다). 아이폰 폭에서 길면 « · » 마디에서만 줄을 바꾼다:
// 마디마다 span(inline-block)으로 싸되 글(textContent)은 npFmt 와 한 글자도 다르지 않다(«·»는 앞 마디 끝, 마디 사이는 빈칸 하나).
let npFmt = "";
const spFmtHTML = t => t ? t.split(" · ").map((x, i, a) => `<span>${esc(i < a.length - 1 ? x + " ·" : x)}</span>`).join(" ") : "";
// 잰 음량 한 줄(0.5.15, app/loudness.py): «−17.4 LUFS · 트루 피크 −0.4 dBTP · DR 13(잰 값)». 재지 않은 곡은 빈 글.
// note: 트루 피크가 0dBTP 를 넘을 때 덧붙이는 말까지(곡 목록에서는 뺀다). 태그의 DR 은 여기 넣지 않는다 — 그래서 «잰 값».
const fmtSigned = (v, plus = false) => { const x = Math.round(v * 10) / 10; return `${x < 0 ? "−" : plus && x > 0 ? "+" : ""}${Math.abs(x).toFixed(1)}`; };
const peakOver = l => !!l && l.peak != null && Math.round(l.peak * 10) > 0;
function loudLine(l, note = true) {
  if (!l) return "";
  return [l.lufs != null && `${fmtSigned(l.lufs)} LUFS`,
    l.peak != null && `트루 피크 ${fmtSigned(l.peak, true)} dBTP${note && peakOver(l) ? " — DAC 필터에서 넘칠 수 있음" : ""}`,
    l.dr != null && `DR ${Math.round(l.dr)}(잰 값)`].filter(Boolean).join(" · ");
}
const fmtKHz = r => r ? `${r / 1000}kHz` : "";             // 44100 → «44.1kHz»(곡 형식 글 scanner.format_label 과 같은 꼴)
// 형식 줄의 글: «곡 형식 → 장치 출력»(화살표 뒤는 재생 엔진이 연 장치 형식 = signal.device).
// 장치 형식이 곡과 같으면(레이트·비트 모두) «→ 44.1kHz 16bit» 로 같은 값을 되풀이하지 않고 «· 장치도 같은 형식».
// 장치 형식을 모르면(멈춤·장치를 놓음) 곡 형식만, 둘 다 모르면 빈 글(줄이 없어진다).
// Apple Music 곡: «Apple Music · 무손실 · ALAC 48kHz 24bit · 장치도 같은 형식». 무손실 여부·코덱은 Music 의 시스템 기록이나
// 보관함 파일로 안 것만(signal.source — 서버가 보관함 표기 «AAC 256»만으로는 코덱을 적지 않는다). 레이트를 맞추는 동안은 그 말만.
const LOSSLESS_CODECS = ["ALAC", "FLAC", "WAV", "AIFF", "PCM"], LOSSY_CODECS = ["AAC", "MP3"];
function fmtLine(n) {
  const t = n && n.track;
  if (!t) return "";
  const g = n.signal || {}, s = g.source || {}, d = g.device || {};
  const same = d.nominal_rate && s.rate && d.bits && s.bits && d.nominal_rate === s.rate && d.bits === s.bits;
  const out = d.nominal_rate ? (same ? "장치도 같은 형식" : `장치 ${[fmtKHz(d.nominal_rate), d.bits ? `${d.bits}bit` : ""].filter(Boolean).join(" ")}`) : "";
  const join = (src, o) => !src ? "" : !o ? src : same ? `${src} · ${o}` : `${src} → ${o}`;
  if (!isAM(n)) return join(t.format || "", n.engine_track === false ? "" : out);
  if (n.am_rate && n.am_rate.holding) return "Apple Music · 레이트 맞추는 중";
  const lg = s.log, codec = s.codec || "";
  const loss = lg && lg.lossless != null ? (lg.lossless ? "무손실" : "손실 압축")
    : LOSSLESS_CODECS.includes(codec) ? "무손실" : LOSSY_CODECS.includes(codec) ? "손실 압축" : "";
  const src = [codec, fmtKHz(s.rate), s.bits ? `${s.bits}bit` : ""].filter(Boolean).join(" ");
  return ["Apple Music", loss, join(src, out)].filter(Boolean).join(" · ");
}
// zoomable: 재생 확대 단추를 넣는다(0.5.5 — 윗부분 .sp-top 이 있는 곡 이야기 화면만. 곡 정보가 없는 화면 .sp-solo 에는 없다)
function storyCtlHTML(zoomable = false) {
  return `<div class="sp-seek">
          <div class="seekbar" id="sp-seekbar" data-seek="1"><div class="seek-fill" id="sp-fill"></div><div class="seek-knob" id="sp-knob"></div></div>
          <div class="sp-times"><span id="sp-pos">0:00</span><span id="sp-len">0:00</span></div>
        </div>
        <div class="sp-ctl">
          <button class="sp-side" data-panel="signal" title="신호 경로" aria-label="신호 경로"><span class="sig-dot" id="sp-sigdot"></span></button>
          <button class="icon-btn" data-ctl="previous" title="이전" data-icon="prev"></button>
          <button class="icon-btn sp-play" id="sp-play" data-ctl="toggle" title="재생/일시정지" data-icon="${ctlShown() ? "pause" : "play"}"></button>
          <button class="icon-btn" data-ctl="next" title="다음" data-icon="next"></button>
          <a class="sp-side" id="sp-queue" href="#/queue" title="재생 대기열" aria-label="재생 대기열" data-icon="queue"></a>
        </div>
        <div class="sp-list" id="sp-list" hidden></div>
        <div class="sp-fmt" id="sp-fmt">${spFmtHTML(npFmt)}</div>
        <button class="sp-bp" id="sp-bp" type="button" title="신호 경로"></button>
        <div class="sp-tools">${dspBtnHTML()}<button class="sp-zone" data-panel="engine" id="sp-zone" title="출력 장치 · 재생 엔진 상태"><span data-icon="speaker"></span><span id="sp-zone-name"></span></button>${zoomable ? zoomBtnHTML() : ""}</div>
        ${volHTML("sp-vol", "vol sp-vol")}`;
}
// 곡 정보가 없는 재생 화면(재생 중인 곡 없음·곡 이야기를 못 받음): 아이폰 폭에서는 아래 막대를 한 줄로 접으므로
// 지금 상태와 조작을 여기에 둔다. 넓은 화면은 예전처럼 까닭 글만 보인다(.sp-solo 는 CSS 가 숨긴다).
// 이름 줄은 아래 재생 막대의 제목·아티스트 줄과 같은 글이다(updateNow 가 먼저 그린다)
const soloText = () => [$("#np-title").textContent, $("#np-artist").textContent];
// 곡 정보가 없는 재생 화면이 무엇을 보이나. 바뀌면(곡을 틀었다·엔진이 끊겼다·Apple Music 으로 옮겼다) updateNow 가 다시 그린다.
const soloKey = n => !n || (!n.connected && !isAM(n)) ? "off"
  : n.track ? (isAM(n) ? `a${n.track.am_id}` : `t${n.track.id}`) : isAM(n) ? "am-none" : "none";
function storySoloHTML() {
  if (!now || (!now.connected && !isAM(now))) return "";
  const [title, sub] = soloText();
  return `<div class="sp-solo">
      <div class="sp-kicker">${isAM(now) ? "Apple Music" : "75 streams of music"}<span class="st" id="sp-state">· ${esc(stateKo(now))}</span></div>
      <div class="sp-solo-title">${esc(title)}</div>
      <div class="sp-album">${esc(sub)}</div>
      ${storyCtlHTML()}
    </div>`;
}
async function drawStory(d) {
  if (!d.song) {
    story.key = null; story.data = null;
    story.soloKey = soloKey(now);
    // 재생 중인 곡이 없으면 까닭 글이 이름 줄(«재생 중인 곡 없음»)과 겹치므로 아이폰 폭에서는 숨긴다(.sp-same)
    const same = story.soloKey === "none" || story.soloKey === "am-none";
    view.innerHTML = `<div class="page"><h1 class="page-title">곡 이야기</h1>${storySoloHTML()}<div class="empty-state${same ? " sp-same" : ""}">${esc(d.why)}</div></div>`;
    zoomSync();                      // 확대할 윗부분이 없다: 재생 확대 중이었으면 끝낸다(0.5.5)
    npToolsPaint(now); bpPaint(now); tick();
    return;
  }
  story.soloKey = undefined;
  if (story.key !== d.key) { story.more = {}; story.wait = {}; story.early = {}; }
  const anchor = story.key === d.key ? storyAnchor() : null;      // 같은 곡을 다시 그린다: 읽던 칸을 제자리에(2026-12-15)
  story.key = d.key; story.data = d;
  const s = d.song, am = amOf(now);
  // Apple Music 곡: 표지는 앱이 가진 지금 곡 표지, 앨범 이름은 보관함의 그 음반 곡 목록으로
  const amSrc = !s.album_id && am && am.cover ? am.cover : "";
  story.cover = amSrc || null;
  const cover = s.album_id ? coverHTML(s.album_id, s.album || s.title, 800) : coverSrcHTML(amSrc, s.album || s.title);
  setBackdrop(s.album_id ? artUrl(s.album_id, 400) : amSrc);
  const source = { "1975": "75 streams of music" }[s.source] || s.source || "75 streams of music";
  const amLink = !s.album_id && s.source === "Apple Music" && system && system.apple_music && system.apple_music.ready;
  const album = s.album ? (s.album_id ? `<a href="#/album/${s.album_id}">${esc(s.album)}</a>`
    : amLink ? `<a href="${esc(amAlbumHref(s.album, s.album_artist))}">${esc(s.album)}</a>` : esc(s.album)) : "";
  const comps = d.composers || [];
  const styles = d.styles.filter(x => !x.needs_lyrics).map(x =>
    `<button class="chip ${x.key === story.style ? "on" : ""}" data-story-style="${x.key}">${esc(x.name)}${d.stories[x.key] ? " ✓" : ""}</button>`).join("");
  const off = !d.ai.ready;
  view.innerHTML = `<div class="page story">
    <div class="sp-top">
      ${cover}
      <canvas id="sp-spec"></canvas>
      <div class="sp-info">
        <div class="sp-kicker">${esc(source)}<span class="st" id="sp-state">· ${esc(stateKo(now))}</span></div>
        <h1 class="sp-title">${esc(s.title)}</h1>
        <div class="sp-artist">${nameLinks(storyArtistText(d))}</div>
        <div class="sp-album">${[album, esc(s.year || "")].filter(Boolean).join(" · ")}</div>
        ${comps.length ? `<div class="sp-album sp-comp">작곡 ${comps.map(c => nameLinks(c)).join(", ")}</div>` : ""}
        ${storyCtlHTML(true)}
      </div>
    </div>
    <div class="box sp-more">
      <div class="sp-tabs">
        <button class="chip" data-story-tab="artist">아티스트 약력</button>
        ${comps.length ? `<button class="chip" data-story-tab="composer" title="${esc(comps.join(", "))}">작곡가</button>` : ""}
        <button class="chip" data-story-tab="album">앨범 정보</button>
        <button class="chip" data-story-tab="credits">트랙 크레딧</button>
      </div>
      <div id="sp-more-body"></div>
    </div>
    <div class="sp-cards">
      <div class="box sp-facts">${factsCardHTML(d)}</div>
      <div class="box sp-ai">
        <div class="sp-ai-head">
          <div><div class="sp-label">AI 해설</div><div class="sp-ask">해설 스타일을 고르세요.</div></div>
          <span class="sp-model">${esc(modelName(d.ai.model))}${d.ai.via ? ` · ${esc(d.ai.via)}` : ""}</span>
        </div>
        <div class="sp-styles">${styles}</div>
        <button class="btn sp-make" id="sp-make" data-story-make="1" ${off ? "disabled" : ""}>한국어 해설 만들기</button>
        ${off ? `<p class="muted sp-small">${d.ai.off ? esc(d.ai.why) : `AI 해설을 아직 쓸 수 없습니다: ${esc(d.ai.why)}`}</p>` : ""}
      </div>
    </div>
    <div class="box sp-result">
      <div class="sp-label">해설 · <span id="sp-style-name"></span></div>
      <div id="story-text" class="story-text"></div>
      <div class="muted sp-foot">일반 해설은 곡 정보(제목·아티스트·앨범·MusicBrainz 자료)를 설정 › 서비스에서 고른 AI 회사에 보냅니다. 가사 해설은 LRCLIB에서 찾은 가사까지 보냅니다.</div>
    </div>
    <div class="sp-updated" id="sp-updated"></div>
  </div>`;
  fitStoryTitle();
  showStory();
  // 작곡가 탭은 연주자와 다른 작곡가가 있는 곡에만 있다. 없는 곡에서는 아티스트 약력을 열되, 고른 탭(pref)은 기억해 둔다.
  const want = story.pref || story.tab;
  pickStoryTab(want === "composer" && !comps.length ? "artist" : want, true);
  storyAnchorBack(anchor);           // 해설 글·탭 글까지 채운 뒤에(그 전에는 아래가 덜 차서 스크롤이 덜 내려간다)
  if (!(d.mb || {}).found && d.fill && d.fill.more) loadFill(d.key);
  if (d.wait) storyLater("story", d.key, d.wait, () => storyRefill(d.key));
  storyLinksLoad(d);
  npToolsPaint(now);
  bpPaint(now);
  tick();
};
// 곡 이야기의 아티스트·작곡가 이름 링크(0.5.0): 먼저 «;»로만 나눠 그리고, 서버가 사람마다 나눈 조각(«A, B & C», 보관함 번호)이 오면 바꾼다.
// 옛 서버(/api/people/links 없음)면 처음 그린 그대로 둔다
const storyArtistText = d => d.song.artist || d.song.album_artist || "";
async function storyLinksLoad(d) {
  const key = d.key, artist = storyArtistText(d), comps = d.composers || [];
  const texts = [artist, ...comps].filter(Boolean);
  if (!texts.length) return;
  let r;
  try { r = await api(`/api/people/links?${texts.map(x => `t=${encodeURIComponent(x)}`).join("&")}`); } catch (e) { return; }
  if (story.key !== key || !r) return;
  const a = document.querySelector(".story .sp-artist"); if (a && artist) a.innerHTML = nameLinks(artist, r[artist]);
  const c = document.querySelector(".story .sp-comp"); if (c) c.innerHTML = `작곡 ${comps.map(x => nameLinks(x, r[x])).join(", ")}`;
}
// 곡 정보 칸(MusicBrainz·채운 줄·가사). drawStory 가 그리고, 곡이 자리 잡은 뒤 storyRefill 이 이 칸만 다시 그린다.
function factsCardHTML(d) {
  const mb = d.mb || {}, ly = d.lyrics || {}, off = !d.ai.ready;
  const who = n => `<a href="${whoHref(n)}">${esc(n)}</a>`;          // 크레딧의 이름은 사람마다 링크(0.5.0)
  const credits = Object.entries(mb.credits || {}).map(([k, v]) => `<div>${esc(k)}</div><div>${v.map(who).join(", ")}</div>`).join("");
  const facts = mb.found ? `<div class="kv sp-kv">
      ${mb.album_match !== false && mb.first_release ? `<div>첫 발매</div><div>${esc(mb.first_release)}</div>` : ""}
      ${credits}
      ${mb.album_match !== false && mb.performers && mb.performers.length ? `<div>연주</div><div>${mb.performers.map(who).join(", ")}</div>` : ""}
      ${mb.genres && mb.genres.length ? `<div>장르</div><div>${esc(mb.genres.join(", "))}</div>` : ""}</div>
      ${mb.album_match === false ? `<p class="muted sp-small">이 앨범에 실린 녹음은 찾지 못했습니다. 작곡·작사만 보여 주고, 발매일·연주자는 다른 음반의 것일 수 있어 뺐습니다.</p>` : ""}`
    : `<div class="muted">${esc(mb.why || "MusicBrainz에서 찾지 못했습니다")}</div><div id="sp-fillfacts"${d.fill && d.fill.more ? ` class="sp-pending"` : ""}>${fillFactsHTML(d.fill)}</div>`;
  const hasLyrics = ly.found && !ly.instrumental && ly.plain;
  const lyrics = ly.instrumental ? `<div class="muted sp-small">연주곡입니다.</div>`
    : hasLyrics ? `<details class="sp-lyrics"><summary class="btn small">가사 보기</summary><div class="story-lyrics">${esc(ly.plain).replace(/\n/g, "<br>")}</div><div class="muted sp-small">출처: LRCLIB</div></details>`
    : `<div class="muted sp-small">가사: ${esc(ly.why || "찾지 못했습니다")}</div>`;
  return `<div class="sp-label">곡 정보 · MusicBrainz</div>
        ${facts}
        <div class="sp-btns">
          <span class="sp-btn-group"><button class="btn small" data-story-refresh="1" ${d.services && d.services.musicbrainz === false ? `disabled title="MusicBrainz 꺼 둠 — 설정 › 서비스에서 켤 수 있습니다"` : `title="저장해 둔 곡 정보를 버리고 MusicBrainz·LRCLIB에 다시 묻습니다"`}>곡 정보 추가 찾기</button>${mb.found ? `<a class="btn small" href="${esc(mb.url)}" target="_blank" rel="noopener">MusicBrainz에서 보기</a>` : ""}</span>
          <button class="btn small" data-story-lyrics="1" ${hasLyrics && !off ? "" : "disabled"} title="${hasLyrics ? "가사를 한국어로 옮기고 풀어 줍니다" : "가사를 찾은 곡만"}" data-why="${esc(!hasLyrics ? "가사를 찾은 곡만 가사 해설을 만들 수 있습니다" : off ? (d.ai.off ? d.ai.why || "AI 해설이 꺼져 있습니다" : `AI 해설을 아직 쓸 수 없습니다: ${d.ai.why || ""}`) : "")}">가사 해설${d.stories.lyrics ? " ✓" : ""}</button>
        </div>
        ${lyrics}`;
}
// 곡이 시작하고 5초 동안(app/main.py _story_quiet) 화면이 저절로 부른 요청에는 서버가 받아 둔 것만 주고 wait(남은 초)를 붙인다.
// 그 자리에는 «곡이 자리 잡으면 불러옵니다»를 두고, 그 시간이 지나면 again() 을 한 번 부른다(name 마다 하나만 걸어 둔다).
// 곡이 바뀌었거나 다른 화면으로 갔으면 부르지 않는다. 사람이 누른 것(탭·곡 정보 추가 찾기·해설)은 기다리지 않는다(auto 를 붙이지 않는다).
function storyLater(name, key, secs, again) {
  clearTimeout(story.later[name]);
  story.later[name] = setTimeout(() => { if (story.key === key && parseHash().name === "story") again(); },
    (Math.max(1, +secs || 1) + 0.5) * 1000);
}
// 곡이 자리 잡은 뒤: 곡 정보 칸만 다시 그린다. 위의 표지·제목·조작 단추·탭과 읽던 글은 그대로 둔다(fillKeep).
async function storyRefill(key) {
  let d;
  // 느린 줄(0.5.7)에서 기다리는 사이 곡이 바뀌었거나 화면을 떠났으면 보내지 않는다. 그때는 새 곡의 storyLater 를 지우지 않게 그냥 끝낸다
  try { d = await api("/api/story?auto=1", undefined, { still: () => story.key === key && parseHash().name === "story" }); }
  catch (e) { if (!e.dropped) storyLater("story", key, 3, () => storyRefill(key)); return; }
  if (story.key !== key || d.key !== key || !story.data) return;
  story.data = { ...d, stories: { ...d.stories, ...story.data.stories } };     // 그사이 쓴 해설은 둔다
  fillKeep(document.querySelector(".story .sp-facts"), factsCardHTML(story.data));
  const tabArtist = document.querySelector('[data-story-tab="artist"]');
  if ((d.composers || []).length && tabArtist && !document.querySelector('[data-story-tab="composer"]'))
    tabArtist.insertAdjacentHTML("afterend", `<button class="chip" data-story-tab="composer" title="${esc(d.composers.join(", "))}">작곡가</button>`);
  if (story.tab === "credits") fillKeep($("#sp-more-body"), moreHTML("credits"));
  if (!(d.mb || {}).found && d.fill && d.fill.more) loadFill(key);
  if (d.wait) storyLater("story", key, d.wait, () => storyRefill(key));
}
// 같은 곡의 곡 이야기를 통째로 다시 그릴 때(곡 서랍이 새 자료를 받았다·곡 정보 추가 찾기): 화면 윗부분 1/3 안에서 읽던 칸
// (탭·곡 정보·AI 해설·해설 글)을 기억했다가 다시 그린 뒤 그 칸을 화면의 같은 높이에 둔다. 맨 위를 보고 있으면 아무것도 하지 않는다.
const SP_BLOCKS = [".sp-more", ".sp-facts", ".sp-ai", ".sp-result"];
function storyAnchor() {
  if (!document.querySelector(".page.story") || view.scrollTop < 1) return null;
  const top = view.getBoundingClientRect().top;
  let hit = null;
  for (const sel of SP_BLOCKS) {
    const el = document.querySelector(`.story ${sel}`);
    if (el && el.getBoundingClientRect().top <= top + view.clientHeight / 3) hit = { sel, off: el.getBoundingClientRect().top - top };
  }
  return hit;
}
function storyAnchorBack(k) {
  const el = k && document.querySelector(`.story ${k.sel}`);
  if (el) view.scrollTop += el.getBoundingClientRect().top - view.getBoundingClientRect().top - k.off;
}
// 늦게 온 자료로 칸 하나를 바꾼다(2026-12-15). 칸이 화면 윗선보다 위에서 시작하면(사람은 그 아래를 읽는 중) 칸이 늘거나 준 만큼
// 스크롤을 옮겨 보이는 글을 제자리에 둔다. 칸이 화면 안이나 아래에서 시작하면 그 위(표지·제목·조작 단추·탭)는 원래 움직이지 않는다.
function fillKeep(el, html) {
  if (!el) return;
  const top = view.getBoundingClientRect().top, r0 = el.getBoundingClientRect();
  el.innerHTML = html;
  if (r0.top < top) view.scrollTop += el.getBoundingClientRect().height - r0.height;
}
function showStory(msg) {
  const box = $("#story-text"); if (!box || !story.data) return;
  const done = story.data.stories[story.style];
  const info = story.data.styles.find(x => x.key === story.style) || {};
  if ($("#sp-style-name")) $("#sp-style-name").textContent = info.name || "";
  const make = $("#sp-make");
  if (make) {
    make.textContent = story.busy ? "쓰는 중…" : story.style === "lyrics" ? (done ? "가사 해설 다시 만들기" : "가사 해설 만들기")
      : done ? "다시 만들기" : "한국어 해설 만들기";
    make.disabled = story.busy || !story.data.ai.ready;
    // 꺼진 단추를 누르면 알릴 까닭(0.5.9)
    make.dataset.why = story.busy ? "해설을 쓰는 중입니다" : story.data.ai.ready ? "" : story.data.ai.off ? story.data.ai.why || "AI 해설이 꺼져 있습니다" : `AI 해설을 아직 쓸 수 없습니다: ${story.data.ai.why || ""}`;
  }
  if (msg) box.innerHTML = msg;
  else if (done) box.innerHTML = storyParas(done.text) +
    `<div class="muted story-meta">${esc(done.name)} · ${esc(modelName(done.model))}${done.via ? ` · ${esc(done.via)}` : ""} · ${fmtDate(done.at)} · 사실은 MusicBrainz 자료 밖이면 확인이 필요합니다</div>`;
  else box.innerHTML = `<div class="muted">${story.data.ai.ready ? "«한국어 해설 만들기»를 누르면 여기에 나옵니다." : "AI 해설을 쓸 수 있게 되면 여기에 나옵니다(설정 › 서비스)."}</div>`;
}
async function writeStory(refresh) {
  if (story.busy || !story.key) return;
  const key = story.key, style = story.style;
  story.busy = true;
  showStory(`<div class="muted"><span class="spin"></span> 해설을 쓰는 중… (한 편에 30초~1분쯤 걸립니다)</div>`);
  try {
    const r = await api("/api/story/write", { key, style, refresh });
    if (story.key === key) {
      story.data.stories[style] = r;
      const chip = document.querySelector(`[data-story-style="${style}"]`);
      if (chip && !chip.textContent.endsWith("✓")) chip.textContent += " ✓";
    }
    story.busy = false;
    if (story.key === key && story.style === style) showStory();
  } catch (e) {
    story.busy = false;
    if (story.key === key && story.style === style) showStory(`<div style="color:var(--red)">${esc(e.message)}</div>`);
  } finally { story.busy = false; }
}

// 아티스트 약력 · 앨범 정보 · 트랙 크레딧. 위키백과 글은 탭을 열 때 가져온다.
// 아티스트 약력은 한국어·영어 글이 없으면 다른 나라 위키백과 글을 옮겨 보여 준다(app/story.py 의 LANG_NAME 과 같은 목록)
const WIKI_LANG = { ko: "한국어", en: "영어", it: "이탈리아어", de: "독일어", fr: "프랑스어", es: "스페인어", ja: "일본어", no: "노르웨이어",
  sv: "스웨덴어", da: "덴마크어", nl: "네덜란드어", pt: "포르투갈어", pl: "폴란드어", fi: "핀란드어" };
const WIKI_NOTE = lang => `위키백과(${WIKI_LANG[lang] || lang}) · <a href="https://creativecommons.org/licenses/by-sa/4.0/deed.ko" target="_blank" rel="noopener">CC BY-SA 4.0</a>`;
function wikiHTML(text) {
  // «== 소제목 ==» 줄은 제목으로, 나머지는 문단으로
  return text.split(/\n+/).map(x => x.trim()).filter(Boolean).map(line => {
    const m = line.match(/^(={2,})\s*(.+?)\s*=+$/);
    return m ? `<h${Math.min(m[1].length + 1, 5)} class="wiki-h">${esc(m[2])}</h${Math.min(m[1].length + 1, 5)}>` : `<p>${esc(line)}</p>`;
  }).join("");
}
// 글이 없어 건너뛴 앞사람들(passed)과, 밴드 글 대신 이끄는 사람의 글을 보이는 까닭(of)
function passedHTML(d) {
  return `${d.passed && d.passed.length ? `<p class="muted sp-small">${d.passed.map((p, i, all) => {
        const last = i === all.length - 1;
        return `«${esc(p.name)}»${p.why === "many" ? `의 경우 같은 이름의 아티스트가 ${last ? "여럿이라" : "여럿이고"}` : `의 글은 위키백과에 ${last ? "없어" : "없고"}`}`;
      }).join(", ")}, ${d.of ? "곡에 함께 이름이 있는 다음 아티스트를 봅니다." : `곡에 함께 이름이 있는 ${esc(d.name || "")}의 글을 보여 줍니다.`}</p>` : ""}
      ${d.of ? `<p class="muted sp-small">«${esc(d.of)}»의 글은 위키백과에 없어, 밴드를 이끄는 ${esc(leadName(d))}의 글을 보여 줍니다.</p>` : ""}`;
}
const leadName = d => (d.of && d.name !== d.of && d.name) || d.title || (d.notes && d.notes[0] ? d.notes[0].name : "") || "";
function wikiBlock(d, heading, note = "", kind = "아티스트") {
  const body = d.text_ko || d.text;
  const src = d.text_ko ? `${WIKI_NOTE(d.lang || "en")} · ${esc(modelName(d.model))} 번역${d.via ? ` · ${esc(d.via)}` : ""}` : WIKI_NOTE(d.lang);
  const links = Object.entries(d.urls || { [d.lang]: d.url }).map(([l, u]) =>
    `<a href="${esc(u)}" target="_blank" rel="noopener">${l === "en" ? "English Wikipedia" : `${esc(WIKI_LANG[l] || l)} 위키백과`}</a>`).join("");
  return `<div class="wiki-main">
      <h2 class="wiki-title">${esc(heading)}</h2>
      ${note}
      ${passedHTML(d)}
      ${notesHTML(d.notes)}
      ${(d.notes || []).length ? `<h3 class="wiki-h">위키백과</h3>` : ""}
      ${d.sure === false ? `<p class="muted sp-small">이름만으로 찾은 글입니다. 다른 ${kind}일 수 있으니 확인이 필요합니다.</p>` : ""}
      ${d.why_en ? `<p class="muted sp-small">${esc(d.why_en)}</p>` : ""}
      <div class="story-text wiki-text">${wikiHTML(body)}</div>
      <div class="muted sp-foot">${src} · 글 «<a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.title)}</a>»</div>
    </div>
    <div class="wiki-side">
      {{SIDE}}
      <div class="wiki-links"><div class="wiki-side-h">원문</div>${links}</div>
    </div>`;
}
// 사람 노트만 보이는 약력(0.5.12): 노트에 «위키백과도 함께»가 없거나 위키백과 글을 못 냈을 때. 못 낸 까닭(wiki_why)은 아래에 한 줄
const wikiWhy = d => d.wiki_why ? `<p class="muted sp-small">${/위키백과/.test(d.wiki_why) ? "" : "위키백과: "}${esc(d.wiki_why)}</p>` : "";
function noteBlock(d, heading, note) {
  return `<div class="wiki-main wiki-wide">
      <h2 class="wiki-title">${esc(heading)}</h2>
      ${note}
      ${passedHTML(d)}
      ${notesHTML(d.notes)}
      ${wikiWhy(d)}
    </div>`;
}
const kvRows = rows => rows.filter(r => r[1]).map(r => `<div>${esc(r[0])}</div><div>${esc(String(r[1]))}</div>`).join("");
// MusicBrainz 에서 못 찾은 곡(12-14): 가진 것(파일 태그·받아 둔 Discogs)으로 채운 줄. 줄마다 출처를 작게 적는다.
// 첫 화면은 서버가 밖에 묻지 않고 만든 줄이다. 더 채울 것이 있으면(more) 한 번 더 물어 바꾼다.
const srcTag = src => `<span class="src-tag">${esc(src)}</span>`;
const STORY_WAIT = "곡이 자리 잡으면 불러옵니다";       // 곡이 시작하고 5초 동안 아직 안 받은 자리(storyLater)
function fillFactsHTML(fill) {
  const rows = (fill && fill.facts) || [];
  return rows.length ? `<div class="sp-fill-h">다른 곳에 적힌 곡 정보</div>
    <div class="kv sp-kv">${rows.map(([k, v, src]) => `<div>${esc(k)}</div><div>${esc(v)} ${srcTag(src)}</div>`).join("")}</div>` : "";
}
// 받아 둔 것으로 채운 줄 다음에 더 채울 것이 있으면(more, 0.5.0): 밖(Apple 공개 검색·Discogs)에 한 번 더 묻는다. 곡이 막 시작했으면 기다린다.
// 옛 서버(/api/story/fill 없음)는 more 를 주지 않아 부르지 않는다
async function loadFill(key) {
  let r;
  try { r = await api(`/api/story/fill?key=${key}&auto=1`, undefined, { still: () => story.key === key && !!story.data }); } catch (e) { return; }
  if (story.key !== key || !story.data) return;
  if (r.wait) { storyLater("fill", key, r.wait, () => loadFill(key)); return; }
  story.data.fill = r;
  const box = $("#sp-fillfacts"); if (box) { box.classList.remove("sp-pending"); fillKeep(box, fillFactsHTML(r)); }
  if (story.tab === "credits") fillKeep($("#sp-more-body"), moreHTML("credits"));
}
// 여럿이 함께한 곡의 나머지 사람들·두 번째 작곡가(12-14): 이름 + 글의 첫 문단 + 원문 링크, 눌러 펼치면 전체.
// 첫 사람 글을 받은 뒤 서버에 한 사람씩 묻는다(who=자리). 못 찾은 사람은 이름과 «찾지 못했습니다»를 흐리게.
function otherHTML(o) {
  const d = o.info, head = `<h3 class="wo-name">${esc((d && d.name) || o.name || "이름 없음")}</h3>`;
  if (!d) return `<div class="wo wo-wait">${head}<div class="muted sp-small">${o.wait ? STORY_WAIT : "위키백과에서 찾는 중입니다."}</div></div>`;
  if (!d.found) return `<div class="wo wo-none">${head}<div class="muted sp-small">${d.why === "many" ? "같은 이름의 음악가가 여럿이라 고르지 않았습니다." : d.why === "none" ? "찾지 못했습니다." : esc(d.why || "찾지 못했습니다.")}</div></div>`;
  const mine = notesHTML(d.notes);                       // 내 노트(0.5.12)가 먼저, 위키백과 글은 그 아래
  const lead = d.of ? `<p class="muted sp-small">«${esc(d.of)}»의 글은 위키백과에 없어, 밴드를 이끄는 ${esc(d.title || leadName(d))}의 글을 보여 줍니다.</p>` : "";
  if (mine && !d.text && !d.text_ko) return `<div class="wo">${head}${lead}${mine}${wikiWhy(d)}</div>`;
  const lines = (d.text_ko || d.text || "").split(/\n+/).map(x => x.trim()).filter(Boolean);
  const at = Math.max(0, lines.findIndex(x => !/^={2,}/.test(x))), rest = lines.slice(at + 1).join("\n");
  const src = d.text_ko ? `${WIKI_NOTE(d.lang || "en")} · ${esc(modelName(d.model))} 번역` : WIKI_NOTE(d.lang);
  const facts = (d.facts || []).filter(r => r[1]).map(r => `<span>${esc(r[0])} ${esc(r[1])}</span>`).join("");
  return `<div class="wo">${head}
    ${mine ? `${mine}<h4 class="wiki-h">위키백과</h4>` : ""}
    ${facts ? `<div class="wo-facts">${facts}</div>` : ""}
    ${lead}
    ${d.sure === false ? `<p class="muted sp-small">이름만으로 찾은 글입니다. 다른 사람일 수 있으니 확인이 필요합니다.</p>` : ""}
    ${d.why_en ? `<p class="muted sp-small">${esc(d.why_en)}</p>` : ""}
    <div class="story-text wiki-text"><p>${esc(lines[at] || "")}</p></div>
    ${rest ? `<details class="wo-more"><summary>전체 보기</summary><div class="story-text wiki-text">${wikiHTML(rest)}</div></details>` : ""}
    <div class="muted sp-foot">${src} · 글 «<a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.title)}</a>»</div>
  </div>`;
}
function othersHTML(tab, d) {
  if (!d.others || !d.others.length) return "";
  return `<div class="wiki-others"><h3 class="wo-h">${tab === "composer" ? "함께 적힌 작곡가" : "함께한 음악가"}</h3>
    ${d.others.map(o => `<div id="sp-o-${tab}-${o.i}">${otherHTML(o)}</div>`).join("")}</div>`;
}
async function loadOthers(tab, key, d, auto = false) {
  for (const o of d.others || []) {
    if (o.info) continue;
    let r;
    try { r = await api(`/api/story/${tab}?key=${key}&who=${o.i}${auto ? "&auto=1" : ""}`, undefined, { still: () => story.key === key && story.more[tab] === d }); }
    catch (e) { r = { found: false, why: e.message }; }
    if (story.key !== key || story.more[tab] !== d) return;      // 곡이 바뀌었거나 새로 받았다
    if (r.wait) {                                                 // 곡이 막 시작했다: 나머지 사람은 그 뒤에 받는다
      o.wait = true;
      fillKeep(document.getElementById(`sp-o-${tab}-${o.i}`), otherHTML(o));
      storyLater(`others-${tab}`, key, r.wait, () => { if (story.more[tab] === d) loadOthers(tab, key, d, true); });
      return;
    }
    o.info = r;
    fillKeep(document.getElementById(`sp-o-${tab}-${o.i}`), otherHTML(o));
  }
}
// ── 사람 노트 시작 (0.5.12): 약력 자리의 «내 노트 · 책에서» — 내가 읽은 책에서 모은 아티스트·작곡가·책 속 인물 노트.
// 서버(app/notes.py show)가 노트마다 준다: {type, name, of(제 노트가 없는 밴드 이름 — 이끄는 사람의 노트를 대신 보일 때),
// name_ko, role, era, memo, url, glance:[{text, page}], now:[항목 + mark], books:[{book,
// author, desc:[{text, page}], items:[항목], recs}], folds:[{title, groups:[{title, items}]}]}. 항목은 {kind, title, sub, book, text, page, rec, albums, album_id,
// songs(한 줄에 늘어놓은 곡들 [{title, page, album_id}])}.
// 차례: 내 메모 → 지금 듣는 곡·음반 → 한눈에 → 책마다 설명·항목(여섯이 넘으면 «더 보기») → 접힌 묶음(생애·작품 …) → 옵시디언 링크.
// 글 속의 **굵게**만 굵게 그리고 나머지는 모두 이스케이프한다. inBox: 사람 화면(제목은 바깥에 있다).
// tests/notes_html_check.cjs 가 이 사이를 떼어 시험한다(esc 만 쓴다).
const NOTE_ITEMS = 6;
function notesHTML(notes, inBox = false) {
  if (!notes || !notes.length) return "";
  const rich = s => esc(s || "").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
  const page = p => p ? ` <span class="muted sp-small">· ${esc(p)}</span>` : "";
  const link = (id, html) => id ? `<a href="#/album/${encodeURIComponent(id)}">${html}</a>` : html;
  const mark = { album: ["《", "》"], song: ["«", "»"] };
  const item = it => {
    const q = mark[it.kind] || ["", ""];
    const head = `${it.mark ? `<span class="pn-now">지금 듣는 ${it.mark === "song" ? "곡" : "음반"}</span>` : ""}${
      it.title ? `<b>${link(it.album_id, `${q[0]}${esc(it.title)}${q[1]}`)}</b>` : ""}${
      it.book ? ` <span class="muted sp-small">『${esc(it.book)}』</span>` : ""}${it.sub ? ` <span class="muted sp-small">${esc(it.sub)}</span>` : ""}`;
    const recs = (it.albums || []).map(a => `${link(a.album_id, `《${esc(a.title)}》`)}${a.year ? ` ${esc(a.year)}` : ""}`).join(" · ");
    return `<div class="book-item pn-item">
      ${head ? `<div class="book-head">${head}${page(it.page)}</div>` : ""}
      ${it.text ? `<div class="story-text wiki-text">${rich(it.text)}${(it.songs || []).length ? `: ${
        it.songs.map(s => `${link(s.album_id, `«${esc(s.title)}»`)}${s.page ? ` <span class="muted sp-small">${esc(s.page)}</span>` : ""}`).join(" · ")}` : ""}${
        head ? "" : page(it.page)}</div>` : ""}
      ${it.rec ? `<div class="sp-small book-note"><span class="muted">책의 추천 녹음</span>${recs ? ` ${recs}` : ""}</div>` : ""}</div>`;
  };
  const para = p => `<p>${rich(p.text)}${page(p.page)}</p>`;
  const one = n => {
    let left = NOTE_ITEMS;
    const book = b => {
      const show = b.items.slice(0, left), rest = b.items.slice(show.length);
      left -= show.length;
      return `${b.book ? `<h4 class="wiki-h">『${esc(b.book)}』${b.author ? ` <span class="muted sp-small">${esc(b.author)}</span>` : ""}</h4>` : ""}
      ${b.desc.length ? `<div class="story-text wiki-text">${b.desc.map(para).join("")}</div>` : ""}
      ${show.map(item).join("")}
      ${rest.length ? `<details class="wo-more"><summary>더 보기 (${rest.length}개)</summary>${rest.map(item).join("")}</details>` : ""}
      ${b.recs ? `<div class="muted sp-small book-note">${b.items.length ? "이 밖에 " : ""}책의 추천 녹음에 오른 곡이 ${b.recs}곡 있습니다.</div>` : ""}`;
    };
    const fold = f => `<details class="book-group"><summary class="wiki-h">${esc(f.title)} <span class="muted sp-small">${
      f.groups.reduce((k, g) => k + g.items.length, 0)}개</span></summary>
      ${f.groups.map(g => `${g.title ? `<h5 class="wiki-h">${esc(g.title)}</h5>` : ""}${g.items.map(item).join("")}`).join("")}</details>`;
    const meta = [n.name_ko, n.role, n.era].filter(Boolean).map(esc).join(" · ");
    return `<div class="pn">
      ${notes.length > 1 ? `<h4 class="wiki-h">${n.type === "composer" ? "작곡가 노트" : "아티스트 노트"}</h4>` : ""}
      ${meta ? `<div class="muted sp-small">${meta}</div>` : ""}
      ${n.memo ? `<div class="pn-memo"><div class="pn-tag">내 메모</div><div class="story-text wiki-text">${
        n.memo.split(/\n{2,}/).map(p => `<p>${rich(p).replace(/\n/g, "<br>")}</p>`).join("")}</div></div>` : ""}
      ${n.now.map(item).join("")}
      ${n.glance.length ? `<div class="story-text wiki-text">${n.glance.map(para).join("")}</div>` : ""}
      ${n.books.map(book).join("")}
      ${n.folds.map(fold).join("")}
      ${n.url ? `<div class="muted sp-foot"><a href="${esc(n.url)}">옵시디언에서 열기</a></div>` : ""}</div>`;
  };
  const lead = notes[0].of ? `<p class="muted sp-small">«${esc(notes[0].of)}»의 노트는 없어, 밴드를 이끄는 ${esc(notes[0].name)}의 노트를 보여 줍니다.</p>` : "";
  return `${inBox ? "" : `<h3 class="wiki-h">내 노트 · 책에서</h3>`}${lead}${notes.map(one).join("")}`;
}
// ── 사람 노트 끝
// ── ECM 시작 (0.5.17): 앨범 정보 맨 위의 «ECM 공식 정보» — ecmrecords.com 의 음반 페이지에서 받아 둔 것(app/ecm.py).
// E: {title, artist, catno, released, original_release, recorded, people:[{name, role}], tracks:[{disc, no, title, by, length, work}],
// text(영어 소개 글), text_ko, model, via, why_en, url}. 없으면 빈 글. 소개 글이 없는 음반은 사실 줄부터 보인다.
// tests/ecm_html_check.cjs 가 이 사이를 떼어 시험한다(esc·modelName 만 쓴다).
function ecmHTML(E) {
  if (!E) return "";
  const kv = rows => rows.filter(r => r[1]).map(r => `<div>${esc(r[0])}</div><div>${esc(r[1])}</div>`).join("");
  const link = `<a href="${esc(E.url)}" target="_blank" rel="noopener">ecmrecords.com에서 보기</a>`;
  const text = E.text_ko || E.text || "";
  const by = !text ? "" : E.text_ko ? `영어 소개 글을 옮김 · ${esc(modelName(E.model))} 번역${E.via ? ` · ${esc(E.via)}` : ""} · ` : "";
  const first = E.original_release && E.original_release !== E.released ? E.original_release : "";
  const facts = kv([["음반", [E.artist, E.title].filter(Boolean).join(" — ")], ["음반 번호", E.catno], ["발매", E.released || E.original_release],
    ["최초 발매", E.released ? first : ""], ["녹음", E.recorded]]);
  const people = kv((E.people || []).map(p => [p.name, p.role || "—"]));
  const T = E.tracks || [], discs = T.some(t => t.disc !== T[0].disc);
  let disc = null, work = "";
  const rows = T.map(t => {
    let head = "";
    if (discs && t.disc !== disc) { head += `<div class="disc-head">CD ${esc(t.disc)}</div>`; work = ""; }
    disc = t.disc;
    if ((t.work || "") !== work) { work = t.work || ""; if (work) head += `<div class="ecm-work">${esc(work)}</div>`; }
    return `${head}<div class="ecm-track"><div class="muted">${esc(t.no)}</div><div>${esc(t.title)}${
      t.by ? ` <span class="muted sp-small">${esc(t.by)}</span>` : ""}</div><div class="muted">${esc(t.length)}</div></div>`;
  }).join("");
  return `<div class="ecm-box"><h3 class="wiki-h">ECM 공식 정보</h3>
      ${E.why_en ? `<p class="muted sp-small">${esc(E.why_en)}</p>` : ""}
      ${text ? `<div class="story-text wiki-text alt-notes">${esc(text)}</div>` : ""}
      <div class="kv wiki-kv alt-kv ecm-kv">${facts}</div>
      ${people ? `<h4 class="wiki-h">연주자</h4><div class="kv wiki-kv alt-kv ecm-people">${people}</div>` : ""}
      ${rows ? `<details class="book-group"><summary class="wiki-h">곡과 작곡가 <span class="muted sp-small">${T.length}곡</span></summary>${rows}</details>` : ""}
      <div class="muted sp-foot">${by}출처 ${link}</div></div>`;
}
// ── ECM 끝
function moreHTML(tab) {
  const data = story.data, s = data.song, mb = data.mb || {};
  if (tab === "credits") {
    const tc = mb.track_credits;
    const list = rows => rows.map(([role, names]) => names.map((n, i) =>
      `<div class="cr-role">${i ? "" : esc(role)}</div><div class="cr-name"><a href="${whoHref(n)}">${esc(n)}</a></div>`).join("")).join("");
    const only = mb.album_match === false;
    const F = (data.fill && data.fill.credits) || [];
    const fillCr = F.length ? `<div class="cr-list cr-fill">${F.map(([role, v, src]) =>
        `<div class="cr-role">${esc(role)}</div><div class="cr-name">${nameLinks(v)} ${srcTag(src)}</div>`).join("")}</div>
      <p class="muted sp-small">MusicBrainz 대신 곡 정보에 적힌 값을 보여 줍니다. 이름 옆의 작은 글자가 출처입니다.</p>` : "";
    const fromMb = !mb.found ? `<div class="muted sp-small">${esc(mb.why || "MusicBrainz에서 이 곡을 찾지 못했습니다")}</div>${fillCr}`
      : !tc ? `<div class="muted">크레딧을 다시 읽는 중입니다. 화면을 다시 열어 보세요.</div>`
      : `${only ? `<p class="muted sp-small">이 앨범에 실린 녹음은 찾지 못했습니다. 다른 음반의 같은 곡에서 가져온 크레딧이라 연주자·제작진이 다를 수 있습니다.</p>` : ""}
      <div class="cr-list">${list(tc.played)}</div>
      ${tc.made.length ? `<h3 class="cr-h">제작</h3><div class="cr-list">${list(tc.made)}</div>` : ""}
      ${tc.played.length <= 1 && !tc.made.length ? `<p class="muted sp-small">MusicBrainz에 이 녹음의 연주자·제작진이 적혀 있지 않습니다.</p>` : ""}
      <div class="muted sp-foot">출처: <a href="${esc(mb.url)}" target="_blank" rel="noopener">MusicBrainz</a></div>`;
    // Discogs: 음반 단위 크레딧·레이블. MusicBrainz 가 못 찾은 음반을 메운다. 토큰이 있을 때만 묻는다.
    const g = story.more.discogs;
    const dc = !g ? `<div class="muted sp-small">Discogs에서 찾는 중입니다.</div>`
      : g.error ? `<div class="muted sp-small">${esc(g.error)}</div>`
      : !g.found ? `<div class="muted sp-small">${esc(g.why || "Discogs에서 찾지 못했습니다")}</div>`
      : `<div class="kv cr-kv">${kvRows([["음반", [g.artist, g.title].filter(Boolean).join(" – ")], ["발매", [g.released || g.year, g.country].filter(Boolean).join(" · ")],
          ["레이블", (g.labels || []).join(", ")], ["형식", (g.formats || []).join(" / ")], ["장르", (g.genres || []).join(", ")]])}</div>
        ${g.track_credits.played.length ? `<div class="cr-list">${list(g.track_credits.played)}</div>` : ""}
        ${g.track_credits.made.length ? `<h3 class="cr-h">제작</h3><div class="cr-list">${list(g.track_credits.made)}</div>` : ""}
        ${!g.track_credits.played.length && !g.track_credits.made.length ? `<p class="muted sp-small">Discogs에 이 음반의 크레딧이 적혀 있지 않습니다.</p>` : ""}
        <p class="muted sp-small">${g.on_track ? "이 곡에 적힌 크레딧과 음반 전체 크레딧을 함께 보여 줍니다." : "음반 전체에 적힌 크레딧입니다. 곡마다 다를 수 있습니다."} 같은 음반의 여러 판 가운데 하나를 골랐습니다.</p>
        <div class="muted sp-foot">출처: <a href="${esc(g.url)}" target="_blank" rel="noopener">Discogs</a></div>`;
    // 한 곳만 보여 준다: Discogs 에 크레딧이 있으면 Discogs, 없으면 MusicBrainz.
    const dgHas = g && g.found && (g.track_credits.played.length || g.track_credits.made.length);
    const body = !g ? `<div class="muted sp-small">${story.wait.discogs ? STORY_WAIT : "크레딧을 찾는 중입니다."}</div>` : dgHas ? dc : fromMb;
    return `<h2 class="wiki-title">트랙 크레딧</h2>${body}`;
  }
  // early(0.5.12): 곡이 막 시작해 위키백과는 아직이지만 내 노트는 있다 — 노트를 먼저 보이고, 곡이 자리 잡으면 다시 받은 것으로 바꾼다
  const d = story.more[tab] || (story.wait[tab] && story.early[tab]);
  if (!d && story.wait[tab]) return `<div class="muted">${STORY_WAIT}</div>`;
  if (!d) return `<div class="muted">${tab === "album" ? "앨범 정보를 찾는 중입니다" : `위키백과에서 ${tab === "composer" ? "작곡가" : "아티스트"} 글을 찾는 중입니다`}. 영어 글은 한국어로 옮기느라 1분쯤 걸립니다.</div>`;
  if (d.error) return `<div style="color:var(--red)">${esc(d.error)}</div>`;
  if (tab === "artist" || tab === "composer") {
    if (!d.found) return `<div class="muted">${esc(d.why || "찾지 못했습니다")}</div>`;
    // 작곡가 탭: 작곡가를 어디서 알았는지 적는다(MusicBrainz 작곡 크레딧이면 확실, 곡 정보의 이름이면 이름으로 찾은 것)
    const note = tab !== "composer" ? "" : `<p class="muted sp-small">${d.from === "mb" ? "MusicBrainz의 작곡 크레딧에 적힌 작곡가입니다."
      : `${esc(d.from_tag || "곡 정보")}에 적힌 작곡가 이름으로 찾았습니다.`}</p>`;
    const name = d.name || (tab === "artist" ? s.artist : "") || "";
    if (d.notes && !d.text && !d.text_ko) return noteBlock(d, name, note) + othersHTML(tab, d);
    return wikiBlock(d, name, note, tab === "composer" ? "작곡가" : "아티스트")
      .replace("{{SIDE}}", () => d.facts && d.facts.length ? `<div class="kv wiki-kv">${kvRows(d.facts)}</div>` : "") + othersHTML(tab, d);
  }
  const L = d.local || {}, R = d.release || {};
  const A = d.alt || {}, T = A.tags || {}, G = A.discogs, N = A.note, E = A.ecm;
  const official = ecmHTML(E);                // ECM 공식 정보(0.5.17): 있으면 제목 바로 아래, 다른 모든 것보다 먼저
  const label = T.label || (N && N.label) || (G && (G.labels || [])[0]) || "";
  const genres = (T.genres && T.genres.length ? T.genres : (G && G.genres) || []).slice(0, 5).join(", ");
  const side = `<div class="kv wiki-kv">${kvRows([
    ["길이", L.seconds ? `${Math.round(L.seconds / 60)}분 · ${L.tracks}곡` : ""],
    ["형식", L.format || ""],
    ["발매", R.date || L.year || s.year || (G && (G.released || G.year)) || ""],
    ["최초 발매", R.first || ""],
    ["종류", R.type || ""],
    ["레이블", label],
    ["음반 번호", T.catalog || (E && E.catno) || (G && (G.catnos || []).length ? `${G.catnos[0]} (Discogs)` : "")],
    ["장르", genres],
    ["나라", (G && G.country) || ""],
    ["추가한 날", L.added_at ? fmtDate(L.added_at) : ""]])}</div>`;
  if (!d.found) {
    // 위키백과 글이 없을 때: Discogs → 내 CD 노트 → 파일 태그 순으로 있는 것을 출처와 함께 보여 준다
    const parts = [];
    if (G) parts.push(`<h3 class="wiki-h">Discogs에 적힌 음반 정보</h3>
      <div class="kv wiki-kv alt-kv">${kvRows([["음반", [G.artist, G.title].filter(Boolean).join(" — ")], ["발매", G.released || G.year || ""],
        ["나라", G.country || ""], ["레이블", (G.labels || []).join(" · ")], ["형식", (G.formats || []).join(" · ")],
        ["장르", (G.genres || []).join(", ")]])}</div>
      ${G.notes ? `<div class="story-text wiki-text alt-notes">${esc(G.notes)}</div>` : ""}
      <div class="muted sp-foot">출처 <a href="${esc(G.url)}" target="_blank" rel="noopener">Discogs</a> · 같은 음반의 다른 판일 수 있습니다</div>`);
    if (N) parts.push(`<h3 class="wiki-h">내 CD 노트${N.section ? ` — ${esc(N.section)}` : ""}</h3>
      ${N.excerpt ? `<div class="story-text wiki-text alt-notes">${esc(N.excerpt)}</div>` : `<div class="muted sp-small">노트에 감상·리뷰 글은 아직 없습니다.</div>`}
      <div class="muted sp-foot">출처 옵시디언 «${N.url ? `<a href="${esc(N.url)}">${esc(N.title)}</a>` : esc(N.title)}»${N.shelf ? ` · 보관 ${esc(N.shelf)}` : ""}</div>`);
    if (!G && !N && (T.label || T.catalog || T.genres))
      parts.push(`<div class="muted sp-small">파일 태그${T.catalog_from === "폴더 이름" ? "와 폴더 이름" : ""}에서 읽은 정보를 오른쪽에 적었습니다.</div>`);
    const why = `<div class="muted sp-small">${esc(d.why || "앨범 글을 찾지 못했습니다")}${A.discogs_why ? ` · ${esc(A.discogs_why)}` : ""}${A.ecm_why ? ` · ${esc(A.ecm_why)}` : ""}</div>`;
    return `<div class="wiki-main"><h2 class="wiki-title">${esc(d.title || s.album || "")}</h2>
      ${official}
      ${parts.length || official ? parts.join("") + why : `<div class="muted">${esc(d.why || "앨범 글을 찾지 못했습니다")}</div>${A.discogs_why ? `<div class="muted sp-small">${esc(A.discogs_why)}</div>` : ""}${A.ecm_why ? `<div class="muted sp-small">${esc(A.ecm_why)}</div>` : ""}
      <p class="muted sp-small">위키백과·Discogs·CD 노트에 있는 것만 보여 줍니다.</p>`}</div>
    <div class="wiki-side">${side}</div>`;
  }
  return wikiBlock(d, d.title || s.album || "", official ? `${official}<h3 class="wiki-h">위키백과</h3>` : "").replace("{{SIDE}}", () => side);
}
// auto: 화면이 저절로 연 탭(곡 이야기를 그릴 때·기다린 뒤 다시). 사람이 누른 탭은 곡이 막 시작했어도 바로 받는다.
async function pickStoryTab(tab, auto = false) {
  story.tab = tab;
  document.querySelectorAll("[data-story-tab]").forEach(b => b.classList.toggle("on", b.dataset.storyTab === tab));
  const body = $("#sp-more-body"); if (!body || !story.data) return;
  body.className = tab === "credits" ? "sp-credits" : "wiki";
  fillKeep(body, moreHTML(tab));
  const what = tab === "credits" ? "discogs" : tab;      // 크레딧 탭은 Discogs 결과를 뒤에 덧붙인다
  if (story.more[what]) return;
  const key = story.key;
  let d;
  // 느린 줄(0.5.7)에서 기다리는 사이 곡이 바뀌었으면 보내지 않는다(다른 탭으로 옮긴 것은 보낸다 — 받은 글은 story.more 에 둔다)
  try { d = await api(`/api/story/${what}?key=${key}${auto ? "&auto=1" : ""}`, undefined, { still: () => story.key === key }); } catch (e) { d = { error: e.message }; }
  if (story.key !== key) return;
  if (d.wait) {                                           // 곡이 막 시작했다: 자리만 두고 그 뒤에 다시 받는다
    story.wait[what] = true;
    if (d.notes) { (d.others || []).forEach(o => { o.wait = true; }); story.early[what] = d; }
    if (story.tab === tab) fillKeep($("#sp-more-body"), moreHTML(tab));
    storyLater(`tab-${what}`, key, d.wait, () => { if (story.tab === tab && !story.more[what]) pickStoryTab(tab, true); });
    return;
  }
  delete story.wait[what];
  if (!d.error || what === "discogs") story.more[what] = d;
  if (story.tab === tab) fillKeep($("#sp-more-body"), d.error && what !== "discogs" ? `<div style="color:var(--red)">${esc(d.error)}</div>` : moreHTML(tab));
  if ((what === "artist" || what === "composer") && d.found && d.others) loadOthers(what, key, d, auto);
}
// «곡 정보 추가 찾기»: 저장해 둔 곡 정보를 버리고 MusicBrainz·LRCLIB 에 다시 묻는다(20초쯤 걸릴 수 있다).
async function refreshStory(btn) {
  if (story.refreshing) return;
  story.refreshing = true;
  btn.disabled = true;
  btn.innerHTML = `<span class="spin"></span> 찾는 중…`;
  try {
    const d = await api("/api/story?refresh=1");
    if (parseHash().name !== "story") return;
    await drawStory(d);
    applyIcons(view);
    const r = d.refreshed || {};
    toast(!d.song ? esc(d.why) : r.after && !r.before ? "새 곡 정보를 찾았습니다"
      : r.after ? "곡 정보를 다시 받아 왔습니다" : esc((d.mb && d.mb.why) || "MusicBrainz에서 찾지 못했습니다"), !r.after, 6000);
  } catch (e) {
    toast(esc(e.message), true, 6000);
    btn.disabled = false;
    btn.textContent = "곡 정보 추가 찾기";
  } finally { story.refreshing = false; }
}
function pickStory(style) {
  story.style = style;
  document.querySelectorAll("[data-story-style]").forEach(b => b.classList.toggle("on", b.dataset.storyStyle === style));
  showStory();
}

// 끝까지 듣지 않은 줄(0.5.15): «2:10 듣고 넘김»·«2:10 듣고 멈춤». 예전 줄(ended 없음)과 거의 끝까지 들은 줄에는 붙이지 않는다.
function heardMark(h) {
  if ((h.ended !== "skip" && h.ended !== "stop") || h.listened == null || (h.length && h.length - h.listened < 5)) return "";
  return `<span class="muted hist-cut">${fmtTime(h.listened)} 듣고 ${h.ended === "skip" ? "넘김" : "멈춤"}</span>`;
}

routes.history = async () => {
  const here = routeMark();
  const d = await api("/api/history");
  if (!here()) return;
  let last = "";
  const rows = d.map(h => {
    const day = fmtDate(h.played_at).slice(0, 10);
    const head = day !== last ? `<div class="disc-head">${day}</div>` : "";
    last = day;
    const thumb = h.album_id ? coverHTML(h.album_id, h.album, 120) : coverSrcHTML("", h.album || h.title);
    return `${head}<div class="lrow"${h.album_id ? ` data-href="#/album/${h.album_id}"` : ""}>
      <div class="thumb">${thumb}</div>
      <div><div class="l1">${esc(h.title)}</div><div class="l2">${esc([h.artist || h.album_artist, h.album].filter(Boolean).join(" · "))}</div></div>
      <div class="r">${heardMark(h)}${fmtDate(h.played_at).slice(11)}</div></div>`;
  }).join("");
  view.innerHTML = `<div class="page"><h1 class="page-title">히스토리</h1><div class="page-sub">30초 넘게 들은 곡</div>
    ${rows ? `<div class="list">${rows}</div>` : `<div class="empty-state">아직 들은 곡이 없습니다.</div>`}</div>`;
};

// ---------- 추천(0.5.14, app/recommend.py) ----------
// 칸: Apple Music 보관함에서 · 내 음반에서 · 함께한 연주자를 따라 · 책이 권한 음반. 까닭은 자료에 있는 사실만(AI 없음).
// 내 음반은 «바로 재생»(data-play-album), Apple Music 보관함 곡은 data-am-play, 보관함에 없는 책 음반은 «Music 앱에서 열기»(틀지 않는다).
// «다른 것»은 그 추천을 한동안 내지 않는다. «다른 추천»은 지금 보인 것을 한 번 더 본 것으로 세고 다시 고른다.
const recWhen = t => t ? fmtDate(t).slice(0, 16) : "";
function recAmLine(am) {
  if (!am || !am.on) return "";
  const head = am.reading ? "Apple Music 보관함을 읽는 중…"
    : am.at ? `Apple Music 보관함 요약 ${recWhen(am.at)} · ${am.count.toLocaleString()}곡${am.took != null ? ` · ${am.took}초 걸림` : ""}`
    : "Apple Music 보관함 요약이 아직 없습니다";
  const tail = am.queued && !am.reading ? " · Music 앱이 재생 중이 아닐 때 읽습니다" : am.error ? ` · 지난번에 읽지 못함: ${am.error}` : "";
  return esc(head + tail);
}
function recRow(it) {
  const p = it.play || {}, c = it.cover || {};
  const thumb = c.album ? coverHTML(c.album, it.album || it.title, 120)
    : c.am ? `<div class="cover"><div class="noart">${initials(it.album || it.title)}</div><img class="am-art" alt="" data-src="/api/applemusic/art?id=${encodeURIComponent(c.am)}"></div>`
    : coverSrcHTML("", it.album || it.title);
  const act = p.album ? `<button class="icon-btn" data-play-album="${p.album}" title="바로 재생">${ic("play")}</button>`
    : p.am_track ? `<button class="icon-btn" data-am-play="${esc(JSON.stringify({ track: p.am_track }))}" title="Apple Music 으로 재생">${ic("play")}</button>`
    : p.open ? `<button class="btn small" data-rec-open="${esc(p.open)}" title="Music 앱에서 엽니다. 재생은 앱에서 누릅니다">Music 앱에서 열기</button>`
    : "";
  const sub = [it.artist, it.kind === "am" ? it.album : "", it.year, it.catalog].filter(Boolean).join(" · ");
  return `<div class="lrow rec-row" data-rec-id="${esc(it.id)}"${p.album ? ` data-href="#/album/${p.album}"` : ""}>
    <div class="thumb">${thumb}</div>
    <div><div class="l1">${esc(it.title || it.album || "")}</div>${sub ? `<div class="l2">${esc(sub)}</div>` : ""}
      <div class="l2 rec-why">${esc(it.reason || "")}</div></div>
    <div class="r rec-act">${act}<button class="icon-btn" data-rec-skip="${esc(it.id)}" title="다른 것(한동안 내지 않음)">${ic("close")}</button></div></div>`;
}
function recEmpty(s, d) {
  if (s.kind === "am") return d.am && d.am.count ? "덜 들은 곡 가운데 많이 들은 곡과 닮은 것이 없습니다." : "Apple Music 보관함 요약이 아직 없습니다. 위 «보관함 새로 읽기»를 누르면 Music 앱이 재생 중이 아닐 때 읽습니다.";
  if (s.kind === "book") return d.books && d.books.on ? "독서 요약 노트에 적힌 음반이 없거나, 모두 최근에 들었습니다."
    : d.books && d.books.set ? "독서 요약 폴더를 읽을 수 없습니다(볼트 폴더·폴더 이름을 확인해 주세요)." : "설정 › 옵시디언 «독서 요약 폴더»를 정하면 책이 권한 음반이 보입니다.";
  return "아직 고를 것이 없습니다. 많이 들은 음반이 쌓이면 보입니다.";
}
routes.recommend = async () => {
  const here = routeMark();
  let d = await api("/api/recommend");
  if (!here()) return;
  const draw = () => {
    const secs = d.sections.filter(s => s.kind !== "am" || (d.am && d.am.on));
    view.innerHTML = `<div class="page"><h1 class="page-title">추천</h1>
      <div class="page-sub">들은 기록·보관함·책에서 고릅니다. 까닭은 자료에 있는 사실만 적습니다. 최근 14일에 들은 것은 빼고, 한 아티스트는 두 개까지입니다.</div>
      <div class="toolbar"><button class="btn small" type="button" id="rec-next">${ic("refresh")}다른 추천</button>
        <label class="rec-auto"><input type="checkbox" id="rec-auto"${d.autoplay ? " checked" : ""}> 끝나면 추천 곡 이어 듣기</label>
        <div class="grow"></div>
        ${d.am && d.am.on ? `<button class="btn small" type="button" id="rec-snap"${d.am.reading ? " disabled" : ""}>Apple Music 보관함 새로 읽기</button>` : ""}</div>
      ${d.am && d.am.on ? `<div class="rec-am muted" id="rec-am">${recAmLine(d.am)}</div>` : ""}
      ${secs.map(s => `<div class="section-title">${esc(s.title)}</div><div class="rec-sub muted">${esc(s.sub)}</div>
        ${s.items.length ? `<div class="list">${s.items.map(recRow).join("")}</div>` : `<div class="rec-none muted">${esc(recEmpty(s, d))}</div>`}`).join("")}</div>`;
    applyIcons(view);
    amArtWatch(view);
    $("#rec-next").onclick = async e => {
      e.currentTarget.disabled = true;
      try { d = await api("/api/recommend/next", {}); if (here()) draw(); } catch (err) { toast(esc(err.message), true); }
    };
    $("#rec-auto").onchange = async e => {
      const on = e.currentTarget.checked;
      try {
        const r = await api("/api/recommend/autoplay", { on });
        d.autoplay = r.autoplay;
        toast(r.autoplay ? "대기열이나 Apple Music 이 저절로 끝나면 추천 곡을 이어 틉니다" : "끝나면 추천 곡 이어 듣기를 껐습니다");
      } catch (err) { e.currentTarget.checked = !on; toast(esc(err.message), true); }
    };
    const snap = $("#rec-snap");
    if (snap) snap.onclick = async () => {
      snap.disabled = true;
      try {
        const r = await api("/api/recommend/snapshot", {});
        d.am = { ...d.am, ...r.am };
        $("#rec-am").innerHTML = recAmLine(d.am);
        toast("Music 앱이 재생 중이 아니면 곧 읽습니다. 보관함이 크면 몇 분 걸릴 수 있습니다");
      } catch (err) { snap.disabled = false; toast(esc(err.message), true); }
    };
    view.querySelectorAll("[data-rec-skip]").forEach(b => b.onclick = async e => {
      e.stopPropagation();
      const row = b.closest(".rec-row");
      try { await api("/api/recommend/skip", { id: b.dataset.recSkip }); row.classList.add("rec-gone"); setTimeout(() => row.remove(), 250); }
      catch (err) { toast(esc(err.message), true); }
    });
    view.querySelectorAll("[data-rec-open]").forEach(b => b.onclick = async e => {
      e.stopPropagation();
      b.disabled = true;
      try { await api("/api/recommend/open", { url: b.dataset.recOpen }); toast("Music 앱에서 열었습니다. 재생은 앱에서 눌러 주세요"); }
      catch (err) { toast(esc(err.message), true); }
      finally { b.disabled = false; }
    });
  };
  draw();
};

// 곡 넘김 기록 칸(설정 › 오디오). 곡 사이를 재생 엔진이 어떻게 이었는지(app/transitions.py).
// gapless: 같은 레이트라 엔진이 틈 없이 이음 · rate: 레이트가 달라 장치 레이트를 바꾼 뒤 이음(그동안 멈춤)
// skip: 사람이 넘김 · reload: 대기열 손질로 엔진에 다시 넣음(장치를 놓았다 다시 잡아 짧게 끊김)
const KIND = { gapless: ["틈 없이", "var(--green)"], rate: ["레이트 바꿈", "var(--amber)"], skip: ["넘김", "var(--muted)"], reload: ["다시 넣음", "var(--amber)"] };
const trFmt = f => !f ? "" : [f.rate ? `${f.rate / 1000}k` : "", f.bits ? `${f.bits}bit` : "", f.codec || ""].filter(Boolean).join(" ") || "?";
function transitionsBox(tr) {
  if (!tr) return "";
  const sm = tr.summary, k = x => KIND[x.kind] || [x.kind, "var(--muted)"];
  const rows = tr.items.slice(0, 15).map(x => `<div class="lrow" style="grid-template-columns:52px 1fr auto">
      <div class="r" style="padding:0">${fmtDate(x.at).slice(11)}</div>
      <div><div class="l1" style="font-weight:500">${esc(x.from)} → ${esc(x.to)}</div>
        ${x.from_fmt || x.to_fmt ? `<div class="l2">${esc(`${trFmt(x.from_fmt) || "?"} → ${trFmt(x.to_fmt) || "?"}`)}</div>` : ""}
        ${x.why || x.underruns ? `<div class="l2">${esc([x.why, x.underruns ? `언더런 ${x.underruns}번` : ""].filter(Boolean).join(" · "))}</div>` : ""}</div>
      <div class="r" style="color:${k(x)[1]};font-weight:600">${k(x)[0]}${x.kind === "rate" && x.rate_switch_ms != null ? ` ${Math.round(x.rate_switch_ms)}ms` : ""}</div></div>`).join("");
  return `<div class="box"><h3>곡 넘김 기록</h3>
    <p class="muted" style="margin:0 0 12px">곡이 넘어갈 때 재생 엔진이 어떻게 이었는지 남깁니다. 레이트가 같으면 엔진이 틈 없이 잇고,
      다르면 장치 레이트를 바꾸는 동안 잠깐 멈춥니다. 언더런은 앞 곡이 나오는 동안 엔진의 버퍼가 비어 무음을 낸 횟수입니다.</p>
    <div class="kv"><div>최근 넘김</div><div>${sm.counted ? `${sm.counted}번 중 <b style="color:var(--green)">틈 없이 ${sm.gapless}</b> · 레이트 바꿈 ${sm.rate}${sm.longest_rate_switch_ms != null ? ` (가장 길게 ${Math.round(sm.longest_rate_switch_ms)}ms)` : ""}${sm.reload ? ` · <b style="color:var(--amber)">다시 넣음 ${sm.reload}</b>` : ""}` : "아직 없음"}</div>
      <div>언더런</div><div>${sm.counted ? (sm.underruns ? `<b style="color:var(--red)">${sm.underruns}번</b>` : "없음") : "—"}</div></div>
    ${rows ? `<div class="list" style="margin-top:14px">${rows}</div>` : ""}</div>`;
}

/* ================================================================ 나만의 재생목록 (0.5.16, app/playlists.py)
   내 음반의 곡과 Apple Music 보관함의 곡을 한 목록에 담는다. 담은 것은 서버가 알고(파일 자리·보관함 번호), 화면은 곡 번호만 보낸다.
   이어 틀기는 서버가 한다. 화면은 /api/now 의 list 로 지금 자리를 보여 준다. */
const myList = { id: 0, name: "", items: [], add: null };      // 연 재생목록 화면 · 담으려고 고르는 중인 것(add)
const LIST_SRC = { local: "내 음반", am: "Apple Music" };
const listCount = p => [p.local ? `내 음반 ${p.local}` : "", p.am ? `Apple Music ${p.am}` : ""].filter(Boolean).join(" · ") || "담은 곡 없음";
const listSum = p => listCount(p) + (p.count ? ` · ${qSpan(p.duration)}` : "");
const listAddBtn = what => `<button class="icon-btn" type="button" data-list-add="${esc(JSON.stringify(what))}" title="재생목록에 담기" aria-label="재생목록에 담기">${ic("plus")}</button>`;
const listAddItem = what => menuItem("list", "재생목록에 담기", `data-list-add="${esc(JSON.stringify(what))}"`);
// send() 로 보내고, 실패면 api() 처럼 까닭을 던진다(PUT·DELETE 가 있어 api() 를 못 쓴다)
async function listSend(method, path, body) {
  const r = await send(method, path, body), det = r.data.detail;
  if (!r.ok) throw Object.assign(new Error(typeof det === "string" ? det : `오류 ${r.status}`), { status: r.status });
  return r.data;
}
// 이름을 묻는 창(새 재생목록·이름 바꾸기). save(이름)이 실패하면 까닭을 창 안에 보이고 열어 둔다. 뒤로·Esc·바깥 누르기로 닫힌다.
function listNameDialog(title, value, okText, save) {
  const wrap = document.createElement("div");
  wrap.className = "picker-wrap";
  wrap.innerHTML = `<form class="picker list-name" role="dialog" aria-modal="true" aria-label="${esc(title)}">
    <div class="picker-head"><b>${esc(title)}</b></div>
    <div class="list-name-body"><input type="text" maxlength="80" placeholder="재생목록 이름" aria-label="재생목록 이름" autocomplete="off" value="${esc(value)}"><div class="list-name-msg" role="alert"></div></div>
    <div class="picker-foot"><span class="sp"></span><button class="btn small" type="button" data-pk="cancel">취소</button>
      <button class="btn small primary" type="submit" data-pk="ok">${esc(okText)}</button></div></form>`;
  document.body.appendChild(wrap);
  const inp = $("input", wrap), msg = $(".list-name-msg", wrap), ok = $("[data-pk=ok]", wrap);
  const done = () => { wrap.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = e => { if (e.key === "Escape") done(); };
  document.addEventListener("keydown", onKey);
  wrap.addEventListener("click", e => { if (e.target === wrap || e.target.closest("[data-pk=cancel]")) done(); });
  $("form", wrap).onsubmit = async e => {
    e.preventDefault();
    const name = inp.value.trim();
    if (!name) { msg.textContent = "이름을 적어 주세요"; inp.focus(); return; }
    if (ok.disabled) return;
    ok.disabled = true;
    try { await save(name); done(); } catch (err) { msg.textContent = err.message; ok.disabled = false; }
  };
  inp.focus(); inp.select();
}
// «재생목록에 담기»: 어느 목록에 담을지 고르는 떠 있는 창(최근에 바꾼 목록부터). 기록 칸을 쌓지 않으므로 뒤로는 이 창만 닫는다.
async function listChoose(anchor, what) {
  myList.add = what;
  popover(anchor, `<div class="lp-head">재생목록에 담기</div><div class="lp-body"><div class="lp-head"><span class="spin"></span></div></div>`);
  const box = $("#popover .lp-body");
  let d;
  try { d = await api("/api/playlists"); } catch (e) {
    if (box.isConnected) closePopover();
    toast(esc(e.message), true);
    return;
  }
  if (!box.isConnected || $("#popover").hidden) return;       // 기다리는 사이 닫았거나 다른 창을 열었다
  box.innerHTML = d.playlists.map(p => `<div class="mi" data-list-to="${p.id}">${ic("list")}<span class="lp-n">${esc(p.name)}</span><span class="lp-c">${p.count}곡</span></div>`).join("")
    + `<div class="mi" data-list-new="add">${ic("plus")}<span class="lp-n">새 재생목록…</span></div>`;
}
async function listAddTo(pid) {
  const what = myList.add;
  closePopover();
  if (!what) return;
  try {
    const d = await listSend("POST", `/api/playlists/${pid}/items`, what);
    const no = d.refused || [];
    toast(`«${esc(d.playlist.name)}»에 ${d.added}곡 담음${no.length ? ` · ${no.length}곡은 담지 못함: ${esc(no[0].why)}` : ""}`, false, no.length ? 6000 : 3200);
  } catch (e) { toast(esc(e.message), true, 6000); }
}
function listNew(add) {
  closePopover();
  listNameDialog("새 재생목록", "", "만들기", async name => {
    const p = await listSend("POST", "/api/playlists", { name });
    if (add) listAddTo(p.id); else go(`#/playlist/${p.id}`);
  });
}
async function listPlay(pid, body = {}) {
  toast(`<span class="spin"></span> 재생목록을 트는 중…`, false, 0);
  try {
    const n = await api(`/api/playlists/${pid}/play`, body);
    updateNow(n);
    toast(`${n.track ? `재생: ${esc(n.track.title)}` : "재생목록을 틀었습니다"}${n.note ? ` · ${esc(n.note)}` : ""}`, false, n.note ? 8000 : 3200);
  } catch (e) { if (!amNeedDefault(e, () => listPlay(pid, body))) toast(esc(e.message), true, 7000); }
}
async function listRepeat(repeat) {
  try { updateNow(await api("/api/playlists/run", { repeat })); } catch (e) { toast(esc(e.message), true); }
}
// 표지: 네 음반이 있으면 네 칸, 아니면 첫 음반 하나. Apple Music 표지는 보이는 것만 받는다(amArtWatch).
function listCoverHTML(p) {
  const img = src => src.startsWith("/api/applemusic/") ? `<img class="am-art" alt="" data-src="${esc(src)}">`
    : `<img loading="lazy" src="${esc(src)}" alt="" onerror="this.remove()">`;
  const c = p.covers.length >= 4 ? p.covers.slice(0, 4) : p.covers.slice(0, 1);
  return `<div class="cover">${p.count ? `<button class="hover-play" data-list-play="${p.id}" title="틀기">${ic("play")}</button>` : ""}<div class="noart">${initials(p.name)}</div>
    ${c.length === 4 ? `<div class="mosaic">${c.map(x => `<span>${img(x)}</span>`).join("")}</div>` : c.map(img).join("")}</div>`;
}
routes.playlists = async () => {
  const here = routeMark();
  await listRoute(["/api/playlists"], d => {
    view.innerHTML = `<div class="page"><h1 class="page-title">재생목록</h1>
      <div class="page-sub">내 음반과 Apple Music 보관함의 곡을 한 목록에 담아 이어 듣습니다</div>
      <div class="toolbar"><button class="btn primary" type="button" data-list-new="open">${ic("plus")} 새 재생목록</button></div>
      ${d.playlists.length ? `<div class="grid">${d.playlists.map(p => `<div class="card" data-href="#/playlist/${p.id}">${listCoverHTML(p)}
        <div class="t" title="${esc(p.name)}">${esc(p.name)}</div><div class="a list-sum">${esc(listSum(p))}</div></div>`).join("")}</div>`
        : `<div class="empty-state">아직 만든 재생목록이 없습니다.<br>곡이나 앨범의 메뉴에서 «재생목록에 담기»를 눌러도 만들 수 있습니다.</div>`}</div>`;
    amArtWatch(view);
  }, here);
};
routes.playlist = async (q, id) => {
  if (!/^\d+$/.test(id || "")) { go("#/playlists", true); return; }
  const here = routeMark();
  try { await listRoute([`/api/playlists/${id}`], listDraw, here); } catch (e) {
    if (e.status !== 404) throw e;
    // 지워진 목록(기록에 남은 칸·다른 기기에서 지움): 오류 화면 대신 그 칸을 재생목록 화면으로 바꾼다
    listCache.delete(`/api/playlists/${id}`);
    if (here()) go("#/playlists", true);
  }
};
function listDraw(d) {
  Object.assign(myList, { id: d.id, name: d.name, items: d.items });
  const row = (t, i) => {
    const album = !t.album ? "" : t.kind === "local" ? (t.album_id ? `<a href="#/album/${t.album_id}">${esc(t.album)}</a>` : esc(t.album))
      : `<a href="${esc(amAlbumHref(t.album, t.album_artist))}">${esc(t.album)}</a>`;
    return `<div class="trow list-row${t.playable ? "" : " off"}" data-list-item="${t.id}"${t.playable ? "" : ` data-why="${esc(t.why_not)}"`} title="이 곡부터 이어서 재생">
      <div class="lno">${i + 1}</div>
      <div><div class="tt">${esc(t.title)}</div>${t.playable ? "" : `<div class="tsub off-why">${esc(t.why_not)}</div>`}
        <div class="tsub"><span class="am-heard">${LIST_SRC[t.kind]}</span>${[esc(t.artist), album].filter(Boolean).join(" · ")}</div></div>
      <div class="tdur">${t.duration ? fmtTime(t.duration) : ""}</div>
      <button class="tmore icon-btn" type="button" data-list-more="${t.id}" title="더 보기" aria-label="더 보기">${ic("more")}</button></div>`;
  };
  const can = d.items.some(t => t.playable), off = can ? "" : ` disabled data-why="틀 수 있는 곡이 없습니다"`;
  view.innerHTML = `<div class="page"><h1 class="page-title">${esc(d.name)}</h1>
    <div class="page-sub"><a href="#/playlists">재생목록</a> · ${esc(listSum(d))}</div>
    <div class="toolbar"><button class="btn primary" type="button" data-list-play="${d.id}"${off}>${ic("play")} 틀기</button>
      <button class="btn" type="button" data-list-play="${d.id}" data-shuffle="1"${off}>${ic("shuffle")} 섞어 듣기</button>
      <button class="btn" type="button" data-list-menu="${d.id}" title="더 보기" aria-label="더 보기">${ic("more")}</button>
      <div class="grow"></div><span id="list-run" class="am-modes"></span></div>
    ${d.local && d.am ? `<div class="page-sub list-gap">내 음반과 Apple Music 이 바뀌는 자리에서는 몇 초 끊깁니다.</div>` : ""}
    ${d.items.length ? `<div class="tracks">${d.items.map(row).join("")}</div>`
      : `<div class="empty-state">담은 곡이 없습니다.<br>곡이나 앨범의 메뉴에서 «재생목록에 담기»를 누르세요.</div>`}</div>`;
  if (now) listPaint(now);
}
// 고친 뒤 서버가 준 목록으로 제자리에서 다시 그린다. 뒤로 왔을 때 옛 목록이 잠깐 보이지 않게 받아 둔 답도 바꾼다.
function listRedraw(d) {
  cacheKeep(`/api/playlists/${d.id}`, [d]);
  listCache.delete("/api/playlists");
  if (parseHash().name !== "playlist" || myList.id !== d.id) return;
  const y = view.scrollTop;
  listDraw(d);
  applyIcons(view);
  view.scrollTop = y;
}
function listRowMenu(id) {
  const i = myList.items.findIndex(t => t.id === id), last = myList.items.length - 1;
  if (i < 0) return "";
  const mi = (icon, text, act) => menuItem(icon, text, `data-list-do="${act}" data-item="${id}"`);
  return (i > 0 ? mi("up", "위로", "up") : "") + (i < last ? mi("down", "아래로", "down") : "") +
    (i > 1 ? mi("up", "맨 위로", "top") : "") + (i < last - 1 ? mi("down", "맨 아래로", "bottom") : "") + mi("close", "빼기", "remove");
}
let listBusy = false;       // 앞의 고치기가 끝나기 전에 또 누르면 옛 차례로 덮는다: 하나씩만
async function listDo(act, item) {
  closePopover();
  const { id, name } = myList, url = `/api/playlists/${id}`;
  if (act === "rename") {
    listNameDialog("이름 바꾸기", name, "바꾸기", async v => { const p = await listSend("PUT", url, { name: v }); listRedraw({ ...await api(url), name: p.name }); });
    return;
  }
  if (act === "delete" && !confirm(`재생목록 «${name}»을(를) 지울까요? 음원 파일과 Apple Music 보관함은 그대로입니다.`)) return;
  if (listBusy) return;
  listBusy = true;
  try {
    if (act === "delete") {
      await listSend("DELETE", url);
      listCache.delete(url); listCache.delete("/api/playlists");
      toast(`재생목록 «${esc(name)}»을(를) 지웠습니다`);
      if (parseHash().name === "playlist" && myList.id === id) {
        if (history.state && history.state.prev === "#/playlists") history.back(); else go("#/playlists", true);
      }
    } else if (act === "remove") listRedraw(await listSend("DELETE", `${url}/items/${item}`));
    else {
      const ids = myList.items.map(t => t.id), i = ids.indexOf(item);
      ids.splice(i, 1);
      ids.splice({ up: i - 1, down: i + 1, top: 0, bottom: ids.length }[act], 0, item);
      listRedraw(await listSend("PUT", `${url}/order`, { item_ids: ids }));
    }
  } catch (e) {
    toast(esc(e.message), true, 5000);
    api(url).then(listRedraw).catch(() => {});       // 다른 기기에서 고쳤을 수 있다: 지금 목록으로 다시 그린다
  } finally { listBusy = false; }
}
// 이어지는 재생목록(now.list)을 보이는 자리: 재생 막대의 작은 줄, 재생 화면의 줄(반복 단추), 연 재생목록의 지금 곡·반복 단추
function listPaint(n) {
  const l = n.list, href = l ? `#/playlist/${l.id}` : "";
  const text = l ? `<span class="ln">재생목록 · ${esc(l.name)}</span><span class="li"> · ${l.index}/${l.total}</span>` : "";      // 이름이 길면 이름만 줄인다
  const bar = $("#np-list");
  bar.hidden = !l;
  if (l) { bar.dataset.listGo = href; if (bar.dataset.h !== text) { bar.dataset.h = text; bar.innerHTML = text; } }
  const rep = l ? `<button class="btn small${l.repeat ? " on" : ""}" type="button" data-list-repeat="${l.repeat ? "off" : "on"}" title="끝까지 들으면 처음부터 다시 틉니다">${ic("refresh")} 반복 ${l.repeat ? "켬" : "끔"}</button>` : "";
  const sp = $("#sp-list");
  if (sp) {
    const h = l ? `<a href="${href}">${text}</a>${rep}` : "";
    if (sp.dataset.h !== h) { sp.dataset.h = h; sp.innerHTML = h; }
    sp.hidden = !l;
  }
  if (parseHash().name !== "playlist") return;
  const mine = l && l.id === myList.id, run = $("#list-run"), a = amOf(n);
  if (run) { const h = mine ? `<span class="muted">${l.index}/${l.total}${l.shuffle ? " · 섞어 듣는 중" : ""}</span>${rep}` : ""; if (run.dataset.h !== h) { run.dataset.h = h; run.innerHTML = h; } }
  // 이 목록이 이어지는 중이면 그 자리 하나만(같은 곡을 두 번 담았을 수 있다), 아니면 앨범 화면처럼 같은 곡을 표시한다
  const on = t => mine ? t.id === l.item_id : a ? t.am_id === String(a.id) : n.current_track_id != null && t.track_id === n.current_track_id;
  const cur = new Set(myList.items.filter(on).map(t => String(t.id)));
  view.querySelectorAll("[data-list-item]").forEach(r => r.classList.toggle("current", cur.has(r.dataset.listItem)));
}

/* ================================================================ 설정 (2026-12-13, 설정 1단계)
   왼쪽에 탭, 오른쪽에 내용. 좁은 화면(900px 이하)에서는 탭이 위의 칩 줄이 된다.
   바꿀 수 있는 칸은 /api/settings 가 알려 주는 대로 그린다(칸 표는 app/settings.py 한 곳).
   탭마다 «저장»(바뀐 것이 있을 때만 켜짐), 다시 켜야 적용되는 칸에는 «다시 켜야 적용» 표시. 비밀값은 다시 보여 주지 않는다. */
const set = { data: null, tab: "", dirty: {}, clear: {} };

// 답을 그대로 받는다. api() 는 실패하면 던져서 400(고칠 곳)·409(재생 중)의 내용을 쓸 수 없다.
async function send(method, path, body) {
  const r = await fetch(path, { method, headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}) });
  let data = null;
  try { data = await r.json(); } catch { /* 빈 응답 */ }
  return { ok: r.ok, status: r.status, data: data || {} };
}
const setFields = () => (set.data.tabs.find(t => t.id === set.tab) || { fields: [] }).fields;
function setLabel(key) {
  for (const t of set.data.tabs) { const f = t.fields.find(x => x.key === key); if (f) return f.label; }
  return key;
}
// 출력 장치 고르기(설정 › 오디오·처음 설정 안내). 목록은 재생 엔진이 알려 준다(/api/output/devices, 장치는 건드리지 않는다).
const rateK = r => r ? `${+(r / 1000).toFixed(3)}k` : "";
function devOptsHTML(d, cur, name) {
  const rows = (d && d.devices) || [];
  const opt = (value, label, help, on) => `<label class="set-opt">
      <input type="radio" name="opt-output_device" value="${esc(value)}" ${on ? "checked" : ""}>
      <span><b>${esc(label)}</b>${help ? `<span class="set-opt-help">${esc(help)}</span>` : ""}</span></label>`;
  const help = x => [x.manufacturer, x.transport, x.rates.length ? `받는 레이트 ${x.rates.map(rateK).join("·")}` : "",
    x.is_default ? "macOS 기본 출력" : "", x.hog_by ? `지금 «${x.hog_by}»가 혼자 쓰는 중` : "", x.fake ? "시험용 가짜 장치 — 소리를 내지 않음" : ""].filter(Boolean).join(" · ");
  let html = rows.map(x => opt(x.uid, x.name, help(x), x.uid === cur)).join("");
  if (cur && !rows.some(x => x.uid === cur)) html += opt(cur, name || cur, "지금 연결돼 있지 않습니다 — 장치를 켜거나 연결하면 다시 보입니다", true);
  html += opt("", "고르지 않음", "재생하지 않습니다", !cur);
  return (d && !d.ok ? `<div class="set-err">${esc(d.detail || "장치 목록을 받지 못했습니다")}</div>` : "") + html;
}
async function devLoad(box, cur, name) {
  const d = await api("/api/output/devices").catch(e => ({ ok: false, detail: e.message, devices: [] }));
  if (!box.isConnected) return null;
  box.innerHTML = devOptsHTML(d, cur, name);
  return d;
}
function setFieldHTML(f) {
  const k = esc(f.key);
  const mark = f.apply === "restart" && f.type !== "readonly" ? `<span class="set-mark">다시 켜야 적용</span>` : "";
  let ctl;
  if (f.type === "readonly") {
    ctl = `<div class="set-ro">${esc(typeof f.value === "boolean" ? (f.value ? "켬" : "끔") : String(f.value ?? ""))}</div>`;
  } else if (f.type === "secret") {
    const has = !!(f.value && f.value.set);
    ctl = `<div class="set-secret"><input class="set-in" type="password" data-key="${k}" autocomplete="new-password" spellcheck="false"
        placeholder="${has ? (f.confirm ? "정해 둠 — 바꾸려면 새 비밀번호를 넣으세요" : "저장됨 — 바꾸려면 새 값을 넣으세요") : (f.confirm ? "없음 — 정하려면 넣으세요" : "없음")}">
      ${has ? `<button class="btn small" type="button" data-set-clear="${k}">지우기</button>` : ""}</div>`;
    // 접속 비밀번호(설정 3단계): 잘못 치면 다른 기기에서 못 연다 — 한 번 더 넣게 한다. 이미 있으면 지금 비밀번호도 묻는다(이 컴퓨터에서 연 화면은 빼고).
    if (f.confirm) ctl += `<input class="set-in set-pw2" type="password" data-pw2="${k}" autocomplete="new-password" spellcheck="false" placeholder="새 비밀번호를 한 번 더">`
      + (f.current_needed ? `<input class="set-in set-pw2" type="password" data-pwcur="${k}" autocomplete="current-password" spellcheck="false" placeholder="지금 비밀번호 — 바꾸거나 지울 때 필요합니다">` : "");
  } else if (f.type === "select") {
    // 고르기 칸(설정 3단계): 고를 것마다 이름과 한 줄 설명
    ctl = `<div class="set-opts" data-key="${k}" role="radiogroup" aria-label="${esc(f.label)}">${(f.options || []).map(o => `<label class="set-opt">
      <input type="radio" name="opt-${k}" value="${esc(o.value)}" ${o.value === f.value ? "checked" : ""}>
      <span><b>${esc(o.label)}</b><span class="set-opt-help">${esc(o.help)}</span></span></label>`).join("")}</div>`;
  } else if (f.type === "device") {
    // 출력 장치: 그린 뒤 엔진에 장치 목록을 물어 채운다(routes.settings 의 devLoad)
    ctl = `<div class="set-opts set-dev" data-key="${k}" role="radiogroup" aria-label="${esc(f.label)}"><div class="muted">장치 목록을 묻는 중…</div></div>`;
  } else if (f.type === "bool") {
    ctl = `<label class="set-check"><input type="checkbox" data-key="${k}" aria-label="${esc(f.label)}" ${f.value ? "checked" : ""}> <span class="set-onoff">${f.value ? "켬" : "꺼 둠"}</span></label>`;
  } else {
    const num = f.type === "number";
    ctl = `<input class="set-in${num ? " num" : ""}" data-key="${k}" ${num ? `type="number" inputmode="numeric" min="${f.min ?? 1}" max="${f.max ?? 65535}"` : `type="text"`}
      value="${esc(f.value ?? "")}" spellcheck="false" autocapitalize="off" autocomplete="off"${f.placeholder ? ` placeholder="${esc(f.placeholder)}"` : f.type === "path" ? ` placeholder="/ 로 시작하는 전체 경로(~ 도 됨)"` : ""}>`;
    // 폴더 칸: 손으로 고칠 수도 있고, «폴더 고르기»로 이 서버의 폴더를 눌러 가며 고를 수도 있다(설정 2단계)
    if (f.type === "path") ctl = `<div class="set-path">${ctl}<button class="btn small" type="button" data-set-pick="${k}">${ic("folder")}폴더 고르기</button></div>`;
    // 음원 폴더: 고르거나 고치면 서버가 그 폴더를 확인한다(있는지·읽을 수 있는지·음원 파일 대강 몇 개 — /api/library/check)
    if (f.key === "library_root") ctl += `<div class="set-libchk muted" id="set-libchk" aria-live="polite"></div>`;
  }
  // when: 다른 칸(예: AI 연결)이 이 값일 때만 보이는 칸(setWhen 이 숨기고 보인다)
  const when = f.when ? ` data-when-key="${esc(f.when.key)}" data-when="${esc(f.when.values.join(" "))}"` : "";
  return `<div class="set-field" data-field="${k}"${when}>
    <div class="set-label">${esc(f.label)}${mark}</div>
    <div class="set-ctl">${ctl}${f.help ? `<div class="set-help">${esc(f.help)}</div>` : ""}<div class="set-err" data-err="${k}" hidden></div></div></div>`;
}
// 칸의 지금 값을 화면에서 읽어, 처음 값과 다르면 «바뀜»에 넣는다
function setTrack(key) {
  const f = setFields().find(x => x.key === key);
  if (!f) return;
  const box = view.querySelector(`.set-field[data-field="${CSS.escape(key)}"]`);
  if (f.type === "secret") {
    const v = box.querySelector("input").value;
    if (set.clear[key]) set.dirty[key] = ""; else if (v.trim()) set.dirty[key] = v; else delete set.dirty[key];
  } else {
    let v, same;
    if (f.type === "select" || f.type === "device") {
      v = (box.querySelector("input:checked") || {}).value ?? f.value;
      same = v === f.value;
    } else {
      const el = box.querySelector("[data-key]");
      if (f.type === "bool") { v = el.checked; box.querySelector(".set-onoff").textContent = v ? "켬" : "꺼 둠"; }
      else if (f.type === "number") { const t = el.value.trim(); v = t !== "" && !isNaN(+t) ? +t : t; }
      else v = el.value;
      same = v === f.value;
    }
    if (same) delete set.dirty[key]; else set.dirty[key] = v;
  }
  if (f.type === "select") setWhen();
  if (key === "library_root") libCheckSoon();
  const btn = $("#set-save");
  if (btn) btn.disabled = !Object.keys(set.dirty).length;
}
// «AI 연결»처럼 고르기 칸의 값에 따라 딸린 칸(키·모델)만 보인다. 숨긴 칸의 값은 그대로 둔다(저장도 그대로).
function setWhen() {
  view.querySelectorAll(".set-field[data-when-key]").forEach(row => {
    const box = view.querySelector(`.set-opts[data-key="${CSS.escape(row.dataset.whenKey)}"]`);
    const cur = box ? (box.querySelector("input:checked") || {}).value ?? "" : "";
    row.hidden = !row.dataset.when.split(" ").includes(cur);
  });
}
// 음원 폴더 확인(설정 › 저장장치). 칸을 고치면 잠깐 기다렸다가 한 번 묻는다. 파일 이름만 세고 내용은 열지 않는다.
let libChkTimer = 0, libChkSeq = 0;
function libCheckSoon(ms = 600) { clearTimeout(libChkTimer); libChkTimer = setTimeout(libCheck, ms); }
async function libCheck() {
  const out = $("#set-libchk"), inp = view.querySelector('.set-field[data-field="library_root"] input');
  if (!out || !inp) return;
  const path = inp.value.trim(), seq = ++libChkSeq;
  if (!path) { out.innerHTML = ""; return; }
  out.innerHTML = `<span class="spin"></span> 폴더를 확인하는 중…`;
  const r = await fetch(`/api/library/check?path=${encodeURIComponent(path)}`).then(async x => x.json().catch(() => ({})))
    .catch(e => ({ ok: false, why: e.message }));
  if (seq !== libChkSeq || !out.isConnected) return;
  out.innerHTML = r.ok
    ? `<span style="color:var(--green)">✓</span> 읽을 수 있습니다 · 음원 파일 ${(r.audio || 0).toLocaleString()}개${r.more ? " 넘음(앞부분만 셈)" : ""}${r.note ? ` · ${esc(r.note)}` : ""}${r.fix ? `<div class="sp-small">${esc(r.fix)}</div>` : ""}`
    : `<span style="color:var(--red)">✗</span> ${esc(r.why || r.detail || "확인하지 못했습니다")}${r.fix ? `<div class="sp-small">${esc(r.fix)}</div>` : ""}`;
}
async function setSave() {
  const values = { ...set.dirty };
  if (!Object.keys(values).length) return;
  if ("library_root" in values && set.data.library_tracks > 0 &&
      !confirm("음원 폴더를 바꾸면, 새 폴더에 없는 곡은 목록에서 빠지고 그 곡의 들은 횟수·기록도 지워집니다. 바꿀까요?")) return;
  const relayout = "library_layout" in values && set.data.library_tracks > 0;
  if (relayout && !confirm("폴더 구조를 바꾸면 음원 폴더의 모든 파일을 처음부터 다시 읽어 앨범을 새로 묶습니다. 곡이 많으면 오래 걸립니다(재생은 그대로입니다). "
      + "파일은 옮기지 않고, 경로가 그대로인 곡의 들은 기록은 남습니다. 바꿀까요?")) return;
  view.querySelectorAll(".set-err").forEach(e => { e.hidden = true; e.textContent = ""; });
  const body = { values };
  // 접속 비밀번호: 두 칸이 같아야 하고, 이미 있으면 지금 비밀번호를 함께 보낸다(설정 3단계)
  const pwf = setFields().find(f => f.confirm && f.key in values);
  if (pwf) {
    const box = view.querySelector(`.set-field[data-field="${CSS.escape(pwf.key)}"]`), err = msg => {
      const el = box.querySelector(".set-err"); el.textContent = msg; el.hidden = false; };
    if (values[pwf.key] !== "" && (box.querySelector("[data-pw2]") || {}).value !== values[pwf.key]) return err("두 칸의 비밀번호가 다릅니다");
    if (pwf.current_needed) {
      body.current_password = (box.querySelector("[data-pwcur]") || {}).value || "";
      if (!body.current_password) return err("지금 비밀번호를 넣어 주세요");
    }
    if (values[pwf.key] === "" && !confirm("접속 비밀번호를 지우면 같은 네트워크의 누구나 이 서버를 열고 조종할 수 있습니다. 지울까요?")) return;
  }
  const btn = $("#set-save");
  btn.disabled = true;
  const scanBefore = relayout ? await api("/api/scan").catch(() => null) : null;
  const r = await send("PUT", "/api/settings", body).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (!r.ok) {
    const left = [];
    for (const [k, m] of Object.entries(r.data.errors || {})) {
      const el = view.querySelector(`.set-err[data-err="${CSS.escape(k)}"]`);
      if (el) { el.textContent = m; el.hidden = false; } else left.push(m);
    }
    toast(esc(left.join(" · ") || r.data.detail || `저장하지 못했습니다(오류 ${r.status})`), true, 6000);
    btn.disabled = false;
    return;
  }
  const d = r.data;
  toast(d.restart_needed.length ? "저장했습니다 · 서버를 다시 켜야 적용됩니다" : d.changed.length ? "저장했습니다" : "바뀐 것이 없습니다");
  if (pwf && d.changed.includes(pwf.key)) toast(values[pwf.key] === "" ? "접속 비밀번호를 지웠습니다"
    : "접속 비밀번호를 정했습니다 · 다른 기기는 처음 열 때 비밀번호를 넣습니다", false, 5000);
  if (d.warnings && d.warnings.length) toast(esc(d.warnings.join(" · ")), true, 9000);
  refreshSystem();
  render();   // 다시 읽어 그린다
  if (relayout && d.changed.includes("library_layout")) setScanWatch(scanBefore, "폴더 구조를 바꿔 음원 폴더를 처음부터 다시 읽는 중…");
}
// 훑기가 끝날 때까지 알림에 보인다. before = 시작 전 /api/scan(끝난 시각이 바뀌면 새 훑기가 끝난 것이다)
function setScanWatch(before, msg) {
  toast(`<span class="spin"></span> ${esc(msg)}`, false, 0);
  const t0 = Date.now(), prev = before ? before.finished_at : null;
  let seen = false;
  const poll = setInterval(async () => {
    const st = await api("/api/scan").catch(() => null);
    if (!st) return;
    if (st.running) { seen = true; return; }
    if (!seen && st.finished_at === prev && Date.now() - t0 < 15000) return;   // 아직 시작 전
    clearInterval(poll);
    toast(st.error ? `스캔 실패: ${esc(st.error)}` : `다 읽었습니다 · 바뀐 파일 ${st.changed}개${st.skipped_total ? ` · 읽지 못한 파일 ${st.skipped_total}개` : ""}`, !!st.error);
    render();
  }, 800);
}
function setRestartHTML(d) {
  const rp = d.restore_pending, done = d.restored;
  // 이번에 켤 때 백업에서 되돌린 결과(설정 3단계). 성공·실패 모두 이 서버가 꺼질 때까지 보인다.
  const restored = !done ? "" : done.ok
    ? `<div class="set-bar ok"><div><b>백업 ${esc(done.backup)}에서 되돌렸습니다</b>
        <div class="muted">바꾸기 전 파일은 ${esc(done.replaced)} 에 남아 있습니다. 되돌리기 전 상태는 «${esc(done.safety_backup || "되돌리기 전 백업")}»으로도 남아 있습니다.</div></div></div>`
    : `<div class="set-bar err"><div><b>백업에서 되돌리지 못했습니다 — 지금 파일 그대로 켰습니다</b><div class="muted">${esc(done.why || "")}</div></div></div>`;
  if (!d.restart_pending.length && !rp) return restored;
  return `${restored}<div class="set-bar" id="set-restart">
    <div>${d.restart_pending.length ? `<b>다시 켜야 적용되는 설정이 있습니다</b><div class="muted">${esc(d.restart_pending.map(setLabel).join(", "))}</div>` : ""}
      ${rp ? `<b>백업 ${esc(rp.backup)}(으)로 되돌리기를 준비했습니다</b><div class="muted">서버를 다시 켜면 설정·음원 목록·들은 기록·대기열이 그 백업 때로 바뀝니다.</div>` : ""}
      <div class="set-bar-msg" id="set-restart-msg" hidden></div></div>
    <div class="set-bar-btns">${rp ? `<button class="btn small" type="button" data-set-unrestore>되돌리기 취소</button>` : ""}<button class="btn small" type="button" data-set-restart="0">서버 다시 켜기</button></div></div>`;
}
// 서버 다시 켜기. 설정 화면과 처음 설정 안내가 함께 쓴다(설정 2단계에서 떼어 냄).
// 돌려줌: "done"(새 서버가 답함) | "busy"(재생 중이라 409 — say 에 까닭) | "fail"
async function restartServer(force, say) {
  const r = await send("POST", "/api/restart", { force }).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (r.status === 409) { say(r.data.detail, true); return "busy"; }
  if (!r.ok || !r.data.restarting) { say(r.data.detail || `다시 켜지 못했습니다(오류 ${r.status})`, true); return "fail"; }
  say("다시 켜는 중… 잠시 기다려 주세요");
  const old = r.data.started_at, t0 = Date.now(), wait = ms => new Promise(res => setTimeout(res, ms));
  await wait(1500);
  while (Date.now() - t0 < 120000) {     // 새 서버가 답할 때까지(켜진 시각이 바뀐다)
    try {
      const s = await api("/api/system");
      if (s.started_at !== old) { system = s; refreshTop(s); return "done"; }
    } catch { /* 아직 꺼져 있다 */ }
    await wait(1500);
  }
  say("2분이 지나도 서버가 돌아오지 않았습니다. 서버 컴퓨터를 확인해 주세요", true);
  return "fail";
}
async function setRestart(force) {
  const msg = $("#set-restart-msg"), btns = $("#set-restart .set-bar-btns");
  const say = (t, err = false) => { msg.textContent = t; msg.hidden = false; msg.classList.toggle("err", err); };
  btns.querySelectorAll("button").forEach(b => (b.disabled = true));
  const res = await restartServer(force, say);
  if (res === "busy") btns.innerHTML = `<button class="btn small" type="button" data-set-restart="1">그래도 다시 켜기</button>`;
  else if (res === "fail") btns.querySelectorAll("button").forEach(b => (b.disabled = false));
  else { toast("서버를 다시 켰습니다"); render(); }
}
async function setRescan(full = false) {
  if (full && !confirm("음원 폴더의 모든 파일을 처음부터 다시 읽습니다. 곡이 많으면 오래 걸립니다(재생은 그대로입니다). 다시 읽을까요?")) return;
  toast(`<span class="spin"></span> 음원 폴더를 ${full ? "처음부터 " : ""}다시 읽는 중…`, false, 0);
  try { await api(`/api/rescan?full=${full}`, {}); } catch (e) { toast(esc(e.message), true, 6000); return; }
  const poll = setInterval(async () => {
    const st = await api("/api/scan");
    if (!st.running) { clearInterval(poll); toast(st.error ? `스캔 실패: ${esc(st.error)}` : `다 읽었습니다 · 바뀐 파일 ${st.changed}개${st.skipped_total ? ` · 읽지 못한 파일 ${st.skipped_total}개` : ""}`, !!st.error); render(); }
  }, 800);
}
// 탭마다 칸 위·아래에 붙는 상태 칸. 예전 설정 화면의 내용을 모두 여기로 옮겼다.
async function setExtra(tab, s) {
  if (tab === "audio") {
    const [tr, n] = await Promise.all([api("/api/transitions").catch(() => null), api("/api/now").catch(() => null)]);
    const e = s.engine || {}, g = (n && n.signal) || {};
    const st = !s.connected ? `<b style="color:var(--red)">연결 안 됨</b><br><span class="muted">${esc(s.error || e.gave_up || "")}</span>`
      : `<b style="color:var(--green)">연결됨</b>${e.fake ? ` — <b style="color:var(--amber)">가짜 장치로 시험 중</b>(소리를 내지 않음)` : ""}`;
    return { before: `<div class="box"><h3>재생 엔진</h3>${st}
      <div class="kv" style="margin-top:14px">
        <div>출력 장치</div><div>${s.output_device ? esc(s.output_device_name || s.output_device) : `<span style="color:var(--amber)">고르지 않음 — 아래에서 고릅니다</span>`}</div>
        <div>지금</div><div class="bp-${esc(g.kind || "idle")}">${esc(g.line || "—")}</div>
        <div>엔진</div><div>${[e.version ? `판 ${esc(e.version)}` : "", e.pid ? `pid ${e.pid}` : "", e.adopted ? "서버보다 먼저 떠 있던 엔진에 붙음" : ""].filter(Boolean).join(" · ") || "—"}<br><span class="muted">${esc(e.socket || "")}</span>
          ${e.state_file ? `<br><span class="muted">상태 파일 ${esc(e.state_file)} — 강제 종료 뒤 다음에 켤 때 장치를 되돌리는 데 씁니다</span>` : ""}</div></div>
      <p class="muted" style="margin:14px 0 0">음원 파일을 그대로 엔진에 넘기고, 엔진이 곡의 샘플레이트·비트 깊이에 맞춰 장치 형식을 바꿔 보냅니다.
        장치가 그 레이트를 받지 않으면 받는 레이트로 바꿔 보내고 «비트 퍼펙트 아님»과 까닭을 보입니다. 75 는 스스로 볼륨을 바꾸지 않습니다 —
        재생 막대의 장치 볼륨은 누를 때만 바뀝니다. 이 볼륨을 헤드폰·DAC 가 안에서 줄이는지 macOS 가 소리를 줄여 보내는지는 알 수 없습니다.</p>
    </div>`, after: transitionsBox(tr) };
  }
  if (tab === "dsp") {      // 소리 처리(0.3.0): 패널은 그린 뒤 dspMount 가 채운다(재생 화면의 시트와 같은 패널)
    return { before: `<div id="dsp-host" class="dsp-host"><div class="empty-state"><span class="spin"></span></div></div>`, after: "" };
  }
  if (tab === "storage") {       // 음원 폴더 등록(설정 › 저장장치): 지금 쓰는 폴더 · 곡 수 · 읽기 시작(/api/rescan) · 진행
    const pend = set.data.restart_pending.includes("library_root");
    return { before: "", after: `<div class="box" id="set-scan-box"><h3>음원 폴더 읽기</h3><div class="kv">
      <div>지금 읽는 폴더</div><div>${s.library_root ? esc(s.library_root) + (s.library_missing ? ` <b style="color:var(--amber)">— 디스크 없음</b>` : "") : `<span class="muted">아직 정하지 않음 — 위에서 고르고 저장하세요</span>`}</div>
      <div>곡</div><div>${set.data.library_tracks.toLocaleString()}개</div>
      <div>읽기</div><div id="set-scan-prog">${scanLine(s.scan)}</div></div>
      ${pend ? `<p class="muted" style="margin:12px 0 0">새 음원 폴더는 저장했지만 서버를 다시 켜야 읽습니다(위 «서버 다시 켜기»).</p>` : ""}
      <div class="actions" style="margin-top:14px"><button class="btn primary" type="button" id="set-scan-start" ${s.library_root && !s.library_missing && !s.scan.running ? "" : "disabled"}
        data-why="${esc(!s.library_root ? "음원 폴더를 먼저 정하고 저장하세요" : s.library_missing ? "음원 폴더가 보이지 않습니다(디스크 없음)" : "읽는 중입니다")}">읽기 시작</button></div>
      <p class="muted sp-small" style="margin-top:10px">바뀐 파일만 읽습니다. 처음이면 모든 파일을 읽습니다(곡이 많으면 오래 걸립니다 — 재생은 그대로입니다).
        한 폴더만 등록할 수 있습니다. 음원 파일은 읽기만 하고 고치거나 옮기지 않습니다.</p></div>` };
  }
  if (tab === "check") {         // 점검(읽기만): 탭을 열 때만 /api/checkup 을 부른다
    return { before: `<div class="box"><h3>처음 쓰는 분이 확인할 것</h3>
      <p class="muted" style="margin:0 0 12px">읽기만 합니다 — 설정·장치·Music 앱은 건드리지 않고 밖으로 아무것도 보내지 않습니다.
        ✓ 된 것 · ✗ 고칠 것 · – 쓰지 않기로 했거나 직접 확인할 것</p>
      <div class="actions"><button class="btn small" type="button" id="set-check-refresh">${ic("refresh")}다시 점검</button></div>
      <div id="set-check" style="margin-top:12px"><div class="muted"><span class="spin"></span> 점검하는 중…</div></div></div>`, after: "" };
  }
  if (tab === "library") {
    const [st, hv, ld] = await Promise.all([api("/api/library/stats").catch(() => null), api("/api/people/harvest").catch(() => null),
      api("/api/loudness").catch(() => null)]);
    return { before: `<div class="box"><h3>라이브러리</h3><div class="kv"><div>음원 폴더</div><div>${s.library_root ? esc(s.library_root) + (s.library_missing ? ` <b style="color:var(--amber)">— 디스크 없음</b>` : "") : `<a href="#/settings/storage">아직 정하지 않음 — 설정 › 저장장치</a>`}</div>
      <div>마지막 스캔</div><div>${s.scan.finished_at ? fmtDate(s.scan.finished_at) : "—"} · ${s.scan.total}개 파일${s.scan.error ? ` · <span style="color:var(--red)">${esc(s.scan.error)}</span>` : ""}</div></div>
      <div class="actions" style="margin-top:16px"><button class="btn" id="set-rescan" ${s.library_root ? "" : "disabled"} title="바뀐 파일만 읽습니다" data-why="음원 폴더를 먼저 정해 주세요(설정 › 저장장치)">${ic("refresh")}다시 읽기</button>
        <button class="btn" id="set-rescan-full" ${s.library_root ? "" : "disabled"} title="모든 파일을 처음부터 다시 읽습니다" data-why="음원 폴더를 먼저 정해 주세요(설정 › 저장장치)">전체 다시 읽기</button></div></div>
      ${libStatsHTML(st)}${loudBoxHTML(ld)}${harvestBoxHTML(hv)}`, after: "" };
  }
  if (tab === "services") {
    const [ai, ec, pf] = await Promise.all([api("/api/ai/status").catch(() => null), api("/api/ecm/status").catch(() => null), api("/api/prefill/status").catch(() => null)]);
    return { before: "", after: `${ecmBoxHTML(ec)}${prefillBoxHTML(pf)}<div class="box" id="set-ai-box"><h3>AI 해설 상태</h3>${!ai ? `<div class="muted">알아보지 못했습니다.</div>`
      : `<div class="kv"><div>켜고 끄기</div><div>${ai.on ? "켬" : "꺼 둠"}</div>
        <div>AI 연결</div><div>${ai.backend ? esc(ai.name || ai.backend) : `<span class="muted">고르지 않음</span>`}</div>
        <div>쓸 수 있나</div><div>${ai.ready ? `<span style="color:var(--green)">쓸 수 있어 보임</span> — ${esc([modelName(ai.model), ai.via, ai.key_from ? `키: ${ai.key_from}` : ""].filter(Boolean).join(" · "))}` : `<span class="muted">아직 쓸 수 없음 — ${esc(ai.why || "")}</span>`}</div></div>`}
      <div class="actions" style="margin-top:14px"><button class="btn" type="button" id="set-ai-test" ${ai && ai.on && ai.backend ? "" : "disabled"}
        data-why="${esc(!ai ? "" : !ai.on ? "AI 해설을 켜야 시험할 수 있습니다" : !ai.backend ? "AI 연결을 먼저 고르고 저장하세요" : "")}">연결 시험</button></div>
      <div class="set-bar-msg" id="set-ai-msg" hidden></div>
      <p class="muted" style="margin:12px 0 0">«연결 시험»은 누를 때만 고른 연결로 아주 짧은 요청을 하나 보냅니다(요금이 조금 붙을 수 있습니다).
        저장한 설정으로 시험합니다 — 바꾼 값은 먼저 저장하세요. API 키는 이 화면에 다시 보이지 않고, 오류 문장에도 넣지 않습니다.
        어느 길이든 곡 제목·아티스트 같은 곡 정보가 그 회사로 가고, 요금은 각자의 계정에 붙습니다.</p></div>` };
  }
  if (tab === "obsidian") {
    return { before: `<div class="box"><h3>옵시디언</h3><div class="kv"><div>볼트</div><div>${esc(s.vault || "연결 안 됨")}</div>
      <div>청취 기록</div><div>${s.listening_log_url ? `<a class="btn small" href="${s.listening_log_url}">이번 달 기록 열기</a>` : "이번 달 기록 없음"}</div></div></div>`, after: "" };
  }
  if (tab === "backup") {
    const b = await api("/api/backups").catch(e => ({ error: e.message }));
    return { before: backupTopHTML(b), after: backupListHTML(b) };
  }
  if (tab === "security") {
    const a = set.data.access;
    const me = a.client_local ? (a.local_free ? "이 서버 컴퓨터 — 비밀번호를 묻지 않습니다" : "이 서버 컴퓨터 — «이 컴퓨터에서는 묻지 않기»가 꺼져 있어 로그인해야 합니다")
      : a.logged_in ? "로그인한 기기" : "다른 기기";
    return { before: `<div class="box"><h3>접속 보안</h3><div class="kv">
      <div>여는 범위(지금)</div><div>${a.lan ? "집 안 다른 기기에서도 열림" : "이 맥에서만 열림"}</div>
      <div>접속 비밀번호</div><div>${a.on ? `<b style="color:var(--green)">정해 둠</b>` : a.lan ? `<b style="color:var(--red)">없음 — 같은 네트워크의 누구나 열 수 있습니다</b>` : `<span class="muted">없음 — 이 맥에서만 열려 있어 묻지 않습니다</span>`}</div>
      ${a.on ? `<div>지금 이 기기</div><div>${esc(me)}</div>` : ""}</div>
      <p class="muted" style="margin:14px 0 0">비밀번호를 정하면 다른 기기는 처음 열 때 한 번 넣고, 그 뒤로는 그 브라우저가 기억합니다(쿠키 400일).
        인터넷에 그대로 내놓는 용도는 아닙니다(HTTPS 가 없습니다). 집 안 네트워크에서만 쓰세요.</p></div>`,
      after: `<div class="box"><h3>모든 기기 로그아웃</h3>
      <p class="muted" style="margin:0 0 12px">휴대폰을 잃어버렸거나 빌려 준 기기를 막을 때 씁니다. 그동안 로그인한 모든 기기가 다시 비밀번호를 넣어야 합니다(이 기기는 그대로 둡니다).</p>
      <button class="btn" type="button" id="set-logout-all" ${a.on ? "" : "disabled"}>모든 기기 로그아웃</button></div>
      <div class="box"><h3>비밀번호를 잊었을 때</h3>
      <p class="muted" style="margin:0">${a.local_free ? "서버 컴퓨터에서 직접 http://127.0.0.1:" + esc(String(location.port || 80)) + " 을 열면 비밀번호를 묻지 않습니다. 거기서 설정 › 보안에서 바꾸거나 지웁니다. " : ""}
        그것도 안 되면 설명서(README) «접속 비밀번호를 잊었을 때»를 따라 서버 컴퓨터에서 비밀번호를 지우고 서버를 다시 켭니다. 네트워크로 비밀번호를 되찾는 길은 없습니다.</p></div>` };
  }
  if (tab === "about") {
    const a = set.data.about;
    return { before: `<div class="box"><h3>${esc(a.name)}</h3><div class="kv">
      <div>버전</div><div>${esc(a.version)}</div>
      <div>이 서버</div><div>${esc(a.server_name)}${a.server_name !== a.host_name ? ` <span class="muted">— 컴퓨터 이름 ${esc(a.host_name)}</span>` : ""}</div>
      <div>설정 폴더</div><div>${esc(a.home)}</div>
      <div>자료 폴더</div><div>${esc(a.data_dir)}</div>
      <div>비밀값 보관</div><div>${esc(a.secret_store)}${a.secret_note ? ` <span class="muted">— ${esc(a.secret_note)}</span>` : ""}</div>
      <div>기록 파일</div><div>${a.log_path ? esc(a.log_path) : `<span class="muted">알 수 없음(터미널에서 켰으면 터미널에 나옵니다)</span>`}</div>
      <div>프로그램 폴더</div><div>${esc(a.code_dir)}</div>
      <div>재생 엔진</div><div>${a.engine && a.engine.built ? esc(a.engine.binary) : `<span style="color:var(--red)">빌드되지 않음 — tools/run.sh 가 빌드합니다</span>`}${a.engine && a.engine.fake ? ` <span class="muted">— 가짜 장치(시험)</span>` : ""}</div>
      <div>ffmpeg</div><div>${a.ffmpeg ? "있음 — 파일 스펙트럼에만 씁니다" : `<span class="muted">없음 — 스펙트럼을 그리지 않습니다</span>`}</div>
      <div>Python</div><div>${esc(a.python)}</div></div>
      <p class="muted" style="margin:14px 0 0">설정 폴더를 Finder 에서 열려면: Finder 에서 «이동 › 폴더로 이동…»(Shift+Command+G)을 누르고 위 «설정 폴더» 경로를 붙여 넣습니다.
        설정은 config.json 에, 음원 목록·대기열·들은 기록은 그 안의 data 폴더에 있습니다.</p></div>`,
      after: `<div class="box"><h3>서버 기록</h3>
      <p class="muted" style="margin:0 0 10px">기록 파일의 마지막 200줄입니다. 문제를 알릴 때 이 내용을 함께 보내면 도움이 됩니다.</p>
      <div class="actions"><button class="btn small" type="button" id="set-log-refresh">${ic("refresh")}새로 고침</button></div>
      <pre class="set-log" id="set-log">불러오는 중…</pre></div>` };
  }
  return { before: "", after: "" };
}
// 음원 폴더 읽기의 한 줄(설정 › 저장장치)
function scanLine(st) {
  if (!st) return "—";
  if (st.running) return `<span class="spin"></span> 읽는 중 — ${st.total ? `${st.done.toLocaleString()} / ${st.total.toLocaleString()}개 파일` : "파일을 세는 중"}`;
  if (st.error) return `<span style="color:var(--red)">실패: ${esc(st.error)}</span>`;
  return st.finished_at ? `마지막으로 ${fmtDate(st.finished_at)} · ${st.total.toLocaleString()}개 파일 · 바뀐 파일 ${st.changed.toLocaleString()}개${st.skipped_total ? ` · 읽지 못한 파일 ${st.skipped_total.toLocaleString()}개` : ""}`
    : "서버를 켠 뒤 아직 읽지 않았습니다";
}
async function scanStart(btn) {
  btn.disabled = true;
  try { await api("/api/rescan?full=false", {}); } catch (e) { toast(esc(e.message), true, 6000); btn.disabled = false; return; }
  const poll = setInterval(async () => {
    const st = await api("/api/scan").catch(() => null), prog = $("#set-scan-prog");
    if (!prog) { clearInterval(poll); return; }               // 다른 화면으로 갔다
    if (!st) return;
    prog.innerHTML = scanLine(st);
    if (!st.running) { clearInterval(poll); toast(st.error ? `읽지 못했습니다: ${esc(st.error)}` : "음원 폴더를 다 읽었습니다", !!st.error); render(); }
  }, 1000);
}
// 점검표(설정 › 점검). ✓ ok · ✗ bad · – skip(쓰지 않음)·manual(직접 확인)
const CHECK_MARK = { ok: ["✓", "var(--green)"], bad: ["✗", "var(--red)"], skip: ["–", "var(--muted)"], manual: ["–", "var(--amber)"] };
async function checkLoad(fresh = false) {
  const box = $("#set-check");
  if (!box) return;
  box.innerHTML = `<div class="muted"><span class="spin"></span> 점검하는 중…</div>`;
  const d = await api(`/api/checkup${fresh ? "?fresh=true" : ""}`).catch(e => ({ error: e.message }));
  if (!box.isConnected) return;
  if (d.error) { box.innerHTML = `<div class="set-err">점검하지 못했습니다: ${esc(d.error)}</div>`; return; }
  box.innerHTML = `<div class="muted sp-small" style="margin-bottom:8px">✓ ${d.count.ok} · ✗ ${d.count.bad} · – ${d.count.skip + d.count.manual}</div>
    <div class="list">${d.items.map(x => { const [m, c] = CHECK_MARK[x.status] || ["?", "var(--muted)"];
      return `<div class="lrow" style="grid-template-columns:28px 1fr">
        <div style="color:${c};font-weight:700;text-align:center">${m}</div>
        <div><div class="l1">${x.n}. ${esc(x.label)}</div><div class="l2">${esc(x.value)}${x.status === "manual" ? " (직접 확인)" : ""}</div>
          ${x.fix ? `<div class="l2 sp-small">${esc(x.fix)}</div>` : ""}</div></div>`; }).join("")}</div>`;
}
async function aiTest(btn) {
  const msg = $("#set-ai-msg"), say = (t, err = false) => { msg.innerHTML = t; msg.hidden = false; msg.classList.toggle("err", err); };
  btn.disabled = true;
  say(`<span class="spin"></span> 고른 연결로 짧은 요청을 보내는 중…`);
  const r = await send("POST", "/api/ai/test", {}).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  btn.disabled = false;
  if (!r.ok) { say(`연결하지 못했습니다 — ${esc(r.data.detail || `오류 ${r.status}`)}`, true); return; }
  const d = r.data;
  say(`<span style="color:var(--green)">연결됨</span> — ${esc([modelName(d.model), d.via].filter(Boolean).join(" · "))} · ${(d.ms / 1000).toFixed(1)}초${d.reply ? ` · 답: «${esc(d.reply)}»` : ""}`);
}
// 설정 › 라이브러리: 숫자(앨범·트랙·길이·형식), 읽지 못한 파일, 캐시
const fmtBytes = b => b >= 1e12 ? `${(b / 1e12).toFixed(2)} TB` : b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : b >= 1e6 ? `${(b / 1e6).toFixed(1)} MB` : b >= 1e3 ? `${Math.round(b / 1e3)} KB` : `${b} B`;
function libStatsHTML(st) {
  if (!st) return `<div class="box"><h3>라이브러리 숫자</h3><div class="muted">불러오지 못했습니다.</div></div>`;
  const fmts = st.formats.map(f => `<span class="chip static${f.playable ? "" : " off"}"${f.playable ? "" : ` title="이 판에서는 못 틉니다"`}>${esc(f.codec)} ${f.n.toLocaleString()}</span>`).join("");
  const skipped = st.skipped_total
    ? `<div class="list set-skip">${st.skipped.map(x => `<div class="set-skip-row"><div class="l1">${esc(x.path)}</div><div class="l2">${esc(x.reason)}</div></div>`).join("")}</div>
       ${st.skipped_total > st.skipped.length ? `<p class="muted sp-small">이 밖에 ${(st.skipped_total - st.skipped.length).toLocaleString()}개가 더 있습니다.</p>` : ""}`
    : `<div class="muted">${st.scan_finished_at ? "없습니다." : "서버를 켠 뒤 아직 음원 폴더를 읽지 않았습니다."}</div>`;
  const c = st.cache, cAll = c.art.bytes + (c.am_format ? c.am_format.bytes : 0);
  return `<div class="box"><h3>라이브러리 숫자</h3><div class="kv">
      <div>앨범</div><div>${st.albums.toLocaleString()}개</div>
      <div>트랙</div><div>${st.tracks.toLocaleString()}곡</div>
      <div>전체 길이</div><div>${st.seconds ? fmtLong(st.seconds) : "—"}</div>
      <div>용량</div><div>${st.bytes ? fmtBytes(st.bytes) : "—"}</div>
      <div>형식</div><div class="set-chips">${fmts || "—"}${st.formats.some(f => !f.playable) ? `<div class="muted sp-small">흐린 형식은 이 판에서 못 틉니다(DSD·APE·손실 압축 등). 보관함에는 보이고 셔플·앨범 재생에서 건너뜁니다.</div>` : ""}</div>
      ${st.missing ? `<div>음원 폴더</div><div style="color:var(--amber)">디스크 없음 — 목록은 그대로 두었습니다</div>` : ""}</div></div>
    <div class="box"><h3>읽지 못한 파일 <span class="muted" style="font-weight:400">— 마지막으로 읽을 때${st.skipped_total ? ` · ${st.skipped_total.toLocaleString()}개` : ""}</span></h3>${skipped}
      <p class="muted sp-small" style="margin-top:10px">음원 폴더 안 경로입니다. 깨진 파일이나 음원이 아닌 파일은 목록에 넣지 않습니다. 서버를 다시 켜면 이 목록은 비고, 다음에 읽을 때 다시 채워집니다.</p></div>
    <div class="box"><h3>캐시</h3><div class="kv">
      <div>${esc(c.art.name)}</div><div>${c.art.files.toLocaleString()}개 · ${fmtBytes(c.art.bytes)}</div>
      ${c.am_format ? `<div>${esc(c.am_format.name)}</div><div>${c.am_format.files.toLocaleString()}곡 · ${fmtBytes(c.am_format.bytes)} <span class="muted">— 들어 본 Apple Music 곡의 실제 형식(캐시 지우기로 함께 지웁니다)</span></div>` : ""}
      ${c.people ? `<div>${esc(c.people.name)}</div><div>${c.people.files.toLocaleString()}줄 · 음반 ${c.people.albums.toLocaleString()}장 · ${c.people.people.toLocaleString()}명${c.people.aliases ? ` · 다른 표기 ${c.people.aliases.toLocaleString()}개를 한 사람으로${c.people.manual ? `(손으로 정한 것 ${c.people.manual.toLocaleString()})` : ""}` : ""} <span class="muted">— 곡 이야기처럼 데이터베이스에 둡니다(캐시 지우기와 따로)</span></div>` : ""}</div>
      <p class="muted" style="margin:12px 0">«캐시 지우기»는 표지 줄인 그림${c.am_format ? "과 Apple Music 곡 형식(곡마다 들어 본 형식)" : ""}만 지웁니다. 필요할 때 다시 만들어집니다.
        음원 목록·대기열·들은 기록·곡 이야기${c.people ? "·참여 정보" : ""}는 지우지 않습니다.</p>
      <button class="btn" type="button" id="set-cache-clear" ${cAll ? "" : "disabled"}>캐시 지우기</button></div>`;
}
// 보관함 참여자 채우기(0.5.0): 누를 때만 돈다. 도는 동안 이 칸만 2초마다 고쳐 그린다(설정 칸의 적던 값은 그대로).
// 옛 서버(이 API 가 없다)면 칸을 그리지 않는다
function harvestBoxHTML(h) {
  if (!h || typeof h.running !== "boolean") return "";
  const pct = h.total ? ` (${Math.round(h.done / h.total * 100)}%)` : "";
  const prog = h.running ? `${h.total ? `${h.done.toLocaleString()} / ${h.total.toLocaleString()}장${pct}` : "받을 음반을 세는 중…"}${h.current ? ` · <span class="muted">${esc(h.current)}</span>` : ""}`
    : h.finished_at ? (h.total ? `${esc(h.why || "끝남")} — ${h.done.toLocaleString()} / ${h.total.toLocaleString()}장 · ${fmtDate(h.finished_at)}`
                               : `받을 음반이 남지 않았습니다 · ${fmtDate(h.finished_at)}`) : "아직 돌리지 않았습니다";
  return `<div class="box" id="set-harvest-box"><h3>보관함 참여자 채우기</h3>
    <p class="muted" style="margin:0 0 12px">아직 Discogs·MusicBrainz 정보가 없는 음반을 한 장씩 천천히 받아 참여자(연주자·악기·프로듀서·엔지니어)를 채웁니다.
      저절로 돌지 않습니다. 곡이 막 시작한 5초와 화면이 정보를 부르는 동안은 쉽니다. 멈추면 다음에 누를 때 남은 음반부터 이어 합니다.</p>
    <div class="kv"><div>진행</div><div>${prog}</div>${h.fetched ? `<div>이번에 받은 것</div><div>${h.fetched.toLocaleString()}건</div>` : ""}</div>
    <div class="actions" style="margin-top:12px"><button class="btn" type="button" id="set-harvest" ${h.running || !h.ready ? "disabled" : ""} data-why="${esc(h.why_off || "")}">${h.running ? "채우는 중…" : "채우기 시작"}</button>
      <button class="btn" type="button" id="set-harvest-stop" ${h.running ? "" : "disabled"}>멈춤</button></div>
    <p class="muted sp-small" style="margin-top:10px">${esc(h.why_off || h.outbound || "")}</p></div>`;
}
let harvestTimer = 0;
function harvestPoll() {
  clearTimeout(harvestTimer);
  harvestTimer = setTimeout(async () => {
    if (!$("#set-harvest-box")) return;                 // 다른 화면으로 갔다
    const h = await api("/api/people/harvest").catch(() => null);
    if (!h || !$("#set-harvest-box")) return;
    $("#set-harvest-box").outerHTML = harvestBoxHTML(h);
    if (h.running) harvestPoll();
  }, 2000);
}
async function harvestSend(stop) {
  const r = await send("POST", stop ? "/api/people/harvest/stop" : "/api/people/harvest", {}).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (!r.ok) { toast(esc(r.data.detail || `하지 못했습니다(오류 ${r.status})`), true, 6000); return; }
  const box = $("#set-harvest-box");
  if (box) box.outerHTML = harvestBoxHTML(r.data);
  if (stop) toast("지금 받는 음반까지 마치고 멈춥니다. 다음에 누르면 이어 합니다.");
  harvestPoll();
}
// ECM 음반 미리 받기(0.5.17): 저절로 돈다(켠 뒤 2분·6시간마다·보관함을 다시 읽은 뒤). «지금 받기»는 기다리지 않고 한 바퀴. 도는 동안 이 칸만 고쳐 그린다. 옛 서버(이 API 가 없다)면 칸을 그리지 않는다
// 걸음(phase)마다 [단추 글, 한 줄 설명](0.5.19). 검색 걸음은 2분에 한 번만 물어 수십 분이 걸릴 수 있어, 받는 중과 다르게 말한다
function ecmStep(h) {
  return { index: ["목록 받는 중…", "ECM 사이트의 음반 주소 목록을 받는 중"], fetch: ["받는 중…", "음반 페이지를 한 장씩 받는 중"],
    translate: ["옮기는 중…", "소개 글을 한국어로 옮기는 중"],
    search: ["남은 음반 검색 중…", `목록에서 못 찾은 음반을 검색으로 찾는 중 · ${(h.pending || 0).toLocaleString()}장 남음 · 2분에 한 번만 물어 오래 걸립니다`] }[h.phase]
    || ["받는 중…", "받는 중"];
}
function ecmBoxHTML(h) {
  if (!h || typeof h.running !== "boolean") return "";
  const n = x => (x || 0).toLocaleString();
  const line = `ECM 음반 ${n(h.total)}장 · 받음 ${n(h.found)} · 못 찾음 ${n(h.missing)} · 남음 ${n(h.pending)} · 한국어 ${n(h.translated)}`;
  const step = h.running ? ecmStep(h) : null;
  const doing = step ? `${step[1]}${h.current ? ` · ${esc(h.current)}` : ""}` : "";
  return `<div class="box" id="set-ecm-box"${h.running ? ` data-run="1"` : ""}><h3>ECM 음반 정보</h3>
    <div>${line}</div>
    ${doing ? `<div class="muted sp-small">${doing}</div>` : ""}
    ${h.last_error ? `<div class="sp-small" style="color:var(--red)">${esc(h.last_error)}</div>` : ""}
    <div class="actions" style="margin-top:12px"><button class="btn" type="button" id="set-ecm" ${h.running || !h.on ? "disabled" : ""} data-why="${h.on ? "" : "ECM 공식 사이트를 꺼 두었습니다. 위에서 켜고 저장하세요"}">${step ? step[0] : "지금 받기"}</button></div>
    <p class="muted sp-small" style="margin-top:10px">보관함의 ECM 음반을 한 장씩 천천히 받습니다. 다 받으면 소개 글을 하나씩 한국어로 옮깁니다(AI 해설을 켰을 때만. 고른 AI 연결의 사용량이나 요금이 듭니다).
      그다음 목록에서 못 찾은 음반을 검색으로 찾습니다. 검색은 2분에 한 번만 해서 오래 걸릴 수 있습니다.
      누르지 않아도 서버를 켠 2분 뒤와 6시간마다, 보관함을 다시 읽은 뒤에 저절로 돕니다.</p></div>`;
}
let ecmTimer = 0;
function ecmPoll() {
  clearTimeout(ecmTimer);
  ecmTimer = setTimeout(async () => {
    if (!$("#set-ecm-box")) return;                     // 다른 화면으로 갔다
    const h = await api("/api/ecm/status").catch(() => null);
    if (!h || !$("#set-ecm-box")) return;
    $("#set-ecm-box").outerHTML = ecmBoxHTML(h);
    if (h.running) ecmPoll();
  }, 3000);
}
async function ecmFetch() {
  const r = await send("POST", "/api/ecm/fetch", {}).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (!r.ok) { toast(esc(r.data.detail || `하지 못했습니다(오류 ${r.status})`), true, 6000); return; }
  if ($("#set-ecm-box")) $("#set-ecm-box").outerHTML = ecmBoxHTML(r.data);
  ecmPoll();
}
// 내 음반 미리 받기(0.5.20, app/prefill.py): 저절로 돈다. 켜 두었으면 이 칸만 5초마다 고쳐 그린다
function prefillBoxHTML(h) {
  if (!h) return "";
  const n = x => (x || 0).toLocaleString(), t = h.translate || {}, g = t.guess || {};
  let line, more = "";
  if (!h.on) line = "꺼 두었습니다. 받아 둔 것은 그대로 보입니다.";
  else if (!h.services.length) line = "켜 둔 서비스가 없어 받지 않습니다.";
  else if (!h.ready) line = "서버를 막 켜서 아직 세지 못했습니다.";
  else {
    line = `음반 ${n(h.albums.total)}장 · 받음 ${n(h.albums.done)} · 남음 ${n(h.albums.pending)}<br>곡 ${n(h.songs.total)}곡 · 받음 ${n(h.songs.done)} · 남음 ${n(h.songs.pending)}`;
    if (t.on) more = `한국어로 옮길 글 ${n(t.waiting)}편 · 이번에 켠 뒤로 옮긴 글 ${n(t.done)}편${g.texts ? ` · 앞으로 더 나올 글 약 ${n(g.texts)}편(어림)` : ""}`;
    else if (t.waiting) more = `옮기지 않은 외국어 글 ${n(t.waiting)}편 · AI 해설을 껐거나 AI 연결을 고르지 않아 원문으로 보입니다`;
  }
  const what = { album: "음반을 받는 중", song: "곡을 받는 중", translate: "한국어로 옮기는 중" }[h.phase] || "받는 중";
  const doing = !h.running ? "" : h.rest ? `쉬는 중 — ${esc(h.rest)}` : `${what}${h.current ? ` · ${esc(h.current)}` : ""}`;
  return `<div class="box" id="set-prefill-box"${h.on ? ` data-run="1"` : ""}><h3>내 음반 미리 받기</h3>
    <div>${line}</div>
    ${more ? `<div>${more}</div>` : ""}
    ${doing ? `<div class="muted sp-small">${doing}</div>` : ""}
    ${h.last_error ? `<div class="sp-small" style="color:var(--red)">${esc(h.last_error)}</div>` : ""}
    <p class="muted sp-small" style="margin-top:10px">많이 들은 음반과 새로 넣은 음반부터 하나씩 천천히 받습니다. 음악이 막 시작했거나 다른 일이 있으면 쉽니다.
      서버를 켜고 5분 뒤에 저절로 시작합니다. 서버를 다시 켜도 이어서 받습니다.</p></div>`;
}
let prefillTimer = 0;
function prefillPoll() {
  clearTimeout(prefillTimer);
  prefillTimer = setTimeout(async () => {
    if (!$("#set-prefill-box")) return;                 // 다른 화면으로 갔다
    const h = await api("/api/prefill/status").catch(() => null);
    if (h && $("#set-prefill-box")) $("#set-prefill-box").outerHTML = prefillBoxHTML(h);
    prefillPoll();
  }, 5000);
}
// 음량 재기(0.5.15, app/loudness.py): 누를 때만 돈다. 도는 동안 이 칸만 2초마다 고쳐 그린다. 옛 서버면 칸을 그리지 않는다
function loudBoxHTML(h) {
  if (!h || typeof h.running !== "boolean") return "";
  const n = x => x.toLocaleString();
  const prog = h.running ? `${n(h.done)} / ${n(h.todo)}곡${h.paused ? ` · 쉬는 중(${esc(h.paused)})` : h.current ? ` · <span class="muted">${esc(h.current)}</span>` : ""}`
    : h.finished_at ? `${esc(h.why || "끝남")} — ${n(h.done)} / ${n(h.todo)}곡 · ${fmtDate(h.finished_at)}` : "";
  const nothing = !h.running && !h.left && !h.failed;
  return `<div class="box" id="set-loud-box"><h3>음량 재기</h3>
    <p class="muted" style="margin:0 0 12px">곡마다 라우드니스(LUFS)·트루 피크(dBTP)·DR 을 파일에서 재어 앨범과 재생 화면에 보입니다. 파일은 읽기만 하고 고치지 않습니다.
      저절로 돌지 않습니다. 재생 중이거나 음원 폴더를 읽는 동안은 쉬었다가 저절로 잇습니다. 멈추면 다음에 누를 때 남은 곡부터 이어 합니다.</p>
    <div class="kv"><div>잰 곡</div><div>${n(h.measured)} / ${n(h.total)}곡${h.left ? ` <span class="muted">— 남은 곡 ${n(h.left)}</span>` : ""}${h.failed ? ` <span class="muted">· 재지 못한 곡 ${n(h.failed)}(다시 누르면 한 번 더 해 봅니다)</span>` : ""}</div>
      ${prog ? `<div>진행</div><div>${prog}</div>` : ""}${h.error ? `<div>마지막 실패</div><div class="muted">${esc(h.error)}</div>` : ""}</div>
    <div class="actions" style="margin-top:12px"><button class="btn" type="button" id="set-loud" ${h.running || !h.ffmpeg || nothing ? "disabled" : ""}
        data-why="${esc(h.why_off || (nothing ? (h.total ? "모두 쟀습니다" : "보관함에 곡이 없습니다") : ""))}">${h.running ? "재는 중…" : "재기 시작"}</button>
      <button class="btn" type="button" id="set-loud-stop" ${h.running ? "" : "disabled"}>멈춤</button></div>
    ${h.why_off ? `<p class="muted sp-small" style="margin-top:10px">${esc(h.why_off)}</p>` : ""}</div>`;
}
let loudTimer = 0;
function loudPoll() {
  clearTimeout(loudTimer);
  loudTimer = setTimeout(async () => {
    if (!$("#set-loud-box")) return;                    // 다른 화면으로 갔다
    const h = await api("/api/loudness").catch(() => null);
    if (!$("#set-loud-box")) return;
    if (h) $("#set-loud-box").outerHTML = loudBoxHTML(h);
    if (!h || h.running) loudPoll();
  }, 2000);
}
async function loudSend(stop) {
  const r = await send("POST", stop ? "/api/loudness/stop" : "/api/loudness/start", {}).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (!r.ok) { toast(esc(r.data.detail || `하지 못했습니다(오류 ${r.status})`), true, 6000); return; }
  const box = $("#set-loud-box");
  if (box) box.outerHTML = loudBoxHTML(r.data);
  loudPoll();
}
async function setCacheClear() {
  if (!confirm("표지 줄인 그림 캐시와 Apple Music 곡 형식(들어 본 형식)을 지웁니다. 필요하면 다시 만들어집니다. 지울까요?")) return;
  const r = await send("POST", "/api/cache/clear", {}).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (!r.ok) { toast(esc(r.data.detail || `지우지 못했습니다(오류 ${r.status})`), true, 6000); return; }
  const d = r.data.done, n = Object.values(d).reduce((a, x) => a + x.files, 0), b = Object.values(d).reduce((a, x) => a + x.bytes, 0);
  toast(`캐시 ${n.toLocaleString()}개(${fmtBytes(b)})를 지웠습니다`, false, 5000);
  render();
}
/* ---------------------------------------------------------------- 백업 (설정 3단계)
   백업 하나 = 백업 폴더의 zip 하나. 되돌리기는 준비만 하고, 서버를 다시 켤 때 바꾼다(위 «다시 켜기» 띠). */
function backupTopHTML(b) {
  if (b.error) return `<div class="box"><h3>백업</h3><div class="muted">불러오지 못했습니다: ${esc(b.error)}</div></div>`;
  const st = b.status || {}, n = b.newest, err = st.last_error;
  const auto = b.auto.on ? `켬 — ${b.auto.every_days}일마다, 자동 백업은 ${b.auto.keep}개까지 남김${b.due ? ` · 다음 예정 ${b.due * 1000 <= Date.now() ? "곧(한 시간 안)" : fmtDate(b.due)}` : ""}` : "꺼 둠";
  return `<div class="box"><h3>백업</h3>
    <p class="muted" style="margin:0 0 14px">백업은 설정과 음원 목록·들은 기록·곡 이야기·대기열을 zip 파일 하나로 남깁니다.
      <b>음원 파일은 백업하지 않습니다</b> — 음원은 따로 복사해 두세요. 비밀값(Discogs 토큰·접속 비밀번호)도 넣지 않아, 되돌려도 지금 값을 그대로 씁니다.</p>
    <div class="kv"><div>백업 폴더</div><div>${esc(b.dir)}${b.dir_default ? ` <span class="muted">— 기본(설정 폴더 안)</span>` : ""}${b.dir_ok ? "" : ` <span style="color:var(--red)">— 보이지 않습니다</span>`}</div>
      <div>마지막 백업</div><div>${n ? `${fmtDate(n.created_ts)} <span class="muted">— ${esc(n.kind_label || n.name)}</span>` : `<span class="muted">아직 없음</span>`}</div>
      <div>자동 백업</div><div>${esc(auto)}</div>
      ${err ? `<div>마지막 오류</div><div style="color:var(--red)">${fmtDate(err.at)} — ${esc(err.why)}</div>` : ""}</div>
    <div class="actions" style="margin-top:16px"><button class="btn primary" type="button" id="set-backup-now" ${st.running ? "disabled" : ""}>지금 백업</button></div></div>`;
}
function backupListHTML(b) {
  if (b.error) return "";
  const rows = b.items.map(x => `<div class="bk-row${x.valid ? "" : " bad"}" data-bk="${esc(x.name)}">
      <div class="bk-main"><div class="l1">${x.created_ts ? fmtDate(x.created_ts) : esc(x.name)}${x.kind_label ? ` <span class="chip static">${esc(x.kind_label)}</span>` : ""}</div>
        <div class="l2">${esc(x.name)} · ${fmtBytes(x.size)}${x.version ? ` · 판 ${esc(x.version)}` : ""}${x.valid && x.tracks != null ? ` · ${x.tracks.toLocaleString()}곡 · 들은 기록 ${(x.plays || 0).toLocaleString()}번` : ""}${x.host ? ` · ${esc(x.host)}` : ""}</div>
        ${x.valid ? "" : `<div class="l2 err">쓸 수 없는 백업 — ${esc(x.why)}</div>`}</div>
      <div class="bk-btns"><button class="btn small" type="button" data-bk-restore="${esc(x.name)}" ${x.valid ? "" : "disabled"}>되돌리기</button>
        <button class="btn small" type="button" data-bk-del="${esc(x.name)}">지우기</button></div></div>`).join("");
  return `<div class="box"><h3>백업 목록 <span class="muted" style="font-weight:400">— ${b.items.length}개</span></h3>
    ${rows ? `<div class="list bk-list">${rows}</div>` : `<div class="muted">아직 백업이 없습니다.</div>`}
    <p class="muted sp-small" style="margin-top:12px">«되돌리기»는 그 백업 때의 설정·음원 목록·들은 기록·대기열로 돌아갑니다. 먼저 지금 상태를 «되돌리기 전 백업»으로 남기고,
      서버를 다시 켤 때 바꿉니다. 바뀌기 전 파일은 설정 폴더의 restore-replaced-날짜 폴더에도 남습니다.</p></div>`;
}
async function backupNow(btn) {
  btn.disabled = true;
  toast(`<span class="spin"></span> 백업하는 중…`, false, 0);
  const r = await send("POST", "/api/backup", {}).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (!r.ok) { toast(esc(r.data.detail || `백업하지 못했습니다(오류 ${r.status})`), true, 6000); btn.disabled = false; return; }
  toast(`백업했습니다 · ${esc(r.data.name)} (${fmtBytes(r.data.size)})`, false, 5000);
  render();
}
async function backupDelete(name) {
  if (!confirm(`백업 ${name} 을(를) 지웁니다. 지우면 되살릴 수 없습니다. 지울까요?`)) return;
  const r = await send("DELETE", `/api/backups/${encodeURIComponent(name)}`, {}).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (!r.ok) { toast(esc(r.data.detail || `지우지 못했습니다(오류 ${r.status})`), true, 6000); return; }
  toast("백업을 지웠습니다");
  render();
}
async function backupRestore(name, force = false) {
  if (!force && !confirm(`백업 ${name} 때로 되돌립니다.\n\n설정·음원 목록·들은 기록·곡 이야기·대기열이 그때로 돌아갑니다. 그 뒤에 생긴 들은 기록은 빠집니다(되돌리기 전 백업에는 남습니다).\n`
      + "지금 상태는 먼저 «되돌리기 전 백업»으로 남깁니다. 비밀값(키체인)은 지금 것을 그대로 씁니다.\n서버를 다시 켜야 바뀝니다. 되돌릴까요?")) return;
  toast(`<span class="spin"></span> 백업을 검사하고 되돌리기를 준비하는 중…`, false, 0);
  const r = await send("POST", `/api/backups/${encodeURIComponent(name)}/restore`, { confirm: true, force })
    .catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (r.status === 409) {
    toast("", false, 1);
    if (confirm(`${r.data.detail}\n\n그래도 되돌릴까요?`)) backupRestore(name, true);
    return;
  }
  if (!r.ok) { toast(esc(r.data.detail || `되돌리지 못했습니다(오류 ${r.status})`), true, 8000); return; }
  toast(`되돌리기를 준비했습니다 · 서버를 다시 켜면 바뀝니다 (되돌리기 전 백업 ${esc(r.data.safety_backup)})`, false, 6000);
  render();
}
async function backupUnrestore() {
  const r = await send("DELETE", "/api/backups-pending", {}).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (!r.ok) { toast(esc(r.data.detail || `취소하지 못했습니다(오류 ${r.status})`), true, 6000); return; }
  toast("되돌리기를 취소했습니다");
  render();
}
async function logoutAll() {
  if (!confirm("그동안 로그인한 모든 기기가 다시 비밀번호를 넣어야 합니다(이 기기는 그대로입니다). 로그아웃할까요?")) return;
  const r = await send("POST", "/api/access/logout-all", {}).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  toast(r.ok ? "모든 기기를 로그아웃했습니다" : esc(r.data.detail || `하지 못했습니다(오류 ${r.status})`), !r.ok, 5000);
}
async function setLogLoad() {
  const box = $("#set-log");
  if (!box) return;
  box.textContent = "불러오는 중…";
  try {
    const d = await api("/api/log/tail?n=200");
    box.textContent = d.lines.length ? d.lines.join("\n") : (d.why || "기록이 비어 있습니다.");
    box.scrollTop = box.scrollHeight;
  } catch (e) { box.textContent = `기록을 읽지 못했습니다: ${e.message}`; }
}

/* ---------------------------------------------------------------- 폴더 고르기 (설정 2단계)
   이 서버 컴퓨터의 폴더를 눌러 가며 고른다. 폴더만 보이고 숨은 폴더(«.»으로 시작)는 빠진다.
   서버가 준 경로(path)를 그대로 다시 보낸다 — 화면 이름(name)은 NFC 로 바꾼 것이라 경로로 쓰면 안 된다. */
function pickFolder(start, title = "폴더 고르기") {
  return new Promise(resolve => {
    const wrap = document.createElement("div");
    wrap.className = "picker-wrap";
    wrap.innerHTML = `<div class="picker" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="picker-head"><b>${esc(title)}</b><div class="picker-roots"></div></div>
      <div class="picker-path"></div>
      <div class="picker-list"></div>
      <div class="picker-foot"><button class="btn small" type="button" data-pk="up">위로</button><span class="sp"></span>
        <button class="btn small" type="button" data-pk="cancel">취소</button>
        <button class="btn small primary" type="button" data-pk="ok">여기로 정하기</button></div></div>`;
    document.body.appendChild(wrap);
    let cur = null;
    const done = v => { wrap.remove(); document.removeEventListener("keydown", onKey); resolve(v); };
    const onKey = e => { if (e.key === "Escape") done(null); };
    document.addEventListener("keydown", onKey);
    async function open(path, fallback = true) {
      const list = $(".picker-list", wrap);
      list.innerHTML = `<div class="muted picker-msg"><span class="spin"></span></div>`;
      const r = await fetch(`/api/fs/dirs?path=${encodeURIComponent(path || "")}`).then(async x => ({ ok: x.ok, d: await x.json().catch(() => ({})) }))
        .catch(e => ({ ok: false, d: { detail: e.message } }));
      if (!r.ok) {
        if (fallback && path) return open("", false);      // 처음 연 곳이 없으면 홈 폴더에서 시작
        if (cur) return show(cur, r.d.detail || "열지 못했습니다");   // 못 연 폴더: 있던 폴더를 그대로 두고 까닭만 위에
        list.innerHTML = `<div class="picker-msg err">${esc(r.d.detail || "열지 못했습니다")}</div>`;
        return;
      }
      show(r.d);
    }
    function show(d, err = "") {
      const list = $(".picker-list", wrap);
      cur = d;
      $(".picker-roots", wrap).innerHTML = d.roots.map(x => `<button class="chip" type="button" data-pk-go="${esc(x.path)}">${esc(x.name)}</button>`).join("");
      $(".picker-path", wrap).textContent = d.display;
      $('[data-pk="up"]', wrap).disabled = !d.parent;
      list.innerHTML = (err ? `<div class="picker-msg err">${esc(err)}</div>` : "") + (d.dirs.length
        ? d.dirs.map(x => `<button class="picker-row" type="button" data-pk-go="${esc(x.path)}">${ic("folder")}<span>${esc(x.name)}</span></button>`).join("")
          + (d.more ? `<div class="muted picker-msg">폴더가 너무 많아 앞의 일부만 보입니다. 경로를 칸에 직접 넣어도 됩니다.</div>` : "")
        : `<div class="muted picker-msg">이 안에는 폴더가 없습니다.</div>`);
      list.scrollTop = 0;
    }
    wrap.addEventListener("click", e => {
      if (e.target === wrap) return done(null);
      const b = e.target.closest("[data-pk],[data-pk-go]");
      if (!b || b.disabled) return;
      if (b.dataset.pkGo) open(b.dataset.pkGo, false);
      else if (b.dataset.pk === "up" && cur && cur.parent) open(cur.parent, false);
      else if (b.dataset.pk === "cancel") done(null);
      else if (b.dataset.pk === "ok" && cur) done(cur.path);
    });
    open(start && start.startsWith("/") ? start : "");
  });
}
// 폴더 칸 옆 «폴더 고르기»: 고른 경로를 칸에 넣고 input 이벤트를 보내 «바뀜»으로 잡히게 한다
async function pickInto(input) {
  const v = await pickFolder(input.value.trim());
  if (v == null) return;
  input.value = v;
  input.dispatchEvent(new Event("input", { bubbles: true }));
}
routes.settings = async (q, arg) => {
  const here = routeMark();
  const [d, s] = await Promise.all([api("/api/settings"), api("/api/system")]);
  if (!here()) return;      // 탭을 빠르게 옮기면 앞 탭의 답이 set.tab·set.data 를 덮지 않게
  system = s;
  refreshTop(s);
  set.data = d;
  set.tab = d.tabs.some(t => t.id === arg) ? arg : d.tabs[0].id;
  set.dirty = {};
  set.clear = {};
  const ex = await setExtra(set.tab, s);
  if (!here()) return;
  const fields = setFields();
  const form = fields.length ? `<div class="box set-form">${fields.map(setFieldHTML).join("")}
      ${fields.some(f => f.type !== "readonly") ? `<div class="set-actions"><button class="btn primary" type="button" id="set-save" disabled>저장</button></div>` : ""}</div>` : "";
  view.innerHTML = `<div class="page" id="set-page"><h1 class="page-title">설정</h1><div class="page-sub">75 streams of music</div>
    ${setRestartHTML(d)}
    <div class="set-wrap">
      <nav class="set-tabs">${d.tabs.map(t => `<a class="set-tab ${t.id === set.tab ? "on" : ""}" href="#/settings/${t.id}">${esc(t.name)}</a>`).join("")}</nav>
      <div class="set-body">${ex.before}${form}${ex.after}</div>
    </div></div>`;
  const page = $("#set-page");
  page.addEventListener("input", e => { const k = e.target.closest("[data-key]"); if (k) setTrack(k.dataset.key); });
  page.addEventListener("click", e => {
    const b = e.target.closest("[data-set-clear],[data-set-restart],[data-set-pick],[data-set-unrestore],[data-bk-restore],[data-bk-del],#set-save,#set-rescan,#set-rescan-full,#set-cache-clear,#set-harvest,#set-harvest-stop,#set-ecm,#set-loud,#set-loud-stop,#set-log-refresh,#set-backup-now,#set-logout-all,#set-ai-test,#set-check-refresh,#set-scan-start,.set-tab");
    if (!b || b.disabled) return;
    if (b.dataset.setPick) pickInto(page.querySelector(`.set-field[data-field="${CSS.escape(b.dataset.setPick)}"] input`));
    else if (b.id === "set-backup-now") backupNow(b);
    else if (b.dataset.bkRestore) backupRestore(b.dataset.bkRestore);
    else if (b.dataset.bkDel) backupDelete(b.dataset.bkDel);
    else if ("setUnrestore" in b.dataset) backupUnrestore();
    else if (b.id === "set-logout-all") logoutAll();
    else if (b.id === "set-rescan-full") setRescan(true);
    else if (b.id === "set-cache-clear") setCacheClear();
    else if (b.id === "set-harvest" || b.id === "set-harvest-stop") harvestSend(b.id === "set-harvest-stop");
    else if (b.id === "set-ecm") ecmFetch();
    else if (b.id === "set-loud" || b.id === "set-loud-stop") loudSend(b.id === "set-loud-stop");
    else if (b.id === "set-log-refresh") setLogLoad();
    else if (b.id === "set-ai-test") aiTest(b);
    else if (b.id === "set-check-refresh") checkLoad(true);
    else if (b.id === "set-scan-start") scanStart(b);
    else if (b.matches(".set-tab")) {
      if (Object.keys(set.dirty).length && !confirm("저장하지 않은 값이 있습니다. 버리고 옮길까요?")) e.preventDefault();
    } else if (b.dataset.setClear) {
      const k = b.dataset.setClear, inp = page.querySelector(`.set-field[data-field="${CSS.escape(k)}"] input`);
      set.clear[k] = !set.clear[k];
      inp.value = "";
      inp.disabled = set.clear[k];
      inp.placeholder = set.clear[k] ? "저장하면 지웁니다" : "저장됨 — 바꾸려면 새 값을 넣으세요";
      b.textContent = set.clear[k] ? "되돌리기" : "지우기";
      const pw2 = page.querySelector(`[data-pw2="${CSS.escape(k)}"]`);   // 지울 때는 «한 번 더» 칸이 필요 없다
      if (pw2) { pw2.value = ""; pw2.hidden = set.clear[k]; }
      setTrack(k);
    } else if (b.dataset.setRestart) setRestart(b.dataset.setRestart === "1");
    else if (b.id === "set-save") setSave();
    else if (b.id === "set-rescan") setRescan();
  });
  if (set.tab === "about") setLogLoad();
  if (set.tab === "check") checkLoad();
  if (set.tab === "storage") libCheckSoon(0);
  setWhen();
  if (set.tab === "dsp") dspMount($("#dsp-host"));
  if (set.tab === "library" && $("#set-harvest-stop") && !$("#set-harvest-stop").disabled) harvestPoll();
  if ($("#set-ecm-box") && $("#set-ecm-box").dataset.run) ecmPoll();
  if ($("#set-prefill-box") && $("#set-prefill-box").dataset.run) prefillPoll();
  if (set.tab === "library" && $("#set-loud-stop") && !$("#set-loud-stop").disabled) loudPoll();
  const dev = fields.find(f => f.type === "device");
  if (dev) devLoad(page.querySelector(".set-dev"), dev.value, s.output_device_name);
};

/* ================================================================ 처음 설정 안내 (#/setup, 설정 2단계)
   음원 폴더를 한 번도 정하지 않은 설치에서만 띄운다(/api/system 의 first_run). 브라우저 창마다 한 번만 저절로 열린다.
   1 음원 폴더(꼭) → 2 출력 장치(건너뛸 수 있음) → 3 이름(건너뛸 수 있음) → 4 마치기(PUT /api/settings).
   건너뛴 단계의 값은 보내지 않는다. 다시 켜야 하는 값이 있으면 설정 화면과 같은 «서버 다시 켜기»를 쓴다. */
const guide = { step: 0, vals: {}, skip: {}, base: {} };
const GUIDE_STEPS = ["음원 폴더", "출력 장치", "이름", "마치기"];
function guideField(key) {
  for (const t of set.data.tabs) { const f = t.fields.find(x => x.key === key); if (f) return f; }
  return null;
}
function guideHTML() {
  const g = guide, v = g.vals, n = g.step;
  const dots = GUIDE_STEPS.map((t, i) => `<span class="gd-step ${i === n ? "on" : i < n ? "done" : ""}">${i + 1}. ${esc(t)}</span>`).join("");
  let body = "", btns = "";
  if (n === 0) {
    // 폴더 구조(설정 3단계): 고르는 칸 하나와 고른 것의 한 줄 설명. 기본값(장르/아티스트/앨범)을 골라 둔다.
    const lf = guideField("library_layout"), opts = (lf && lf.options) || [], cur = opts.find(o => o.value === v.library_layout) || opts[0];
    body = `<h2>음원 폴더를 골라 주세요</h2>
      <p>75 streams of music 이 읽을 음원 폴더입니다. 이 컴퓨터에 있거나 연결된 폴더(외장 디스크 등)여야 합니다. 파일은 읽기만 합니다.</p>
      <div class="set-path"><input class="set-in" id="gd-lib" type="text" value="${esc(v.library_root || "")}" placeholder="예: ~/Music/음원 또는 /Volumes/디스크 이름/MUSIC" spellcheck="false" autocapitalize="off" autocomplete="off">
        <button class="btn small" type="button" data-gd="pick">${ic("folder")}폴더 고르기</button></div>
      <div class="set-err" id="gd-err" hidden></div>
      ${opts.length ? `<label class="gd-layout">폴더 안의 구조<select class="set-in" id="gd-layout">${opts.map(o => `<option value="${esc(o.value)}" ${o === cur ? "selected" : ""}>${esc(o.label)}</option>`).join("")}</select></label>
      <p class="muted" id="gd-layout-help">${esc(cur.help)}</p>` : ""}`;
    btns = `<span class="sp"></span><button class="btn primary" type="button" data-gd="next">다음</button>`;
  } else if (n === 1) {
    body = `<h2>소리를 낼 장치를 골라 주세요</h2>
      <p>재생 엔진이 소리를 보낼 장치입니다(USB DAC 등). 틀 때 그 장치를 혼자 쓰고, 곡의 형식에 맞춰 장치를 바꾸며, 멈추면 처음대로 돌려놓습니다.</p>
      <p class="muted">그동안 다른 앱(Apple Music 등)은 그 장치로 소리를 내지 못합니다. 나중에 설정 › 오디오에서 바꿀 수 있습니다.</p>
      <div class="set-opts" id="gd-dev" role="radiogroup" aria-label="출력 장치"><div class="muted">장치 목록을 묻는 중…</div></div>`;
    btns = `<button class="btn" type="button" data-gd="back">이전</button><span class="sp"></span>
      <button class="btn" type="button" data-gd="skip">건너뛰기</button><button class="btn primary" type="button" data-gd="next">다음</button>`;
  } else if (n === 2) {
    body = `<h2>이름 (고르지 않아도 됩니다)</h2>
      <p>화면 오른쪽 위 동그라미에 첫 글자가 나옵니다. 비워 두면 동그라미를 감춥니다.</p>
      <input class="set-in" id="gd-name" type="text" maxlength="40" value="${esc(v.user_name || "")}" autocomplete="off">`;
    btns = `<button class="btn" type="button" data-gd="back">이전</button><span class="sp"></span>
      <button class="btn" type="button" data-gd="skip">건너뛰기</button><button class="btn primary" type="button" data-gd="next">다음</button>`;
  } else {
    const lo = ((guideField("library_layout") || {}).options || []).find(o => o.value === v.library_layout);
    const rows = [["음원 폴더", v.library_root], ...(lo ? [["폴더 구조", lo.label]] : []),
      ["출력 장치", g.skip.dev ? "건너뜀 — 나중에 설정 › 오디오에서" : (v.output_device ? guideDevName(v.output_device) : "고르지 않음")],
      ["이름", g.skip.name ? "건너뜀" : (v.user_name || "(비워 둠)")]];
    body = `<h2>이대로 저장할까요?</h2>
      <div class="kv">${rows.map(r => `<div>${esc(r[0])}</div><div>${esc(r[1])}</div>`).join("")}</div>
      <p class="muted">나중에 설정 화면에서 언제든 바꿀 수 있습니다. 저장한 뒤 <a href="#/settings/check">설정 › 점검</a>에서
        처음 쓰는 분이 확인할 것(재생 엔진·장치·폴더 권한·서비스·접속 범위)을 한눈에 볼 수 있습니다.</p>
      <div class="set-err" id="gd-err" hidden></div>
      <div class="set-bar" id="set-restart" hidden><div><b>서버를 다시 켜야 적용되는 설정이 있습니다</b>
        <div class="set-bar-msg" id="set-restart-msg" hidden></div></div>
        <div class="set-bar-btns"><button class="btn small" type="button" data-gd="restart">서버 다시 켜기</button><a class="btn small" href="#/home">나중에</a></div></div>`;
    btns = `<button class="btn" type="button" data-gd="back">이전</button><span class="sp"></span>
      <button class="btn primary" type="button" data-gd="save">저장하고 시작</button>`;
  }
  return `<h1 class="page-title">처음 설정</h1><div class="page-sub">75 streams of music 을 쓰기 전에 세 가지만 정합니다</div>
    <div class="gd-steps">${dots}</div><div class="box gd-box">${body}<div class="gd-btns">${btns}</div></div>
    <p class="muted gd-later"><a href="#/settings">설정 화면으로 가기</a> · 안내는 화면 위 띠에서 다시 열 수 있습니다.</p>`;
}
function guideRead() {      // 지금 단계의 칸 값을 guide.vals 로
  const val = id => { const el = $(id); return el ? el.value : undefined; };
  if (guide.step === 0) { guide.vals.library_root = val("#gd-lib").trim(); const lay = val("#gd-layout"); if (lay !== undefined) guide.vals.library_layout = lay; }
  if (guide.step === 1) { const c = document.querySelector("#gd-dev input:checked"); if (c) guide.vals.output_device = c.value; }
  if (guide.step === 2) guide.vals.user_name = val("#gd-name");
}
// 바깥 칸(#gd-page)은 그대로 두고 안만 바꾼다 — 누르기 처리는 바깥 칸에 한 번만 붙인다
function guideShow() {
  const p = $("#gd-page"); if (!p) return;
  p.innerHTML = guideHTML(); applyIcons(p); p.querySelector("input")?.focus();
  if (guide.step === 1) devLoad($("#gd-dev"), guide.vals.output_device || "", "").then(d => { if (d) guide.devs = d.devices; });
}
const guideDevName = uid => ((guide.devs || []).find(x => x.uid === uid) || {}).name || uid;
async function guideNext() {
  guideRead();
  if (guide.step === 0) {   // 음원 폴더는 꼭: 있는지·읽을 수 있는지·음원 파일이 있는지 서버에 물어본다(/api/library/check)
    const err = $("#gd-err"), p = guide.vals.library_root;
    const r = p ? await fetch(`/api/library/check?path=${encodeURIComponent(p)}`).then(async x => x.json().catch(() => ({}))).catch(e => ({ ok: false, why: e.message }))
      : { ok: false, why: "음원 폴더를 골라 주세요" };
    if (!r.ok) { err.textContent = [r.why || r.detail || "열 수 없는 폴더입니다", r.fix].filter(Boolean).join(" — "); err.hidden = false; return; }
    toast(`음원 파일 ${(r.audio || 0).toLocaleString()}개${r.more ? " 넘게" : ""} 찾았습니다`);
  }
  if (guide.step === 1) guide.skip.dev = false;
  if (guide.step === 2) guide.skip.name = false;
  guide.step++;
  guideShow();
}
async function guideSave() {
  const v = guide.vals, base = guide.base, values = {};
  const put = (k, x) => { if (x !== base[k]) values[k] = x; };
  put("library_root", v.library_root);
  if (v.library_layout !== undefined) put("library_layout", v.library_layout);
  if (!guide.skip.dev && v.output_device !== undefined) put("output_device", v.output_device);
  if (!guide.skip.name) put("user_name", v.user_name);
  const err = $("#gd-err"), btn = $('[data-gd="save"]');
  btn.disabled = true;
  const r = await send("PUT", "/api/settings", { values }).catch(e => ({ ok: false, status: 0, data: { detail: e.message } }));
  if (!r.ok) {
    const errs = r.data.errors || {};
    err.textContent = Object.entries(errs).map(([k, m]) => `${(guideField(k) || {}).label || k}: ${m}`).join(" · ") || r.data.detail || `저장하지 못했습니다(오류 ${r.status})`;
    err.hidden = false;
    btn.disabled = false;
    return;
  }
  await refreshSystem();
  if (r.data.restart_needed && r.data.restart_needed.length) {
    btn.hidden = true;
    $("#set-restart").hidden = false;
    $("#set-restart-msg").textContent = `${r.data.restart_needed.map(k => (guideField(k) || {}).label || k).join(", ")} — 서버를 다시 켜면 적용됩니다`;
    $("#set-restart-msg").hidden = false;
    return;
  }
  toast("설정을 마쳤습니다");
  go("#/home");
}
async function guideRestart(force) {
  const msg = $("#set-restart-msg"), btns = $("#set-restart .set-bar-btns");
  const say = (t, e = false) => { msg.textContent = t; msg.hidden = false; msg.classList.toggle("err", e); };
  btns.querySelectorAll("button").forEach(b => (b.disabled = true));
  const res = await restartServer(force, say);
  if (res === "busy") btns.innerHTML = `<button class="btn small" type="button" data-gd="restart-force">그래도 다시 켜기</button><a class="btn small" href="#/home">나중에</a>`;
  else if (res === "fail") btns.querySelectorAll("button").forEach(b => (b.disabled = false));
  else { toast("설정을 마쳤습니다"); go("#/home"); }
}
routes.setup = async () => {
  sessionStorage.setItem("setup-seen", "1");
  const here = routeMark();
  const [d, s] = await Promise.all([api("/api/settings"), api("/api/system")]);
  if (!here()) return;
  system = s;
  refreshTop(s);
  set.data = d;
  if (!d.first_run) {       // 이미 설정한 설치: 안내 대신 설정 화면으로 이끈다
    view.innerHTML = `<div class="page"><h1 class="page-title">처음 설정</h1><div class="box"><p>이미 설정되어 있습니다. 바꿀 것은 설정 화면에서 고칩니다.</p>
      <div class="actions"><a class="btn primary" href="#/settings">설정 열기</a></div></div></div>`;
    return;
  }
  const val = k => { const f = guideField(k); return f ? f.value : ""; };
  guide.base = { library_root: val("library_root"), library_layout: val("library_layout"), output_device: val("output_device"), user_name: val("user_name") };
  if (!guide.vals.library_root && guide.step === 0) guide.vals = { ...guide.base };
  view.innerHTML = `<div class="page gd-page" id="gd-page"></div>`;
  guideShow();
  const page = $("#gd-page");
  page.addEventListener("change", e => {     // 폴더 구조를 고르면 그 설명으로 바꾼다
    if (e.target.id !== "gd-layout") return;
    const o = ((guideField("library_layout") || {}).options || []).find(x => x.value === e.target.value);
    if (o) $("#gd-layout-help").textContent = o.help;
  });
  page.addEventListener("click", async e => {
    const b = e.target.closest("[data-gd]");
    if (!b || b.disabled) return;
    const a = b.dataset.gd;
    if (a === "pick") { const inp = $("#gd-lib"); const p = await pickFolder(inp.value.trim(), "음원 폴더 고르기"); if (p != null) { inp.value = p; $("#gd-err").hidden = true; } }
    else if (a === "next") guideNext();
    else if (a === "back") { guideRead(); guide.step--; guideShow(); }
    else if (a === "skip") { if (guide.step === 1) guide.skip.dev = true; if (guide.step === 2) guide.skip.name = true; guide.step++; guideShow(); }
    else if (a === "save") guideSave();
    else if (a === "restart" || a === "restart-force") guideRestart(a === "restart-force");
  });
};

// 모든 화면 위의 띠(꼭 채울 설정이 비었을 때)·오른쪽 위 이름 동그라미·서랍의 청취 기록 링크
function refreshTop(s) {
  const bar = $("#setup-bar");
  const need = !!(s && s.needs_setup && s.needs_setup.length);
  // 켤 때 설정 파일이 깨져 사본·기본값으로 켰으면(config_problem, 2026-12-14) 그 사정을 알린다. 꼭 채울 설정이 비었으면 그쪽 안내가 먼저다.
  const broke = !need && s && s.config_problem;
  bar.hidden = !need && !broke;
  if (broke) bar.innerHTML = `<span>${esc(s.config_problem)}</span><a class="btn small" href="#/settings">설정 열기</a>`;
  // 처음 켠 설치면 «처음 설정 안내»로, 정해 둔 폴더가 안 보이는 것이면 저장장치 설정으로 이끈다
  if (need) bar.innerHTML = s.first_run
    ? `<span>설정이 아직 비어 있습니다 — 음원 폴더부터 정해 주세요</span><a class="btn small" href="#/setup">처음 설정 안내</a><a class="btn small" href="#/settings/storage">설정 열기</a>`
    : s.library_missing ? `<span>디스크 없음 — 음원 폴더 ${esc(s.library_root)} 가 보이지 않습니다. 외장 디스크를 붙이면 다시 틀 수 있습니다(보관함 목록은 그대로 둡니다)</span><a class="btn small" href="#/settings/storage">설정 열기</a>`
    : `<span>설정이 아직 비어 있습니다 — 음원 폴더를 정해 주세요</span><a class="btn small" href="#/settings/storage">설정 열기</a>`;
  const av = $("#avatar"), ch = ((s && s.user_name) || "").trim().charAt(0).toUpperCase();
  av.textContent = ch;
  av.hidden = !ch;
  $("#nav-log").href = (s && s.listening_log_url) || "#/settings/obsidian";
}
async function refreshSystem() {
  try {
    system = await api("/api/system"); refreshTop(system);
    $("#nav-am").hidden = !(system.apple_music && system.apple_music.ready);
  } catch { /* 서버가 잠깐 없을 때 */ }
}

/* ================================================================ 길 찾기 */
function parseHash() {
  const h = location.hash.replace(/^#\/?/, "") || "home";
  const [path, qs] = h.split("?");
  const [name, arg] = path.split("/");
  return { name, arg: arg ? decodeURIComponent(arg) : undefined, q: new URLSearchParams(qs || "") };
}
// 화면을 옮긴다. 같은 화면(screenKey)의 탭으로 가면 기록 칸을 쌓지 않고 지금 칸을 바꿔 쓴다(0.5.15): 탭을 몇 번 눌렀든 «뒤로» 한 번에 앞 화면이다.
function go(hash, replace = screenKey(hash) === screenKey(location.hash)) {
  const on = onMark();
  if (nav.dropping || (on && replace)) {       // 서랍·확대의 표시 칸 위다: 그 칸을 뺀 뒤 밑의 칸을 바꾼다
    nav.then = () => go(hash, replace);
    dropMark();
    return;
  }
  if (replace) nav.carry = history.state ? history.state.prev : null;    // 칸을 바꿔 써도 그 앞 화면은 그대로다
  else { keepY(); if (on) nav.carry = location.hash; }
  if (replace || on) history.replaceState(null, "", hash); else history.pushState(null, "", hash);    // 표시 칸은 새 화면이 물려 쓴다
  render();
}
// 두 주소가 같은 화면인가(경로와 물음표 뒤의 값을 차례와 적는 법에 상관없이 견준다. 빈 aa 는 없는 것과 같게 본다)
function routeKey(h) {
  const [p, qs] = String(h).replace(/^#\/?/, "").split("?"), q = new URLSearchParams(qs || "");
  if (!q.get("aa")) q.delete("aa");
  q.sort();
  return `${decodeURIComponent(p)}?${q}`;
}
// 화면의 열쇠(0.5.15): 탭만 다른 주소는 열쇠가 같다 — 같은 사람(보관함의 사람·이름으로 연 사람), Apple Music 첫 화면(플레이리스트|앨범),
// 설정의 모든 탭. 연 플레이리스트·음반·찾기 결과는 저마다 다른 화면이다(routeKey).
function screenKey(h) {
  const [p, qs] = String(h).replace(/^#\/?/, "").split("?"), q = new URLSearchParams(qs || "");
  const [name, arg] = p.split("/");
  if (name === "settings") return "settings";
  if (name === "person") return `person/${arg}`;
  if (name === "who") return `who/${q.get("name") || ""}`;
  if (name === "applemusic" && !arg && (q.get("albums") || !(q.get("album") || q.get("q")))) return "applemusic";
  return routeKey(name ? h : "#/home");
}
// 기록 칸(history.state): h 주소 · prev 앞 화면(없으면 null) · y 스크롤 자리 · n 보던 만큼 · k 화면마다 하나인 열쇠 · over 표시 칸(0.5.15).
// 모든 뒤로·앞으로가 y 를 되살린다(0.5.9, popstate). prev 가 있으면 «뒤로»는 브라우저의 뒤로, 없으면 한 단계 위(parentOf)다(0.5.15).
// 재생 확대 중(0.5.5)에는 윗부분이 빠져 스크롤 자리가 줄어 있으니 확대하기 전 자리(zoom.y)를 적는다.
function keepY() { const st = history.state; if (st && st.h === location.hash) history.replaceState({ ...st, y: zoomOn() ? zoom.y : view.scrollTop }, ""); }

// 표시 칸(0.5.15): 서랍(좁은 화면)이나 재생 확대를 열 때 같은 주소의 기록 칸을 하나 더 넣는다(over: "drawer"·"zoom", 나머지 값은 밑의 칸과 같다).
// 그래서 브라우저의 뒤로·쓸어 넘기기가 화면을 떠나지 않고 연 것만 닫는다. 다른 길(X·Esc·바깥 누르기)로 닫으면 dropMark 가 그 칸을 뺀다.
// 표시 칸과 밑의 칸은 k 가 같다: popstate 는 k 가 지금 화면(nav.at)이면 화면을 다시 그리지 않는다. 스크롤 자리도 건드리지 않는다.
const onMark = () => (history.state && history.state.over) || "";
function openMark(kind) {
  if (nav.dropping) { nav.then = () => { if (kind === "zoom" ? zoomOn() : drawerOpen()) openMark(kind); }; return; }    // 앞 표시 칸이 빠지는 중
  if (!history.state) return;
  keepY();
  const st = { ...history.state, over: kind };
  if (onMark()) history.replaceState(st, ""); else history.pushState(st, "");
}
// 표시 칸을 뺀다(브라우저의 뒤로, 답은 popstate). 그 뒤에 할 일은 nav.then 에 둔다. popstate 가 끝내 오지 않으면 1초 뒤에 그 칸을 보통 칸으로 바꾼다.
function dropMark() {
  if (nav.dropping || !onMark()) return;
  nav.dropping = true;
  nav.dropT = setTimeout(() => {
    const then = nav.then;
    nav.dropping = false; nav.then = null;
    if (onMark()) history.replaceState({ ...history.state, over: undefined }, "");
    if (then) then();
  }, 1000);
  history.back();
}
async function render() {
  const here = (++nav.seq, routeMark());       // 화면 순번(2026-12-14): 이 화면을 연 차례
  if (!history.state || history.state.h !== location.hash) {
    const from = nav.last === location.hash ? nav.prev : nav.last;      // 주소창에 같은 주소를 다시 넣었다: 제 자신이 앞 화면이 되지 않게
    history.replaceState({ h: location.hash, prev: (nav.carry !== undefined ? nav.carry : from) || null }, "");
  }
  if (!history.state.k) history.replaceState({ ...history.state, k: `${Date.now().toString(36)}-${nav.seq}` }, "");
  nav.at = history.state.k; nav.prev = history.state.prev;
  nav.carry = undefined; nav.last = location.hash;
  backPaint();
  const backY = nav.keepY ? history.state.y : null;
  nav.pop = !!nav.keepY;                       // 뒤로·앞으로 온 화면(0.5.9): 목록은 직전 답으로 먼저 그린다(listRoute)
  nav.backY = backY; nav.early = false;
  nav.keepY = false;
  document.body.dataset.route = parseHash().name || "home";
  const { name, arg, q } = parseHash();
  if (name !== "story") zoomExit("leave");     // 재생 화면을 떠나면 재생 확대도 끝난다(0.5.5)
  const fn = routes[name] || routes.home;
  document.querySelectorAll("#drawer nav a").forEach(a => a.classList.toggle("active", a.getAttribute("href") === `#/${name === "playlist" ? "playlists" : name}`));
  closeDrawer(); closePopover();
  if (dspS.sheet) dspSheetClose(); else if (dspS.host) dspUnmount();   // 소리 처리 패널을 떠난다(«처리 끄고 듣기»는 풀린다)
  view.innerHTML = `<div class="page"><div class="empty-state"><span class="spin"></span></div></div>`;
  try { await fn(q, arg); } catch (e) { if (here()) view.innerHTML = `<div class="page"><div class="empty-state">불러오지 못했습니다.<br>${esc(e.message)}</div></div>`; }
  if (!here()) return;                         // 그사이 다른 화면을 열었다: 그 화면의 스크롤을 건드리지 않는다
  applyIcons(view);
  zoomSync();                                  // 곡 이야기를 못 받아 윗부분이 없으면 재생 확대를 끝낸다(0.5.5)
  if (!nav.early) view.scrollTop = backY || 0;  // 직전 답으로 먼저 그린 목록은 이미 되살렸다(그 뒤 사람이 옮긴 자리는 그대로)
}
// 뒤로·앞으로(0.5.9): 그 칸에 적어 둔 스크롤 자리(history.state.y)를 되살린다. 링크로 새로 연 칸은 state 가 아직 없다(맨 위에서 연다).
window.addEventListener("popstate", e => {
  const st = e.state, then = nav.then;
  nav.then = null; nav.dropping = false; clearTimeout(nav.dropT);
  if (st && st.over) { dropMark(); return; }   // 닫힌 서랍·확대의 표시 칸으로 왔다(앞으로 등): 머물지 않고 밑의 칸으로 간다
  if (st && st.k && st.k === nav.at) {         // 표시 칸이 빠졌다: 같은 화면이니 다시 그리지 않는다
    if (then) then();
    else { dspSheetClose(); closePopover(); zoomExit(); shutDrawer(); }
    return;
  }
  nav.keepY = !!st;
  render();
});
// 화면 링크(<a href="#/…">, 0.5.15): 보통은 브라우저가 기록 칸을 쌓게 두고, 같은 화면의 탭이거나 서랍·확대의 표시 칸 위일 때만 go() 로 옮긴다.
// window 에서 받아 화면마다의 누름 처리(document 까지)가 다 끝난 뒤에 본다: 거기서 막은 것(설정의 «저장하지 않은 값» 물음 등)은 건드리지 않는다.
window.addEventListener("click", e => {
  if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || !(e.target instanceof Element)) return;
  const a = e.target.closest('a[href^="#/"]');
  if (!a || a.target) return;
  const h = a.getAttribute("href");
  if (!onMark() && screenKey(h) !== screenKey(location.hash)) return;
  e.preventDefault();
  go(h);
});
view.addEventListener("scroll", () => { clearTimeout(nav.yT); nav.yT = setTimeout(keepY, 250); }, { passive: true });
document.addEventListener("click", keepY, true);      // 스크롤을 멈추자마자 곡을 눌러도 그 자리를 적어 둔다

/* ================================================================ 서랍 */
const wide = () => window.matchMedia("(min-width: 1280px)").matches;
const drawerOpen = () => !wide() && document.body.classList.contains("drawer-open");
function shutDrawer() {
  document.body.classList.remove("drawer-open");
  if (onMark() === "drawer") dropMark();       // 열 때 넣은 표시 칸을 뺀다(0.5.15)
}
function closeDrawer() { if (!wide()) shutDrawer(); }
$("#btn-menu").onclick = () => {
  if (wide()) {
    const pinned = document.body.classList.toggle("drawer-pinned");
    localStorage.setItem("pinned", pinned ? "1" : "0");
  } else if (drawerOpen()) shutDrawer();
  else { document.body.classList.add("drawer-open"); openMark("drawer"); }
};
$("#scrim").onclick = shutDrawer;
// «뒤로»(0.5.15, 2026-12-23). 곡 이야기도 다른 화면과 같다 — 보던 화면으로 돌아간다
// (2026-12-15 의 «지금 곡이 든 목록으로»는 거두었다. 그 목록은 앞 화면이 없을 때의 한 단계 위로만 쓴다).
// 1. 열린 것이 있으면 맨 위의 것 하나만 닫고 화면에 머문다. 차례는 화면에 쌓인 차례(app.css 의 z-index)이고 Esc 와 같다:
//    폴더·가져오기 창(.picker-wrap) → 소리 처리 시트 → 떠 있는 창 → 재생 확대 → 서랍.
// 2. 앞 화면이 있으면(history.state.prev) 브라우저의 뒤로: 스크롤 자리까지 되살린다.
// 3. 없으면(첫 화면, 주소로 바로 연 화면) 한 단계 위로 간다. 칸을 바꿔 쓰므로 돌고 도는 고리가 없다. 홈이면 아무 일도 없다(단추가 흐리다).
function goBack() {
  const pick = document.querySelector(".picker-wrap [data-pk=\"cancel\"]");
  if (pick) { pick.click(); return; }
  if (dspS.sheet) { dspSheetClose(); return; }
  if (!$("#popover").hidden) { closePopover(); return; }
  if (zoomOn()) { zoomExit(); return; }
  if (drawerOpen()) { shutDrawer(); return; }
  if (onMark()) { nav.then = goBack; dropMark(); return; }      // 창을 넓혀 서랍이 사라진 뒤 등: 남은 표시 칸을 먼저 뺀다
  if (history.state && history.state.prev) { history.back(); return; }
  const to = parentOf();
  if (to) go(to, true);
}
$("#btn-back").onclick = goBack;
// 앞 화면이 없을 때의 한 단계 위. 홈(모르는 주소도 홈을 그린다)이면 null
function parentOf() {
  const { name, arg, q } = parseHash();
  if (name === "home" || !routes[name]) return null;
  if (name === "album") return "#/albums";
  if (name === "playlist") return "#/playlists";
  if (name === "person" || name === "who") return "#/artists";
  if (name === "albums" && q.get("genre")) return "#/genres";
  if (name === "applemusic" && !q.get("albums")) {
    if (arg) return "#/applemusic";
    if (q.get("album")) return "#/applemusic?albums=1";
  }
  return (name === "story" && storyBackTo(now)) || "#/home";
}
// 갈 곳이 없으면(앞 화면 없이 연 홈) «뒤로»를 흐리게 한다. render() 가 화면을 열 때마다(뒤로·앞으로 포함) 부른다.
// disabled 를 쓰지 않는다: 홈에서 서랍·떠 있는 창을 연 때는 그것을 닫아야 한다.
function backPaint() {
  $("#btn-back").setAttribute("aria-disabled", (history.state && history.state.prev) || parentOf() ? "false" : "true");
}
// 곡이 든 목록: 재생 대기열(비었으면 그 앨범). Apple Music 곡이면 그 플레이리스트, «75 이어 듣기»·보관함이면 그 음반.
// 곡이 없으면 null. 앞 화면 없이 연 곡 이야기의 «뒤로»(parentOf)만 쓴다. 대기열 단추는 amListHref 다.
function storyBackTo(n) {
  const a = amOf(n);
  if (a && n.track) {
    const pl = a.playlist || {};
    if (pl.from === "playlist" && /^[0-9A-F]{16}$/.test(pl.id || "")) return `#/applemusic/${pl.id}`;
    if ((pl.from === "queue" || pl.from === "library") && a.album) return amAlbumHref(a.album, a.album_artist);
    return "#/applemusic";
  }
  return n && n.track ? (n.queue_length ? "#/queue" : n.album ? `#/album/${n.album.id}` : null) : null;
}
if (localStorage.getItem("pinned") !== "0") document.body.classList.add("drawer-pinned");
$("#search-form").onsubmit = e => { e.preventDefault(); const v = $("#search-input").value.trim(); if (v) go(`#/search?q=${encodeURIComponent(v)}`); };

/* ================================================================ 재생 */
async function play(body, label = "재생 엔진에 보내는 중…") {
  toast(`<span class="spin"></span> ${label}`, false, 0);
  try {
    const d = await api("/api/play", body);
    updateNow(d);
    const t = d.track, skip = d.skipped ? ` · 이 판에서 못 트는 곡 ${d.skipped}개는 건너뜀` : "";
    const note = d.note ? ` · ${esc(d.note)}` : "";        // Apple Music 을 세웠다·기본 출력을 되돌렸다(0.2.0)
    toast(t ? `재생: ${esc(t.title)}${skip}${note}` : `재생 대기열을 바꿨습니다${skip}${note}`, false, note ? 6000 : 3200);
  } catch (e) { toast(esc(e.message), true, 6000); }
}
// «다음»을 쓸 수 있나: 대기열에 다음 곡이 있다
// (재생목록이 이어지는 동안에는 토막의 끝이어도 다음 토막이 있으면 된다, 0.5.16)
const canNext = n => !!n && (!!(n.list && n.list.next) || (isAM(n) ? !!n.track : n.current_index != null && n.current_index + 1 < n.queue_length));
// 재생 단추(0.5.9): 누르자마자 화면을 바꾼다. 재생/일시정지는 아이콘을, 다음·이전은 위치를 0:00 으로. 서버 답이 오면 그 상태를 그리고,
// 실패하면 서버가 마지막으로 알려 준 상태로 되돌리고 까닭을 알린다.
// 답을 기다리는 동안 누른 것은 버리지 않는다. 재생/일시정지는 누를 때마다 아이콘을 뒤집고, 앞 명령이 끝나면 이어 보낸다
// (두 번 더 누르면 서로 지워 한 번도 보내지 않는다). 다른 단추는 앞 명령이 끝난 뒤에 보낸다(마지막에 누른 것 하나).
// 다음·이전을 보내는 중에 같은 단추를 또 누르면 두 곡이 넘어가지 않게 보내지 않고 «넘기는 중»이라고 알린다.
const ctl = { busy: "", pending: "", want: null };      // want: 누른 대로 보일 재생 상태 { playing, until }
const CTL_DOING = { toggle: "재생/일시정지를 보내는", next: "다음 곡으로 넘기는", previous: "앞으로 가는" };
const CTL_FAIL = { toggle: "재생/일시정지를 하지 못했습니다", next: "다음 곡으로 넘기지 못했습니다", previous: "앞으로 가지 못했습니다" };
const ctlServerPlaying = n => !!n && n.state === "playing";
const ctlShown = () => (ctl.want ? ctl.want.playing : ctlServerPlaying(now));
function ctlPaint(playing) {
  for (const b of [$("#np-play"), $("#sp-play")]) {
    if (b && b.dataset.icon !== (playing ? "pause" : "play")) { b.dataset.icon = playing ? "pause" : "play"; applyIcons(b.parentElement); }
  }
}
function ctlFlip() { ctl.want = { playing: !ctlShown(), until: Infinity }; ctlPaint(ctl.want.playing); }
function control(action) {
  if (action === "next" && now && !isAM(now) && !canNext(now)) {
    const why = now.current_index != null && now.current_index + 1 >= now.queue_length ? "대기열의 마지막 곡입니다. 넘길 다음 곡이 없습니다." : "";
    if (why) { toast(why, true, 4000); return; }
  }
  if (!ctl.busy) {
    if (action === "toggle") ctlFlip();
    ctlRun(action);
    return;
  }
  if (action === ctl.busy && action !== "toggle") {
    if (ctl.pending === "toggle") ctlFlip();             // 접어 둔 재생/일시정지는 버린다: 아이콘도 되돌린다
    ctl.pending = "";
    toast(`${CTL_DOING[action]} 중입니다. 잠시만 기다려 주세요`);
    return;
  }
  if (action === "toggle") { ctlFlip(); ctl.pending = ctl.pending === "toggle" ? "" : "toggle"; return; }
  if (ctl.pending === "toggle") ctlFlip();
  ctl.pending = action;
  toast(`${CTL_DOING[ctl.busy]} 중입니다. 끝나면 이어서 보냅니다`);
}
async function ctlRun(action) {
  ctl.busy = action;
  document.body.classList.add("ctl-busy");
  if (action !== "toggle") { seekHold = { target: 0, at: performance.now() }; tick(); }
  try {
    const n = await api(`/api/control/${action}`, {});
    if (ctl.want && ctl.pending !== "toggle") ctl.want.until = performance.now() + 1500;   // 서버 상태가 따라올 때까지 잠깐 더
    updateNow(n);
  } catch (e) {
    ctl.want = null; ctl.pending = "";
    if (action !== "toggle") seekHold = null;
    if (now) updateNow(now);                // 누르기 전(서버가 마지막으로 알려 준) 상태로 되돌린다
    poll();
    // Apple Music 을 다시 틀려는데 macOS 기본 출력이 설정 장치가 아니다(0.2.0): 안내와 바꾸기 단추. 바꾸면 다시 누른다
    // 재생목록의 다음 토막이 Apple Music 이라 막혔으면(진행은 끝났다) 그 곡부터 다시 튼다
    const li = e.detail && e.detail.list;
    if (!amNeedDefault(e, () => li ? listPlay(li.id, { from_item: li.item }) : control(action))) toast(`${CTL_FAIL[action]}: ${esc(e.message)}`, true, 6000);
  } finally {
    ctl.busy = "";
    document.body.classList.remove("ctl-busy");
    const more = ctl.pending;
    ctl.pending = "";
    if (more) ctlRun(more);
  }
}

function popover(anchor, html) {
  const p = $("#popover");
  p.innerHTML = html;
  p.hidden = false;
  applyIcons(p);
  popPlace.anchor = anchor;
  popPlace.rect = anchor.getBoundingClientRect();
  p.scrollTop = 0;
  placePopover();
}
// 떠 있는 창의 자리(0.3.2): 아래 끝은 재생 막대 위 8px, 위 끝은 머리줄 아래 8px. 그 사이에 다 들어가면 스크롤 없이,
// 넘치면 창 안에서 스크롤한다(max-height). 막대 쪽 단추에서 열면 위로 자란다. 내용이 늦게 오거나 다시 그려져 키가 바뀌어도
// (재생 엔진 상태판은 updateNow 마다 다시 그린다 · Apple Music 신호 경로는 검사 칸 10가지가 붙어 길다) 다시 잡는다.
// 75 는 재생 막대 위에 비트 퍼펙트 한 줄(#np-bp, 막대 밖으로 떠 있음)이 있어 그 줄의 위 끝까지를 막대로 친다.
// 아이폰 폭의 재생 화면은 막대를 접으므로(display:none) 화면 아래 끝(홈 막대 자리 뺌)까지 쓴다.
const popPlace = { anchor: null, rect: null };
function popSafeBottom() {          // 아이폰 홈 막대 자리(env(safe-area-inset-bottom))를 px 로
  const d = document.createElement("div");
  d.style.cssText = "position:fixed;visibility:hidden;pointer-events:none;height:var(--sab,0px)";
  document.body.append(d);
  const v = d.offsetHeight;
  d.remove();
  return v;
}
function popBarTop() {              // 재생 막대(+ 그 위 비트 퍼펙트 줄)의 위 끝. 둘 다 숨었으면 null
  let top = null;
  for (const el of [$("#nowbar"), $("#np-bp")]) {
    const r = el.getBoundingClientRect();
    if (r.height) top = top === null ? r.top : Math.min(top, r.top);
  }
  return top;
}
function placePopover() {
  const p = $("#popover");
  if (p.hidden) return;
  const a = popPlace.anchor;
  if (a && a.isConnected && a.getClientRects().length) popPlace.rect = a.getBoundingClientRect();
  const r = popPlace.rect;
  if (!r) return;
  const barTop = popBarTop(), head = $("#topbar").getBoundingClientRect();
  const lo = Math.max(10, head.height ? head.bottom + 8 : 10);
  const hi = (barTop !== null ? Math.min(barTop, innerHeight) : innerHeight - popSafeBottom()) - 8;
  const h = p.scrollHeight;                       // 내용 전체 키(max-height 로 줄어 있어도)
  const downTop = Math.max(lo, r.bottom + 6), upBottom = Math.min(hi, r.top - 6);
  const roomDown = hi - downTop, roomUp = upBottom - lo;
  const down = h <= roomDown || (h > roomUp && roomDown >= roomUp);
  const maxH = Math.max(120, down ? roomDown : roomUp);
  p.style.maxHeight = `${maxH}px`;
  p.style.top = `${Math.max(lo, down ? downTop : upBottom - Math.min(h, maxH))}px`;
  p.style.left = `${Math.max(10, Math.min(r.left, innerWidth - p.offsetWidth - 10))}px`;
}
new MutationObserver(placePopover).observe($("#popover"), { childList: true, subtree: true });
addEventListener("resize", placePopover);
if (window.visualViewport) visualViewport.addEventListener("resize", placePopover);
function closePopover() { $("#popover").hidden = true; }
const menuItem = (icon, text, attrs) => `<div class="mi" ${attrs}>${ic(icon)}${esc(text)}</div>`;

document.addEventListener("click", e => {
  const t = e.target.closest("[data-play-album],[data-play-from],[data-play-person],[data-play-tracks],[data-play-track],[data-shuffle-album],[data-shuffle-person],[data-queue-album],[data-album-menu],[data-person-menu],[data-track-menu],[data-qdel],[data-qedit],[data-jump],[data-story-style],[data-story-tab],[data-story-make],[data-story-lyrics],[data-story-refresh],[data-am-play],[data-am-mode],[data-am-fav],[data-am-album],[data-am-menu],[data-am-tmenu],[data-am-queue],[data-am-default],[data-ctl],[data-seek],[data-mode],[data-row-play],[data-list-add],[data-list-to],[data-list-new],[data-list-play],[data-list-item],[data-list-menu],[data-list-more],[data-list-do],[data-list-repeat],[data-list-go],[data-href],[data-panel]");
  const insidePop = e.target.closest("#popover");
  if (!t) { if (!insidePop && !e.target.closest("#np-signal,#np-zone,#eng-pill,#np-bp,#sp-bp")) closePopover(); return; }
  const d = t.dataset;
  // 이 판에서 못 트는 곡의 줄: 틀지 않고 까닭을 알린다(줄 안의 링크·빼기 단추는 그대로)
  const off = t.matches("[data-play-track],[data-play-from],[data-row-play],[data-jump],[data-list-item]") && !e.target.closest("a") && t.closest(".off[data-why]");
  if (off) { toast(esc(off.dataset.why), true, 5000); return; }
  if (d.playAlbum) { e.preventDefault(); e.stopPropagation(); play({ album_id: +d.playAlbum }); }
  else if (d.playFrom) { const albumId = +location.hash.split("/")[2]; play({ album_id: albumId, start_track_id: +d.playFrom }); }
  else if (d.playPerson) play(personBody(d.playPerson));
  else if (d.playTracks) { e.preventDefault(); play({ track_ids: d.playTracks.split(",").map(Number) }); }
  else if (d.playTrack) { if (!e.target.closest("a")) play({ track_ids: [+d.playTrack] }); }
  else if (d.shuffleAlbum) play({ album_id: +d.shuffleAlbum, shuffle: true });
  else if (d.shufflePerson) play({ ...personBody(d.shufflePerson), shuffle: true });
  else if (d.queueAlbum) play({ album_id: +d.queueAlbum, mode: "queue" }, "대기열에 넣는 중…");
  else if (d.qdel) api("/api/queue/remove", { index: +d.qdel }).then(qAgain).catch(err => toast(esc(err.message), true));
  else if (d.qedit) {
    if (d.qedit !== "clear" || confirm("지금 곡 뒤의 곡을 대기열에서 모두 지울까요?"))
      api(`/api/queue/${d.qedit}`, {}).then(qAgain).catch(err => toast(esc(err.message), true));
  }
  else if (d.jump) api("/api/jump", { index: +d.jump }).then(updateNow).then(qAgain).catch(err => toast(esc(err.message), true));
  else if (d.storyTab) { story.pref = d.storyTab; pickStoryTab(d.storyTab); }
  else if (d.storyStyle) { if (!t.disabled) pickStory(d.storyStyle); }
  else if (d.storyMake) { if (!t.disabled && story.data) writeStory(!!story.data.stories[story.style]); }
  else if (d.storyRefresh) { if (!t.disabled) refreshStory(t); }
  else if (d.storyLyrics) { if (!t.disabled && story.data) { pickStory("lyrics"); if (!story.data.stories.lyrics) writeStory(false); } }
  else if (d.ctl) control(d.ctl);
  else if (d.seek) { if (performance.now() - seekSkipClick > 400) seekAt(e, t); }
  else if (d.albumMenu) popover(t, menuItem("shuffle", "셔플 재생", `data-mode="shuffle" data-target='{"album_id":${d.albumMenu}}'`) +
      menuItem("nextup", "다음에 재생", `data-mode="next" data-target='{"album_id":${d.albumMenu}}'`) +
      menuItem("plus", "대기열 끝에 추가", `data-mode="queue" data-target='{"album_id":${d.albumMenu}}'`) +
      listAddItem({ album_id: +d.albumMenu }));
  else if (d.personMenu) {
    const target = esc(JSON.stringify(personBody(d.personMenu)));
    popover(t, menuItem("shuffle", "셔플 재생", `data-mode="shuffle" data-target="${target}"`) +
      menuItem("plus", "대기열 끝에 추가", `data-mode="queue" data-target="${target}"`));
  }
  else if (d.trackMenu) {
    const albumId = +location.hash.split("/")[2];
    popover(t, menuItem("play", "여기서부터 재생", `data-mode="now" data-target='{"album_id":${albumId},"start_track_id":${d.trackMenu}}'`) +
      menuItem("play", "이 곡만 재생", `data-mode="now" data-target='{"track_ids":[${d.trackMenu}]}'`) +
      menuItem("nextup", "다음에 재생", `data-mode="next" data-target='{"track_ids":[${d.trackMenu}]}'`) +
      menuItem("plus", "대기열 끝에 추가", `data-mode="queue" data-target='{"track_ids":[${d.trackMenu}]}'`) +
      listAddItem({ track_ids: [+d.trackMenu] }));
  }
  else if (d.mode) {
    const body = JSON.parse(d.target);
    if (d.mode === "shuffle") body.shuffle = true; else body.mode = d.mode;
    closePopover();
    play(body, d.mode === "now" || d.mode === "shuffle" ? "재생 엔진에 보내는 중…" : "대기열에 넣는 중…");
  }
  else if (d.rowPlay) { if (!e.target.closest("a,button")) play({ album_id: +parseHash().arg, start_track_id: +d.rowPlay }); }
  else if (d.amPlay) { if (insidePop) closePopover(); if (!e.target.closest("a")) amPlay(JSON.parse(d.amPlay)); else { e.preventDefault(); go(e.target.closest("a").getAttribute("href")); } }
  else if (d.amMode) amSend("/api/applemusic/mode", JSON.parse(d.amMode));
  else if (d.amFav) amFav(JSON.parse(d.amFav));
  else if (d.amMenu) popover(t, amAlbumMenu());
  else if (d.amTmenu) popover(t, amTrackMenu(d.amTmenu));
  else if (d.amQueue) amQueue(JSON.parse(d.amQueue));
  else if (d.amAlbum) { e.preventDefault(); go(d.amAlbum); }      // 재생 막대의 Apple Music 앨범 이름(막대의 곡 이야기 링크 대신)
  else if (d.amDefault) { e.preventDefault(); amMakeDefault(t); }      // 알림 안의 단추면 알림은 #toast 의 누름이 닫는다
  // 나만의 재생목록(0.5.16)
  else if (d.listAdd) { e.preventDefault(); listChoose(insidePop ? popPlace.anchor : t, JSON.parse(d.listAdd)); }
  else if (d.listTo) listAddTo(+d.listTo);
  else if (d.listNew) listNew(d.listNew === "add");
  else if (d.listPlay) { e.preventDefault(); listPlay(+d.listPlay, d.shuffle ? { shuffle: true } : {}); }
  else if (d.listItem) { if (!e.target.closest("a,button")) listPlay(myList.id, { from_item: +d.listItem }); }
  else if (d.listMenu) popover(t, menuItem("note", "이름 바꾸기", `data-list-do="rename"`) + menuItem("close", "지우기", `data-list-do="delete"`));
  else if (d.listMore) popover(t, listRowMenu(+d.listMore));
  else if (d.listDo) listDo(d.listDo, +d.item);
  else if (d.listRepeat) listRepeat(d.listRepeat === "on");
  else if (d.listGo) { e.preventDefault(); go(d.listGo); }      // 재생 막대의 재생목록 줄(막대의 곡 이야기 링크 대신)
  else if (d.panel) { e.stopPropagation(); if (d.panel === "signal") signalPanel(t); else { popover(t, engPanelHTML()); engInfo.open = true; } }    // 재생 화면의 신호 경로·출력 장치(0.2.0)
  else if (d.href) { if (!e.target.closest("a,button") || t.matches("a")) { e.preventDefault(); go(d.href); } }
});
// 꺼진 단추(0.5.9): 눌러도 아무 일이 없어 까닭을 알 수 없었다(title 은 아이폰에서 보이지 않는다). 브라우저는 꺼진 단추에 click 을
// 내지 않으므로 CSS 로 꺼진 단추가 누름을 받지 않게 두고(pointer-events: none, 누름은 그 밑의 칸으로 간다), 누른 자리에 꺼진 단추가
// 있으면 그 까닭(data-why, 없으면 title)을 알린다. 밑의 칸이 하는 일(줄 재생 등)은 하지 않는다.
document.addEventListener("click", e => {
  if (!e.detail || !(e.target instanceof Element)) return;      // 키보드로 누른 것(꺼진 단추는 초점을 받지 않는다)
  const b = [...e.target.querySelectorAll("button:disabled")].find(x => {
    const r = x.getBoundingClientRect();
    return r.width && e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
  });
  if (!b) return;
  e.preventDefault(); e.stopPropagation();
  const why = b.dataset.why || b.title;
  if (why) toast(esc(why));
}, true);

/* ================================================================ 지금 재생 막대 */
let now = null, system = null, nowAt = 0, seekHold = null;
let nowGen = 0;      // updateNow 가 지금 상태를 바꾼 횟수. poll() 이 «보낸 뒤 더 새 상태가 들어왔나»를 본다(2026-12-14)

// 신호 경로(소스 → 재생 엔진 → 장치). 값은 모두 엔진 status 에서 온다(/api/now 의 signal, app/main.py signal_view).
function signalSteps(n) {
  if (isAM(n)) return amSignalSteps(n);
  const g = n.signal || {}, src = g.source, dv = g.device || {}, t = n.track, e = n.engine || {};
  const steps = [];
  steps.push({ c: "var(--green)", b: "소스", s: src ? `${src.label} · ${src.channels || 2}ch · 파일 그대로` : t ? `${t.format || "형식 정보 없음"}` : "—" });
  const eng = [];
  if (g.resampled) eng.push(`리샘플 ${rateK(src && src.rate)} → ${rateK(g.output_rate)}${g.resampler_note ? ` (${g.resampler_note})` : ""}`);
  else if (src) eng.push("디코딩만 — 샘플을 고치지 않음");
  const x = n.dsp || {};
  eng.push(x.on ? `소리 처리 켜짐(${x.summary || (x.items || []).join(", ") || "적용 중"})` : x.bypass ? "소리 처리를 잠깐 끄고 듣는 중" : "소리 처리 없음");
  if (dv.encoding) eng.push(`보내는 형식 ${dv.encoding}`);
  steps.push({ c: g.resampled || x.on ? "var(--amber)" : "var(--green)", b: `재생 엔진${e.fake ? " · 가짜 장치(시험)" : ""}`, s: eng.join(" · ") });
  const dev = [dv.label, dv.physical && `물리 형식 ${dv.physical}`,
    dv.hog === true ? "혼자 씀(독점)" : dv.hog === false ? "혼자 쓰지 못함" : ""].filter(Boolean);
  const items = (g.reasons || []).map(r => ({ c: "var(--amber)", t: r }))
    .concat((g.warnings || []).map(w => ({ c: "var(--muted)", t: w })));
  steps.push({ c: g.bit_perfect === false ? "var(--amber)" : g.bit_perfect ? "var(--green)" : "var(--muted)",
    b: dv.short || dv.name || "출력 장치", s: dev.join(" · ") || (n.device_set ? "아직 열지 않음" : "고르지 않음 — 설정 › 오디오"), items: items.length ? items : null });
  return steps;
}
// Apple Music 의 신호 경로: Music 앱(공유 모드) → macOS 기본 출력 → 장치. 75 는 소리를 만지지 않고 장치 레이트만 곡에 맞춘다.
function amSignalSteps(n) {
  const g = n.signal || {}, src = g.source, dv = g.device || {}, a = n.am || {}, r = n.am_rate || {}, ds = n.am_default || {};
  const steps = [];
  // 0.3.1: Music 이 시스템 기록에 남긴 실제 형식을 읽었으면(src.log) 그 값으로, 아니면 보관함 표기(kind·kbps)
  const kb = src && src.log ? src.kbps : a.kbps;
  steps.push({ c: "var(--green)", b: "소스 · Apple Music", s: src ? `${src.label || "형식 정보 없음"}${kb ? ` · ${kb.toLocaleString()}kbps` : ""}` : "재생 중인 곡 없음",
    items: src && src.log ? [{ c: "var(--muted)", t: `Music 이 보낸 형식(시스템 기록): ${src.log.text}${src.log.at ? ` · ${src.log.at} 읽음` : ""}` }] : null });
  const app = ["Music 앱이 macOS 기본 출력으로 보냄 · 장치를 혼자 쓰지 못함(공유 모드)"];
  if (n.dsp && n.dsp.set) app.push("75 의 소리 처리는 걸리지 않음(내장 음원에만)");
  if (r.why) app.push(r.why);
  steps.push({ c: "var(--muted)", b: `Music 앱${dv.fake ? " · 가짜(시험)" : ""}`, s: app.join(" · ") });
  const dev = [dv.label && `장치 레이트 ${dv.label}`, dv.physical && `물리 형식 ${dv.physical}`,
    ds.current ? `macOS 기본 출력 «${ds.current.name}»` : ""].filter(Boolean);
  const items = (g.reasons || []).map(x => ({ c: "var(--amber)", t: x })).concat((g.warnings || []).map(w => ({ c: "var(--muted)", t: w })));
  steps.push({ c: g.bit_perfect === false ? "var(--amber)" : g.kind === "ok" ? "var(--green)" : "var(--muted)",
    b: dv.short || dv.name || "출력 장치", s: dev.join(" · ") || "—", items: items.length ? items : null });
  return steps;
}

function updateNow(n) {
  if (!n) return;
  now = n; nowAt = performance.now(); nowGen++;
  const t = n.track, a = n.album, am = amOf(n);
  $("#np-title").textContent = t ? t.title : am || isAM(n) ? "Apple Music · 재생 중인 곡 없음" : n.connected ? "재생 중인 곡 없음" : "재생 엔진 연결 안 됨";
  const npA = $("#np-artist");
  if (t && am && t.album) {
    // Apple Music 곡: 앨범 이름을 누르면 보관함의 그 음반 곡 목록으로. 막대 전체가 곡 이야기 링크라 span 에 단다(전역 클릭)
    const h = [t.artist || am.album_artist].filter(Boolean).map(esc).concat(`<span class="np-album" data-am-album="${esc(amAlbumHref(t.album, am.album_artist))}" title="Apple Music 보관함의 이 음반">${esc(t.album)}</span>`).join(" · ");
    if (npA.dataset.h !== h) { npA.dataset.h = h; npA.innerHTML = h; }
  } else {
    delete npA.dataset.h;
    npA.textContent = t ? (t.artist || (a && a.artist) || "") : "";
  }
  $("#np-cover").style.backgroundImage = a ? `url('${artUrl(a.id, 160)}')` : am && am.cover ? `url('${am.cover}')` : "";
  $("#np-link").setAttribute("href", t ? "#/story" : "#/home");
  $("#np-play").title = isAM(n) ? "재생/일시정지 (Apple Music 앱)" : "재생/일시정지";
  let playing = ctlServerPlaying(n);
  if (ctl.want) {     // 재생/일시정지를 누른 뒤(0.5.9): 답을 기다리는 동안, 그리고 서버 상태가 따라올 때까지 잠깐은 누른 대로 보인다
    if (!ctl.busy && (ctl.want.playing === playing || performance.now() > ctl.want.until)) ctl.want = null;
    else playing = ctl.want.playing;
  }
  ctlPaint(playing);
  if ($("#sp-state")) $("#sp-state").textContent = `· ${stateKo(n)}`;
  if ($("#sp-updated")) $("#sp-updated").textContent = `마지막 갱신 ${new Date().toLocaleTimeString("ko-KR")}`;
  const noNext = !canNext(n);
  document.querySelectorAll('#np-next,[data-ctl="next"]').forEach(b => b.classList.toggle("dim", noNext));
  const g = n.signal || {};
  npFmt = [fmtLine(n), isAM(n) || !n.track ? "" : loudLine(n.track.loudness)].filter(Boolean).join(" · ");   // 재생 화면의 형식 줄(#sp-fmt) 글 — npToolsPaint 가 채운다(0.3.2)
  volFollow(n.volume);           // 장치 볼륨(0.4.0): 밖에서 바뀐 값을 1초 읽기로 따라간다 — npToolsPaint 가 그린다
  npToolsPaint(n);
  if (engInfo.open && !$("#popover").hidden && $("#popover").querySelector(".eng-panel")) $("#popover").innerHTML = engPanelHTML();
  else engInfo.open = false;
  const pill = $("#eng-pill"), e = n.engine || {};
  if (isAM(n)) {       // Apple Music 을 듣는 동안 엔진은 쉬고(장치를 놓음) 소리는 Music 앱이 낸다
    pill.className = `pill ${g.kind === "warn" ? "amber" : "ok"}`;
    pill.title = "Apple Music 직결 — 재생 엔진은 쉬는 중";
    pill.innerHTML = `Apple Music<span class="long">${g.device && g.device.label ? ` · ${esc(g.device.label)}` : ""}</span>`;
  } else {
    pill.className = `pill ${!n.connected ? "bad" : g.kind === "warn" ? "amber" : "ok"}`;
    pill.title = !n.connected ? "재생 엔진에 연결되지 않았습니다" : e.fake ? "재생 엔진 · 가짜 장치(시험)" : "재생 엔진 상태";
    pill.innerHTML = n.connected ? `엔진<span class="long">${e.fake ? " · 시험" : g.device && g.device.label && g.source ? ` · ${esc(g.device.label)}` : ""}</span>` : `엔진 <span class="long">연결 안 됨</span>`;
  }
  // 서버가 알린 일(다시 켠 뒤 이어받음·엔진을 다시 띄움 등): 바뀔 때 한 번 알린다
  if (n.notice && n.notice !== updateNow.notice && updateNow.notice !== undefined) toast(esc(n.notice), false, 5000);
  updateNow.notice = n.notice || null;
  // 대기열 화면: 곡이 바뀌거나 다른 기기에서 곡을 넣으면 따라간다
  const qKey = [n.state, n.current_index, n.queue_length, n.current_track_id].join("|");
  if (qKey !== updateNow.qKey) {
    const first = updateNow.qKey === undefined;
    updateNow.qKey = qKey;
    if (!first && parseHash().name === "queue") routes.queue().then(() => applyIcons(view)).catch(() => {});
  }
  // 곡 서랍(app/songstore.py)이 저장본을 고쳤다(곡 정보·가사·약력 등이 원천에서 바뀜): 곡 이야기를 다시 받는다.
  if (story.rev !== undefined && n.story_rev !== undefined && n.story_rev !== story.rev && parseHash().name === "story" && !story.busy) {
    story.more = {}; story.song = null;
  }
  if (n.story_rev !== undefined) story.rev = n.story_rev;
  // Apple Music 앨범 저장본이 뒤 확인·재생으로 바뀌었다: 보고 있는 그 앨범 화면만 다시 받는다(스크롤 자리는 그대로)
  if (n.am_album_rev !== undefined && amAlb.rev !== undefined && n.am_album_rev !== amAlb.rev) {
    amAlb.rev = n.am_album_rev;
    const h = parseHash();
    if (h.name === "applemusic" && !h.arg && h.q.get("album") === amAlb.name && h.q.get("aa") === amAlb.aa) {
      const here = routeMark(), y = view.scrollTop;
      amAlbum(amAlb.name, amAlb.aa, here).then(() => { if (here()) { applyIcons(view); view.scrollTop = y; } }).catch(() => {});
    }
  }
  // 플레이리스트 곡 목록 저장본이 바뀌었다(앨범 화면과 같은 am_album_rev): 열려 있으면 스스로 다시 받는다
  if (n.am_album_rev !== undefined && amPl.rev !== undefined && n.am_album_rev !== amPl.rev) {
    amPl.rev = n.am_album_rev;
    if (amPl.redraw) amPl.redraw();
  }
  // 앨범 목록·홈 숫자 칸·플레이리스트 목록 저장본이 바뀌었다: 열려 있는 쪽(amLib.redraw)이 스스로 다시 받는다
  if (n.am_list_rev !== undefined && amLib.rev !== undefined && n.am_list_rev !== amLib.rev) {
    amLib.rev = n.am_list_rev;
    if (amLib.redraw) amLib.redraw();
  }
  // Apple Music 곡의 표지를 앱에서 늦게 받았다: 곡 이야기 화면의 표지·배경도 바꾼다
  if (parseHash().name === "story" && am && am.cover && story.cover !== am.cover && story.song === storySongId(n)) {
    const box = document.querySelector(".story .sp-top .cover");
    if (box) {
      story.cover = am.cover;
      let img = box.querySelector("img");
      if (!img) { img = document.createElement("img"); img.alt = ""; img.onerror = () => img.remove(); box.appendChild(img); }
      if (img.getAttribute("src") !== am.cover) img.src = am.cover;
      setBackdrop(am.cover);
    }
  }
  if (parseHash().name === "story" && (storySongId(n) !== story.song || (story.soloKey !== undefined && soloKey(n) !== story.soloKey)) && !story.busy && !(story.loading && Date.now() - story.loadingAt < 20000) && Date.now() >= (story.retryAt || 0)) routes.story().then(() => applyIcons(view)).catch(() => {});
  const curId = n.current_track_id;
  specWant(n.spectrum && curId || null); specRun();
  document.querySelectorAll(".trow:not([data-list-item])").forEach(r => r.classList.toggle("current", +r.dataset.track === curId));
  if (parseHash().name === "applemusic") amMark();
  bpPaint(n);
  dspNowPaint(n);
  recoveryToast(n);
  tick();
}
// 대기열 단추·신호 경로 점·출력 장치 이름. 아래 재생 막대와 재생 화면(아이폰 폭의 .sp-side·.sp-zone)의 것을 함께 그린다(0.2.0).
function npToolsPaint(n) {
  if (!n) return;
  listPaint(n);
  // 대기열 단추: Apple Music 으로 듣는 동안은 앱이 잇는 목록으로(75 대기열은 비었거나 지난 것이다)
  const amList = amListHref(n);
  for (const q of [$("#np-queue"), $("#sp-queue")]) {
    if (q && q.getAttribute("href") !== (amList || "#/queue")) {
      q.setAttribute("href", amList || "#/queue");
      q.title = amList ? "지금 듣는 목록 (Apple Music)" : "재생 대기열";
    }
  }
  const g = n.signal || {}, cls = `sig-dot ${g.kind || ""}`;
  $("#np-signal").className = cls;
  const sd = $("#sp-sigdot"); if (sd && sd.className !== cls) sd.className = cls;
  // 출력 장치 이름(설정 › 오디오에서 고른 것). 누르면 재생 엔진 상태판. Apple Music 이면 그 소리가 가는 장치
  const dv = n.device || {}, gd = g.device || {};
  const zoneName = isAM(n) ? `${gd.short || gd.name || "출력 장치"} · Apple Music`
    : !n.connected ? "엔진 연결 안 됨" : dv.set ? (dv.short || dv.name || "출력 장치") : "장치 고르기";
  $("#np-zone-name").textContent = zoneName;
  const sz = $("#sp-zone-name"); if (sz && sz.textContent !== zoneName) sz.textContent = zoneName;
  // 형식 줄(0.3.2): updateNow 가 만든 npFmt 그대로. 재생 화면을 새로 그린 뒤(drawStory)에도 여기서 채운다
  const sf = $("#sp-fmt"); if (sf && sf.textContent !== npFmt) sf.innerHTML = spFmtHTML(npFmt);
  volDraw();
}

// ---------- 장치 볼륨 (0.4.0, 서버 app/devvolume.py) ----------
// 장치 볼륨(kAudioDevicePropertyVolumeScalar) — 헤드폰·DAC 안에서 줄이는지 macOS 가 소리를 줄여 보내는지는 알 수 없다(0.5.4 고쳐 적음,
// Apple Music 검사 칸 ⑦ 과 같은 말). 소프트 볼륨·Music 앱 볼륨은 쓰지 않는다.
// 넓은 화면은 아래 재생 막대 오른쪽(#np-vol, index.html), 아이폰 폭은 재생 화면의 출력 장치 줄 아래(#sp-vol). 한 줄 막대에는 넣지 않는다.
// 75 는 스스로 볼륨을 바꾸지 않는다: 사람이 막대를 끌거나(화살표 키 1%p) 음소거 단추를 누를 때만 보낸다.
// - 끄는 동안 요청은 한 번에 하나, VOL_GAP 간격(마지막 값은 꼭 보낸다). 쉬다가 움직이면 첫 값은 곧바로 보낸다.
//   내리는 쪽은 폭 제한이 없다(끝까지 한 번에 내려간다). 방금 성공한 값과 같은 값은 다시 보내지 않는다.
// - 귀 보호: 한 번 끌기(또는 키 한 번)로 올릴 수 있는 것은 끌기를 시작한 때의 실제 값 + max_step_up(15%p)까지. 넘게 끌면 손잡이가
//   거기서 멈추고 «한 번에 15%p 까지만 올라갑니다». 화면이 여러 번에 나눠 보내 이 제한을 넘기지 않는다.
//   (0.5.0 고침, 12-18) 끝은 % 로 반올림하지 않고 «마지막으로 읽은 실제 값 + max_step_up» 에서 내린 값이다(volCap). 끄는 동안 값이
//   내려갔으면 그 낮은 값에서 센다(서버도 지금 값에서 센다). 거절되면 답의 max_allowed 로 한 번만 다시 보내고, 같은 거절 요청은 되풀이하지 않는다.
// - (0.5.0 고침) 장치가 단계로 반올림해 값이 그대로면(Px8: (n/15)² 단계 — 1%p 는 같은 단계로 돌아온다) 손을 뗀 뒤 같은 쪽으로 폭을
//   두 배씩 넓혀 다시 보내 최소 한 단계는 움직인다(volNudge). 올리는 쪽은 귀 보호 끝을 넘지 않는다.
// - 답의 실제 값(장치가 반올림한 값)으로 손잡이를 맞춘다. 끄는 동안은 손가락 밑의 손잡이를 덮어쓰지 않는다.
// - 밖에서 바뀐 값(시스템 볼륨 키 등)은 /api/now 의 1초 읽기로 따라간다. 방금 보낸 뒤 1.5초는 그 읽기를 쓰지 않는다
//   (엔진 상태를 0.5~1초마다 읽어 두는 것이라 방금 바꾸기 전 값일 수 있다).
// 옛 서버(volume 칸이 없음)면 숨긴다. 볼륨이 없는 장치·바꿀 수 없음·다른 프로그램이 독점·옛 엔진이면 끄고 까닭을 툴팁에.
const VOL_TIP = "장치 볼륨 — 헤드폰·DAC 안에서 줄이는지 macOS 가 소리를 줄여 보내는지는 알 수 없음";
const VOL_GAP = 120;
const vol = { v: undefined, cur: null, step: 0.15, drag: null, want: null, busy: false, sentAt: 0, lastOk: null, timer: null, quiet: 0, warnAt: 0,
  lastBad: null, retried: false, lastRes: null, nudge: null, intent: null };
const volPct = x => `${Math.round(x * 100)}%`;
const volScalar = v => v && Array.isArray(v.channels) && v.channels.length ? Math.min(...v.channels) : v && typeof v.scalar === "number" ? v.scalar : null;
function volHTML(id, cls) {
  return `<div class="${cls}" id="${id}" title="${esc(VOL_TIP)}"${vol.v === undefined ? " hidden" : ""}>
          <button class="icon-btn vol-mute" type="button" data-vol-mute title="음소거" aria-label="음소거" data-icon="vol"></button>
          <input class="vol-range" type="range" min="0" max="100" step="1" value="${Math.round((vol.cur || 0) * 100)}" aria-label="장치 볼륨">
          <span class="vol-val"><span class="vol-pct">—</span><span class="vol-db"></span></span>
        </div>`;
}
// /api/now 의 volume 을 받는다. 보내는 중·끄는 중·방금 보낸 뒤면 값(scalar·mute)은 두고 쓸 수 있는지·까닭만 바꾼다
function volFollow(v) {
  if (v === undefined) { vol.v = undefined; return; }
  if (vol.busy || vol.want != null || vol.drag || performance.now() < vol.quiet) {
    if (vol.v) { vol.v = { ...v, scalar: vol.v.scalar, channels: vol.v.channels, mute: vol.v.mute, db: vol.v.db }; return; }
  }
  vol.v = v;
  vol.cur = volScalar(v);
  vol.lastOk = vol.lastBad = null;     // 밖에서 바뀌었을 수 있다: 같은 값이라도 다음에는 보낸다
  if (v.max_step_up) vol.step = v.max_step_up;
}
function volGot(v) {             // 서버 답의 실제 값(다시 읽은 것)
  if (!v) return;
  vol.v = { ...(vol.v || {}), ...v };
  if (!("channels" in v) && vol.v.channels) delete vol.v.channels;
  vol.cur = volScalar(vol.v);
  if (v.max_step_up) vol.step = v.max_step_up;
  volDraw();
}
function volDraw() {
  const v = vol.v, sc = volScalar(v);
  const ok = !!(v && v.available);
  // 음소거는 볼륨 막대와 따로: 볼륨이 없거나 못 바꾸는 장치라도 음소거가 있으면 쓴다(독점·읽기 전용·옛 엔진이면 못 쓴다)
  const canMute = !!(v && v.path && v.mute != null && v.mute_settable !== false
    && (v.available || ["volume_unavailable", "volume_not_settable"].includes(v.why_code)));
  const tip = [VOL_TIP, v && v.why, ok ? (v.path === "engine" ? "재생 엔진이 장치에 씁니다" : "macOS(CoreAudio)로 장치에 씁니다") : ""]
    .filter(Boolean).join("\n");
  for (const g of document.querySelectorAll(".vol")) {
    g.hidden = v === undefined;
    if (v === undefined) continue;
    const r = g.querySelector(".vol-range"), b = g.querySelector(".vol-mute");
    r.disabled = !ok;
    if (sc != null && !vol.drag && !vol.busy && vol.want == null) {     // 끄는 중·보내는 중에는 손잡이를 덮어쓰지 않는다
      const x = Math.round(sc * 100);
      if (+r.value !== x) r.value = x;
    }
    g.classList.toggle("off", !ok);
    g.classList.toggle("muted", !!(v && v.mute));
    if (g.title !== tip) { g.title = tip; r.title = tip; }      // 꺼진 입력 칸 위에서도 까닭이 보이게 칸에도 단다
    b.disabled = !canMute;
    const icon = v && v.mute ? "volmute" : "vol";
    if (b.dataset.icon !== icon) { b.dataset.icon = icon; applyIcons(g); }
    b.title = !canMute ? (v.why || "이 장치에는 음소거가 없습니다") : v.mute ? "음소거 풀기" : "음소거";
    b.setAttribute("aria-pressed", v && v.mute ? "true" : "false");
    const shown = vol.drag && vol.drag.el === r ? +r.value / 100 : sc;
    g.querySelector(".vol-pct").textContent = !v.present && v.path ? "볼륨 없음" : v.mute ? "음소거" : shown != null ? volPct(shown) : "—";
    g.querySelector(".vol-db").textContent = !v.mute && typeof v.db === "number" && !(vol.drag && vol.drag.el === r) ? `${v.db.toFixed(1)} dB` : "";
  }
}
// 이번에 올릴 수 있는 끝: (끌기를 시작한 값과 마지막으로 읽은 실제 값 중 낮은 것) + max_step_up. % 로 반올림하지 않고 1e-6 아래로 내린다
// (서버·엔진이 같은 셈으로 막는다 — 반올림해 올린 0.368 이 한도 0.367778 을 넘어 매번 거절되던 것, 12-18).
function volCap() {
  const b = vol.drag && vol.drag.base != null ? (vol.cur != null ? Math.min(vol.drag.base, vol.cur) : vol.drag.base) : vol.cur;
  if (b == null) return null;
  const cap = b + vol.step;
  return cap >= 1 ? 1 : Math.floor((cap - 1e-6) * 1e6) / 1e6;
}
function volWarn(cap) {
  const first = vol.drag ? !vol.drag.warned : performance.now() - vol.warnAt > 3000;
  if (vol.drag) vol.drag.warned = true;
  if (first) { vol.warnAt = performance.now(); toast(`한 번에 ${volPct(vol.step)}p 까지만 올라갑니다 — 이번에는 ${volPct(cap)}까지(귀 보호)`, true, 4000); }
}
// 사람이 막대를 움직였다(끌기·키). 한 번 끌기로 올릴 수 있는 끝(cap)에서 멈춘다
function volTarget(t, el) {
  vol.nudge = null;                        // 사람이 새로 움직였다: 넓혀 다시 보내기는 그만
  vol.intent = vol.drag ? { drag: true, base: vol.drag.base } : { drag: false };
  const cap = volCap();
  if (cap != null && t > cap) {
    if (t > cap + 0.005) volWarn(cap);     // 손잡이 % 와 끝이 같은 칸이면(37% 와 36.78%) 알리지 않는다
    t = cap;
    el.value = Math.round(cap * 100);
  }
  vol.want = Math.round(t * 1e6) / 1e6;
  volDraw();
  volFlush();
}
function volFlush() {
  if (vol.busy || vol.want == null) return;
  if (vol.want === vol.lastOk || vol.want === vol.lastBad) { vol.want = null; return; }     // 방금 된 값·방금 거절된 값은 다시 보내지 않는다
  const wait = VOL_GAP - (performance.now() - vol.sentAt);
  if (wait > 0) {
    if (!vol.timer) vol.timer = setTimeout(() => { vol.timer = null; volFlush(); }, wait);
    return;
  }
  clearTimeout(vol.timer); vol.timer = null;
  const t = vol.want;
  vol.want = null; vol.busy = true; vol.sentAt = performance.now(); vol.lastOk = null; vol.lastRes = null;
  api("/api/volume", { value: t })
    .then(r => {
      vol.lastOk = t; vol.lastBad = null; vol.retried = false;
      vol.lastRes = { t, before: volScalar(r.before), changed: !!r.changed };
      if (r.changed) vol.nudge = null;
      volGot(r.volume);
    })
    .catch(e => volFail(e, t))
    .finally(() => {
      vol.busy = false;
      vol.quiet = performance.now() + 1500;
      if (vol.want != null) volFlush(); else if (!volNudge()) volDraw();
    });
}
// 장치가 값을 같은 단계로 반올림해 그대로였다(changed false): 손을 뗀 뒤 같은 쪽으로 폭을 두 배씩 넓혀 다시 보낸다.
// 한 단계 움직이면(changed) 멈춘다. 올리는 쪽은 귀 보호 끝을 넘지 않는다.
// - 키(1%p): 누른 쪽으로. 끌기: 끄는 동안 장치 값이 한 번도 안 바뀌었고(시작 값 그대로) 시작에서 반 % 넘게 옮겨 놓았을 때만, 옮긴 쪽으로.
//   (끄는 동안 이미 한 단계 움직였거나, 놓은 자리가 장치의 가까운 단계로 반올림된 것이면 그대로 둔다.)
function volNudge() {
  const r = vol.lastRes, it = vol.intent || {};
  if (!r || r.changed || r.before == null || vol.drag || vol.busy || vol.want != null) return false;
  const d = r.t - r.before;
  let dir = 0;
  if (vol.nudge) dir = vol.nudge.dir;
  else if (it.drag && it.base != null) {
    const m = r.t - it.base;
    if (Math.abs(r.before - it.base) < 1e-4 && Math.abs(m) >= 0.005) dir = Math.sign(m);
  } else if (Math.abs(d) > 0.0005) dir = Math.sign(d);
  if (!dir || Math.sign(d) !== dir) return false;
  const n = vol.nudge || { dir, tries: 0 };
  let next = r.before + dir * Math.max(0.01, Math.abs(d) * 2);
  if (dir > 0) { const cap = volCap(); if (cap != null && next > cap) next = cap; }
  next = Math.round(Math.max(0, Math.min(1, next)) * 1e6) / 1e6;
  vol.lastRes = null;
  if (n.tries >= 6 || Math.abs(next - r.t) < 0.001) {     // 더 넓힐 수 없다(끝·귀 보호 한도)
    vol.nudge = null;
    if (dir > 0 && next < 1) toast(`장치가 ${volPct(next)}까지는 같은 단계로 반올림합니다 — 한 번에 올릴 수 있는 폭(${volPct(vol.step)}p)으로는 더 올라가지 않습니다`, true, 4000);
    return false;
  }
  n.tries++;
  vol.nudge = n;
  vol.want = next;
  volFlush();
  return true;
}
function volFail(e, t) {
  const d = e.detail || {};
  vol.lastRes = null;
  if (d.volume) volGot(d.volume);          // 서버가 새로 읽은 실제 값 — 다음 끝(volCap)은 이것으로 센다
  if (d.code === "volume_step_too_large") {
    vol.lastBad = t;
    const ma = d.max_allowed;
    if (typeof ma === "number" && ma < t && !vol.retried && vol.want == null) {
      vol.retried = true;                  // 답의 max_allowed 그대로(반올림하지 않고) 한 번만 다시 — 거기까지는 실제로 올린다
      vol.want = ma;
    }
    if (performance.now() - vol.warnAt > 3000) {
      vol.warnAt = performance.now();
      toast(`한 번에 ${volPct(d.max_step_up || vol.step)}p 까지만 올라갑니다 — 이번에는 ${volPct(ma)}까지(귀 보호)`, true, 4000);
    }
  } else {
    toast(`장치 볼륨을 바꾸지 못했습니다: ${esc(e.message)}`, true, 5000);
  }
  if (!d.volume) volDraw();
}
function volDragEnd() {
  if (!vol.drag) return;
  vol.drag = null;
  if (!volNudge()) volDraw();
}
document.addEventListener("pointerdown", e => {
  const r = e.target.closest && e.target.closest(".vol-range");
  if (!r || r.disabled) return;
  vol.drag = { el: r, base: vol.cur, warned: false };
  vol.lastOk = vol.lastBad = null; vol.retried = false; vol.nudge = null;
});
addEventListener("pointerup", volDragEnd, true);
addEventListener("pointercancel", volDragEnd, true);
document.addEventListener("input", e => {
  const r = e.target.closest && e.target.closest(".vol-range");
  if (r && !r.disabled) volTarget(+r.value / 100, r);
});
document.addEventListener("change", e => {
  if (e.target.closest && e.target.closest(".vol-range")) volDragEnd();
});
document.addEventListener("click", e => {
  const b = e.target.closest && e.target.closest("[data-vol-mute]");
  if (!b || b.disabled || !vol.v) return;
  e.preventDefault();
  const on = !vol.v.mute;
  api("/api/volume/mute", { on })
    .then(r => volGot(r.volume))
    .catch(volFail)
    .finally(() => { vol.quiet = performance.now() + 1500; });
});
// 비트 퍼펙트 한 줄(재생 막대 위·재생 화면): 엔진이 알려 준 대로 늘 보인다. 초록 비트 퍼펙트 · 주황 아님(까닭) · 붉은 엔진 문제.
// 누르면 신호 경로(소스 → 엔진 → 장치)와 엔진이 댄 까닭 전부.
function bpPaint(n) {
  const g = (n && n.signal) || { line: "재생 엔진 상태를 받는 중…", kind: "idle" };
  const err = n && n.error && n.state !== "playing" ? n.error : "";
  const text = err || g.line, kind = err ? "bad" : g.kind || "idle";
  for (const el of [$("#np-bp"), $("#sp-bp")]) {
    if (!el) continue;
    if (el.textContent !== text) el.textContent = text;
    const cls = `${el.id === "np-bp" ? "np-bp" : "sp-bp"} ${kind}`;
    if (el.className !== cls) el.className = cls;
    el.title = (g.reasons || []).join("\n") || "신호 경로";
  }
  // 아이폰 폭의 한 줄 막대(0.2.0): 제목 옆 작은 점. 초록 = 비트 퍼펙트(Apple Music 은 조건 충족), 주황 = 아님, 빨강 = 엔진 문제.
  // 곡이 없거나 상태를 아직 모르면 숨긴다. 누르면 까닭을 알림으로(bpWhy)
  const dot = $("#np-bpdot");
  const dk = kind === "ok" ? "ok" : kind === "warn" ? "warn" : kind === "bad" ? "bad" : "";
  dot.hidden = !dk || !(n && (n.track || err));
  const dcls = `np-bpdot ${dk || "idle"}`;
  if (dot.className !== dcls) dot.className = dcls;
  dot.title = text;
  dot.setAttribute("aria-label", text);
}
// 한 줄 막대의 점을 누름: 막대 전체가 곡 이야기 링크라 그 링크로 가지 않게 막고, 까닭을 알림으로 띄운다
function bpWhy() {
  const n = now || {}, g = n.signal || {};
  const err = n.error && n.state !== "playing" ? n.error : "";
  const why = err ? [err] : (g.short_reasons && g.short_reasons.length ? g.short_reasons : g.reasons || []);
  const head = err ? "재생 엔진 문제" : g.line || "비트 퍼펙트 상태";
  const more = !err && why.length > 1 ? `<br>${why.slice(1).map(esc).join("<br>")}` : "";
  toast(`${esc(head)}${more}`, g.kind === "warn" || !!err, 6000);
}
$("#np-bpdot").addEventListener("click", e => { e.preventDefault(); e.stopPropagation(); bpWhy(); });
// ---------- 스펙트럼 ----------
// 서버가 곡 전체를 한 번 계산해 둔 것(칸마다 31대역, 20Hz~20kHz)을 받아, 재생 위치에 맞는 칸을 곡 이야기 화면의 제목 뒤에 그린다.
// 브라우저에는 소리가 없어 직접 재지 못한다. 재생되는 소리는 건드리지 않는다(app/spectrum.py).
// max: 이 곡에서 가장 큰 막대 값(specShape). 그린 높이 = 값 / max 라 곡의 가장 큰 순간이 꼭 맨 위에 닿는다(0.5.4).
const spec = { id: null, data: null, cols: 0, dur: 0, max: 0, lv: new Float32Array(31), pk: new Float32Array(31), raf: 0, last: 0, tries: 0, timer: 0 };
const SPEC_COLORS = ["#ff5fb0", "#c97bf0", "#8f8bff", "#4fb8ff", "#52d6e8", "#bfe9d0", "#ffe9b0"];
// 서버 파일의 대역 배치(spectrum.LAYOUT). 주소에 붙여, 브라우저가 하루 동안 들고 있는 40Hz 시절 답을 다시 쓰지 않게 한다(0.5.4)
const SPEC_LAYOUT = "20hz";
// 막대 값의 모양. 눈금은 실제 음원으로 맞췄다(2026-12-14, 세 곡: 낮은 대역 중간값 45~65·상위 5% 100~150, 높은 대역은 0~60).
// 높은 대역일수록 바닥과 폭을 줄인다(음악은 높은 쪽 에너지가 작다). 12-14 다시 맞춤: 장르별 실제 16곡으로 재 보니 조용한 곡·높은 대역이
// 거의 안 보였다(중간값 0.0~0.2) — 바닥을 낮추고 높은 대역의 폭을 좁힌 뒤 0.75제곱으로 작은 값을 키웠다.
// 0.5.4(12-19): 1 에서 자르지 않는다. 전에는 시끄러운 대목에서 많은 막대가 맨 위에 납작하게 붙어 잘린 것처럼 보였다. 이제 곡의 가장 큰 값으로 나눈다(specLevel).
function specShape(raw, b) { return Math.pow(Math.max(0, (raw - Math.max(0, 10 - b * 0.4)) / Math.max(34, 120 - b * 3.0)), 0.75); }
// 곡 전체(칸마다 31바이트)에서 가장 큰 specShape. 대역마다 가장 큰 바이트를 먼저 찾는다(specShape 는 바이트가 클수록 크다)
function specMax(data) {
  const top = new Uint8Array(31);
  for (let i = 0; i < data.length; i++) { const b = i % 31; if (data[i] > top[b]) top[b] = data[i]; }
  let m = 0;
  for (let b = 0; b < 31; b++) m = Math.max(m, specShape(top[b], b));
  return m;
}
// 그릴 높이(0~1): 가장 큰 값(top)이 1. 맨 끝의 1 자르기는 안전장치일 뿐이다(top 이 정말 가장 큰 값이면 걸리지 않는다)
function specLevel(raw, b, top) { return top > 0 ? Math.min(1, specShape(raw, b) / top) : 0; }
function specWant(id) {
  if (id === spec.id) return;
  spec.id = id; spec.data = null; spec.max = 0; spec.tries = 0; clearTimeout(spec.timer);
  if (id) specFetch(id);
  specRun();
}
async function specFetch(id) {
  try {
    const r = await fetch(`/api/spectrum/${id}?layout=${SPEC_LAYOUT}`);
    if (spec.id !== id) return;
    if (r.status === 202) { if (++spec.tries < 40) spec.timer = setTimeout(() => specFetch(id), 1500); return; }
    if (!r.ok) return;
    const buf = await r.arrayBuffer(); if (spec.id !== id) return;
    const v = new DataView(buf);
    spec.cols = v.getUint32(4, true); spec.dur = v.getFloat32(8, true); spec.data = new Uint8Array(buf, 12);
    spec.max = specMax(spec.data);
    specRun();
  } catch (e) { /* 스펙트럼은 없어도 된다 */ }
}
function specRun() { if (!spec.raf) spec.raf = requestAnimationFrame(specFrame); }
function specFrame(t) {
  spec.raf = 0;
  const cv = document.getElementById("sp-spec");
  const playing = !!spec.data && !!now && now.state === "playing" && !document.hidden;
  let alive = false;
  if (t - spec.last >= 33) {
    const dt = Math.min(0.1, (t - spec.last) / 1000); spec.last = t;
    let col = -1;
    if (playing && spec.data) {
      const pos = (now.position || 0) + (now.status_age || 0) + (performance.now() - nowAt) / 1000;
      col = Math.min(spec.cols - 1, Math.max(0, Math.floor(pos / spec.dur * spec.cols)));
    }
    for (let b = 0; b < 31; b++) {
      const raw = col < 0 ? 0 : spec.data[col * 31 + b];
      const want = specLevel(raw, b, spec.max);          // 눈금: specShape. 곡의 가장 큰 순간이 맨 위(0.5.4)
      spec.lv[b] = want > spec.lv[b] ? spec.lv[b] + (want - spec.lv[b]) * 0.6 : Math.max(want, spec.lv[b] - dt * 1.6);
      spec.pk[b] = spec.lv[b] >= spec.pk[b] ? spec.lv[b] : Math.max(spec.lv[b], spec.pk[b] - dt * 0.35);
      if (spec.lv[b] > 0.004 || spec.pk[b] > 0.004) alive = true;
    }
    if (cv) specDraw(cv);
  } else alive = true;
  if (playing || alive) spec.raf = requestAnimationFrame(specFrame);
}
function specDraw(cv) {
  // 휴대폰(한 줄 배치)에서는 제목 위부터 재생 막대의 시간 아래까지만 쓴다. 책상 화면은 표지부터 끝까지 전체.
  // 재생 확대(0.5.5)에서도 여백은 쓰지 않는다: 표지 왼쪽 끝부터 글 칸 오른쪽 끝까지, 그 칸들의 높이만(specZoomBox).
  const info = cv.parentNode.querySelector(".sp-info"), seek = info && info.querySelector(".sp-seek");
  const zb = zoomOn() ? specZoomBox(cv.parentNode, info, seek) : null;
  const narrow = !zb && info && seek && info.offsetTop > 40;          // 정보 칸이 표지 아래로 내려갔다 = 한 줄 배치
  const top = zb ? zb.top : narrow ? `${info.offsetTop}px` : "0", h = zb ? zb.height : narrow ? `${seek.offsetTop + seek.offsetHeight}px` : "100%";
  const left = zb ? zb.left : "", w = zb ? zb.width : "";
  if (cv.style.top !== top) cv.style.top = top;
  if (cv.style.height !== h) cv.style.height = h;
  if (cv.style.left !== left) cv.style.left = left;
  if (cv.style.width !== w) cv.style.width = w;
  const dpr = Math.min(2, window.devicePixelRatio || 1), W = Math.round(cv.clientWidth * dpr), H = Math.round(cv.clientHeight * dpr);
  if (!W || !H) return;
  if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
  const g = cv.getContext("2d"); g.clearRect(0, 0, W, H);
  const slot = W / 31, bw = Math.max(2, slot * 0.78), seg = Math.max(3, Math.round(5 * dpr)), gap = Math.max(1, Math.round(1.5 * dpr));
  const rows = Math.floor(H / (seg + gap));
  for (let b = 0; b < 31; b++) {
    const x = Math.round(b * slot + (slot - bw) / 2), n = Math.round(spec.lv[b] * rows);
    g.fillStyle = SPEC_COLORS[Math.min(6, Math.floor(b / 31 * 7))];
    for (let i = 0; i < n; i++) g.fillRect(x, H - (i + 1) * (seg + gap), Math.round(bw), seg);
    // 꼭대기 표시(흰 줄)는 막대 한 줄 위. 맨 위에서는 맨 윗줄 안에 그린다 — 전에는 캔버스 위로 삐져나갔다(0.5.4)
    const p = Math.round(spec.pk[b] * rows), r = Math.min(p, rows - 1);
    if (p > n) { g.fillStyle = "#fff"; g.fillRect(x, H - (r + 1) * (seg + gap), Math.round(bw), Math.max(2, seg >> 1)); }
  }
}
// 재생 확대 중 스펙트럼 자리(.sp-top 안쪽 px). 넓은 창: 표지와 글 칸을 합친 네모(여백 안). 쌓인 창: 휴대폰처럼 제목 위부터 시간 아래까지,
// 가로는 표지·글 칸 중 넓은 쪽. 화면 배치 값(offset*)을 써서 들어오고 나갈 때의 크기 바뀜(transform)에 흔들리지 않는다.
function specZoomBox(top, info, seek) {
  const cover = top.querySelector(".cover");
  if (!cover || !info || !seek) return null;
  const stacked = info.offsetTop >= cover.offsetTop + cover.offsetHeight - 1;
  const x0 = Math.min(cover.offsetLeft, info.offsetLeft), x1 = Math.max(cover.offsetLeft + cover.offsetWidth, info.offsetLeft + info.offsetWidth);
  const y0 = stacked ? info.offsetTop : Math.min(cover.offsetTop, info.offsetTop);
  const y1 = stacked ? info.offsetTop + seek.offsetTop + seek.offsetHeight : Math.max(cover.offsetTop + cover.offsetHeight, info.offsetTop + info.offsetHeight);
  return { left: `${x0}px`, top: `${y0}px`, width: `${x1 - x0}px`, height: `${y1 - y0}px` };
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) specRun(); });

const nowLen =n => (n && (n.duration || (n.track && n.track.duration))) || 0;
function tick() {
  if (!now) return;
  const len = nowLen(now);
  let pos = now.position || 0;
  // 서버가 보낸 위치는 status_age 초 전에 엔진에서 읽은 값이다. 그만큼 더해야 뒤로 튀지 않는다.
  if (now.state === "playing") pos += (now.status_age || 0) + (performance.now() - nowAt) / 1000;
  if (seekHold) {
    // 누른 자리에 멈춰 둔다. 엔진이 새 위치를 알리고, 그 위치가 누른 자리에 닿으면 놓는다(3초가 지나면 그냥 놓는다).
    const near = Math.abs(pos - seekHold.target) < 3;
    if (performance.now() - seekHold.at > 3000 || (near && (pos >= seekHold.target || now.state !== "playing"))) seekHold = null;
    else pos = seekHold.target;
  }
  pos = Math.min(pos, len || pos);
  $("#np-pos").textContent = fmtTime(pos);
  $("#np-len").textContent = fmtTime(len);
  const pct = len ? (pos / len) * 100 : 0;
  $("#np-fill").style.width = `${pct}%`;
  $("#np-knob").style.left = `calc(${pct}% - 1px)`;
  $("#np-line-fill").style.width = `${pct}%`;          // 아이폰 폭의 한 줄 막대 맨 위 진행 선(보기만)
  if ($("#sp-fill")) {          // 곡 이야기 화면의 큰 막대
    $("#sp-pos").textContent = fmtTime(pos);
    $("#sp-len").textContent = fmtTime(len);
    $("#sp-fill").style.width = `${pct}%`;
    $("#sp-knob").style.left = `calc(${pct}% - 1px)`;
  }
}
// 상태 확인(2026-12-14): /api/now 가 1초보다 늦게 오면 요청이 겹쳐 쌓였고, 늦게 온 옛 답이 새 답을 덮었다.
// 이제는 한 번에 하나만 보낸다. 1초 확인(how="tick")은 앞 요청이 아직이면 이번 차례를 건너뛰고,
// 그 밖의 부름(돌아왔을 때·출력 바꾼 뒤 등)은 앞 요청이 끝나자마자 한 번 더 묻는다(again).
// 보낸 뒤에 다른 곳(재생 단추·위치 이동 등의 답)이 더 새 상태를 그렸으면 이 답은 버린다(nowGen).
// 15초가 넘도록 답이 없는 요청, 화면이 가려지기 전에 보내 놓고 돌아올 때까지 걸려 있는 요청(아이폰에서 앱을 오가면
// 멈춰 버릴 수 있다)은 끊고 새로 묻는다. 서버가 15초 넘게 못 답하면 그때도 한 번에 하나씩만 보낸다.
const pollJob = { ctl: null, at: 0, again: false };
let hiddenAt = 0;
async function poll(how) {
  const j = pollJob;
  if (j.ctl) {
    const stuck = Date.now() - j.at > 15000 || (how === "back" && j.at <= hiddenAt);
    if (!stuck) { if (how !== "tick") j.again = true; return; }
    j.ctl.abort();
  }
  const ctl = j.ctl = new AbortController(), gen = nowGen;
  j.at = Date.now(); j.again = false;
  try {
    const r = await fetch("/api/now", { signal: ctl.signal });
    const n = r.ok ? await r.json() : null;
    if (j.ctl === ctl && gen === nowGen) updateNow(n);
  } catch { /* 서버가 잠깐 없을 때, 또는 끊은 요청 */ }
  finally {
    if (j.ctl === ctl) { j.ctl = null; if (j.again) poll(); }
  }
}
// 아이폰에서 다른 앱에 갔다 오면 화면이 옛 상태로 남는다. 돌아오는 즉시 다시 읽고, 가려진 동안은 쉰다.
setInterval(() => { if (!document.hidden) poll("tick"); }, 1000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll("back"); else hiddenAt = Date.now(); });
addEventListener("pageshow", () => poll("back"));
addEventListener("focus", () => poll("back"));
setInterval(tick, 250);
setInterval(refreshSystem, 30000);

$("#np-play").onclick = () => control("toggle");
$("#np-next").onclick = () => control("next");
$("#np-prev").onclick = () => control("previous");
// 위치 이동: 누르자마자 막대를 그 자리로 옮긴다. 서버 답이 오기까지 그사이 들어오는 옛 위치는 3초까지 무시한다
// (막대가 옛 자리로 돌아갔다가 튀지 않게). 판단은 tick() 에서 한다.
async function seekAt(e, bar = e.currentTarget) {
  const len = nowLen(now);
  if (!len) return;
  const r = bar.getBoundingClientRect();
  // 초 단위로 옮긴다(소수점은 버린다).
  const target = Math.floor(Math.max(0, Math.min(len - 1, ((e.clientX - r.left) / r.width) * len)));
  seekHold = { target, at: performance.now() };
  tick();
  try { updateNow(await api("/api/seek", { position: target })); } catch (err) { seekHold = null; toast(esc(err.message), true); }
}
// 끌기: 손가락·마우스로 막대를 끄는 동안 그 자리를 미리 보여 주고, 뗄 때 한 번만 엔진에 보낸다.
let seekDrag = null;
function seekPreview(e, bar) {
  const len = nowLen(now);
  if (!len) return;
  const r = bar.getBoundingClientRect();
  seekHold = { target: Math.floor(Math.max(0, Math.min(len - 1, ((e.clientX - r.left) / r.width) * len))), at: performance.now() };
  tick();
}
document.addEventListener("pointerdown", e => {
  const bar = e.target.closest(".seekbar");
  if (!bar || (e.pointerType === "mouse" && e.button !== 0)) return;
  seekDrag = { bar, moved: false, x: e.clientX };
  bar.classList.add("dragging");
});
document.addEventListener("pointermove", e => {
  if (!seekDrag) return;
  if (Math.abs(e.clientX - seekDrag.x) > 4) seekDrag.moved = true;
  if (seekDrag.moved) { e.preventDefault(); seekPreview(e, seekDrag.bar); }
}, { passive: false });
const seekEnd = e => {
  if (!seekDrag) return;
  const d = seekDrag; seekDrag = null;
  d.bar.classList.remove("dragging");
  if (d.moved && e.type === "pointerup") { seekSkipClick = performance.now(); seekAt(e, d.bar); }
  else if (d.moved) seekHold = null;
};
let seekSkipClick = 0;                     // 끌고 나서 따라오는 click 은 버린다(두 번 보내지 않게)
document.addEventListener("pointerup", seekEnd);
document.addEventListener("pointercancel", seekEnd);
$("#np-seekbar").onclick = e => { if (performance.now() - seekSkipClick > 400) seekAt(e); };

// 마우스·손가락으로 눌러서 초점이 간 요소(크롬은 누른 단추에 초점을 남긴다). 아래 스페이스 처리에서 «키보드로 옮겨 둔
// 초점»과 가른다(2026-12-14). 크롬은 키를 누르는 순간 그 단추도 :focus-visible 로 바꿔서 그것으로는 가를 수 없었다.
let pointerAt = -1e9, pointerFocus = null;
document.addEventListener("pointerdown", () => { pointerAt = performance.now(); }, true);
document.addEventListener("focusin", e => { pointerFocus = performance.now() - pointerAt < 300 ? e.target : null; });
// 맥 키보드: 스페이스 재생/일시정지, ←/→ 10초, Shift+←/→ 이전/다음 곡, / 검색
document.addEventListener("keydown", e => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const el = document.activeElement;
  if (el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable)) return;
  const len = nowLen(now);
  const jump = async d => {
    if (!len) return;
    const cur = seekHold ? seekHold.target : (now.position || 0) + (now.state === "playing" ? (now.status_age || 0) + (performance.now() - nowAt) / 1000 : 0);
    const target = Math.floor(Math.max(0, Math.min(len - 1, cur + d)));
    seekHold = { target, at: performance.now() }; tick();
    try { updateNow(await api("/api/seek", { position: target })); } catch (err) { seekHold = null; toast(esc(err.message), true); }
  };
  if (e.key === " ") {
    // 스페이스(2026-12-14): 재생 막대의 재생 단추와 같은 재생/일시정지. 키보드(Tab 등)로 단추·펼침 제목(summary)에
    // 초점을 옮겨 둔 때는 스페이스가 그 단추를 누르게 그대로 둔다. 마우스로 누른 단추에 초점만 남은 때는 예전처럼
    // 재생/일시정지로 쓰고, 그 단추가 한 번 더 눌리지 않게 초점을 뗀다(그러지 않으면 «바로 재생»을 누른 뒤 스페이스가 앨범을 처음부터 다시 튼다).
    // 누르고 있어 되풀이되는 키는 처음 한 번만 받는다. 가로챈 때는 페이지가 스크롤되지 않게 기본 동작을 막는다.
    if (el && el !== document.body && el.matches("button,summary,[role=button],[role=checkbox],[role=radio],[role=switch],[role=tab],[role=menuitem],[role=option]")) {
      if (el !== pointerFocus) return;
      el.blur();
    }
    e.preventDefault();
    if (!e.repeat) control("toggle");
  }
  else if (e.key === "ArrowRight") { e.preventDefault(); e.shiftKey ? control("next") : jump(10); }
  else if (e.key === "ArrowLeft") { e.preventDefault(); e.shiftKey ? control("previous") : jump(-10); }
  else if (e.key === "/") { e.preventDefault(); $("#search-input").focus(); }
});
function signalPanel(anchor) {
  const n = now || {}, g = n.signal || {}, r = n.am_rate || {};
  const am = isAM(n);
  const hist = am && r.history && r.history.length ? `<div class="chk-note"><b>레이트 맞추기 기록</b><br>${r.history.slice(0, 5).map(esc).join("<br>")}</div>` : "";
  popover(anchor, `<div class="sigpath"><h4>신호 경로${am ? " · Apple Music" : ""}</h4>
    <div class="qual ${esc(g.kind || "")}">${esc(n.error && n.state !== "playing" && !am ? n.error : g.line || "")}</div>
    ${signalSteps(n).map(x => `<div class="sig-step" style="--c:${x.c}"><div><b>${esc(x.b)}</b><span>${esc(x.s)}</span>${x.items
      ? `<div class="bp-list">${x.items.map(i => `<div class="bp-item" style="--c:${i.c}">${esc(i.t)}</div>`).join("")}</div>` : ""}</div></div>`).join("")}
    ${am ? amDefaultHTML(n.am_default) + amChecksHTML(n.am_checks, true) + hist : ""}</div>`);
}
const sigPop = signalPanel;
for (const id of ["#np-signal", "#np-bp"]) $(id).onclick = e => { e.stopPropagation(); e.preventDefault(); signalPanel(e.currentTarget); };
// 곡 이야기 화면의 비트 퍼펙트 한 줄(다시 그려지므로 문서에서 받는다)
document.addEventListener("click", e => {
  const el = e.target instanceof Element && e.target.closest("#sp-bp");
  if (!el) return;
  e.stopPropagation();
  sigPop(el);
}, true);
// 재생 엔진 상태판: 장치·언더런·레이트 전환 시간. 열려 있는 동안 상태가 올 때마다 새로 그린다.
function engPanelHTML() {
  const n = now || {}, e = n.engine || {}, g = n.signal || {}, dv = g.device || {}, d = n.device || {};
  const rate = dv.nominal_rate || (g.source && g.source.rate) || 0;
  const am = isAM(n);
  return `<div class="sigpath eng-panel"><h4>재생 엔진</h4>
    <div class="qual ${n.connected ? "" : "bad"}">${!n.connected ? `연결 안 됨${e.gave_up ? ` — ${esc(e.gave_up)}` : ""}` : e.fake ? "가짜 장치로 시험 중 — 소리를 내지 않습니다" : "연결됨"}</div>
    ${am ? `<div class="chk-note">지금은 Apple Music 을 듣는 중입니다. 재생 엔진은 멈춰 장치를 놓았고, 소리는 Music 앱이 macOS 기본 출력으로 냅니다.
      75 는 장치 레이트만 곡에 맞춥니다. 내장 음원을 틀면 Music 앱을 일시정지하고 엔진이 다시 장치를 잡습니다.</div>` : ""}
    <div class="kv" style="grid-template-columns:96px 1fr">
      <div>출력 장치</div><div>${d.set ? esc(d.name || d.uid) : `<a href="#/settings/audio">고르지 않음 — 설정 › 오디오</a>`}</div>
      <div>상태</div><div>${am ? `쉬는 중 · Apple Music ${esc(stateKo(n))}` : esc(stateKo(n))}</div>
      <div>장치 형식</div><div>${esc(dv.physical || "—")}</div>
      <div>독점</div><div>${dv.hog === true ? "혼자 씀 — 그동안 다른 앱 소리는 이 장치로 나오지 않음" : dv.hog === false ? "혼자 쓰지 못함" : "—"}</div>
      <div>언더런</div><div>${e.underruns ?? "—"}번 <span class="muted">버퍼가 비어 무음을 낸 횟수</span></div>
      <div>레이트 전환</div><div>${e.last_rate_switch_ms != null ? `${Math.round(e.last_rate_switch_ms)} ms` : "—"} <span class="muted">마지막으로 장치 레이트를 바꾸는 데 걸린 시간</span></div>
      <div>버퍼</div><div>${e.buffered_frames != null && rate ? `${(e.buffered_frames / rate).toFixed(2)}초` : "—"}</div>
      <div>장치 놓기</div><div>${e.released ? `<b style="color:var(--amber)">놓음</b> — 일시정지가 길어 장치를 놓았습니다. 재생을 누르면 다시 잡습니다<br>` : ""}${e.release_after != null
        ? `일시정지 ${e.release_after}초 뒤 놓음` : n.connected && e.version ? "일시정지 동안 놓지 않음" : "—"}${e.release_pending
        ? ` <span class="muted">— 설정(${e.release_after_set != null ? `${e.release_after_set}초` : "놓지 않음"})은 엔진이 멈춰 있을 때 다시 띄워 적용합니다</span>` : ""}</div>
      <div>엔진</div><div>${[e.version ? `판 ${esc(e.version)}` : "", e.pid ? `pid ${e.pid}` : ""].filter(Boolean).join(" · ") || "—"}</div>
      ${e.last_error ? `<div>마지막 오류</div><div style="color:var(--red)">${esc(e.last_error)}</div>` : ""}
    </div>
    ${e.recovery ? `<details class="eng-rec"><summary class="${e.recovery.ok ? "" : "bad"}">${esc(e.recovery.text)}</summary>
      <div class="chk-note">${e.recovery.device ? `장치 «${esc(e.recovery.device)}» · ` : ""}${esc(e.recovery.at || "")}<br>${(e.recovery.detail || []).map(esc).join("<br>")
        || "엔진이 장치를 바꾸기 전에 적어 둔 상태 파일을 보고, 다시 켤 때 처음 값으로 돌렸는지 살폈습니다."}</div></details>` : ""}
    <div class="eng-acts" style="margin-top:14px;display:flex;gap:8px;flex-wrap:wrap">
      ${!am && ["playing", "paused"].includes(n.state) ? `<button class="btn small" type="button" id="eng-stop" title="일시정지는 장치를 계속 혼자 씁니다. 멈추면 장치를 놓고 처음 형식으로 돌려놓습니다">멈추고 장치 놓기</button>` : ""}
      <a class="btn small" href="#/settings/audio">설정 › 오디오 · 곡 넘김 기록</a></div></div>`;
}
// 엔진 창의 «멈추고 장치 놓기»: 일시정지는 장치를 놓지 않는다(다른 앱이 그 장치를 못 쓴다). 멈춤은 장치를 처음대로 돌려놓는다.
document.addEventListener("click", async e => {
  if (!e.target.closest("#eng-stop")) return;
  e.stopPropagation();
  closePopover();
  try {
    updateNow(await api("/api/control/stop", {}));
    toast("멈췄습니다 — 장치를 놓고 처음 형식으로 돌려놓았습니다");
  } catch (err) {
    toast(`멈추지 못했습니다: ${esc(err.message)}`, true, 6000);
  }
}, true);
const engInfo = e => {
  e.stopPropagation();
  popover(e.currentTarget, engPanelHTML());
  engInfo.open = true;
};
$("#np-zone").onclick = engInfo;
$("#eng-pill").onclick = engInfo;

/* ================================================================ 소리 처리(0.3.0, 4단계)
   설정 › 소리 처리 탭과 재생 화면의 «소리 처리» 시트가 같은 패널을 쓴다(dspMount). 서버(/api/dsp)가 출력 장치마다 설정과 프리셋을
   기억하고 엔진에 dsp_set 을 보낸다. 엔진은 dsp_set 마다 처리기를 바꿔 끼워 딸깍 소리가 날 수 있어서(페이드는 엔진 3차),
   값은 숫자 칸을 다 쓰고 나올 때(change)·슬라이더나 그래프 점을 놓을 때만 보낸다. 고치는 동안에는 그래프만
   150ms 쉬었다가 /api/dsp/response 로 다시 그린다(적용하지 않음).
   블록은 엔진이 소리를 지나게 하는 차례로 보인다: EQ → 크로스피드 → 헤드룸 → 디더. */
const dspS = { host: null, sheet: null, d: null, chain: null, err: "", sel: -1, resp: null, respErr: "", respT: 0, respSeq: 0,
  sending: 0, q: Promise.resolve(), ab: false, abT0: 0, abWas: false, down: false, later: false, drag: null, g: null, nowKey: "" };
const DSP_FREQ = [20, 20000];
const DSP_AM_NOTE = "Apple Music 에는 아직 걸리지 않습니다 — 내장 음원에만";
const dspT = (v, [a, b]) => (Math.log(v) - Math.log(a)) / (Math.log(b) - Math.log(a));      // 로그 눈금: 값 → 0..1
const dspV = (t, [a, b]) => a * Math.pow(b / a, Math.max(0, Math.min(1, t)));                // 0..1 → 값
const dspFreqRound = f => f >= 1000 ? Math.round(f / 10) * 10 : f >= 100 ? Math.round(f) : Math.round(f * 10) / 10;
const dspHz = f => f >= 1000 ? `${+(f / 1000).toFixed(f >= 10000 ? 1 : 2)}k` : `${+(+f).toFixed(f < 100 ? 1 : 0)}`;
const dspDb = v => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}`;
const dspMouse = () => matchMedia("(hover: hover) and (pointer: fine)").matches;

// 키마다 범위·눈금·반올림(서버 app/dsp.py LIMITS 와 같다. 서버가 다시 검사한다)
function dspSpec(k) {
  const L = (dspS.d && dspS.d.limits) || {}, f = k.replace(/~r$/, "").split(".").pop();
  return {
    freq_hz: { r: L.freq || [20, 20000], log: true, step: 1, round: dspFreqRound },
    gain_db: { r: L.gain || [-24, 24], step: 0.1, round: v => Math.round(v * 10) / 10 },
    q: { r: L.q || [0.1, 10], log: true, step: 0.01, round: v => Math.round(v * 100) / 100 },
    cutoff_hz: { r: L.cutoff || [300, 2000], step: 10, round: v => Math.round(v) },
    feed_db: { r: L.feed || [1, 15], step: 0.5, round: v => Math.round(v * 10) / 10 },
    db: { r: L.headroom || [-12, 0], step: 0.5, round: v => Math.round(v * 2) / 2 || 0 },
  }[f];
}
// 키 → [그 값을 가진 객체, 필드 이름]. b3.gain_db · eq.enabled · cf.feed_db · hr.db · dither
function dspPath(k) {
  k = k.replace(/~r$/, "");
  const m = /^b(\d+)\.(\w+)$/.exec(k);
  if (m) return [dspS.chain.eq.bands[+m[1]], m[2]];
  if (k === "dither") return [dspS.chain, "dither"];
  const [blk, f] = k.split(".");
  return [dspS.chain[{ eq: "eq", cf: "crossfeed", hr: "headroom" }[blk]], f];
}

function dspBtnHTML() {
  const x = (now && now.dsp) || {};
  return `<button class="sp-dsp${x.on && x.applies !== false ? " on" : ""}${x.bypass ? " ab" : ""}" id="sp-dsp" type="button" data-dsp-open
    title="소리 처리(EQ·헤드룸·크로스피드)">${ic("eq")}<span>소리 처리</span></button>`;
}
// 재생 상태가 올 때마다(updateNow): 재생 화면의 단추, 열린 패널의 클립 수, 장치·Apple Music 이 바뀌면 다시 읽기
// 지금 곡에 걸린 «음량 맞추기»(dB, 0.5.15). 소리 처리가 꺼져 있어도 이것이 걸리면 비트 퍼펙트가 아니다
const dspLevel = n => (n && !isAM(n) && n.track && n.track.gain_db) || 0;
const dspClean = () => { const g = dspLevel(now); return g ? `음량 맞추기 ${dspDb(g)}dB만 걸림` : "비트 퍼펙트"; };
function dspNowPaint(n) {
  const x = n.dsp || {}, b = $("#sp-dsp");
  if (b) {      // Apple Music 을 듣는 동안은 처리가 걸리지 않으므로 강조하지 않는다
    b.classList.toggle("on", !!x.on && x.applies !== false);
    b.classList.toggle("ab", !!x.bypass);
    b.title = x.applies === false ? `소리 처리 — ${DSP_AM_NOTE}` : x.bypass ? "소리 처리 — 처리 끄고 듣는 중"
      : x.on ? `소리 처리 켜짐 — ${x.summary || ""}` : `소리 처리 꺼짐 — ${dspClean()}`;
  }
  if (!dspS.host || !dspS.d) return;
  const key = `${(n.device || {}).uid || ""}|${isAM(n) ? 1 : 0}|${n.connected ? 1 : 0}|${dspLevel(n)}`;
  if (dspS.nowKey && key !== dspS.nowKey) { dspS.nowKey = key; dspReload(); return; }
  dspS.nowKey = key;
  const e = dspS.d.engine || {};
  if ((x.clipped || 0) !== (e.clipped_samples || 0)) { e.clipped_samples = x.clipped || 0; dspClipPaint(); }
  const tid = n.track ? n.track.id : null, sg = dspS.host.querySelector("#dsp-suggest");
  if (tid !== dspS.nowTrack) { dspS.nowTrack = tid; if (sg) sg.innerHTML = dspSuggestText(); }      // 곡이 바뀌면 트루 피크 문장도(0.5.15)
}

async function dspMount(host, sheet = null) {
  if (!host) return;
  if (dspS.host && dspS.host !== host) dspUnmount();
  Object.assign(dspS, { host, sheet, d: null, err: "", sel: -1, resp: null, respErr: "", nowKey: "", later: false, down: false, drag: null });
  host.addEventListener("click", dspClick);
  host.addEventListener("input", dspInput);
  host.addEventListener("change", dspChange);
  host.addEventListener("pointerdown", dspDown);
  host.addEventListener("pointermove", dspMove);
  host.addEventListener("contextmenu", e => { if (e.target.closest('[data-dsp="ab"]')) e.preventDefault(); });
  await dspReload();
}
// 패널을 떠난다(설정 탭을 옮김·시트를 닫음): «처리 끄고 듣기»를 켜 둔 채 떠나지 않게 푼다
function dspUnmount() {
  if (dspS.ab) dspBypassOff();
  clearTimeout(dspS.respT);
  dspS.respSeq++;
  dspS.host = null; dspS.sheet = null; dspS.d = null; dspS.drag = null;
}
function dspBypassOff() {
  dspS.ab = false;
  fetch("/api/dsp/bypass", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ on: false }), keepalive: true })
    .catch(() => {});
}
window.addEventListener("pagehide", () => { if (dspS.ab) dspBypassOff(); });
// 놓는 곳이 패널 밖이어도 받도록 창에서 듣는다(슬라이더·«처리 끄고 듣기»·그래프 점)
window.addEventListener("pointerup", e => dspUp(e), true);
window.addEventListener("pointercancel", e => dspUp(e), true);
window.addEventListener("resize", () => { if (dspS.host && dspS.d) dspGraphDraw(); });

async function dspReload() {
  try { dspSet(await api("/api/dsp")); }
  catch (e) { dspS.err = e.message; dspS.d = null; dspPaint(); }
}
function dspSet(d) {
  if (!dspS.host) return;
  dspS.d = d;
  dspS.chain = structuredClone(d.chain);
  dspS.ab = !!d.bypass;
  if (dspS.sel >= dspS.chain.eq.bands.length) dspS.sel = -1;
  if (d.note) toast(esc(d.note), false, 6000);
  dspPaint();
}
// 서버에 차례로 보낸다. 답이 오는 사이에 또 고쳤으면 마지막 답만 화면에 받아들인다
function dspSend(path, body, after) {
  dspS.sending++;
  dspS.q = dspS.q.then(async () => {
    let d = null;
    try { d = await api(path, body); }
    catch (e) { toast(`소리 처리: ${esc(e.message)}`, true, 7000); }
    dspS.sending--;
    if (!dspS.host) return;
    if (d && after) after(d);
    if (dspS.sending) return;
    if (d) dspSet(d); else dspReload();       // 서버가 받지 않았으면 저장된 값으로 되돌려 보인다
  });
  return dspS.q;
}
const dspCommit = () => dspSend("/api/dsp", { chain: dspS.chain });

/* ---- 그리기 */
function dspPaint() {
  const h = dspS.host;
  if (!h) return;
  if (dspS.down) { dspS.later = true; return; }       // 슬라이더를 끄는 중에는 다시 그리지 않는다(놓으면 그린다)
  dspS.later = false;
  const a = document.activeElement, k = a && h.contains(a) ? a.dataset.k : null;
  const raw = k && (a.type === "number" || a.type === "text") ? { v: a.value, s: a.selectionStart } : null;
  // 통째로 다시 그려도 보던 자리를 지킨다(시트 안 스크롤·설정 화면 #view)
  const sc = h.closest(".dsp-sheet-body") || $("#view"), top = sc ? sc.scrollTop : 0;
  h.innerHTML = dspS.d ? dspPanelHTML(dspS.d, dspS.chain)
    : `<div class="box"><h3>소리 처리</h3><p style="color:var(--red);margin:0">불러오지 못했습니다${dspS.err ? `: ${esc(dspS.err)}` : ""}</p></div>`;
  if (k) {
    const e = h.querySelector(`[data-k="${CSS.escape(k)}"]`);
    if (e) {
      e.focus({ preventScroll: true });
      if (raw) { e.value = raw.v; try { if (raw.s != null) e.setSelectionRange(raw.s, raw.s); } catch { /* number 칸 */ } }
    }
  }
  if (dspS.d) { dspGraphDraw(); dspGraphLoad(); }
  if (sc) sc.scrollTop = top;
}

function dspSwitch(k, on, label, dis = false, cls = "") {
  return `<label class="dsp-switch ${cls}"><input type="checkbox" data-k="${k}" ${on ? "checked" : ""} ${dis ? "disabled" : ""}>
    <span class="dsp-knob"></span>${label ? `<b>${label}</b>` : ""}</label>`;
}
function dspField(k, label, unit, v) {
  const s = dspSpec(k), [lo, hi] = s.r;
  const range = s.log ? `min="0" max="1000" step="1" value="${Math.round(dspT(v, s.r) * 1000)}"` : `min="${lo}" max="${hi}" step="${s.step}" value="${v}"`;
  return `<div class="dsp-f"><label><span>${label}</span><input type="number" inputmode="decimal" data-k="${k}" value="${v}" min="${lo}" max="${hi}" step="${s.step}"
      aria-label="${label}${unit ? ` (${unit})` : ""}">${unit ? `<i>${unit}</i>` : ""}</label>
    <input type="range" data-k="${k}~r" ${range} aria-label="${label} 슬라이더"></div>`;
}

function dspPanelHTML(d, c) {
  const dev = d.device || {}, e = d.engine || {}, L = d.limits;
  const nb = c.eq.bands.length, gain = new Set(d.types.filter(t => t.gain).map(t => t.id));
  const res = d.result || {}, resKind = res.kind === "warn" ? "warn" : res.kind === "ok" ? "ok" : "muted";
  const top = `<div class="box dsp-top">
    ${d.am_note ? `<div class="am-note dsp-am">${esc(d.am_note)}. 지금 Apple Music 을 듣는 중이라, 아래 설정은 내장 음원을 틀 때 걸립니다.</div>` : ""}
    <div class="dsp-master">${dspSwitch("on", d.on, "소리 처리 켜기", !dev.set, "big")}
      <div class="dsp-result ${resKind}" id="dsp-result">${esc(res.text)}${d.applies === false && d.active ? " — 내장 음원을 틀 때" : ""}</div></div>
    <div class="dsp-row">
      <button class="btn dsp-ab${d.bypass ? " on" : ""}" type="button" data-dsp="ab" ${d.on || d.bypass ? "" : "disabled"} aria-pressed="${d.bypass}"
        data-why="«소리 처리 켜기»를 켜면 처리한 소리와 처리하지 않은 소리를 견줘 들을 수 있습니다">처리 끄고 듣기</button>
      <span class="muted dsp-hint">${d.bypass ? "지금 처리 없이 듣는 중(" + dspClean() + ") — 한 번 더 누르면 처리로 돌아갑니다"
        : "누르고 있는 동안 처리 없이 듣습니다. 짧게 누르면 켜 두고, 다시 누르면 돌아옵니다"}</span></div>
    <div class="dsp-dev muted">${dev.set ? `출력 장치 «${esc(dev.name || dev.uid)}» — 소리 처리 설정과 프리셋은 장치마다 따로 기억합니다${d.fake ? " · 가짜 장치(시험)" : ""}`
      : `출력 장치를 고르지 않았습니다 — <a href="#/settings/audio">설정 › 오디오</a>에서 고르면 그 장치의 소리 처리를 정할 수 있습니다`}</div>
    ${!d.connected ? `<div class="dsp-warn">재생 엔진에 연결되지 않았습니다 — 설정은 저장해 두고, 엔진이 다시 뜨면 적용합니다.</div>` : ""}
    ${d.error ? `<div class="dsp-warn bad">엔진이 받지 않았습니다: ${esc(d.error)}</div>` : ""}
    ${d.on && e.in_sync === false && !d.bypass ? `<div class="dsp-warn">엔진에 아직 걸리지 않았습니다 — 곡을 틀면 적용합니다.</div>` : ""}
  </div>`;
  // 음량 맞추기(0.5.15): 장치·프리셋과 따로 도는 설정 하나(설정 › 오디오의 같은 칸). 옛 서버면 그리지 않는다
  const lv = d.level;
  const level = !lv ? "" : `<div class="box dsp-block${lv.on ? "" : " off"}">
    <div class="dsp-bh">${dspSwitch("level", lv.on, "음량 맞추기")}<span class="muted">${lv.now_db ? `지금 곡 ${dspDb(lv.now_db)}dB` : lv.on ? "지금 곡은 그대로" : ""}</span></div>
    <p class="muted dsp-p">큰 음반을 −${Math.abs(lv.target)} LUFS 까지 낮춰 틉니다. 켜면 낮춘 곡은 비트 퍼펙트가 아닙니다. 작은 음반을 올리지는 않습니다.
      한 음반의 곡들은 같은 만큼 낮춥니다. <a href="#/settings/library">설정 › 라이브러리</a>의 «음량 재기»로 잰 곡에만 걸리고, 다음에 새로 트는 곡부터 바뀝니다.</p>
    ${lv.on && !lv.engine_ok ? `<div class="dsp-warn">돌고 있는 재생 엔진이 옛 판이라 아직 걸리지 않습니다 — 75 를 완전히 껐다 켜면 걸립니다.</div>` : ""}</div>`;
  if (!dev.set) return top + level;

  const presets = `<div class="box dsp-presets"><div class="dsp-bh"><b>프리셋</b>${d.dirty ? `<span class="chip static dsp-dirty" title="불러온 뒤 값을 바꿨습니다. 저장하면 덮어씁니다">바뀜</span>` : ""}</div>
    <div class="dsp-row">
      <select data-dsp="load" aria-label="프리셋 불러오기">${d.preset ? "" : `<option value="" selected>— 프리셋 고르기 —</option>`}
        ${d.presets.map(p => `<option value="${esc(p)}" ${p === d.preset ? "selected" : ""}>${esc(p)}</option>`).join("")}</select>
      <button class="btn small" type="button" data-dsp="dup" ${d.preset ? "" : "disabled"} data-why="프리셋을 먼저 고르세요">복제</button>
      <button class="btn small" type="button" data-dsp="del" ${d.preset ? "" : "disabled"} data-why="프리셋을 먼저 고르세요">삭제</button></div>
    <div class="dsp-row">
      <input type="text" class="dsp-name" data-k="pname" maxlength="${L.name}" placeholder="${d.preset ? `${esc(d.preset)} (비우면 이 이름에 덮어씀)` : "새 프리셋 이름"}" aria-label="프리셋 이름">
      <button class="btn small primary" type="button" data-dsp="save">지금 값 저장</button></div>
    <div class="dsp-row">
      <a class="btn small" href="/api/dsp/export" download>내보내기(JSON)</a>
      <button class="btn small" type="button" data-dsp="import">가져오기…</button>
      <span class="muted dsp-hint">프리셋 ${d.presets.length}/${L.presets} · 보정 값은 들어 있지 않습니다 — 직접 넣거나 가져옵니다</span></div></div>`;

  const bands = c.eq.bands.map((b, i) => `<div class="dsp-band${b.enabled ? "" : " off"}${i === dspS.sel ? " sel" : ""}" data-band="${i}">
      <div class="dsp-band-h">${dspSwitch(`b${i}.enabled`, b.enabled, "", false, "sm")}
        <b class="dsp-bno">${i + 1}</b>
        <select data-k="b${i}.type" aria-label="${i + 1}번 대역 종류">${d.types.map(t => `<option value="${t.id}" ${t.id === b.type ? "selected" : ""}>${esc(t.name)}</option>`).join("")}</select>
        <span class="sp"></span>
        <button class="icon-btn dsp-ib" type="button" data-dsp="up" data-i="${i}" ${i ? "" : "disabled"} title="위로" aria-label="${i + 1}번 대역 위로">${ic("up")}</button>
        <button class="icon-btn dsp-ib" type="button" data-dsp="down" data-i="${i}" ${i < nb - 1 ? "" : "disabled"} title="아래로" aria-label="${i + 1}번 대역 아래로">${ic("down")}</button>
        <button class="icon-btn dsp-ib" type="button" data-dsp="delband" data-i="${i}" title="삭제" aria-label="${i + 1}번 대역 삭제">${ic("close")}</button></div>
      <div class="dsp-fields">${dspField(`b${i}.freq_hz`, "주파수", "Hz", b.freq_hz)}
        ${gain.has(b.type) ? dspField(`b${i}.gain_db`, "게인", "dB", b.gain_db)
          : `<div class="dsp-f dsp-nogain muted">${esc((d.types.find(t => t.id === b.type) || {}).name || "")}는 게인을 쓰지 않습니다</div>`}
        ${dspField(`b${i}.q`, "Q", "", b.q)}</div></div>`).join("");
  const eq = `<div class="box dsp-block${c.eq.enabled ? "" : " off"}">
    <div class="dsp-bh">${dspSwitch("eq.enabled", c.eq.enabled, "파라메트릭 EQ")}<span class="muted">${nb}대역</span></div>
    <div class="dsp-graph${dspMouse() ? " mouse" : ""}" id="dsp-graph"></div>
    <div class="dsp-legend muted"><span class="lg eq"></span>EQ <span class="lg tot"></span>EQ + 헤드룸(장치로 나가는 크기)
      · 동그라미는 대역 번호${dspMouse() ? " — 끌어서 주파수·게인을 바꿉니다" : " — 누르면 그 대역으로 갑니다"}${c.eq.enabled ? "" : " · 블록이 꺼져 있어도 모양은 그립니다"}</div>
    <div class="dsp-body">${bands || `<div class="muted dsp-empty">대역이 없습니다. «대역 추가»로 시작하거나 프리셋에서 가져옵니다.</div>`}
      <div class="dsp-row"><button class="btn small" type="button" data-dsp="addband" ${nb >= L.bands ? "disabled" : ""} data-why="대역은 ${L.bands}개까지입니다">${ic("plus")}대역 추가</button>
        <span class="muted dsp-hint">${nb}/${L.bands} · 주파수 ${L.freq[0]}~${L.freq[1] / 1000}k Hz · 게인 ±${L.gain[1]}dB · Q ${L.q[0]}~${L.q[1]}</span></div></div></div>`;

  const cf = c.crossfeed, custom = cf.preset === "custom";
  const cross = `<div class="box dsp-block${cf.enabled ? "" : " off"}">
    <div class="dsp-bh">${dspSwitch("cf.enabled", cf.enabled, "크로스피드")}<span class="muted">헤드폰용</span></div>
    <p class="muted dsp-p">헤드폰으로 들을 때 씁니다. 왼쪽·오른쪽 소리를 조금씩 섞어, 소리가 머리 안에 갇힌 느낌과 귀의 피로를 덜어 줍니다. 스피커로 들을 때는 끕니다.</p>
    <div class="dsp-body"><div class="chips dsp-chips">${d.crossfeed_presets.map(p => `<button class="chip${cf.preset === p.id ? " on" : ""}" type="button" data-dsp="cf" data-v="${p.id}">${esc(p.name)} · ${p.cutoff_hz}Hz · ${p.feed_db}dB</button>`).join("")}
      <button class="chip${custom ? " on" : ""}" type="button" data-dsp="cf" data-v="custom">직접 값</button></div>
      ${custom ? `<div class="dsp-fields two">${dspField("cf.cutoff_hz", "차단 주파수", "Hz", cf.cutoff_hz)}${dspField("cf.feed_db", "섞는 양", "dB", cf.feed_db)}</div>` : ""}</div></div>`;

  const hr = c.headroom;
  const head = `<div class="box dsp-block${hr.enabled ? "" : " off"}">
    <div class="dsp-bh">${dspSwitch("hr.enabled", hr.enabled, "헤드룸")}<span class="muted">${hr.enabled && hr.db < 0 ? `${dspDb(hr.db)}dB` : "0dB"}</span></div>
    <p class="muted dsp-p">EQ 로 올린 만큼 소리 전체를 미리 내려, 디지털 클립(0dBFS 를 넘어 잘리는 것)을 막습니다.</p>
    <div class="dsp-body"><div class="dsp-fields one">${dspField("hr.db", "감쇠", "dB", hr.db)}</div>
      <div class="dsp-row"><button class="btn small" type="button" data-dsp="suggest">자동 제안</button><span class="muted dsp-hint" id="dsp-suggest">${dspSuggestText()}</span></div>
      <div class="dsp-clip" id="dsp-clip">${dspClipHTML()}</div></div></div>`;

  const dith = `<div class="box dsp-block${c.dither ? "" : " off"}">
    <div class="dsp-bh">${dspSwitch("dither", c.dither, "디더")}</div>
    <p class="muted dsp-p">소리 처리로 생긴 아주 작은 값을 장치의 비트 깊이${e.output_bits ? `(지금 ${e.output_bits}비트)` : ""}로 줄일 때 섞는 아주 작은 잡음입니다.
      소리 처리가 켜져 있을 때만 뜻이 있습니다 — 꺼져 있으면(비트 퍼펙트) 엔진은 디더를 넣지 않습니다. 음량 맞추기가 곡을 낮출 때는 이 스위치와 상관없이 넣습니다.${e.installed ? ` 지금은 ${e.dither_active ? "넣는 중" : "넣지 않는 중"}입니다.` : ""}</p></div>`;

  const foot = `<p class="muted dsp-foot">곡의 샘플레이트가 바뀌어도 설정은 그대로이고 계수는 엔진이 다시 계산합니다. 값을 엔진에 보낼 때 딸깍 소리가 날 수 있으니
    처음에는 볼륨을 작게 두고 고칩니다.${e.sample_rate ? ` 엔진의 지금 레이트 ${rateK(e.sample_rate)}.` : ""}</p>`;
  return top + level + presets + eq + cross + head + dith + foot;
}

function dspSuggestText() {
  const r = dspS.resp;
  if (!r) return dspS.respErr ? `제안을 받지 못했습니다(${esc(dspS.respErr)})` : "EQ 의 가장 큰 이득만큼 내리기를 제안합니다";
  const m = r.max_eq_gain_db || 0;
  return (m > 0 ? `EQ 가 가장 크게 올리는 곳 ${dspDb(m)}dB → 제안 ${dspDb(r.suggested_headroom_db)}dB${r.suggest_note ? ` · ${esc(r.suggest_note)}` : ""}`
    : "EQ 가 올리는 곳이 없어 헤드룸이 없어도 됩니다(제안 0dB)") + dspPeakText(m);
}
// 지금 곡의 잰 트루 피크를 알면(0.5.15): «EQ 최대 올림 + 트루 피크»가 지금 헤드룸 안에 드는지 알리기만 한다. 값을 저절로 바꾸지 않는다
function dspPeakText(max) {
  const t = now && !isAM(now) && now.track, c = dspS.chain;
  if (!c || !t || !t.loudness || t.loudness.peak == null) return "";
  const eq = c.eq.enabled ? Math.max(0, max) : 0, hr = c.headroom.enabled ? c.headroom.db : 0, cut = t.gain_db || 0;
  const over = eq + t.loudness.peak + cut + hr;
  return `<br>지금 곡: EQ 최대 올림 ${fmtSigned(eq, true)}dB, 트루 피크 ${fmtSigned(t.loudness.peak, true)} dBTP${cut ? `, 음량 맞추기 ${fmtSigned(cut)}dB` : ""} — 지금 헤드룸(${fmtSigned(hr)}dB)${
    over > 0.05 ? `으로는 ${fmtSigned(over)}dB 모자랍니다` : "으로 충분합니다"}.`;
}
function dspClipHTML() {
  const e = (dspS.d && dspS.d.engine) || {}, n = e.clipped_samples || 0;
  if (!e.installed && !n) return `<span class="muted">클립 수: 엔진이 처리를 걸고 있을 때 셉니다</span>`;
  return n ? `<span class="dsp-clipn bad">클립 ${n.toLocaleString()}샘플 — 헤드룸을 더 내리세요</span>
      <button class="btn small" type="button" data-dsp="clips" title="엔진에 같은 설정을 다시 보내 0으로 만듭니다(딸깍 소리가 날 수 있습니다)">지우기</button>`
    : `<span class="dsp-clipn ok">클립 0 — 잘린 샘플 없음</span>`;
}
function dspClipPaint() { const x = dspS.host && dspS.host.querySelector("#dsp-clip"); if (x) x.innerHTML = dspClipHTML(); }

/* ---- 주파수 응답 그래프: 로그 주파수 20~20k Hz, ±15dB. 점은 대역(마우스로만 끈다. 터치는 숫자·슬라이더) */
function dspGraphLoad() {
  clearTimeout(dspS.respT);
  dspS.respT = setTimeout(async () => {
    const seq = ++dspS.respSeq;
    try {
      const r = await api("/api/dsp/response", { chain: dspS.chain, points: 160 });
      if (seq !== dspS.respSeq) return;
      dspS.resp = r; dspS.respErr = "";
    } catch (e) {
      if (seq !== dspS.respSeq) return;
      dspS.resp = null; dspS.respErr = e.message;
    }
    dspGraphDraw();
    const s = dspS.host && dspS.host.querySelector("#dsp-suggest");
    if (s) s.innerHTML = dspSuggestText();
  }, 150);
}
function dspGraphDraw() {
  const box = dspS.host && dspS.host.querySelector("#dsp-graph");
  if (!box || !dspS.chain) return;
  const W = Math.max(260, Math.floor(box.clientWidth || 600)), H = W < 520 ? 190 : 240;
  const pl = 34, pr = 10, pt = 10, pb = 22, pw = W - pl - pr, ph = H - pt - pb;
  const X = f => pl + dspT(f, DSP_FREQ) * pw, Y = db => pt + (15 - Math.max(-15.5, Math.min(15.5, db))) / 30 * ph;
  dspS.g = { pl, pt, pw, ph };
  const grid = [];
  for (const f of [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]) {
    grid.push(`<line x1="${X(f)}" x2="${X(f)}" y1="${pt}" y2="${pt + ph}"/>`);
    grid.push(`<text x="${X(f)}" y="${H - 6}" text-anchor="${f === 20 ? "start" : f === 20000 ? "end" : "middle"}">${dspHz(f)}</text>`);
  }
  for (let db = -15; db <= 15; db += 5) {
    grid.push(`<line class="${db ? "" : "zero"}" x1="${pl}" x2="${pl + pw}" y1="${Y(db)}" y2="${Y(db)}"/>`);
    grid.push(`<text x="${pl - 5}" y="${Y(db) + 3.5}" text-anchor="end">${db > 0 ? "+" : ""}${db}</text>`);
  }
  const r = dspS.resp, curve = key => r && r.freqs && r.freqs.length
    ? "M" + r.freqs.map((f, i) => `${X(Math.max(20, Math.min(20000, f))).toFixed(1)},${Y(r[key][i]).toFixed(1)}`).join("L") : "";
  const gain = new Set(((dspS.d && dspS.d.types) || []).filter(t => t.gain).map(t => t.id));
  const hs = dspS.chain.eq.bands.map((b, i) => {
    const x = X(b.freq_hz), y = Y(gain.has(b.type) ? b.gain_db : 0);
    return `<g class="dsp-h${b.enabled ? "" : " off"}${i === dspS.sel ? " sel" : ""}" data-h="${i}" transform="translate(${x.toFixed(1)},${y.toFixed(1)})">
      <circle class="hit" r="22"/><circle class="dot" r="9"/><text>${i + 1}</text></g>`;
  }).join("");
  const msg = !r && dspS.respErr ? `<text class="msg" x="${pl + pw / 2}" y="${pt + 18}" text-anchor="middle">그래프를 그리지 못했습니다: ${esc(dspS.respErr)}</text>` : "";
  box.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="주파수 응답 그래프">
    <defs><clipPath id="dsp-clip-r"><rect x="${pl}" y="${pt - 1}" width="${pw}" height="${ph + 2}"/></clipPath></defs>
    <g class="grid">${grid.join("")}</g>
    <g clip-path="url(#dsp-clip-r)"><path class="c-tot" d="${curve("db")}"/><path class="c-eq" d="${curve("eq_db")}"/></g>
    ${msg}<g class="hs">${hs}</g></svg>`;
}
function dspSelect(i, scroll) {
  dspS.sel = i;
  if (!dspS.host) return;
  dspS.host.querySelectorAll(".dsp-band").forEach(x => x.classList.toggle("sel", +x.dataset.band === i));
  dspS.host.querySelectorAll(".dsp-h").forEach(x => x.classList.toggle("sel", +x.dataset.h === i));
  const row = dspS.host.querySelector(`.dsp-band[data-band="${i}"]`);
  if (row && scroll) row.scrollIntoView({ block: "nearest", behavior: "smooth" });
}
// 숫자 칸과 슬라이더를 값에 맞춘다(그래프를 끄는 중·다른 쪽을 움직인 뒤)
function dspSync(k, v) {
  const s = dspSpec(k), h = dspS.host;
  if (!h) return;
  const n = h.querySelector(`input[type=number][data-k="${CSS.escape(k)}"]`), r = h.querySelector(`input[type=range][data-k="${CSS.escape(k + "~r")}"]`);
  if (n && document.activeElement !== n) n.value = v;
  if (r) r.value = s.log ? Math.round(dspT(v, s.r) * 1000) : v;
}

/* ---- 이벤트 */
function dspDown(e) {
  if (e.target.matches('input[type="range"]')) dspS.down = true;
  const ab = e.target.closest('[data-dsp="ab"]');
  if (ab && !ab.disabled && e.button === 0) {          // «처리 끄고 듣기»: 누르는 동안 끔. 짧게 누르면 켜 둔다
    try { ab.setPointerCapture(e.pointerId); } catch { /* 없음 */ }
    dspS.abT0 = performance.now(); dspS.abWas = dspS.ab; dspS.down = true;
    if (!dspS.ab) dspBypass(true);
    return;
  }
  const h = e.target.closest("[data-h]");
  if (!h) return;
  const i = +h.dataset.h;
  dspSelect(i, e.pointerType !== "mouse");
  if (e.pointerType !== "mouse" || e.button !== 0) return;     // 터치는 고르기만(끌지 않는다 — 화면을 스크롤할 수 있게)
  e.preventDefault();
  // 끄는 동안 그래프(svg)를 다시 그리므로, 붙잡기·좌표는 그대로 남는 바깥 칸(#dsp-graph)에 건다
  const box = h.closest(".dsp-graph");
  try { box.setPointerCapture(e.pointerId); } catch { /* 없음 */ }
  dspS.drag = { i, box, moved: false, id: e.pointerId };
  dspS.down = true;
}
function dspMove(e) {
  const g = dspS.drag;
  if (!g || e.pointerId !== g.id || !dspS.g) return;
  const r = g.box.getBoundingClientRect(), G = dspS.g, b = dspS.chain.eq.bands[g.i];
  if (!b) return;
  const f = dspFreqRound(dspV((e.clientX - r.left - G.pl) / G.pw, DSP_FREQ));
  b.freq_hz = Math.max(20, Math.min(20000, f));
  dspSync(`b${g.i}.freq_hz`, b.freq_hz);
  if ((dspS.d.types.find(t => t.id === b.type) || {}).gain) {
    const db = 15 - (e.clientY - r.top - G.pt) / G.ph * 30;
    b.gain_db = Math.round(Math.max(-15, Math.min(15, db)) * 10) / 10;
    dspSync(`b${g.i}.gain_db`, b.gain_db);
  }
  g.moved = true;
  dspGraphDraw();
  dspGraphLoad();
}
function dspUp(e) {
  if (!dspS.host) return;
  dspS.down = false;
  if (dspS.abT0) {
    const held = performance.now() - dspS.abT0 > 400 || e.type === "pointercancel";
    dspS.abT0 = 0;
    if (dspS.abWas || held) dspBypass(false);           // 켜 둔 것을 다시 누름 · 길게 누르고 놓음 → 처리로 돌아감
  } else if (dspS.drag && e.pointerId === dspS.drag.id) {
    const g = dspS.drag;
    dspS.drag = null;
    if (g.moved) dspCommit();
  }
  if (dspS.later) dspPaint();
}
function dspBypass(on) {
  dspS.ab = on;
  const b = dspS.host && dspS.host.querySelector('[data-dsp="ab"]');
  if (b) { b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); }
  const res = dspS.host && dspS.host.querySelector("#dsp-result");
  if (res && dspS.d.on) { res.textContent = on ? `처리 끄고 듣는 중 — ${dspClean()}` : "되돌리는 중…"; res.className = `dsp-result ${on ? (dspLevel(now) ? "warn" : "ok") : "muted"}`; }
  return dspSend("/api/dsp/bypass", { on });
}

function dspInput(e) {
  const t = e.target, k = t.dataset.k;
  if (!k || !dspS.chain || !(t.type === "range" || t.type === "number")) return;
  const s = dspSpec(k);
  if (!s) return;
  let v = t.type === "range" ? (s.log ? dspV(+t.value / 1000, s.r) : +t.value) : parseFloat(t.value);
  if (!isFinite(v) || v < s.r[0] || v > s.r[1]) return;          // 아직 쓰는 중인 숫자: 칸을 나올 때 범위에 맞춘다
  v = s.round(v);
  const [o, f] = dspPath(k);
  o[f] = v;
  if (t.type === "range") dspSync(k.replace(/~r$/, ""), v);
  else dspSync(k, v);
  dspGraphDraw();
  dspGraphLoad();
}
function dspChange(e) {
  const t = e.target;
  if (!dspS.d) return;
  if (t.dataset.dsp === "load") {
    if (t.value) dspSend("/api/dsp/preset", { action: "load", name: t.value });
    return;
  }
  const k = t.dataset.k;
  if (!k || k === "pname") return;
  if (k === "on") return dspSend("/api/dsp", { on: t.checked });
  if (k === "level") return dspSend("/api/dsp/level", { on: t.checked });
  const [o, f] = dspPath(k);
  if (t.type === "checkbox") o[f] = t.checked;
  else if (t.tagName === "SELECT") o[f] = t.value;
  else {
    const s = dspSpec(k);
    let v = t.type === "range" ? (s.log ? dspV(+t.value / 1000, s.r) : +t.value) : parseFloat(t.value);
    if (!isFinite(v)) { toast("숫자를 넣어 주세요", true); dspPaint(); return; }
    if (v < s.r[0] || v > s.r[1]) toast(`${s.r[0]}~${s.r[1]} 사이로 맞췄습니다`);
    o[f] = s.round(Math.max(s.r[0], Math.min(s.r[1], v)));
  }
  dspCommit();
}
function dspClick(e) {
  const b = e.target.closest("[data-dsp]");
  if (!b || b.disabled || !dspS.d) return;
  const a = b.dataset.dsp, bands = dspS.chain.eq.bands, i = +b.dataset.i;
  if (a === "ab") { if (e.detail === 0) dspBypass(!dspS.ab); return; }     // 키보드(Enter·Space)는 켬/끔. 누름은 pointer 쪽에서
  if (a === "addband") {
    const used = new Set(bands.map(x => x.freq_hz));
    const f = [1000, 100, 3000, 300, 8000, 60, 600, 5000, 200, 12000].find(x => !used.has(x)) || 1000;
    bands.push({ type: "peak", freq_hz: f, gain_db: 0, q: 1, enabled: true });
    dspS.sel = bands.length - 1;
    dspCommit().then(() => dspSelect(dspS.sel, true));
  } else if (a === "delband") {
    bands.splice(i, 1);
    dspS.sel = -1;
    dspCommit();
  } else if (a === "up" || a === "down") {
    const j = a === "up" ? i - 1 : i + 1;
    if (j < 0 || j >= bands.length) return;
    [bands[i], bands[j]] = [bands[j], bands[i]];
    dspS.sel = j;
    dspCommit();
  } else if (a === "cf") {
    const c = dspS.chain.crossfeed, p = dspS.d.crossfeed_presets.find(x => x.id === b.dataset.v);
    c.preset = b.dataset.v;
    if (p) Object.assign(c, { cutoff_hz: p.cutoff_hz, feed_db: p.feed_db });
    c.enabled = true;
    dspCommit();
  } else if (a === "suggest") {
    const r = dspS.resp;
    if (!r) return toast("제안을 아직 받지 못했습니다 — 엔진에 연결되면 다시 눌러 주세요", true);
    Object.assign(dspS.chain.headroom, { enabled: true, db: r.suggested_headroom_db || 0 });
    dspCommit();
  } else if (a === "clips") {
    dspSend("/api/dsp/clips/clear", {});
  } else if (a === "save") {
    const inp = dspS.host.querySelector('[data-k="pname"]'), name = (inp.value || "").trim() || dspS.d.preset;
    if (!name) { toast("프리셋 이름을 넣어 주세요", true); inp.focus(); return; }
    if (name !== dspS.d.preset && dspS.d.presets.includes(name) && !confirm(`«${name}» 프리셋이 이미 있습니다. 지금 값으로 덮어쓸까요?`)) return;
    inp.value = "";
    // 고치는 중인 체인(아직 보내지 않은 값 포함)을 먼저 저장하고 그 이름으로 남긴다
    dspSend("/api/dsp", { chain: dspS.chain });
    dspSend("/api/dsp/preset", { action: "save", name }, () => toast(`«${esc(name)}» 프리셋에 저장했습니다`));
  } else if (a === "dup") {
    dspSend("/api/dsp/preset", { action: "duplicate", name: dspS.d.preset }, () => toast("복제했습니다 — 목록에서 고르면 불러옵니다"));
  } else if (a === "del") {
    const n = dspS.d.preset;
    if (!confirm(`«${n}» 프리셋을 지울까요? 지금 걸린 값은 그대로 둡니다.`)) return;
    dspSend("/api/dsp/preset", { action: "delete", name: n }, () => toast(`«${esc(n)}» 프리셋을 지웠습니다`));
  } else if (a === "import") dspImport();
}

// 가져오기: 이 앱의 JSON 내보내기 · 체인 JSON · «Filter 1: ON PK Fc 1000 Hz Gain -3.0 dB Q 1.41» 꼴 텍스트(파일 또는 붙여 넣기)
function dspImport() {
  const wrap = document.createElement("div");
  wrap.className = "picker-wrap";
  wrap.innerHTML = `<div class="picker dsp-imp" role="dialog" aria-modal="true" aria-label="소리 처리 가져오기">
    <div class="picker-head"><b>소리 처리 가져오기</b></div>
    <div class="dsp-imp-body">
      <p class="muted">이 앱에서 내보낸 JSON 이나, 한 줄에 필터 하나씩 «Filter 1: ON PK Fc 1000 Hz Gain -3.0 dB Q 1.41» 꼴로 적힌 텍스트를 붙여 넣거나 파일로 고릅니다.
        «Preamp: -6 dB» 줄은 헤드룸이 됩니다. 읽지 못한 줄은 건너뛰고 몇 줄인지 알려 드립니다.
        가져온 값은 지금 장치(${esc((dspS.d.device || {}).name || "")})의 설정이 되고, «소리 처리 켜기» 스위치는 그대로 둡니다.</p>
      <input type="file" accept=".txt,.json,text/plain,application/json" aria-label="파일 고르기">
      <textarea rows="8" spellcheck="false" placeholder="Preamp: -6.0 dB&#10;Filter 1: ON PK Fc 105 Hz Gain -4.2 dB Q 0.70&#10;Filter 2: ON LSC Fc 80 Hz Gain 3.0 dB Q 0.71"></textarea>
      <label class="dsp-imp-name"><span>프리셋으로도 남길 이름(비우면 남기지 않음)</span><input type="text" maxlength="40"></label>
      <div class="dsp-imp-msg"></div>
    </div>
    <div class="picker-foot"><span class="sp"></span><button class="btn small" type="button" data-pk="cancel">취소</button>
      <button class="btn small primary" type="button" data-pk="ok">가져오기</button></div></div>`;
  document.body.appendChild(wrap);
  const ta = $("textarea", wrap), nm = $(".dsp-imp-name input", wrap), msg = $(".dsp-imp-msg", wrap);
  const done = () => { wrap.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = e => { if (e.key === "Escape") done(); };
  document.addEventListener("keydown", onKey);
  $("input[type=file]", wrap).addEventListener("change", async e => {
    const f = e.target.files[0];
    if (!f) return;
    if (f.size > 512 * 1024) { msg.textContent = "파일이 너무 큽니다(512KB 까지)"; return; }
    ta.value = await f.text();
    if (!nm.value) nm.value = f.name.replace(/\.(txt|json)$/i, "").slice(0, 40);
  });
  wrap.addEventListener("click", async e => {
    if (e.target === wrap) return done();
    const b = e.target.closest("[data-pk]");
    if (!b) return;
    if (b.dataset.pk === "cancel") return done();
    if (!ta.value.trim()) { msg.textContent = "가져올 내용을 붙여 넣거나 파일을 골라 주세요"; return; }
    b.disabled = true;
    try {
      const d = await api("/api/dsp/import", { text: ta.value, name: nm.value.trim() || null });
      done();
      const im = d.imported || {};
      const parts = [`필터 ${im.read || 0}개를 읽었습니다`];
      if (im.skipped) parts.push(`읽지 못한 줄 ${im.skipped}개는 건너뛰었습니다`);
      if (im.presets_added && im.presets_added.length) parts.push(`프리셋 ${im.presets_added.length}개를 더했습니다`);
      toast(esc(parts.join(" · ") + (im.notes && im.notes.length ? ` (${im.notes.join(" ")})` : "")), false, 8000);
      dspSet(d);
    } catch (err) {
      msg.textContent = err.message;
      b.disabled = false;
    }
  });
  ta.focus();
}

// 재생 화면의 «소리 처리» 단추 → 같은 패널을 시트로(아이폰 폭에서는 아래에서 올라온다)
function dspSheetOpen() {
  if (dspS.sheet) return;
  if (dspS.host) dspUnmount();
  const wrap = document.createElement("div");
  wrap.className = "dsp-sheet-wrap";
  wrap.innerHTML = `<div class="dsp-sheet" role="dialog" aria-modal="true" aria-label="소리 처리">
    <div class="dsp-sheet-head"><b>소리 처리</b><a class="btn small" href="#/settings/dsp">설정에서 열기</a>
      <button class="icon-btn" type="button" data-sheet-close aria-label="닫기" title="닫기">${ic("close")}</button></div>
    <div class="dsp-sheet-body"><div class="dsp-host"><div class="empty-state"><span class="spin"></span></div></div></div></div>`;
  document.body.appendChild(wrap);
  document.body.classList.add("dsp-sheet-open");
  wrap.addEventListener("click", e => { if (e.target === wrap || e.target.closest("[data-sheet-close]")) dspSheetClose(); });
  dspMount($(".dsp-host", wrap), wrap);
}
function dspSheetClose() {
  const w = dspS.sheet;
  if (!w) return;
  dspUnmount();
  w.remove();
  document.body.classList.remove("dsp-sheet-open");
}
document.addEventListener("keydown", e => { if (e.key === "Escape" && dspS.sheet && !document.querySelector(".picker-wrap")) dspSheetClose(); });
document.addEventListener("click", e => {
  if (!e.target.closest("[data-dsp-open]")) return;
  e.preventDefault();
  dspSheetOpen();
});

// 엔진이 켤 때 지난번 비정상 종료 뒤 장치를 되돌린 결과: 한 번만 알리고(이 브라우저에서), 엔진 창에는 접어 둔다
function recoveryToast(n) {
  const r = n && n.engine && n.engine.recovery;
  if (!r || !r.key) return;
  try {
    if (localStorage.getItem("m75-recovery") === r.key) return;
    localStorage.setItem("m75-recovery", r.key);
  } catch { return; }
  toast(esc(r.text), !r.ok, 9000);
}

/* ================================================================ 시작 */
applyIcons();
render();
dropMark();       // 서랍·확대를 연 채 새로 고쳤다: 남은 표시 칸을 뺀다(0.5.15)
poll();
// 처음 켠 설치(음원 폴더를 한 번도 정하지 않음)면 처음 설정 안내로 한 번 옮긴다. 브라우저 창(탭)마다 한 번,
// 설정·안내 화면을 보고 있으면 옮기지 않는다. 이미 설정한 설치는 first_run 이 거짓이라 절대 옮기지 않는다.
refreshSystem().then(() => {
  const at = parseHash().name;
  if (system && system.first_run && !sessionStorage.getItem("setup-seen") && !["settings", "setup"].includes(at)) {
    sessionStorage.setItem("setup-seen", "1");
    go("#/setup", true);
  }
});
