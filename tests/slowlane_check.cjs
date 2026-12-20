// 느린 줄(web/app.js 0.5.7) 시험. app.js 의 «느린 줄 시작»~«느린 줄 끝» 사이를 떼어 가짜 fetch 로 돌린다.
// 화면·서버·네트워크를 쓰지 않는다. tests/test_slowlane.py 가 node 로 부른다. 혼자 돌려도 된다:
//   node tests/slowlane_check.cjs
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

const src = fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8");
const a = src.indexOf("// ── 느린 줄 시작"), b = src.indexOf("// ── 느린 줄 끝");
assert(a > 0 && b > a, "app.js 에 «느린 줄 시작»·«느린 줄 끝» 표시가 없습니다");
const block = src.slice(a, b);

const flush = () => new Promise(r => setImmediate(r));      // 걸려 있는 약속(마이크로태스크)을 다 돌린다

// 새 판을 하나 띄운다: 가짜 fetch 는 요청을 적어 두고, 시험이 reply·fail 로 답할 때까지 붙잡는다.
function load() {
  const sent = [], live = new Map();
  let peak = 0;
  const peakOf = {};
  const fetch = (p, opt) => new Promise((resolve, reject) => {
    sent.push({ path: p, method: (opt && opt.method) || "GET" });
    live.set(p, { resolve, reject });
    peak = Math.max(peak, live.size);
  });
  const ctx = vm.createContext({ fetch });
  const lib = vm.runInContext(`"use strict";\n${block}\n;({ api, laneOf, makeLane })`, ctx);
  const res = (status, data) => ({ ok: status >= 200 && status < 300, status, json: async () => data });
  return {
    ...lib, sent, live,
    peak: () => peak,
    paths: () => sent.map(x => x.path),
    reply(p, status = 200, data = { ok: true, p }) { const w = live.get(p); assert(w, `답할 요청이 없습니다: ${p}`); live.delete(p); w.resolve(res(status, data)); },
    fail(p) { const w = live.get(p); assert(w, `끊을 요청이 없습니다: ${p}`); live.delete(p); w.reject(new TypeError("Load failed")); },
    // 지금 나가 있는 요청 가운데 이 묶음의 수
    liveOf(re) { return [...live.keys()].filter(k => re.test(k)).length; },
  };
}

const cases = [];
const it = (name, fn) => cases.push([name, fn]);

it("어느 요청이 느린 줄을 지나나(laneOf)", async () => {
  const L = load();
  const slow = { "/api/story?auto=1": "story", "/api/story?refresh=1": "story", "/api/story": "story",
    "/api/story/fill?key=k&auto=1": "story", "/api/story/discogs?key=k": "story", "/api/story/write": "story",
    "/api/story/artist?key=k": "wiki", "/api/story/artist?key=k&who=1&auto=1": "wiki",
    "/api/story/composer?key=k": "wiki", "/api/story/album?key=k&auto=1": "wiki" };
  for (const [p, g] of Object.entries(slow)) assert.strictEqual(L.laneOf(p), g, p);
  const fast = ["/api/play", "/api/control/next", "/api/control/toggle", "/api/now", "/api/queue", "/api/queue/remove", "/api/jump",
    "/api/seek", "/api/volume", "/api/volume/mute", "/api/settings", "/api/dsp", "/api/applemusic/play", "/api/applemusic/search?q=ab",
    "/api/album/12", "/api/albums?sort=added", "/api/home", "/api/art/album/12?size=400", "/api/person/3",
    "/api/people/links?t=A", "/api/spectrum/5?layout=2", "/api/storyx", "/api/history"];
  for (const p of fast) assert.strictEqual(L.laneOf(p), null, p);
});

it("(a) 느린 요청 5개를 한꺼번에 걸면 동시에 2개까지만 나간다", async () => {
  const L = load();
  const keys = [1, 2, 3, 4, 5].map(i => `/api/story/fill?key=k${i}&auto=1`);
  const got = keys.map(p => L.api(p));
  await flush();
  assert.deepStrictEqual(L.paths(), keys.slice(0, 2), "처음에는 2개만 나가야 합니다");
  for (let i = 0; i < keys.length; i++) {
    L.reply(keys[i]);
    await flush();
    assert.ok(L.live.size <= 2, `동시에 ${L.live.size}개가 나가 있습니다`);
    assert.strictEqual(L.sent.length, Math.min(keys.length, i + 3), "하나가 끝나면 다음 하나가 나가야 합니다");
  }
  const out = await Promise.all(got);
  assert.deepStrictEqual(out.map(x => x.p), keys, "답이 제 요청에 돌아가야 합니다");
  assert.deepStrictEqual(L.paths(), keys, "건 차례대로 나가야 합니다");
  assert.strictEqual(L.peak(), 2);
});

it("(a) 위키백과 글(wiki 묶음)은 1개만, 곡 이야기 첫 답은 남은 자리로", async () => {
  const L = load();
  const wiki = ["/api/story/artist?key=k", "/api/story/composer?key=k", "/api/story/album?key=k"];
  const all = [...wiki.map(p => L.api(p)), L.api("/api/story?auto=1")];
  await flush();
  assert.deepStrictEqual(L.paths(), [wiki[0], "/api/story?auto=1"], "위키 1개 + 곡 이야기 1개가 나가야 합니다");
  L.reply("/api/story?auto=1");
  await flush();
  assert.strictEqual(L.liveOf(/\/api\/story\/(artist|composer|album)/), 1, "위키 글은 한 번에 1개");
  assert.strictEqual(L.sent.length, 2, "위키 글이 끝나기 전에는 다음 위키 글이 나가지 않습니다");
  L.reply(wiki[0]); await flush();
  assert.deepStrictEqual(L.paths().slice(2), [wiki[1]]);
  L.reply(wiki[1]); await flush();
  L.reply(wiki[2]); await flush();
  await Promise.all(all);
  assert.strictEqual(L.peak(), 2);
});

it("(b) 느린 줄이 가득해도 재생·조작·지금 재생은 곧바로 나간다", async () => {
  const L = load();
  const slow = [1, 2, 3, 4].map(i => `/api/story/discogs?key=k${i}`);
  slow.forEach(p => L.api(p).catch(() => {}));
  await flush();
  assert.strictEqual(L.sent.length, 2);
  const play = L.api("/api/play", { ids: [1, 2], index: 0 });
  const next = L.api("/api/control/next", {});
  const now = L.api("/api/now");
  const q = L.api("/api/queue");
  // 기다리지 않고(flush 없이) 이미 나가 있어야 한다
  assert.deepStrictEqual(L.paths().slice(2), ["/api/play", "/api/control/next", "/api/now", "/api/queue"]);
  assert.deepStrictEqual(L.sent.slice(2, 4).map(x => x.method), ["POST", "POST"]);
  L.reply("/api/play", 200, { state: "playing" });
  L.reply("/api/control/next"); L.reply("/api/now"); L.reply("/api/queue");
  assert.deepStrictEqual(await play, { state: "playing" }, "느린 요청이 끝나기 전에 재생 답이 와야 합니다");
  await Promise.all([next, now, q]);
  assert.strictEqual(L.liveOf(/discogs/), 2, "느린 요청 둘은 아직 붙잡혀 있다");
  assert.strictEqual(L.sent.filter(x => /discogs/.test(x.path)).length, 2, "나머지 느린 요청은 아직 나가지 않았다");
});

it("(c) 느린 요청이 실패해도(연결 끊김·HTTP 오류) 자리가 풀린다", async () => {
  const L = load();
  const keys = [1, 2, 3, 4].map(i => `/api/story/fill?key=k${i}`);
  const got = keys.map(p => L.api(p).then(v => ["ok", v], e => ["err", e]));
  await flush();
  L.fail(keys[0]);                                  // 연결이 끊김(fetch 가 던진다)
  await flush();
  assert.deepStrictEqual(L.paths(), keys.slice(0, 3));
  L.reply(keys[1], 500, { detail: "서버 오류" });    // HTTP 500(api 가 던진다)
  await flush();
  assert.deepStrictEqual(L.paths(), keys);
  L.reply(keys[2]); L.reply(keys[3]);
  const out = await Promise.all(got);
  assert.strictEqual(out[0][0], "err"); assert.match(out[0][1].message, /Load failed/);
  assert.strictEqual(out[1][0], "err"); assert.strictEqual(out[1][1].message, "서버 오류"); assert.strictEqual(out[1][1].status, 500);
  assert.deepStrictEqual(out.slice(2).map(x => x[0]), ["ok", "ok"]);
  assert.strictEqual(L.live.size, 0);
});

it("(c) 일 자체가 곧바로 던져도 자리가 풀린다(makeLane)", async () => {
  const L = load();
  const lane = L.makeLane(2);
  const r1 = lane(() => { throw new Error("곧바로 실패"); }).then(() => "ok", e => e.message);
  const r2 = lane(async () => { throw new Error("나중에 실패"); }).then(() => "ok", e => e.message);
  const r3 = lane(async () => 3);
  assert.deepStrictEqual(await Promise.all([r1, r2, r3]), ["곧바로 실패", "나중에 실패", 3]);
  let running = 0, peak = 0;
  const job = () => { running++; peak = Math.max(peak, running); return new Promise(r => setTimeout(() => { running--; r(); }, 5)); };
  await Promise.all([1, 2, 3, 4, 5, 6].map(() => lane(job)));
  assert.strictEqual(peak, 2, "실패 뒤에도 2개까지만");
});

it("차례가 왔을 때 필요 없어진 요청(still 거짓)은 보내지 않는다", async () => {
  const L = load();
  let key = "k1";
  const keys = [1, 2, 3].map(i => `/api/story/fill?key=k1&n=${i}`);
  L.api(keys[0]); L.api(keys[1]);
  const third = L.api(keys[2], undefined, { still: () => key === "k1" }).then(() => "sent", e => (e.dropped ? "dropped" : e.message));
  const later = L.api("/api/story/fill?key=k2", undefined, { still: () => key === "k2" }).then(() => "sent", e => (e.dropped ? "dropped" : e.message));
  await flush();
  key = "k2";                                       // 기다리는 사이 곡이 바뀌었다
  L.reply(keys[0]); await flush();
  assert.strictEqual(await third, "dropped");
  assert.deepStrictEqual(L.paths(), [...keys.slice(0, 2), "/api/story/fill?key=k2"], "버린 요청은 나가지 않고 다음 것이 나간다");
  L.reply(keys[1]); L.reply("/api/story/fill?key=k2");
  assert.strictEqual(await later, "sent");
});

// 시험 안에서 놓친 거절은 그 시험의 실패로 센다(프로세스가 죽지 않게)
let stray = 0;
process.on("unhandledRejection", e => { stray++; console.log(`FAIL 처리되지 않은 거절: ${e && e.message || e}`); });

// 끝까지 가지 못하고 멈추면(기다리는 약속이 영영 안 풀림) node 는 조용히 끝난다: 처음부터 실패로 두고, 시험마다 2초 제한을 둔다
process.exitCode = 1;
const limited = fn => new Promise((resolve, reject) => {
  const t = setTimeout(() => reject(new Error("2초 안에 끝나지 않았습니다(요청이 줄에 갇힘)")), 2000);
  Promise.resolve().then(fn).then(v => { clearTimeout(t); resolve(v); }, e => { clearTimeout(t); reject(e); });
});

(async () => {
  let bad = 0;
  for (const [name, fn] of cases) {
    try { await limited(fn); console.log(`ok   ${name}`); }
    catch (e) { bad++; console.log(`FAIL ${name}\n     ${e && e.stack || e}`); }
  }
  await flush();
  bad += stray;
  console.log(bad ? `${bad}개 실패` : `모두 통과(${cases.length}개)`);
  process.exitCode = bad ? 1 : 0;
})();
