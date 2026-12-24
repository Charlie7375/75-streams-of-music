// 앨범 정보 맨 위의 «ECM 공식 정보»(web/app.js 0.5.17 ecmHTML·moreHTML) 시험. 화면·서버·네트워크를 쓰지 않는다. tests/test_ecm.py 가 node 로 부른다.
//   node tests/ecm_html_check.cjs
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const src = fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8");
const a = src.indexOf("// ── ECM 시작"), b = src.indexOf("// ── ECM 끝");
assert(a > 0 && b > a, "app.js 에 «ECM 시작»·«ECM 끝» 표시가 없습니다");
const escLine = src.split("\n").find(l => l.startsWith("const esc = "));
const ecmHTML = vm.runInContext(`"use strict";\n${escLine}\nconst modelName = m => m;\n${src.slice(a, b)}\n;ecmHTML`, vm.createContext({}));

const E = (o = {}) => Object.assign({ title: "River Lamp", artist: "Nora <b>Fjeld", catno: "ECM 9001", released: "2018-03-05", original_release: "2018-03-05",
  recorded: "May 2017, Oslo", url: "https://ecmrecords.com/product/p1/", text: "English words.", text_ko: "비를 다룬 음반이다.", model: "m1", via: "구독",
  people: [{ name: "Nora Fjeld", role: "Voice" }, { name: "Pavel", role: "" }],
  tracks: [{ disc: 1, no: 1, title: "First", by: "Nora", length: "04:12" }, { disc: 1, no: 2, title: "Second", by: "", length: "" }] }, o);
const cases = [], it = (n, f) => cases.push([n, f]);

it("없으면 빈 글", () => { assert.strictEqual(ecmHTML(null), ""); assert.strictEqual(ecmHTML(undefined), ""); });
it("한국어 글·사실·연주자·접어 둔 곡 목록·링크, 글자는 esc 를 지난다", () => {
  const h = ecmHTML(E());
  for (const s of ["ECM 공식 정보", "비를 다룬 음반이다.", "ECM 9001", "2018-03-05", "May 2017, Oslo", "Nora &lt;b&gt;Fjeld — River Lamp", "Voice",
    "곡과 작곡가", "2곡", "<details", 'href="https://ecmrecords.com/product/p1/"', "ecmrecords.com에서 보기", "m1 번역"]) assert(h.includes(s), `${s}\n${h}`);
  for (const s of ["English words.", "<b>", "disc-head", "최초 발매", "<details class=\"book-group\" open"]) assert(!h.includes(s), s);
});
it("옮기지 않았으면 영어 글과 까닭", () => {
  const h = ecmHTML(E({ text_ko: undefined, why_en: "아직 옮기지 않음" }));
  assert(h.includes("English words.") && h.includes("아직 옮기지 않음") && !h.includes("번역"));
});
it("두 장: 디스크 머리, 작품 제목은 한 번만", () => {
  const h = ecmHTML(E({ original_release: "1975-01-01", tracks: [{ disc: 1, no: 1, title: "I", by: "M", length: "", work: "Suite" }, { disc: 1, no: 2, title: "II", by: "M", length: "", work: "Suite" },
    { disc: 2, no: 1, title: "I", by: "M", length: "", work: "Suite" }] }));
  assert(h.includes("CD 1") && h.includes("CD 2") && h.includes("최초 발매") && h.includes("1975-01-01"));
  assert.strictEqual((h.match(/ecm-work/g) || []).length, 2);
});
it("글·연주자·곡이 없어도 깨지지 않는다", () => {
  const h = ecmHTML({ title: "x", artist: "", catno: "ECM 1", url: "https://ecmrecords.com/product/x/" });
  assert(h.includes("ECM 1") && !h.includes("undefined") && !h.includes("연주자") && !h.includes("<details"));
});
it("앨범 정보의 두 갈래 모두 맨 위, 보관함·Apple Music 앨범 화면에도", () => {
  const body = src.slice(src.indexOf("function moreHTML"), src.indexOf("async function pickStoryTab"));
  assert(/<h2 class="wiki-title">[^\n]*\n\s*\$\{official\}/.test(body), "위키백과 글이 없을 때 제목 바로 아래");
  assert(body.includes('official ? `${official}<h3 class="wiki-h">위키백과</h3>`'), "위키백과 글이 있을 때 그 앞");
  assert(src.includes("${ecmHTML(d.ecm)}"), "Apple Music 보관함의 앨범 화면");
  assert(src.includes("${ecmHTML(a.ecm)}"), "내 음반의 앨범 화면");
});
// 설정 › 서비스의 «ECM 음반 정보» 상자: 단추와 한 줄 설명이 지금 걸음을 말한다
const boxAt = src.indexOf("function ecmStep("), boxEnd = src.indexOf("let ecmTimer");
assert(boxAt > 0 && boxEnd > boxAt, "app.js 에 ecmStep·ecmBoxHTML 이 없습니다");
const ecmBoxHTML = vm.runInContext(`"use strict";\n${escLine}\n${src.slice(boxAt, boxEnd)}\n;ecmBoxHTML`, vm.createContext({}));
const S = (o = {}) => Object.assign({ on: true, running: true, phase: "", current: "", last_error: "", total: 1300, found: 200, missing: 20, pending: 1080, translated: 7 }, o);
const button = h => /<button[^>]*>([^<]*)<\/button>/.exec(h);
it("걸음마다 단추 글이 다르고, 도는 동안은 눌리지 않는다", () => {
  for (const [phase, want] of [["index", "목록 받는 중…"], ["fetch", "받는 중…"], ["translate", "옮기는 중…"], ["search", "남은 음반 검색 중…"], ["", "받는 중…"], ["모르는 걸음", "받는 중…"]]) {
    const h = ecmBoxHTML(S({ phase })), b = button(h);
    assert.strictEqual(b[1], want, phase); assert(/ disabled /.test(b[0]) && h.includes('data-run="1"'), phase);
  }
});
it("검색 걸음은 남은 수와 오래 걸린다는 말, 지금 음반은 esc 를 지난다", () => {
  const h = ecmBoxHTML(S({ phase: "search", current: "River <b>Lamp" }));
  for (const s of ["검색으로 찾는 중 · 1,080장 남음", "오래 걸립니다", "River &lt;b&gt;Lamp"]) assert(h.includes(s), `${s}\n${h}`);
  assert(!h.includes("undefined") && !ecmBoxHTML(S({ phase: "translate" })).includes("장 남음"));
});
it("쉬는 중이면 «지금 받기», 꺼 두었으면 눌리지 않는다", () => {
  const h = ecmBoxHTML(S({ running: false })), b = button(h);
  assert(b[1] === "지금 받기" && !/ disabled /.test(b[0]) && !h.includes("data-run"));
  assert(/ disabled /.test(button(ecmBoxHTML(S({ running: false, on: false })))[0]));
});
let bad = 0;
for (const [n, f] of cases) { try { f(); console.log("  통과", n); } catch (e) { bad++; console.log("  실패", n, e.message); } }
console.log(bad ? `${bad}개 실패` : "모두 통과"); process.exit(bad ? 1 : 0);
