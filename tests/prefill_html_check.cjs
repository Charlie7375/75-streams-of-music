// 설정 › 서비스의 «내 음반 미리 받기» 칸(web/app.js prefillBoxHTML, 0.5.20). tests/test_prefill.py 가 node 로 부른다.
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const src = fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8");
const a = src.indexOf("function prefillBoxHTML"), b = src.indexOf("let prefillTimer");
assert(a > 0 && b > a);
const box = vm.runInContext(`"use strict";\n${src.split("\n").find(l => l.startsWith("const esc = "))}\n${src.slice(a, b)}\n;prefillBoxHTML`, vm.createContext({}));
const S = o => Object.assign({ on: true, services: ["musicbrainz"], ready: true, running: false, phase: "", current: "", rest: "", last_error: "",
  albums: { total: 1500, done: 120, pending: 1380 }, songs: { total: 15000, done: 300, pending: 14700 },
  translate: { on: true, waiting: 35, done: 12, guess: { people: 900, albums: 1380, texts: 400 } } }, o);
const has = (h, ...xs) => xs.forEach(x => assert(h.includes(x), `${x}\n${h}`));
assert.strictEqual(box(null), "");
has(box(S()), "1,500장", "받음 120", "남음 1,380", "15,000곡", "옮길 글 35편", "옮긴 글 12편", "약 400편(어림)", 'data-run="1"');
has(box(S({ running: true, phase: "song", current: "A <b> — C" })), "곡을 받는 중 · A &lt;b&gt; — C");
has(box(S({ running: true, phase: "album", rest: "곡이 막 시작했음" })), "쉬는 중 — 곡이 막 시작했음");
has(box(S({ last_error: "MusicBrainz: 답 없음" })), "MusicBrainz: 답 없음");
has(box(S({ translate: { on: false, waiting: 3, done: 0, guess: { texts: null } } })), "옮기지 않은 외국어 글 3편", "AI 연결을 고르지 않아");
assert(!box(S({ translate: { on: true, waiting: 0, done: 0, guess: { texts: null } } })).includes("어림"));
const off = box({ on: false, services: [], ready: false, running: false });
has(off, "꺼 두었습니다"); assert(!off.includes("data-run") && !off.includes("undefined"));
has(box({ on: true, services: [], ready: false }), "켜 둔 서비스가 없어");
has(box({ on: true, services: ["lyrics"], ready: false }), "아직 세지 못했습니다");
