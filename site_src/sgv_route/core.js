/* The route finder. No page code in here: the worker, the page and the tests all use this one file.
   Same rules as src/safer_route_paths.py + safer_route_test.py, which is what was tested on held-out years:
     cost = seconds + strength x estimated crashes per million trips, for six strengths
     then the lowest-risk route that is at most 20% and at most 4 minutes longer than the fastest. */
(function (root) {
  'use strict';
  var TYPES = { u1: Uint8Array, u2: Uint16Array, i2: Int16Array, u4: Uint32Array, i4: Int32Array, f4: Float32Array };

  function open(buf) {
    var b = new Uint8Array(buf), n = new DataView(buf).getUint32(4, true);
    if (String.fromCharCode(b[0], b[1], b[2], b[3]) !== 'SGVR') throw new Error('not a street file');
    var g = JSON.parse(new TextDecoder().decode(b.subarray(8, 8 + n)));
    g.arrays.forEach(function (a) { g[a[0]] = new TYPES[a[1]](buf, 8 + n + a[2], a[3]); });
    return g;
  }

  // one arc per street per allowed direction; `out` lists the arcs leaving each corner
  function build(g) {
    var S = g.s_a.length, N = g.node_lon.length, m = 0, s, i;
    for (s = 0; s < S; s++) m += (g.s_way[s] & 1) + (g.s_way[s] >> 1);
    var A = { n: m, seg: new Uint32Array(m), u: new Uint32Array(m), v: new Uint32Array(m), hs: new Float32Array(m), he: new Float32Array(m), sec: new Float64Array(m), risk: new Float64Array(m), enter: new Int32Array(m) };
    i = 0;
    [1, 2].forEach(function (w) {
      for (s = 0; s < S; s++) {
        if (!(g.s_way[s] & w)) continue;
        var f = w === 1, u = f ? g.s_a[s] : g.s_b[s], v = f ? g.s_b[s] : g.s_a[s], ju = g.node_j[u], j = g.node_j[v];
        A.seg[i] = s; A.u[i] = u; A.v[i] = v;
        A.hs[i] = f ? g.s_hs[s] / 50 : g.s_he[s] / 50 + 180; A.he[i] = f ? g.s_he[s] / 50 : g.s_hs[s] / 50 + 180;
        j = A.enter[i] = j >= 0 && ju !== j ? j : -1;
        var wait = j < 0 ? 0 : g.j_signal[j] ? g.signal : g.j_stop[j] && g.s_cls[s] <= 3 ? g.stop : 0;
        A.sec[i] = g.s_sec[s] + wait; A.risk[i] = g.s_risk[s] + (j < 0 ? 0 : g.j_risk[j]); i++;
      }
    });
    A.at = new Uint32Array(N + 1); for (i = 0; i < m; i++) A.at[A.u[i] + 1]++;
    for (i = 0; i < N; i++) A.at[i + 1] += A.at[i];
    var fill = A.at.slice(); A.out = new Uint32Array(m); for (i = 0; i < m; i++) A.out[fill[A.u[i]]++] = i;
    A.ban = new Set(); for (i = 0; i < g.ban.length; i += 3) A.ban.add(key(g.ban[i], g.ban[i + 1], g.ban[i + 2]));
    g.A = A; return g;
  }
  function key(a, n, b) { return (n * 65536 + a) * 65536 + b; }

  // seconds a move from arc i to arc j adds, or -1 when it isn't allowed. U-turns only at dead ends.
  function turn(g, i, j) {
    var A = g.A, v = A.v[i];
    if (A.seg[i] === A.seg[j] && A.u[i] !== A.u[j]) return g.node_end[v] ? 0 : -1;
    if (A.ban.size && A.ban.has(key(A.seg[i], v, A.seg[j]))) return -1;
    var t = ((A.hs[j] - A.he[i] + 180) % 360 + 360) % 360 - 180, q = Math.abs(t);
    return q > g.uturn ? -1 : q < 40 ? 0 : t > 0 ? g.right : g.left;
  }

  function search(g, from, to, strength) {
    var A = g.A, D = g.D || (g.D = new Float64Array(A.n)), P = g.P || (g.P = new Int32Array(A.n));
    D.fill(Infinity); P.fill(-1);
    var hd = [], ha = [], n = 0;
    function push(d, a) { var i = n++; while (i) { var p = (i - 1) >> 1; if (hd[p] <= d) break; hd[i] = hd[p]; ha[i] = ha[p]; i = p; } hd[i] = d; ha[i] = a; }
    function pop() { var a = ha[0], d = hd[--n], b = ha[n], i = 0; for (;;) { var c = 2 * i + 1; if (c >= n) break; if (c + 1 < n && hd[c + 1] < hd[c]) c++; if (hd[c] >= d) break; hd[i] = hd[c]; ha[i] = ha[c]; i = c; } hd[i] = d; ha[i] = b; return a; }
    var k, i, j, d;
    for (k = A.at[from]; k < A.at[from + 1]; k++) { i = A.out[k]; d = A.sec[i] + strength * A.risk[i]; D[i] = d; push(d, i); }
    while (n) {
      d = hd[0]; i = pop(); if (d > D[i]) continue;
      if (A.v[i] === to) { var path = []; while (i >= 0) { path.push(i); i = P[i]; } return path.reverse(); }
      for (k = A.at[A.v[i]]; k < A.at[A.v[i] + 1]; k++) {
        j = A.out[k]; var t = turn(g, i, j); if (t < 0) continue;
        t += d + A.sec[j] + strength * A.risk[j]; if (t < D[j]) { D[j] = t; P[j] = i; push(t, j); }
      }
    }
    return null;
  }

  function measure(g, p) {
    var A = g.A, sec = 0, risk = 0;
    p.forEach(function (a, i) { sec += A.sec[a] + (i ? turn(g, p[i - 1], a) : 0); risk += A.risk[a]; });
    return { path: p, sec: sec, risk: risk };
  }

  function routes(g, from, to) {
    if (from === to) return null;
    var p = search(g, from, to, 0); if (!p) return null;
    var fast = measure(g, p), low = fast, cap = fast.sec + Math.min(g.cap_share * fast.sec, g.cap_s) + 1e-6;
    g.lambdas.forEach(function (l) { var r = measure(g, search(g, from, to, l)); if (r.sec <= cap && r.risk < low.risk) low = r; });
    return { fast: tally(g, fast), low: tally(g, low), same: low === fast || low.path.join() === fast.path.join() };
  }

  // what's on record along a route: each corner and street counted once
  function tally(g, r) {
    var A = g.A, js = new Set(), ss = new Set(), n = 0, tc = g.cities.indexOf('temple-city'); r.temple = false;
    r.path.forEach(function (a) { ss.add(A.seg[a]); if (A.enter[a] >= 0) js.add(A.enter[a]); });
    js.forEach(function (j) { n += g.j_n[j]; if (g.j_city[j] === tc) r.temple = true; });
    ss.forEach(function (s) { n += g.s_n[s]; if (g.s_city[s] === tc) r.temple = true; });
    r.crashes = n; r.corners = Array.from(js); return r;
  }

  function nearest(g, lat, lon) {      // the closest corner or bend you can both leave and reach
    var best = -1, bd = Infinity, kx = Math.cos(lat * Math.PI / 180), x = lon * 1e5, y = lat * 1e5;
    for (var i = 0; i < g.node_lon.length; i++) { if (!g.node_ok[i]) continue; var a = (g.node_lon[i] - x) * kx, b = g.node_lat[i] - y, d = a * a + b * b; if (d < bd) { bd = d; best = i; } }
    return { node: best, feet: Math.sqrt(bd) * 3.6515 };
  }

  function line(g, s, back) {          // [lat, lon] points of one street piece
    if (!g.mid_at) { g.mid_at = new Uint32Array(g.s_mid.length + 1); for (var i = 0; i < g.s_mid.length; i++) g.mid_at[i + 1] = g.mid_at[i] + g.s_mid[i]; }
    var a = g.s_a[s], b = g.s_b[s], x = g.node_lon[a], y = g.node_lat[a], o = [[y / 1e5, x / 1e5]];
    for (var k = g.mid_at[s]; k < g.mid_at[s + 1]; k++) { x += g.mid_x[k]; y += g.mid_y[k]; o.push([y / 1e5, x / 1e5]); }
    o.push([g.node_lat[b] / 1e5, g.node_lon[b] / 1e5]); return back ? o.reverse() : o;
  }
  function shape(g, path) { var o = []; path.forEach(function (a) { var s = g.A.seg[a]; o = o.concat(line(g, s, g.A.u[a] !== g.s_a[s])); }); return o; }

  function corner(g, j) { var a = g.names[g.j_name[2 * j]], b = g.names[g.j_name[2 * j + 1]]; return a && b ? a + ' & ' + b : a || b; }

  var api = { open: open, build: build, search: search, measure: measure, routes: routes, nearest: nearest, line: line, shape: shape, corner: corner, turn: turn };
  if (typeof module === 'object' && module.exports) module.exports = api; else root.RouteCore = api;
})(typeof self === 'object' ? self : this);
