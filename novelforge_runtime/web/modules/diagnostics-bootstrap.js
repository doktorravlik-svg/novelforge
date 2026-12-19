// Early resource-load diagnostics. This classic script runs before ES modules.
//
// Feature-gated ES2023–ES2025 polyfills (no User-Agent sniffing). Every block
// is guarded on the absence of the native method, so modern engines install
// nothing and only legacy engines (Chrome 109 / Firefox 115 ESR / old WebView)
// gain the methods the UI uses. Runs before ES modules.
(function nfPolyfills() {
  "use strict";
  function def(obj, key, value) {
    if (!obj || obj[key] !== undefined) return;
    try {
      Object.defineProperty(obj, key, { value, writable: true, configurable: true, enumerable: false });
    } catch (_) {
      obj[key] = value;
    }
  }
  // Array.prototype.toSorted / toReversed / toSpliced / with (ES2023)
  if (!Array.prototype.toSorted) {
    Array.prototype.toSorted = function (cmp) { return Array.prototype.slice.call(this).sort(cmp); };
  }
  if (!Array.prototype.toReversed) {
    Array.prototype.toReversed = function () { return Array.prototype.slice.call(this).reverse(); };
  }
  if (!Array.prototype.with) {
    Array.prototype.with = function (i, v) {
      const arr = Array.prototype.slice.call(this);
      const len = arr.length;
      const idx = i < 0 ? len + i : i;
      if (idx < 0 || idx >= len) throw new RangeError("Invalid index");
      arr[idx] = v;
      return arr;
    };
  }
  if (!Array.prototype.toSpliced) {
    Array.prototype.toSpliced = function (start, deleteCount, ...items) {
      const arr = Array.prototype.slice.call(this);
      const startIdx = start < 0 ? Math.max(arr.length + start, 0) : Math.min(start, arr.length);
      const del = Number(deleteCount) || 0;
      const deleteEnd = Math.min(startIdx + Math.max(del, 0), arr.length);
      return arr.slice(0, startIdx).concat(items, arr.slice(deleteEnd));
    };
  }
  // Object.groupBy / Map.groupBy (ES2024)
  if (!Object.groupBy) {
    Object.groupBy = function (items, callback) {
      const out = Object.create(null);
      Array.prototype.forEach.call(items, (v, i) => {
        const key = callback(v, i);
        if (Object.prototype.hasOwnProperty.call(out, key)) out[key].push(v);
        else out[key] = [v];
      });
      return out;
    };
  }
  if (!Map.groupBy) {
    Map.groupBy = function (items, callback) {
      const out = new Map();
      Array.prototype.forEach.call(items, (v, i) => {
        const key = callback(v, i);
        const bucket = out.get(key);
        if (bucket) bucket.push(v); else out.set(key, [v]);
      });
      return out;
    };
  }
  // Promise.withResolvers (ES2024) + Array.fromAsync (ES2024)
  if (!Promise.withResolvers) {
    Promise.withResolvers = function () {
      let resolve, reject;
      const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
      return { promise, resolve, reject };
    };
  }
  if (!Array.fromAsync) {
    Array.fromAsync = async function (iterable) {
      const out = [];
      for await (const v of iterable) out.push(v);
      return out;
    };
  }
  // Set set operations (ES2025)
  if (typeof Set !== "undefined" && !Set.prototype.union) {
    Set.prototype.union = function (other) {
      const out = new Set(this);
      new Set(other).forEach((v) => out.add(v));
      return out;
    };
    Set.prototype.intersection = function (other) {
      const o = new Set(other);
      return new Set([...this].filter((v) => o.has(v)));
    };
    Set.prototype.difference = function (other) {
      const o = new Set(other);
      return new Set([...this].filter((v) => !o.has(v)));
    };
    Set.prototype.symmetricDifference = function (other) {
      const o = new Set(other);
      return new Set([...this].filter((v) => !o.has(v)).concat([...o].filter((v) => !this.has(v))));
    };
  }
})();

(function () {
  "use strict";
  function reportAssetFailure(event) {
    const target = event && event.target;
    if (!target || target === window) return;
    const source = String(target.src || target.href || "");
    if (!source) return;
    const filename = source.split(/[?#]/, 1)[0].split("/").pop().slice(0, 80);
    try {
      fetch("/api/diagnostics/ui", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          event_type: "asset_load_error",
          error_type: "AssetLoadError",
          source: filename
        }),
        keepalive: true
      }).catch(function () {});
    } catch (_error) {
      // Diagnostics must never block the UI.
    }
  }
  window.addEventListener("error", reportAssetFailure, true);
})();
