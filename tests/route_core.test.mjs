// site_src/sgv_route/core.js on a tiny made-up town. Run by tests/test_route_page.py, or: node --test tests/route_core.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const C = createRequire(import.meta.url)('../site_src/sgv_route/core.js');

// corners 0-1-2 on a big road (risky corner at 1), and a way round 0-3-4-2 that is a little slower. Every corner is its own junction.
const lon = [0, 100, 200, 0, 200], lat = [0, 0, 0, 100, 100];
const streets = [[0, 1, 90, 90, 50], [1, 2, 90, 90, 50], [0, 3, 0, 0, 5], [3, 4, 90, 90, 100], [4, 2, 180, 180, 5]];      // a, b, heading out, heading in, seconds
function town(over = {}) {
  const col = (i, T) => T.from(streets.map((s) => s[i]));
  return C.build({ names: ['', 'A St', 'B St'], cities: ['el-monte', 'temple-city'], signal: 14, stop: 6, left: 7, right: 2, uturn: 175, lambdas: [5, 15, 40, 100, 250, 600], cap_share: .2, cap_s: 240,
    node_lon: Int32Array.from(lon), node_lat: Int32Array.from(lat), node_j: Int32Array.from([0, 1, 2, 3, 4]), node_ok: Uint8Array.from([1, 1, 1, 1, 1]), node_end: new Uint8Array(5),
    j_risk: Float32Array.from([0, 2, .1, .1, .1]), j_n: Uint16Array.from([1, 30, 2, 0, 3]), j_name: Uint16Array.from([1, 2, 1, 2, 1, 2, 1, 2, 1, 0]), j_city: new Uint8Array(5), j_signal: new Uint8Array(5), j_stop: new Uint8Array(5),
    s_a: col(0, Uint16Array), s_b: col(1, Uint16Array), s_way: Uint8Array.from([3, 3, 3, 3, 3]), s_sec: col(4, Float32Array), s_risk: new Float32Array(5).fill(.01), s_n: Uint16Array.from([4, 0, 0, 1, 0]), s_city: new Uint8Array(5), s_cls: new Uint8Array(5).fill(5),
    s_hs: Int16Array.from(streets.map((s) => s[2] * 50)), s_he: Int16Array.from(streets.map((s) => s[3] * 50)), s_mid: new Uint16Array(5), mid_x: new Int16Array(0), mid_y: new Int16Array(0), ban: new Uint32Array(0), ...over });
}

test('fastest goes straight, the other goes round the risky corner and stays under the cap', () => {
  const r = C.routes(town(), 0, 2);
  assert.equal(r.fast.sec, 100); assert.equal(r.low.sec, 5 + 2 + 100 + 2 + 5);        // two right turns
  assert.equal(r.fast.crashes, 30 + 2 + 4); assert.equal(r.low.crashes, 0 + 3 + 2 + 1); assert.equal(r.same, false);
});
test('a detour over 20% is never offered', () => {
  const s = Float32Array.from([50, 50, 5, 112, 5]); const r = C.routes(town({ s_sec: s }), 0, 2);
  assert.equal(r.same, true); assert.equal(r.low.sec, 100);
});
test('one-way streets and banned turns are obeyed', () => {
  assert.equal(C.routes(town({ s_way: Uint8Array.from([3, 2, 3, 3, 3]) }), 0, 2).fast.sec, 114);
  assert.equal(C.routes(town({ ban: Uint32Array.from([0, 1, 1]) }), 0, 2).fast.sec, 114);
  assert.equal(C.routes(town({ s_way: Uint8Array.from([3, 2, 3, 3, 2]) }), 0, 2), null);
});
test('no U-turn in the middle of a street, only at a real dead end', () => {
  const g = town(); assert.equal(C.turn(g, 0, 5), -1); g.node_end[1] = 1; assert.equal(C.turn(g, 0, 5), 0);
});
test('a light and a left turn cost time; Temple City is flagged', () => {
  const sig = new Uint8Array(5); sig[1] = 1; assert.equal(C.routes(town({ j_signal: sig, lambdas: [] }), 0, 2).fast.sec, 114);
  const r = C.routes(town({ lambdas: [] }), 2, 0); assert.equal(r.fast.sec, 100); assert.equal(r.fast.temple, false);
  assert.equal(C.routes(town({ s_city: Uint8Array.from([1, 0, 0, 0, 0]) }), 0, 2).fast.temple, true);
});
test('same start and end gives nothing; nearest skips corners you cannot reach', () => {
  assert.equal(C.routes(town(), 1, 1), null);
  assert.equal(C.nearest(town({ node_ok: Uint8Array.from([1, 0, 1, 1, 1]) }), 0, .00101).node !== 1, true);
});
