// 뒤로 가기와 기록 칸(web/app.js 0.5.15) 시험. app.js 의 «길 찾기»·«서랍»·재생 확대·누름 처리를 떼어 가짜 history·location·DOM 으로 돌린다.
// 화면·서버·네트워크를 쓰지 않는다. tests/test_navigation.py 가 node 로 부른다. 혼자 돌려도 된다:
//   node tests/nav_check.cjs
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

const src = fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8");
function between(a, z) {
  const i = src.indexOf(a), j = src.indexOf(z, i + a.length);
  assert(i >= 0 && j > i, `app.js 에서 떼어 낼 자리를 찾지 못했습니다: ${a}`);
  return src.slice(i, j);
}
const BLOCKS = [
  between("const $ = (s, r", "\n"),
  "const view = $(\"#view\"), applyIcons = () => {}, esc = String, ic = () => '', toast = () => {}, fitStoryTitle = () => {}, specRun = () => {}, popover = () => { $('#popover').hidden = false; };",
  between("const routes = {};", "// 목록 화면의 직전 답(0.5.9)"),
  between("// Apple Music 보관함의 한 음반 곡 목록. 앨범 아티스트를 알면", "// ---------- "),     // amAlbumHref
  between("const amTabs = ", "// ---------- "),
  between("const zoom = { y: 0", "// 크기 맞추기: 확대 칸"),
  between("/* ================================================================ 길 찾기 */", "/* ================================================================ 재생 */"),
  between("function closePopover() {", "\n"),
  between("document.addEventListener(\"click\", e => {\n  const t = e.target.closest(\"[data-play-album]", "// 꺼진 단추(0.5.9)"),
  "const myList = {}, api = async () => ({ playlists: [{ id: 1, name: 'A', count: 2 }] });",
  between("async function listChoose(", "async function listAddTo("),
  "const gone = new Set(), listCache = new Map(), listDraw = () => {}, confirm = () => true;",
  "async function listSend(method, path) { gone.add(+path.split('/')[3]); return { ok: true }; }",
  "async function listRoute([url]) { await null; if (gone.has(+url.split('/')[3])) throw Object.assign(new Error('없는 재생목록'), { status: 404 }); }",
  between("routes.playlist = async", "function listDraw("),
  between("let listBusy = false;", "// 이어지는 재생목록(now.list)"),
  "let now = null, system = null;",
  between("const isAM = ", "\n"), between("const amOf = ", "\n"),
  // 소리 처리 시트(75 에만 있다): 닫기는 진짜 코드, 패널 떼기(dspUnmount)만 흉내 낸다
  "const dspS = { sheet: null, host: null }; function dspUnmount() { dspS.host = dspS.sheet = null; }",
  between("function dspSheetClose() {", "document.addEventListener(\"keydown\""),
].join("\n");

// ---------------------------------------------------------------- 가짜 브라우저
class Classes extends Set {
  add(...a) { a.forEach(x => super.add(x)); }
  remove(...a) { a.forEach(x => super.delete(x)); }
  contains(x) { return this.has(x); }
  toggle(x, on = !this.has(x)) { if (on) this.add(x); else this.remove(x); return on; }
}
class Element {
  constructor(tag, attrs = {}, parent = null) {
    Object.assign(this, { tagName: tag.toUpperCase(), attrs: { ...attrs }, parent, classList: new Classes(), style: { removeProperty() {} }, dataset: {}, hidden: false, scrollTop: 0, innerHTML: "", onclick: null });
    for (const [k, v] of Object.entries(attrs)) if (k.startsWith("data-")) this.dataset[k.slice(5).replace(/-(\w)/g, (_, c) => c.toUpperCase())] = v;
    if (attrs.class) this.classList.add(...attrs.class.split(" "));
  }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  get target() { return this.attrs.target || ""; }
  matches(sel) {      // «태그#id.class[속성]·[속성^="값"]» 을 쉼표로 이은 것만
    return sel.split(",").some(one => {
      const parts = one.trim().match(/^[\w-]+|#[\w-]+|\.[\w-]+|\[[^\]]+\]/g);
      return parts.every(p => {
        if (p[0] === "#") return this.attrs.id === p.slice(1);
        if (p[0] === ".") return this.classList.contains(p.slice(1));
        if (p[0] !== "[") return this.tagName === p.toUpperCase();
        const m = p.match(/^\[([\w-]+)(?:\^="([^"]*)")?\]$/);
        assert(m, `가짜 DOM 이 모르는 선택자: ${p}`);
        return m[1] in this.attrs && (m[2] === undefined || this.attrs[m[1]].startsWith(m[2]));
      });
    });
  }
  closest(sel) { for (let e = this; e; e = e.parent) if (e.matches(sel)) return e; return null; }
  querySelector() { return null; }
  addEventListener() {}
  appendChild(e) { this.kids = [...(this.kids || []), e]; }
  remove() {}
}

const tick = () => new Promise(r => setImmediate(r));
const settle = async () => { for (let i = 0; i < 8; i++) await tick(); };

// 창 하나를 연다. entries 를 주면 그 기록을 물려받는다(새로 고침).
async function open(hash, { wide = false, still = true, keep = null, lost = false } = {}) {
  const w = { drawn: [], wide, lost };
  const tab = keep || { list: [{ url: hash, state: null }], at: 0 };
  const on = { capture: {}, doc: {}, win: {} };
  const emit = (table, type, e) => (table[type] || []).forEach(f => f(e));
  const pop = () => emit(on.win, "popstate", { state: tab.list[tab.at].state });
  const clone = x => (x == null ? null : JSON.parse(JSON.stringify(x)));
  const history = {
    get length() { return tab.list.length; },
    get state() { return tab.list[tab.at].state; },
    pushState(st, _, url) { const now = tab.list[tab.at].url; tab.list.length = tab.at + 1; tab.list.push({ url: url === undefined ? now : url, state: clone(st) }); tab.at++; },
    replaceState(st, _, url) { const e = tab.list[tab.at]; e.state = clone(st); if (url !== undefined) e.url = url; },
    go(n) { setImmediate(() => { if (w.lost || !tab.list[tab.at + n]) return; tab.at += n; pop(); }); },      // 브라우저처럼 나중에 옮긴다
    back() { this.go(-1); }, forward() { this.go(1); },
  };
  const els = {}, el = id => els[id] || (els[id] = new Element("div", { id }));
  el("popover").hidden = true;
  const top = new Element("div", { class: "sp-top" }), body = new Element("body");
  const document = {
    body, activeElement: null, createElement: t => new Element(t), querySelectorAll: () => [],
    addEventListener: (t, f, o) => { const k = o === true || (o && o.capture) ? on.capture : on.doc; (k[t] = k[t] || []).push(f); },
    querySelector(s) {
      if (/\.sp-top$/.test(s)) return body.dataset.route === "story" && !w.noTop ? top : null;
      if (s === ".picker-wrap") return w.picker || null;
      if (s === '.picker-wrap [data-pk="cancel"]') return w.picker ? { click: () => { w.picker = null; } } : null;
      if (s === "#popover .lp-body") return Object.assign(el("lp-body"), { isConnected: true });
      if (s === "#sp-zoom-x" || s === "#sp-zoomb") return null;
      assert(/^#[\w-]+$/.test(s), `가짜 DOM 이 모르는 선택자: ${s}`);
      return el(s.slice(1));
    },
  };
  const ctx = vm.createContext({
    document, history, Element, URLSearchParams, console, setTimeout, clearTimeout, setInterval, clearInterval, performance,
    location: { get hash() { return tab.list[tab.at].url; } },
    localStorage: { getItem: () => null, setItem() {} },
    matchMedia: q => ({ matches: /min-width: 1280px/.test(q) ? w.wide : /reduced-motion/.test(q) ? still : false }),
    addEventListener: (t, f) => { (on.win[t] = on.win[t] || []).push(f); },
    PointerEvent: function () {},
  });
  ctx.window = ctx;
  w.app = vm.runInContext(`"use strict";\n${BLOCKS}\n;({ go, render, goBack, parentOf, screenKey, zoomEnter, zoomExit, zoomOn, onMark, dropMark, amTabs, nav, routes, popover, choose: () => listChoose(null, { track_ids: [1] }), del: id => { myList.id = id; return listDo("delete"); }, list: routes.playlist,
    set: n => { now = n; }, dspS,
    sheet: () => { dspS.sheet = dspS.host = document.createElement("div"); document.body.classList.add("dsp-sheet-open"); } })`, ctx);
  for (const r of ["home", "albums", "album", "artists", "person", "who", "genres", "applemusic", "settings", "story", "queue", "composers", "search", "setup", "playlists", "playlist"])
    w.app.routes[r] = async (q, arg) => { await tick(); const url = tab.list[tab.at].url; if (r === "playlist") await w.app.list(q, arg); w.drawn.push(url); };
  Object.assign(w, {
    tab, history, body, view: el("view"), backBtn: el("btn-back"),
    hash: () => tab.list[tab.at].url,
    // 사람이 누른다: capture → 제 onclick → document → window, 막지 않은 링크는 브라우저가 옮긴다(같은 주소면 칸을 바꿔 쓴다)
    async press(target, more = {}) {
      const e = { type: "click", target, currentTarget: target, button: 0, detail: 1, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, stopPropagation() { this.stopped = true; }, ...more };
      emit(on.capture, "click", e);
      for (let x = target; x; x = x.parent) if (x.onclick) x.onclick(e);
      if (!e.stopped) emit(on.doc, "click", e);
      if (!e.stopped) emit(on.win, "click", e);
      const a = target.closest("a");
      if (a && !e.defaultPrevented) {
        if (a.getAttribute("href") === w.hash()) history.replaceState(null, ""); else history.pushState(null, "", a.getAttribute("href"));
        pop();
      }
      await settle();
      return e;
    },
    link: (href, more) => w.press(new Element("a", { href }), more),        // <a href="#/…">
    row: href => w.press(new Element("div", { "data-href": href })),          // data-href 줄·카드
    back: () => w.press(w.backBtn),                                       // 화면의 «뒤로»
    async swipe() { history.back(); await settle(); },                      // 브라우저의 뒤로·쓸어 넘기기
    async forward() { history.forward(); await settle(); },
    menu: () => w.press(el("btn-menu")), scrim: () => w.press(el("scrim")),
    drawer: () => body.classList.contains("drawer-open"),
    popOpen: () => !el("popover").hidden,
    off: () => w.backBtn.getAttribute("aria-disabled") === "true",
    async key(key, code) { emit(on.capture, "keydown", { key, code, type: "keydown", target: body, preventDefault() {} }); await settle(); },
  });
  w.app.render(); w.app.dropMark();
  await settle();
  return w;
}

const cases = [];
const it = (name, fn) => cases.push([name, fn]);
const PL = "0123456789ABCDEF";

it("탭은 기록을 쌓지 않는다: 사람 화면에서 탭 셋을 눌러도 뒤로 한 번이면 떠난다", async () => {
  const w = await open("#/home");
  await w.link("#/artists");
  await w.row("#/person/7");
  const n = w.history.length;
  for (const t of ["discography", "works", "overview", "works"]) {
    await w.link(`#/person/7?tab=${t}`);
    assert.strictEqual(w.hash(), `#/person/7?tab=${t}`);
    assert.strictEqual(w.drawn[w.drawn.length - 1], w.hash(), "탭을 새로 그려야 합니다");
    assert.strictEqual(w.history.length, n);
  }
  await w.back();
  assert.strictEqual(w.hash(), "#/artists");
  await w.back();
  assert.strictEqual(w.hash(), "#/home");
});

it("탭은 기록을 쌓지 않는다: 이름으로 연 사람 · Apple Music · 설정(진짜 탭 링크)", async () => {
  const w0 = await open("#/home");
  const hrefs = h => h.match(/href="([^"]+)"/g).map(x => x.slice(6, -1));
  const sets = { am: hrefs(w0.app.amTabs("list")), who: ["overview", "discography", "works"].map(t => `#/who?name=Mira%20Solvang&tab=${t}`),
    settings: ["#/settings", ...["general", "library", "storage", "audio", "dsp", "services", "obsidian"].map(t => `#/settings/${t}`)] };
  assert.strictEqual(sets.am.length, 2);
  for (const list of Object.values(sets)) {
    const w = await open("#/genres");
    await w.link(list[0]);
    for (const h of [...list, ...list]) await w.link(h);
    assert.strictEqual(w.history.length, 2, list[0]);
    await w.back();
    assert.strictEqual(w.hash(), "#/genres");
  }
});

it("다른 화면은 예전처럼 쌓인다: 다른 사람 · 연 플레이리스트·음반 · 찾기 · ⌘ 누름은 건드리지 않는다", async () => {
  const w = await open("#/applemusic");
  const list = [`#/applemusic/${PL}`, "#/applemusic?albums=1", "#/applemusic?album=A&aa=B", "#/applemusic?q=x", "#/applemusic?q=y", "#/person/1", "#/person/2?tab=works", "#/who?name=A", "#/who?name=B", "#/search?q=a", "#/search?q=b"];
  for (const h of list) { await w.link(h); assert.strictEqual(w.hash(), h); }
  assert.strictEqual(w.history.length, 1 + list.length);
  for (const h of ["#/applemusic", ...list].slice(0, -1).reverse()) { await w.back(); assert.strictEqual(w.hash(), h); }
  const w2 = await open("#/person/1");
  const e = await w2.link("#/person/1?tab=works", { metaKey: true });
  assert.strictEqual(e.defaultPrevented, false);
});

it("설정: 저장하지 않은 값이 있어 막은 탭은 옮기지 않는다", async () => {
  const w = await open("#/settings/general");
  const a = new Element("a", { href: "#/settings/audio" });
  a.onclick = e => e.preventDefault();
  await w.press(a);
  assert.strictEqual(w.hash(), "#/settings/general");
  assert.strictEqual(w.drawn.length, 1);
});

it("같은 화면의 링크를 다시 눌러도 앞 화면이 그대로다", async () => {
  const w = await open("#/genres");
  await w.link("#/story");
  await w.link("#/story");
  assert.strictEqual(w.history.length, 2);
  await w.back();
  assert.strictEqual(w.hash(), "#/genres");
  const h = await open("#/home");
  await h.link("#/home");
  assert.ok(h.off(), "홈에서 홈을 눌러도 갈 곳이 생기지 않습니다");
});

it("곡 이야기의 뒤로는 보던 화면으로, 스크롤 자리까지", async () => {
  const w = await open("#/home");
  await w.link("#/album/3");
  w.app.set({ track: { id: 1 }, queue_length: 5, album: { id: 9 } });      // 지금 곡은 대기열에 있다: 예전에는 #/queue 로 갔다
  w.view.scrollTop = 640;
  await w.link("#/story");
  assert.strictEqual(w.view.scrollTop, 0);
  await w.back();
  assert.strictEqual(w.hash(), "#/album/3");
  assert.strictEqual(w.view.scrollTop, 640);
});

it("앞 화면이 없으면 한 단계 위로 가고, 거듭 눌러도 홈에서 멈춘다", async () => {
  const amNow = pl => ({ source: "applemusic", track: { title: "T" }, am: { playlist: pl, album: "A", album_artist: "B" } });
  const table = [
    ["#/album/3", ["#/albums", "#/home"]],
    ["#/applemusic?album=A&aa=B", ["#/applemusic?albums=1", "#/home"]],
    [`#/applemusic/${PL}`, ["#/applemusic", "#/home"]],
    ["#/applemusic?q=x", ["#/home"]],
    ["#/person/7?tab=works", ["#/artists", "#/home"]],
    ["#/who?name=A", ["#/artists", "#/home"]],
    ["#/albums?genre=ECM&sort=added&q=", ["#/genres", "#/home"]],
    ["#/albums?genre=&sort=added&q=", ["#/home"]],
    ["#/settings/audio", ["#/home"]],
    ["#/queue", ["#/home"]],
    ["#/playlists", ["#/home"]],
    ["#/playlist/3", ["#/playlists", "#/home"]],
    ["#/story", ["#/home"]],
    ["#/story", ["#/queue", "#/home"], { track: { id: 1 }, queue_length: 5 }],
    ["#/story", [`#/applemusic/${PL}`, "#/applemusic", "#/home"], amNow({ from: "playlist", id: PL })],
    ["#/story", ["#/applemusic?album=A&aa=B", "#/applemusic?albums=1", "#/home"], amNow({ from: "library" })],
  ];
  for (const [from, steps, now] of table) {
    const w = await open(from);
    w.app.set(now || null);
    for (const to of steps) {
      assert.strictEqual(w.off(), false, `${w.hash()} 에서는 켜져 있어야 합니다`);
      await w.back();
      assert.strictEqual(w.hash(), to, from);
      assert.strictEqual(w.history.length, 1, "칸을 바꿔 써야 합니다");
    }
    assert.ok(w.off(), "홈에서는 흐려야 합니다");
    const n = w.drawn.length;
    await w.back(); await w.back();
    assert.strictEqual(w.hash(), "#/home");
    assert.strictEqual(w.drawn.length, n, "홈에서는 아무 일도 없어야 합니다");
  }
});

it("단추 상태는 옮길 때마다 맞춘다", async () => {
  const w = await open("#/home");
  assert.ok(w.off());
  await w.link("#/genres"); assert.ok(!w.off());
  await w.link("#/home"); assert.ok(!w.off(), "앞 화면이 있는 홈은 켜져 있다");
  await w.swipe(); await w.swipe();
  assert.strictEqual(w.hash(), "#/home"); assert.ok(w.off(), "브라우저의 뒤로로 첫 홈에 왔다");
  await w.forward(); assert.ok(!w.off());
});

for (const how of ["back", "swipe"]) {
  const label = how === "back" ? "화면의 뒤로" : "브라우저의 뒤로";
  it(`서랍이 열려 있으면 ${label}가 서랍만 닫는다(스크롤 자리 그대로)`, async () => {
    const w = await open("#/home");
    await w.link("#/albums");
    w.view.scrollTop = 500;
    const n = w.drawn.length;
    await w.menu();
    assert.ok(w.drawer());
    await w[how]();
    assert.ok(!w.drawer());
    assert.strictEqual(w.hash(), "#/albums"); assert.strictEqual(w.drawn.length, n, "다시 그리지 않아야 합니다"); assert.strictEqual(w.view.scrollTop, 500);
    assert.strictEqual(w.app.onMark(), "");
    await w.link("#/album/3");
    await w[how]();
    assert.strictEqual(w.hash(), "#/albums"); assert.strictEqual(w.view.scrollTop, 500);
    await w[how]();
    assert.strictEqual(w.hash(), "#/home");
  });
  for (const still of [true, false]) it(`재생 확대 중이면 ${label}가 확대만 끝낸다(움직임 줄이기 ${still ? "켬" : "끔"})`, async () => {
    const w = await open("#/genres", { still });
    await w.link("#/story");
    w.view.scrollTop = 120;
    const n = w.drawn.length;
    w.app.zoomEnter();
    w.view.scrollTop = 0;                  // 확대 중에는 다른 칸이 숨어 자리가 0 이 된다
    await w[how]();
    if (!still) await new Promise(r => setTimeout(r, 200));
    assert.ok(!w.app.zoomOn());
    assert.strictEqual(w.hash(), "#/story"); assert.strictEqual(w.drawn.length, n); assert.strictEqual(w.view.scrollTop, 120);
    await w.link("#/album/3");
    await w[how]();
    assert.strictEqual(w.hash(), "#/story"); assert.strictEqual(w.view.scrollTop, 120);
    await w[how]();
    assert.strictEqual(w.hash(), "#/genres");
  });
}

it("떠 있는 창이 열려 있으면 화면의 뒤로가 그 창만 닫는다", async () => {
  const w = await open("#/home");
  await w.link("#/album/3");
  w.app.popover();
  await w.back();
  assert.strictEqual(w.hash(), "#/album/3");
  await w.back();
  assert.strictEqual(w.hash(), "#/home");
});

it("재생목록(0.5.16): 연 목록마다 다른 화면이고, 담을 곳 고르기는 기록을 쌓지 않으며 뒤로가 그 창만 닫는다", async () => {
  const w = await open("#/home");
  assert.notStrictEqual(w.app.screenKey("#/playlist/3"), w.app.screenKey("#/playlist/4"));
  assert.notStrictEqual(w.app.screenKey("#/playlist/3"), w.app.screenKey("#/playlists"));
  await w.link("#/playlists");
  w.view.scrollTop = 300;
  await w.link("#/playlist/3");
  await w.link("#/album/7");
  const n = w.history.length, drawn = w.drawn.length;
  w.app.choose(); await settle();
  assert.ok(w.popOpen()); assert.strictEqual(w.history.length, n, "고르기 창은 기록을 쌓지 않아야 합니다");
  await w.back();
  assert.ok(!w.popOpen()); assert.strictEqual(w.hash(), "#/album/7"); assert.strictEqual(w.drawn.length, drawn, "다시 그리지 않아야 합니다");
  await w.back(); assert.strictEqual(w.hash(), "#/playlist/3");
  await w.back(); assert.strictEqual(w.hash(), "#/playlists"); assert.strictEqual(w.view.scrollTop, 300);
  await w.back(); assert.strictEqual(w.hash(), "#/home"); assert.ok(w.off());
});

it("연 재생목록을 지우면 재생목록 화면으로 가고, 뒤로는 지운 화면에 서지 않는다", async () => {
  const w = await open("#/home");
  await w.link("#/playlists"); await w.link("#/playlist/3");
  await w.app.del(3); await settle();
  assert.strictEqual(w.hash(), "#/playlists");
  await w.forward(); assert.strictEqual(w.hash(), "#/playlists", "브라우저의 앞으로에 남은 칸도 지운 화면을 열지 않는다");
  await w.back(); await w.back(); assert.strictEqual(w.hash(), "#/home");
  // 재생 막대에서 바로 열었다: 그 칸을 바꿔 쓴다
  const x = await open("#/album/7");
  await x.link("#/playlist/3");
  const n = x.history.length;
  await x.app.del(3); await settle();
  assert.strictEqual(x.hash(), "#/playlists"); assert.strictEqual(x.history.length, n);
  await x.back(); assert.strictEqual(x.hash(), "#/album/7");
  // 같은 목록이 더 앞의 기록에도 있다
  const y = await open("#/home");
  await y.link("#/playlist/3"); await y.link("#/album/7"); await y.link("#/playlist/3");
  await y.app.del(3); await settle();
  await y.back(); assert.strictEqual(y.hash(), "#/album/7");
  await y.back(); assert.strictEqual(y.hash(), "#/playlists");
  await y.back(); assert.strictEqual(y.hash(), "#/home");
});

it("소리 처리 시트가 열려 있으면 화면의 뒤로가 시트부터 닫는다: 고르기 창 → 시트 → 떠 있는 창 → 재생 확대 → 화면", async () => {
  const w = await open("#/genres");
  await w.link("#/story");
  const n = w.drawn.length;
  w.app.zoomEnter(); w.app.popover(); w.app.sheet(); w.picker = true;
  const left = () => [!!w.picker, !!w.app.dspS.sheet, w.popOpen(), w.app.zoomOn()].map(Number).join("");
  const seen = [left()];
  for (let i = 0; i < 4; i++) { w.app.goBack(); await settle(); seen.push(left()); }      // 바깥 누름 처리가 끼지 않게 곧바로 부른다
  assert.deepStrictEqual(seen, ["1111", "0111", "0011", "0001", "0000"]);
  assert.ok(!w.body.classList.contains("dsp-sheet-open"));
  assert.strictEqual(w.hash(), "#/story"); assert.strictEqual(w.drawn.length, n); assert.strictEqual(w.app.onMark(), "");
  await w.back();
  assert.strictEqual(w.hash(), "#/genres");
});

it("재생 확대 위에 시트를 연 채 브라우저의 뒤로: 둘 다 닫고 화면에 머문다. 시트만 열었으면 앞 화면으로 가며 닫힌다", async () => {
  const w = await open("#/genres");
  await w.link("#/story");
  w.app.zoomEnter(); w.app.sheet();
  await w.swipe();
  assert.strictEqual(w.hash(), "#/story"); assert.ok(!w.app.zoomOn() && !w.app.dspS.sheet);
  w.app.sheet();
  await w.swipe();
  assert.strictEqual(w.hash(), "#/genres"); assert.ok(!w.app.dspS.sheet);
});

it("다른 길로 닫으면 표시 칸이 빠진다: 바깥 누르기 · 메뉴 단추 · Esc · X · 확대 단추", async () => {
  const w = await open("#/genres");
  await w.link("#/story");
  const n = w.drawn.length;
  const x = new Element("button", { "data-zoom": "off" }), b = new Element("button", { "data-zoom": "" });
  const ways = [[w.menu, w.scrim], [w.menu, w.menu], [() => w.key("f", "KeyF"), () => w.key("Escape", "Escape")], [() => w.press(b), () => w.press(x)], [() => w.press(b), () => w.press(b)]];
  for (const [on, off] of ways) {
    await on(); assert.ok(w.app.onMark());
    await off(); assert.strictEqual(w.app.onMark(), ""); assert.ok(!w.drawer() && !w.app.zoomOn());
  }
  assert.strictEqual(w.drawn.length, n, "다시 그리지 않아야 합니다");
  await w.swipe();
  assert.strictEqual(w.hash(), "#/genres");
});

it("서랍에서 고른 화면은 표시 칸을 물려 쓴다. 같은 화면의 탭이면 밑의 칸을 바꾼다", async () => {
  const w = await open("#/genres");
  await w.link("#/applemusic?albums=1");
  w.view.scrollTop = 300;
  await w.menu();
  await w.link("#/story");
  assert.ok(!w.drawer());
  await w.back();
  assert.strictEqual(w.hash(), "#/applemusic?albums=1"); assert.strictEqual(w.view.scrollTop, 300);
  await w.menu();
  await w.link("#/applemusic");
  assert.strictEqual(w.hash(), "#/applemusic"); assert.ok(!w.drawer()); assert.strictEqual(w.app.onMark(), "");
  await w.back();
  assert.strictEqual(w.hash(), "#/genres");
});

it("재생 확대 안의 링크로 옮겨도 뒤로 한 번이면 재생 화면이다", async () => {
  const w = await open("#/genres");
  await w.link("#/story");
  w.view.scrollTop = 80;
  w.app.zoomEnter();
  await w.link("#/who?name=A");
  assert.ok(!w.app.zoomOn());
  await w.back();
  assert.strictEqual(w.hash(), "#/story"); assert.strictEqual(w.view.scrollTop, 80);
  await w.back();
  assert.strictEqual(w.hash(), "#/genres");
});

it("서랍을 연 채 F: 표시 칸은 하나만 쓴다", async () => {
  const w = await open("#/genres");
  await w.link("#/story");
  await w.menu();
  await w.key("f", "KeyF");
  assert.ok(w.app.zoomOn() && !w.drawer()); assert.strictEqual(w.app.onMark(), "zoom");
  await w.swipe(); assert.ok(!w.app.zoomOn()); assert.strictEqual(w.hash(), "#/story");
  await w.swipe(); assert.strictEqual(w.hash(), "#/genres");
});

it("앞으로 눌러 빈 표시 칸에 닿으면 머물지 않는다", async () => {
  const w = await open("#/genres");
  await w.link("#/albums");
  await w.menu(); await w.swipe();
  await w.forward();
  assert.strictEqual(w.app.onMark(), ""); assert.ok(!w.drawer());
  await w.swipe();
  assert.strictEqual(w.hash(), "#/genres");
  await w.link("#/story");
  w.app.zoomEnter(); await w.swipe();
  await w.forward();
  assert.strictEqual(w.app.onMark(), ""); assert.ok(!w.app.zoomOn());
  await w.swipe();
  assert.strictEqual(w.hash(), "#/genres");
});

it("서랍을 연 채 새로 고치면 남은 표시 칸을 뺀다", async () => {
  const w = await open("#/genres");
  await w.link("#/albums");
  await w.menu();
  const w2 = await open(null, { keep: w.tab });
  assert.strictEqual(w2.app.onMark(), ""); assert.strictEqual(w2.hash(), "#/albums");
  await w2.back();
  assert.strictEqual(w2.hash(), "#/genres");
});

it("넓은 화면의 서랍 단추는 고정만 바꾼다: 기록 칸을 넣지 않는다", async () => {
  const w = await open("#/home", { wide: true });
  await w.menu(); await w.menu();
  assert.strictEqual(w.history.length, 1); assert.strictEqual(w.app.onMark(), "");
});

it("탭을 바꾼 뒤에도 스크롤 자리를 되살린다", async () => {
  const w = await open("#/artists");
  w.view.scrollTop = 900;
  await w.link("#/person/7");
  await w.link("#/person/7?tab=works");
  assert.strictEqual(w.view.scrollTop, 0);
  w.view.scrollTop = 410;
  await w.link("#/album/3");
  await w.back();
  assert.strictEqual(w.hash(), "#/person/7?tab=works"); assert.strictEqual(w.view.scrollTop, 410);
  await w.back();
  assert.strictEqual(w.hash(), "#/artists"); assert.strictEqual(w.view.scrollTop, 900);
});

it("popstate 가 끝내 오지 않아도 화면이 갇히지 않는다", async () => {
  const w = await open("#/genres");
  await w.menu();
  w.lost = true;
  await w.scrim();
  await w.link("#/albums");
  await new Promise(r => setTimeout(r, 1050)); await settle();
  assert.strictEqual(w.hash(), "#/albums");
});

process.exitCode = 1;      // 끝까지 가지 못하고 멈추면 실패로 둔다
process.on("unhandledRejection", e => { console.log(`FAIL 처리되지 않은 거절: ${e && e.stack || e}`); process.exit(1); });
(async () => {
  let bad = 0;
  for (const [name, fn] of cases) {
    try { await fn(); console.log(`ok   ${name}`); }
    catch (e) { bad++; console.log(`FAIL ${name}\n     ${e && e.stack || e}`); }
  }
  console.log(bad ? `${bad}개 실패` : `모두 통과(${cases.length}개)`);
  process.exit(bad ? 1 : 0);
})();
