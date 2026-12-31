/* Opens the street file and finds routes off the main thread. The trip never leaves this device: the only request is the file itself. */
/* global importScripts, RouteCore */
'use strict';
var g = null;
self.onmessage = function (e) {
  var m = e.data;
  if (m.file) {
    importScripts(m.core);
    fetch(m.file).then(function (r) { if (!r.ok) throw new Error(r.status); return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(); })
      .then(function (b) { g = RouteCore.build(RouteCore.open(b)); self.postMessage({ ready: b }); })
      .catch(function (x) { self.postMessage({ failed: String(x) }); });
  } else if (g) self.postMessage({ id: m.id, routes: RouteCore.routes(g, m.from, m.to) });
};
