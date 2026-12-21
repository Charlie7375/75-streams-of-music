// 약력 자리의 «내 노트 · 책에서»(web/app.js 0.5.12 notesHTML) 시험. app.js 의 «사람 노트 시작»~«사람 노트 끝» 사이를 떼어 그린다.
// 화면·서버·네트워크를 쓰지 않는다. tests/test_notes.py 가 node 로 부른다. 혼자 돌려도 된다:
//   node tests/notes_html_check.cjs
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

const src = fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8");
const a = src.indexOf("// ── 사람 노트 시작"), b = src.indexOf("// ── 사람 노트 끝");
assert(a > 0 && b > a, "app.js 에 «사람 노트 시작»·«사람 노트 끝» 표시가 없습니다");
const escLine = src.split("\n").find(l => l.startsWith("const esc = "));
assert(escLine, "app.js 에 esc 가 없습니다");
const notesHTML = vm.runInContext(`"use strict";\n${escLine}\n${src.slice(a, b)}\n;notesHTML`, vm.createContext({}));

const item = (o = {}) => Object.assign({ kind: "song", title: "Slow Ferry", sub: "", book: "", text: "천천히 간다.", page: "쪽 40", rec: false, albums: [],
  album_id: null }, o);
const book = (o = {}) => Object.assign({ book: "유리 재즈", author: "홍가람", desc: [], items: [], recs: 0 }, o);
const note = (o = {}) => Object.assign({ type: "artist", name: "Mira Solvang", name_ko: "미라 솔방", role: "", era: "", wiki: false, url: "obsidian://open?a=1&b=2",
  memo: "", glance: [], now: [], books: [], folds: [] }, o);
const cases = [];
const it = (name, fn) => cases.push([name, fn]);
const order = (h, ...xs) => xs.reduce((at, x) => { const i = h.indexOf(x, at); assert(i >= 0, `«${x}» 가 차례대로 없습니다:\n${h}`); return i + x.length; }, 0);

it("없으면 빈 글", () => {
  for (const x of [[], null, undefined]) assert.strictEqual(notesHTML(x), "");
});

it("차례: 제목 → 내 메모 → 지금 듣는 곡 → 책(설명 → 항목 → 추천 수) → 옵시디언 링크", () => {
  const h = notesHTML([note({ memo: "직접 들었다.\n둘째 줄.\n\n새 문단.", now: [item({ mark: "song", book: "유리 재즈", album_id: 7, title: "Tin Moon" }),
    item({ mark: "album", kind: "album", title: "Glass Harbour", text: "" })],
    books: [book({ desc: [{ text: "**유리 소리**의 피아니스트다.", page: "쪽 11" }], items: [item()], recs: 3 })] })]);
  order(h, "내 노트 · 책에서", "미라 솔방", "내 메모", "<p>직접 들었다.<br>둘째 줄.</p><p>새 문단.</p>", "지금 듣는 곡", '<a href="#/album/7">«Tin Moon»</a>', "『유리 재즈』",
    "지금 듣는 음반", "《Glass Harbour》", "『유리 재즈』", "홍가람", "<b>유리 소리</b>의 피아니스트다.", "쪽 11", "«Slow Ferry»", "쪽 40", "천천히 간다.",
    "이 밖에 책의 추천 녹음에 오른 곡이 3곡", 'href="obsidian://open?a=1&amp;b=2"', "옵시디언에서 열기");
  assert(!h.includes("더 보기"), h);
  assert(!notesHTML([note()]).includes("내 메모"), "메모가 없으면 이름표도 없다");
  assert(!notesHTML([note({ url: null })]).includes("옵시디언"), "링크가 없으면 줄도 없다");
});

it("여섯이 넘는 항목은 «더 보기» 뒤로(책이 여럿이면 합쳐서 여섯)", () => {
  const seven = Array.from({ length: 7 }, (_, i) => item({ title: `곡 ${i}` }));
  const h = notesHTML([note({ books: [book({ items: seven }), book({ book: "다른 책", items: [item({ title: "뒤의 곡" })] })] })]);
  order(h, "곡 5", "<details class=\"wo-more\"><summary>더 보기 (1개)</summary>", "곡 6", "</details>", "『다른 책』", "더 보기 (1개)", "뒤의 곡");
});

it("작곡가: 한눈에가 먼저, 나머지는 접힌 묶음. 노트가 둘이면 어느 노트인지 적는다", () => {
  const c = note({ type: "composer", era: "후기 낭만", glance: [{ text: "호숫가에서 태어났다.", page: "쪽 5" }],
    folds: [{ title: "생애", groups: [{ title: "『호수의 작곡가들』", items: [item({ kind: "text", title: "", text: "오르간을 배웠다.", page: "쪽 6" })] }] }] });
  const h = notesHTML([c, note()], true);
  order(h, "작곡가 노트", "미라 솔방 · 후기 낭만", "호숫가에서 태어났다.", "쪽 5", "<details class=\"book-group\">", "생애", "1개", "『호수의 작곡가들』",
    "오르간을 배웠다.", "쪽 6", "</details>", "아티스트 노트");
  assert(!h.includes("내 노트 · 책에서"), "사람 화면은 제목이 바깥에 있다");
});

it("이끄는 사람의 노트로 보이는 밴드: 까닭을 한 번만, 위키백과를 찾아본 것처럼 말하지 않는다", () => {
  const h = notesHTML([note({ type: "composer", of: "Solvang <4>" }), note({ of: "Solvang <4>" })], true), line = "«Solvang &lt;4&gt;»의 노트는 없어, 밴드를 이끄는 Mira Solvang의 노트를 보여 줍니다.";
  order(h, line, "작곡가 노트", "아티스트 노트");
  assert.strictEqual(h.split(line).length, 2);
  assert(!h.includes("위키백과"), h);
  assert(!notesHTML([note({ of: "" })]).includes("이끄는"), "본인이면 줄이 없다");
});

it("책의 추천 녹음: 보관함에 있는 음반은 링크", () => {
  const h = notesHTML([note({ now: [item({ mark: "song", rec: true, text: "", albums: [{ title: "Glass Harbour", year: "1983", album_id: 3 },
    { title: "Other Water", year: "", album_id: null }] })] })]);
  order(h, "책의 추천 녹음", '<a href="#/album/3">《Glass Harbour》</a> 1983', "《Other Water》");
});

it("늘어놓은 곡들: 곡마다 쪽, 보관함에 있는 곡은 링크", () => {
  const h = notesHTML([note({ books: [book({ items: [item({ kind: "text", title: "", page: "", text: "작사로 이름이 오른 곡",
    songs: [{ title: "Slow <Ferry>", page: "쪽 40", album_id: null }, { title: "Tin Moon", page: "쪽 41", album_id: 5 }] })] })] })]);
  order(h, "작사로 이름이 오른 곡: «Slow &lt;Ferry&gt;»", "쪽 40", " · ", '<a href="#/album/5">«Tin Moon»</a>', "쪽 41");
});

it("글은 모두 이스케이프", () => {
  const x = "<img src=x onerror=1>\"'";
  const h = notesHTML([note({ name_ko: x, role: x, era: x, url: `javascript:${x}`, memo: x, glance: [{ text: `**${x}**`, page: x }],
    now: [item({ mark: "song", title: x, sub: x, book: x, text: x, page: x, rec: true, albums: [{ title: x, year: x, album_id: x }], album_id: x })],
    books: [book({ book: x, author: x, desc: [{ text: x, page: x }], items: [item({ title: x, text: x })] })],
    folds: [{ title: x, groups: [{ title: x, items: [item({ title: x })] }] }] }), note({ type: x })]);
  assert(!h.includes("<img"), h);
  assert(!/href="[^"]*"[^ >]/.test(h), h);
});

// 약력 탭 전체(moreHTML): 곡 이야기의 약력 묶음을 통째로 떼어 그린다
const from = src.indexOf("const WIKI_LANG = "), to = src.indexOf("async function pickStoryTab");
assert(from > 0 && to > from, "app.js 에서 약력 탭 자리를 찾지 못했습니다");
const tab = (kind, d, story = {}) => vm.runInContext(`"use strict";\n${escLine}\nconst modelName = m => m;
const story = Object.assign({ more: {}, wait: {}, early: {}, data: { song: { artist: "A", title: "t" } } }, extra);\n${src.slice(from, to)}\n;moreHTML(kind)`,
  vm.createContext({ kind, extra: Object.assign(d ? { more: { [kind]: d } } : {}, story) }));
const mine = { found: true, name: "Mira Solvang", notes: [note({ books: [book({ items: [item()] })] })] };
const wiki = { text: "위키 글이다.", lang: "ko", title: "솔방", url: "https://ko.wikipedia.org/wiki/x", facts: [["태어남", "$1 $& 1950"]] };

it("약력 탭: 책만 보일 때는 위키백과 자리가 없다. 노트가 없으면 노트 자리가 없다", () => {
  const h = tab("artist", mine);
  order(h, "Mira Solvang", "내 노트 · 책에서", "«Slow Ferry»");
  assert(!h.includes("위키백과"), h);
  const old = tab("artist", Object.assign({ found: true, name: "B" }, wiki));
  assert(old.includes("위키 글이다.") && !old.includes("내 노트") && !old.includes("{{SIDE}}"), old);
});

it("약력 탭: 위키백과도 함께면 노트가 먼저, 못 냈으면 까닭 한 줄", () => {
  const h = tab("composer", Object.assign({}, mine, wiki));
  order(h, "내 노트 · 책에서", "«Slow Ferry»", "<h3 class=\"wiki-h\">위키백과</h3>", "위키 글이다.", "$1 $&amp; 1950");
  order(tab("artist", Object.assign({ wiki_why: "연결 <실패>" }, mine)), "내 노트 · 책에서", "위키백과: 연결 &lt;실패&gt;");
});

it("약력 탭: 곡이 막 시작했을 때 노트부터, 함께 적힌 사람의 노트, 밴드를 이끄는 사람의 노트", () => {
  order(tab("artist", null, { wait: { artist: true }, early: { artist: mine } }), "내 노트 · 책에서", "«Slow Ferry»");
  assert(tab("artist", null, { wait: { artist: true } }).includes("곡이 자리 잡으면"));
  order(tab("artist", Object.assign({}, mine, { others: [{ i: 1, name: "C", info: Object.assign({}, mine, { name: "Otto Fennig" }) }, { i: 2, name: "D", wait: true }] })),
    "함께한 음악가", "Otto Fennig", "내 노트 · 책에서", "곡이 자리 잡으면");
  order(tab("artist", Object.assign({}, mine, { name: "Solvang Machine", of: "Solvang Machine" })), "«Solvang Machine»의 글은 위키백과에 없어, 밴드를 이끄는 Mira Solvang의 글");
});

let failed = 0;
for (const [name, fn] of cases) {
  try { fn(); console.log(`ok   ${name}`); } catch (e) { failed++; console.log(`FAIL ${name}\n     ${e.message}`); }
}
if (failed) { console.log(`${failed}개 실패`); process.exit(1); }
console.log("모두 통과");
