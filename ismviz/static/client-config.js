"use strict";
/* Client-side display configuration: wall layout, waterfall palette,
 * marker enable/order, and display toggles.  Everything lives in
 * localStorage; the server stores only marker definitions, never
 * these per-browser choices.  Settings can be exported/imported as
 * JSON and carried in a ?cfg= query string for deployment to other
 * browsers/devices.  Format is versioned (v:1); unknown fields are
 * dropped on import so old/new shapes do not break each other. */
const ClientConfig = (() => {
  const KEYS = {
    wall: "ismviz-wall-layout-v1",
    palette: "ismviz-palette-v1",
    diffPalette: "ismviz-diff-palette-v1",
    diffHuePalette: "ismviz-diffhue-palette-v1",
    range: "ismviz-palette-range-v1",
    markers: "ismviz-marker-state",
    normalize: "ismviz-normalize-gain",
    composite: "ismviz-composite-gain",
    wfMode: "ismviz-wf-mode",
    notesHidden: "ismviz-notes-hidden-v1",
  };
  const PALETTE_PRESETS = {
    default: null,  // theme ramp from CSS variables
    viridis: [[0, "#440154"], [0.25, "#414487"], [0.5, "#2a788e"],
              [0.75, "#22a884"], [1, "#fde725"]],
    inferno: [[0, "#000004"], [0.25, "#57106e"], [0.5, "#bc3754"],
              [0.75, "#f98e09"], [1, "#fcffa4"]],
    gray: [[0, "#000000"], [1, "#ffffff"]],
    rainbow: [[0, "#00008b"], [0.25, "#00bfff"], [0.5, "#00ff7f"],
              [0.75, "#ffff00"], [1, "#ff0000"]],
    /* The two families everyone meets: rainbow-like (jet/turbo,
     * the SDR-software staple) and perceptually uniform
     * (viridis/inferno/magma, the matplotlib staple). */
    jet: [[0, "#00008f"], [0.125, "#0000ff"], [0.375, "#00ffff"],
          [0.5, "#7fff7f"], [0.625, "#ffff00"], [0.875, "#ff0000"],
          [1, "#7f0000"]],
    turbo: [[0, "#30123b"], [0.1, "#4145ad"], [0.2, "#4675ed"],
            [0.3, "#39a2fc"], [0.4, "#1bcfd4"], [0.5, "#24eca6"],
            [0.6, "#61fc6c"], [0.7, "#a4fc3b"], [0.8, "#f3c63a"],
            [0.9, "#fe9b2d"], [0.95, "#d93806"], [1, "#7a0403"]],
    magma: [[0, "#000004"], [0.2, "#3b0f4f"], [0.4, "#812581"],
            [0.6, "#dd513a"], [0.8, "#fca50a"], [1, "#fcfdbf"]],
  };
  /* Diff (delta-t) mode palette: amplitude -> hue/saturation from
   * colour stops, delta -> luminance from a curve
   *   L = clamp(base + up*upT - down*downT)
   *   upT   = clamp01(( d - deadband) / span)
   *   downT = clamp01((-d - deadband) / span)
   * The default preset (stops: null) reproduces the original
   * hue=240-240*rel, sat=0.35+0.55*rel formula exactly, so the
   * out-of-the-box look does not change.  For stop-based palettes
   * the interpolated stop colour supplies hue/saturation and the
   * curve replaces its lightness. */
  const DIFF_CURVE_DEFAULT =
    { base: 0.07, up: 0.58, down: 0.05, deadband: 2, span: 10 };
  const DIFF_HUE_STOPS =
    [[0, "#2b2bd6"], [0.5, "#20c060"], [1, "#e51a1a"]];
  const DIFF_PRESETS = {
    default: { stops: null, curve: DIFF_CURVE_DEFAULT },
    redmap: { stops: [[0, "#2b1a12"], [0.35, "#7a2e1d"],
                       [0.65, "#c1440e"], [1, "#ffd23f"]],
              curve: { base: 0.12, up: 0.55, down: 0.10,
                       deadband: 2, span: 10 } },
    viridis: { stops: PALETTE_PRESETS.viridis,
               curve: { base: 0.10, up: 0.60, down: 0.08,
                        deadband: 2, span: 10 } },
    inferno: { stops: PALETTE_PRESETS.inferno,
               curve: { base: 0.10, up: 0.60, down: 0.08,
                        deadband: 2, span: 10 } },
    gray: { stops: PALETTE_PRESETS.gray,
            curve: { base: 0.08, up: 0.80, down: 0.06,
                     deadband: 2, span: 10 } },
    turbo: { stops: PALETTE_PRESETS.turbo,
             curve: { base: 0.12, up: 0.55, down: 0.08,
                      deadband: 2, span: 10 } },
    jet: { stops: PALETTE_PRESETS.jet,
           curve: { base: 0.12, up: 0.55, down: 0.08,
                    deadband: 2, span: 10 } },
    magma: { stops: PALETTE_PRESETS.magma,
             curve: { base: 0.10, up: 0.60, down: 0.08,
                      deadband: 2, span: 10 } },
    contrast: { stops: DIFF_HUE_STOPS,
                curve: { base: 0.18, up: 0.72, down: 0.16,
                         deadband: 1, span: 6 } },
    subtle: { stops: DIFF_HUE_STOPS,
              curve: { base: 0.30, up: 0.35, down: 0.20,
                       deadband: 3, span: 14 } },
  };
  /* Inverse diff mode (luminance = amplitude, hue = delta):
   * colour stops sit on the delta axis (0 = falling fast,
   * 0.5 = static, 1 = rising fast) and supply hue/saturation;
   * lightness comes from amplitude via
   *   L = clamp(base + gain * rel)
   * with rel normalised by the Lower/Higher range as usual.
   * Delta is mapped through deadband/span like the diff curve:
   * |d| <= deadband stays at the centre stop, saturation at
   * deadband + span.  Default: falling blue, static grey,
   * rising red -- a static strong signal is bright grey, its
   * onset flashes red, its disappearance leaves a blue trail. */
  const DIFFHUE_CURVE_DEFAULT =
    { base: 0.03, gain: 0.55, deadband: 2, span: 10 };
  const DIFFHUE_STOPS =
    [[0, "#2456e0"], [0.5, "#8a8a8a"], [1, "#e0311a"]];
  const DIFFHUE_PRESETS = {
    default: { stops: DIFFHUE_STOPS, curve: DIFFHUE_CURVE_DEFAULT },
    vivid: { stops: [[0, "#0033ff"], [0.5, "#777777"], [1, "#ff2200"]],
             curve: { base: 0.02, gain: 0.65, deadband: 1, span: 6 } },
    cyanmagenta: { stops: [[0, "#00b7c9"], [0.5, "#8a8a8a"],
                           [1, "#e0218a"]],
                   curve: DIFFHUE_CURVE_DEFAULT },
    greenred: { stops: [[0, "#1a9e4b"], [0.5, "#8a8a8a"],
                        [1, "#e0311a"]],
                curve: DIFFHUE_CURVE_DEFAULT },
    contrast: { stops: DIFFHUE_STOPS,
                curve: { base: 0.05, gain: 0.75, deadband: 1, span: 6 } },
    subtle: { stops: [[0, "#5b7fb8"], [0.5, "#9a9a9a"],
                      [1, "#c96a5b"]],
              curve: { base: 0.15, gain: 0.40, deadband: 3, span: 14 } },
  };
  const read = key => {
    try { return JSON.parse(localStorage.getItem(key)); }
    catch { return null; }
  };
  const write = (key, value) => {
    if (value === null || value === undefined)
      localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(value));
  };
  const isHex = c => typeof c === "string" && /^#[0-9a-fA-F]{6}$/.test(c);
  function cleanStops(stops) {
    if (!Array.isArray(stops)) return null;
    const out = stops
      .filter(s => Array.isArray(s) && s.length === 2 &&
                   Number.isFinite(s[0]) && isHex(s[1]))
      .map(s => [Math.max(0, Math.min(1, s[0])), s[1].toLowerCase()])
      .sort((a, b) => a[0] - b[0]);
    return out.length >= 2 ? out : null;
  }
  function cleanWall(wall) {
    if (!wall || typeof wall !== "object") return null;
    const order = Array.isArray(wall.order)
      ? wall.order.filter(b => typeof b === "string") : [];
    const hidden = {}, size = {};
    if (wall.hidden && typeof wall.hidden === "object")
      for (const [k, v] of Object.entries(wall.hidden))
        if (v) hidden[k] = true;
    if (wall.size && typeof wall.size === "object")
      for (const [k, v] of Object.entries(wall.size))
        if (v === "wide" || v === "full") size[k] = v;
    return { v: 1, order, hidden, size };
  }
  function cleanPalette(palette) {
    if (!palette || typeof palette !== "object") return null;
    const name = typeof palette.name === "string" ? palette.name : "custom";
    if (name !== "custom" && name in PALETTE_PRESETS)
      return { v: 1, name, stops: PALETTE_PRESETS[name] };
    const stops = cleanStops(palette.stops);
    return stops ? { v: 1, name: "custom", stops } : null;
  }
  const clampNum = (v, lo, hi, fallback) =>
    Number.isFinite(v) ? Math.max(lo, Math.min(hi, v)) : fallback;
  function cleanCurve(curve) {
    const c = curve && typeof curve === "object" ? curve : {};
    const d = DIFF_CURVE_DEFAULT;
    return {
      base: clampNum(c.base, 0, 0.6, d.base),
      up: clampNum(c.up, 0, 1, d.up),
      down: clampNum(c.down, 0, 0.6, d.down),
      deadband: clampNum(c.deadband, 0, 10, d.deadband),
      span: clampNum(c.span, 0.5, 30, d.span),
    };
  }
  function cleanDiffPalette(palette) {
    if (!palette || typeof palette !== "object") return null;
    const name = typeof palette.name === "string"
      ? palette.name : "custom";
    if (name !== "custom" && name in DIFF_PRESETS) {
      const preset = DIFF_PRESETS[name];
      return { v: 1, name, stops: preset.stops,
               curve: cleanCurve(preset.curve) };
    }
    const stops = cleanStops(palette.stops);
    return stops ? { v: 1, name: "custom", stops,
                     curve: cleanCurve(palette.curve) } : null;
  }
  function cleanDiffHueCurve(curve) {
    const c = curve && typeof curve === "object" ? curve : {};
    const d = DIFFHUE_CURVE_DEFAULT;
    return {
      base: clampNum(c.base, 0, 0.6, d.base),
      gain: clampNum(c.gain, 0, 1, d.gain),
      deadband: clampNum(c.deadband, 0, 10, d.deadband),
      span: clampNum(c.span, 0.5, 30, d.span),
    };
  }
  function cleanDiffHuePalette(palette) {
    if (!palette || typeof palette !== "object") return null;
    const name = typeof palette.name === "string"
      ? palette.name : "custom";
    if (name !== "custom" && name in DIFFHUE_PRESETS) {
      const preset = DIFFHUE_PRESETS[name];
      return { v: 1, name, stops: preset.stops,
               curve: cleanDiffHueCurve(preset.curve) };
    }
    const stops = cleanStops(palette.stops);
    return stops ? { v: 1, name: "custom", stops,
                     curve: cleanDiffHueCurve(palette.curve) } : null;
  }
  /* Palette conversion range: amplitude above the floor in dB
   * mapped onto palette position 0..1 (clamped outside).  The
   * default lower=+2, higher=+32 reproduces the original fixed
   * (v - floor - 2) / 30 mapping exactly.  One global pair applies
   * everywhere; per-band pairs override it.  The same range feeds
   * the amplitude palette and the diff-mode hue axis. */
  const RANGE_DEFAULT = { lower: 2, higher: 32 };
  function cleanRangePair(pair) {
    if (!pair || typeof pair !== "object") return null;
    const lower = clampNum(pair.lower, -10, 50, NaN);
    let higher = clampNum(pair.higher, -5, 70, NaN);
    if (!Number.isFinite(lower) || !Number.isFinite(higher))
      return null;
    if (higher <= lower) higher = lower + 1;
    return { lower, higher };
  }
  function cleanPaletteRange(doc) {
    if (!doc || typeof doc !== "object") return null;
    const global = cleanRangePair(doc.global) || { ...RANGE_DEFAULT };
    const bands = {};
    if (doc.bands && typeof doc.bands === "object")
      for (const [band, pair] of Object.entries(doc.bands)) {
        const cleaned = cleanRangePair(pair);
        if (cleaned && typeof band === "string" && band.length <= 32)
          bands[band] = cleaned;
      }
    return { v: 1, global, bands };
  }
  function paletteRange() {
    return cleanPaletteRange(read(KEYS.range)) ||
      { v: 1, global: { ...RANGE_DEFAULT }, bands: {} };
  }
  function rangeFor(band) {
    const cfg = paletteRange();
    const pair = (band && cfg.bands[band]) || cfg.global;
    return { ...pair, override: Boolean(band && cfg.bands[band]) };
  }
  function relOf(value, floor, range) {
    const r = range || RANGE_DEFAULT;
    return clamp01((value - floor - r.lower) / (r.higher - r.lower));
  }
  function saveGlobalRange(pair) {
    const cfg = paletteRange();
    cfg.global = cleanRangePair(pair) || { ...RANGE_DEFAULT };
    write(KEYS.range, cfg);
    return cfg;
  }
  function saveBandRange(band, pair) {
    const cfg = paletteRange();
    const cleaned = pair ? cleanRangePair(pair) : null;
    if (cleaned) cfg.bands[band] = cleaned;
    else delete cfg.bands[band];
    write(KEYS.range, cfg);
    return cfg;
  }
  function cleanMarkers(markers) {
    if (!markers || typeof markers !== "object") return null;
    const order = Array.isArray(markers.order)
      ? markers.order.filter(n => typeof n === "string") : [];
    const enabled = {};
    if (markers.enabled && typeof markers.enabled === "object")
      for (const [k, v] of Object.entries(markers.enabled))
        if (typeof v === "boolean") enabled[k] = v;
    return { order, enabled };
  }
  /* Dismissed explanatory notes, by note id (data-note-id).
   * Shown on first visit; hiding is per browser, and the settings
   * dialog can bring them back. */
  function notesHidden() {
    const stored = read(KEYS.notesHidden);
    if (!stored || typeof stored !== "object") return [];
    return Object.keys(stored).filter(k => stored[k] === true).sort();
  }
  function setNotesHidden(ids) {
    const hidden = {};
    for (const id of ids || [])
      if (typeof id === "string" && id) hidden[id] = true;
    write(KEYS.notesHidden,
          Object.keys(hidden).length ? hidden : null);
    return Object.keys(hidden).sort();
  }
  function current() {
    return {
      v: 1,
      wall: cleanWall(read(KEYS.wall)) ||
            { v: 1, order: [], hidden: {}, size: {} },
      palette: cleanPalette(read(KEYS.palette)) ||
               { v: 1, name: "default", stops: null },
      diffPalette: cleanDiffPalette(read(KEYS.diffPalette)) ||
               { v: 1, name: "default", stops: null,
                 curve: { ...DIFF_CURVE_DEFAULT } },
      diffHuePalette: cleanDiffHuePalette(read(KEYS.diffHuePalette)) ||
               { v: 1, name: "default", stops: DIFFHUE_STOPS,
                 curve: { ...DIFFHUE_CURVE_DEFAULT } },
      paletteRange: paletteRange(),
      markers: cleanMarkers(read(KEYS.markers)) ||
               { order: [], enabled: {} },
      display: {
        normalize: localStorage.getItem(KEYS.normalize) !== "0",
        composite: localStorage.getItem(KEYS.composite) !== "0",
        wfMode: ["diff", "diffhue"].includes(
            localStorage.getItem(KEYS.wfMode))
          ? localStorage.getItem(KEYS.wfMode) : "level",
        notesHidden: notesHidden(),
      },
    };
  }
  function validate(doc) {
    if (!doc || typeof doc !== "object" || doc.v !== 1) return null;
    const out = { v: 1 };
    const wall = cleanWall(doc.wall);
    if (wall) out.wall = wall;
    const palette = cleanPalette(doc.palette);
    if (palette) out.palette = palette;
    const diffPalette = cleanDiffPalette(doc.diffPalette);
    if (diffPalette) out.diffPalette = diffPalette;
    const diffHuePalette = cleanDiffHuePalette(doc.diffHuePalette);
    if (diffHuePalette) out.diffHuePalette = diffHuePalette;
    const paletteRangeDoc = cleanPaletteRange(doc.paletteRange);
    if (paletteRangeDoc) out.paletteRange = paletteRangeDoc;
    const markers = cleanMarkers(doc.markers);
    if (markers) out.markers = markers;
    if (doc.display && typeof doc.display === "object") {
      out.display = {};
      if (typeof doc.display.normalize === "boolean")
        out.display.normalize = doc.display.normalize;
      if (typeof doc.display.composite === "boolean")
        out.display.composite = doc.display.composite;
      if (["level", "diff", "diffhue"].includes(doc.display.wfMode))
        out.display.wfMode = doc.display.wfMode;
      if (Array.isArray(doc.display.notesHidden))
        out.display.notesHidden = doc.display.notesHidden
          .filter(id => typeof id === "string" && id);
    }
    return Object.keys(out).length > 1 ? out : null;
  }
  function apply(doc) {
    const cfg = validate(doc);
    if (!cfg) return null;
    if (cfg.wall) write(KEYS.wall, cfg.wall);
    if (cfg.palette) write(KEYS.palette, cfg.palette);
    if (cfg.diffPalette) write(KEYS.diffPalette, cfg.diffPalette);
    if (cfg.diffHuePalette) write(KEYS.diffHuePalette, cfg.diffHuePalette);
    if (cfg.paletteRange) write(KEYS.range, cfg.paletteRange);
    if (cfg.markers) write(KEYS.markers, cfg.markers);
    if (cfg.display) {
      if ("normalize" in cfg.display)
        localStorage.setItem(KEYS.normalize,
                             cfg.display.normalize ? "1" : "0");
      if ("composite" in cfg.display)
        localStorage.setItem(KEYS.composite,
                             cfg.display.composite ? "1" : "0");
      if ("wfMode" in cfg.display)
        localStorage.setItem(KEYS.wfMode, cfg.display.wfMode);
      if ("notesHidden" in cfg.display)
        setNotesHidden(cfg.display.notesHidden);
    }
    return cfg;
  }
  function reset() {
    for (const key of Object.values(KEYS)) localStorage.removeItem(key);
  }
  /* Query form: defaults are omitted and keys shortened, then
   * base64url.  Prefix "z." = gzip via CompressionStream when the
   * browser has it, "j." = plain JSON otherwise. */
  function compact(cfg) {
    const out = { v: 1 };
    const wall = cfg.wall || {};
    const w = {};
    if (wall.order && wall.order.length) w.o = wall.order;
    if (wall.hidden && Object.keys(wall.hidden).length)
      w.h = Object.keys(wall.hidden);
    if (wall.size && Object.keys(wall.size).length) w.s = wall.size;
    if (Object.keys(w).length) out.w = w;
    const palette = cfg.palette || {};
    if (palette.name && palette.name !== "default")
      out.p = palette.name === "custom"
        ? { n: "custom", s: palette.stops } : { n: palette.name };
    const diffPalette = cfg.diffPalette || {};
    if (diffPalette.name && diffPalette.name !== "default") {
      const c = cleanCurve(diffPalette.curve);
      out.q = diffPalette.name === "custom"
        ? { n: "custom", s: diffPalette.stops,
            c: [c.base, c.up, c.down, c.deadband, c.span] }
        : { n: diffPalette.name };
    }
    const diffHuePalette = cfg.diffHuePalette || {};
    if (diffHuePalette.name && diffHuePalette.name !== "default") {
      const c = cleanDiffHueCurve(diffHuePalette.curve);
      out.h = diffHuePalette.name === "custom"
        ? { n: "custom", s: diffHuePalette.stops,
            c: [c.base, c.gain, c.deadband, c.span] }
        : { n: diffHuePalette.name };
    }
    const range = cleanPaletteRange(cfg.paletteRange);
    if (range) {
      const r = {};
      if (range.global.lower !== RANGE_DEFAULT.lower ||
          range.global.higher !== RANGE_DEFAULT.higher)
        r.g = [range.global.lower, range.global.higher];
      const bands = {};
      for (const [band, pair] of Object.entries(range.bands))
        bands[band] = [pair.lower, pair.higher];
      if (Object.keys(bands).length) r.b = bands;
      if (Object.keys(r).length) out.r = r;
    }
    const markers = cfg.markers || {};
    const m = {};
    if (markers.order && markers.order.length) m.o = markers.order;
    if (markers.enabled && Object.keys(markers.enabled).length)
      m.e = markers.enabled;
    if (Object.keys(m).length) out.m = m;
    const d = cfg.display || {}, dd = {};
    if (d.normalize === false) dd.n = 0;
    if (d.composite === false) dd.c = 0;
    if (d.wfMode === "diff" || d.wfMode === "diffhue") dd.f = d.wfMode;
    if (Array.isArray(d.notesHidden) && d.notesHidden.length)
      dd.h = d.notesHidden;
    if (Object.keys(dd).length) out.d = dd;
    return out;
  }
  function expand(doc) {
    if (!doc || doc.v !== 1) return null;
    const out = { v: 1 };
    if (doc.w) out.wall = { v: 1, order: doc.w.o || [],
      hidden: Object.fromEntries((doc.w.h || []).map(b => [b, true])),
      size: doc.w.s || {} };
    if (doc.p) out.palette = { v: 1, name: doc.p.n, stops: doc.p.s };
    if (doc.q) out.diffPalette = { v: 1, name: doc.q.n,
      stops: doc.q.s,
      curve: Array.isArray(doc.q.c)
        ? { base: doc.q.c[0], up: doc.q.c[1], down: doc.q.c[2],
            deadband: doc.q.c[3], span: doc.q.c[4] } : undefined };
    if (doc.h) out.diffHuePalette = { v: 1, name: doc.h.n,
      stops: doc.h.s,
      curve: Array.isArray(doc.h.c)
        ? { base: doc.h.c[0], gain: doc.h.c[1],
            deadband: doc.h.c[2], span: doc.h.c[3] } : undefined };
    if (doc.r) {
      const pair = a => Array.isArray(a)
        ? { lower: a[0], higher: a[1] } : undefined;
      const bands = {};
      if (doc.r.b && typeof doc.r.b === "object")
        for (const [band, a] of Object.entries(doc.r.b))
          bands[band] = pair(a);
      out.paletteRange = { v: 1, global: pair(doc.r.g), bands };
    }
    if (doc.m) out.markers = { order: doc.m.o || [],
                               enabled: doc.m.e || {} };
    if (doc.d) out.display = {
      normalize: doc.d.n !== 0, composite: doc.d.c !== 0,
      wfMode: ["diff", "diffhue"].includes(doc.d.f)
        ? doc.d.f : "level",
      notesHidden: Array.isArray(doc.d.h) ? doc.d.h : undefined };
    return validate(out);
  }
  const b64url = bytes => {
    let s = "";
    bytes.forEach(b => { s += String.fromCharCode(b); });
    return btoa(s).replace(/\+/g, "-").replace(/\//g, "_")
      .replace(/=+$/, "");
  };
  const unb64url = text => {
    const s = atob(text.replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(s, c => c.charCodeAt(0));
  };
  async function encodeQuery(cfg) {
    const json = JSON.stringify(compact(cfg || current()));
    const bytes = new TextEncoder().encode(json);
    if (typeof CompressionStream !== "undefined") {
      try {
        const stream = new Blob([bytes]).stream()
          .pipeThrough(new CompressionStream("gzip"));
        const packed = new Uint8Array(
          await new Response(stream).arrayBuffer());
        return "z." + b64url(packed);
      } catch { /* fall through to plain */ }
    }
    return "j." + b64url(bytes);
  }
  async function decodeQuery(text) {
    try {
      let bytes;
      if (text.startsWith("z.")) {
        const stream = new Blob([unb64url(text.slice(2))]).stream()
          .pipeThrough(new DecompressionStream("gzip"));
        bytes = new Uint8Array(await new Response(stream).arrayBuffer());
      } else if (text.startsWith("j.")) {
        bytes = unb64url(text.slice(2));
      } else return null;
      return expand(JSON.parse(new TextDecoder().decode(bytes)));
    } catch { return null; }
  }
  /* Apply ?cfg= on page load; returns the applied config or null.
   * The parameter is stripped from the URL so a later manual change
   * is not silently overwritten on reload. */
  async function applyFromQuery() {
    const params = new URLSearchParams(location.search);
    const text = params.get("cfg");
    if (!text) return null;
    const cfg = await decodeQuery(text);
    params.delete("cfg");
    const rest = params.toString();
    history.replaceState(null, "",
      location.pathname + (rest ? "?" + rest : ""));
    return cfg ? apply(cfg) : null;
  }
  function paletteStops() {
    const palette = cleanPalette(read(KEYS.palette));
    return palette ? palette.stops : null;
  }
  function rampFromStops(stops) {
    const rgb = stops.map(([pos, color]) => [pos,
      [1, 3, 5].map(i => parseInt(color.slice(i, i + 2), 16))]);
    return v => {
      const x = Math.max(0, Math.min(1, v));
      if (x <= rgb[0][0]) return rgb[0][1];
      for (let i = 1; i < rgb.length; i++) {
        if (x <= rgb[i][0]) {
          const [p0, c0] = rgb[i - 1], [p1, c1] = rgb[i];
          const f = p1 > p0 ? (x - p0) / (p1 - p0) : 0;
          return c0.map((c, k) => Math.round(c + (c1[k] - c) * f));
        }
      }
      return rgb[rgb.length - 1][1];
    };
  }
  function diffPalette() {
    return cleanDiffPalette(read(KEYS.diffPalette)) ||
      { v: 1, name: "default", stops: null,
        curve: { ...DIFF_CURVE_DEFAULT } };
  }
  const clamp01 = v => Math.max(0, Math.min(1, v));
  function hslRgb(h, s, l) {  // h: 0-360, s/l: 0-1
    const c = (1 - Math.abs(2 * l - 1)) * s;
    const x = c * (1 - Math.abs((h / 60) % 2 - 1)), m = l - c / 2;
    const rgb = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0]
      : h < 180 ? [0, c, x] : h < 240 ? [0, x, c]
      : h < 300 ? [x, 0, c] : [c, 0, x];
    return rgb.map(v => Math.round((v + m) * 255));
  }
  function rgbHsl([r, g, b]) {  // -> [h 0-360, s 0-1, l 0-1]
    r /= 255; g /= 255; b /= 255;
    const max = Math.max(r, g, b), min = Math.min(r, g, b);
    const l = (max + min) / 2, d = max - min;
    if (!d) return [0, 0, l];
    const s = d / (1 - Math.abs(2 * l - 1));
    const h = max === r ? 60 * (((g - b) / d) % 6)
      : max === g ? 60 * ((b - r) / d + 2)
      : 60 * ((r - g) / d + 4);
    return [(h + 360) % 360, s, l];
  }
  /* rel: amplitude above floor, normalised 0-1 (2-32 dB).
   * d: delta from the previous row in dB.  cfg defaults to the
   * stored palette; pass a resolved cleanDiffPalette result to
   * avoid re-reading localStorage per bin. */
  function diffColor(rel, d, cfg) {
    const palette = cfg || diffPalette();
    const curve = palette.curve || DIFF_CURVE_DEFAULT;
    const x = clamp01(rel);
    const up = clamp01((d - curve.deadband) / curve.span);
    const down = clamp01((-d - curve.deadband) / curve.span);
    const light = clamp01(curve.base + curve.up * up
                          - curve.down * down);
    if (!palette.stops)
      return hslRgb(240 - 240 * x, 0.35 + 0.55 * x,
                    Math.max(0.02, light));
    const [h, s] = rgbHsl(rampFromStops(palette.stops)(x));
    return hslRgb(h, s, light);
  }
  function diffHuePalette() {
    return cleanDiffHuePalette(read(KEYS.diffHuePalette)) ||
      { v: 1, name: "default", stops: DIFFHUE_STOPS,
        curve: { ...DIFFHUE_CURVE_DEFAULT } };
  }
  /* Inverse diff colour: rel (amplitude, range-normalised 0-1)
   * sets lightness, d (delta dB/row) sets hue via the stops on
   * the delta axis. */
  function diffHueColor(rel, d, cfg) {
    const palette = cfg || diffHuePalette();
    const curve = palette.curve || DIFFHUE_CURVE_DEFAULT;
    const t = clamp01((Math.abs(d) - curve.deadband) / curve.span);
    const pos = 0.5 + (d < 0 ? -0.5 : 0.5) * t;
    const [h, s] = rgbHsl(
      rampFromStops(palette.stops || DIFFHUE_STOPS)(pos));
    const light = clamp01(curve.base + curve.gain * clamp01(rel));
    return hslRgb(h, s, light);
  }
  /* Spectrum vertical axis that cannot oscillate with the gain
   * interleave: the range expands immediately when data exceeds
   * it, but shrinks only one 10 dB step at a time and only after
   * the data has stayed inside the smaller range continuously
   * for 30 s (a target alternating across a 10 dB boundary every
   * interleave cycle therefore never shrinks the axis).  The
   * caller keeps one state object per band/geometry and resets
   * it when the band changes. */
  function stableAxisRange(state, values, nowMs) {
    const finite = values.filter(
      v => v !== null && v !== undefined && isFinite(v));
    if (!finite.length)
      return state.lo === undefined ? null
                                    : { lo: state.lo, hi: state.hi };
    const targetLo = Math.floor((Math.min(...finite) - 5) / 10) * 10 + 0;
    const targetHi = Math.ceil((Math.max(...finite) + 3) / 10) * 10 + 0;
    if (state.lo === undefined) {
      state.lo = targetLo; state.hi = targetHi;
      state.shrinkLoSince = state.shrinkHiSince = null;
      state.lastShrinkLo = state.lastShrinkHi = 0;
      return { lo: state.lo, hi: state.hi };
    }
    if (targetLo < state.lo) {
      state.lo = targetLo; state.shrinkLoSince = null;
    }
    if (targetHi > state.hi) {
      state.hi = targetHi; state.shrinkHiSince = null;
    }
    const HOLD_MS = 30000, STEP_MS = 10000;
    if (targetLo > state.lo) {
      if (state.shrinkLoSince === null) state.shrinkLoSince = nowMs;
      else if (nowMs - state.shrinkLoSince >= HOLD_MS
               && nowMs - state.lastShrinkLo >= STEP_MS) {
        state.lo = Math.min(targetLo, state.lo + 10);
        state.lastShrinkLo = nowMs;
        if (state.lo >= targetLo) state.shrinkLoSince = null;
      }
    } else state.shrinkLoSince = null;
    if (targetHi < state.hi) {
      if (state.shrinkHiSince === null) state.shrinkHiSince = nowMs;
      else if (nowMs - state.shrinkHiSince >= HOLD_MS
               && nowMs - state.lastShrinkHi >= STEP_MS) {
        state.hi = Math.max(targetHi, state.hi - 10);
        state.lastShrinkHi = nowMs;
        if (state.hi <= targetHi) state.shrinkHiSince = null;
      }
    } else state.shrinkHiSince = null;
    return { lo: state.lo, hi: state.hi };
  }
  return { KEYS, PALETTE_PRESETS, DIFF_PRESETS, DIFF_CURVE_DEFAULT,
           DIFFHUE_PRESETS, DIFFHUE_CURVE_DEFAULT, DIFFHUE_STOPS,
           DIFF_HUE_STOPS, current, validate, apply, reset,
           encodeQuery, decodeQuery, applyFromQuery, paletteStops,
           rampFromStops, cleanWall, cleanPalette, cleanDiffPalette,
           cleanCurve, diffPalette, diffColor, cleanDiffHuePalette,
           cleanDiffHueCurve, diffHuePalette, diffHueColor,
           RANGE_DEFAULT, notesHidden, setNotesHidden,
           cleanRangePair, cleanPaletteRange, paletteRange, rangeFor,
           relOf, saveGlobalRange, saveBandRange,
           stableAxisRange };
})();

/* Attach a close button to every [data-note-id] explanatory note
 * and hide the ones this browser has dismissed.  First visit shows
 * them; the settings dialog's re-show button (or a full reset)
 * brings them back. */
ClientConfig.setupDismissibleNotes = () => {
  const hidden = new Set(ClientConfig.notesHidden());
  document.querySelectorAll("[data-note-id]").forEach(el => {
    const id = el.dataset.noteId;
    if (hidden.has(id)) { el.style.display = "none"; return; }
    if (el.querySelector(".noteClose")) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "noteClose";
    button.textContent = "\u00d7";
    button.title = "この説明を消す (表示設定から再表示できる)";
    button.setAttribute("aria-label", "説明文を消す");
    button.style.cssText =
      "float:right;margin-left:8px;padding:0 6px;line-height:1.4";
    button.onclick = () => {
      ClientConfig.setNotesHidden(
        [...ClientConfig.notesHidden(), id]);
      el.style.display = "none";
    };
    el.prepend(button);
  });
};

/* Shared settings dialog: JSON export/import, share URL, reset.
 * onApply is called after an import/reset so the page can re-read
 * localStorage and redraw (or reload). */
ClientConfig.openDialog = onApply => {
  let dialog = document.getElementById("clientConfigDialog");
  if (!dialog) {
    dialog = document.createElement("dialog");
    dialog.id = "clientConfigDialog";
    dialog.style.width = "min(560px,92vw)";
    dialog.innerHTML = `
      <h3 style="margin:0 0 8px">表示設定 (このブラウザに保存)</h3>
      <p class="note">wall配置・パレット・表示範囲・マーカーON/OFF/順序・表示トグル・
        説明文の表示/非表示を
        JSONやURLで持ち運べます。サーバーには保存されません
        (マーカー定義自体は対象外)。</p>
      <textarea id="cfgJson" rows="10" spellcheck="false"
        style="width:100%;font-family:ui-monospace,monospace;font-size:12px"></textarea>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin:8px 0">
        <button id="cfgCopy">JSONをコピー</button>
        <button id="cfgDownload">JSONをダウンロード</button>
        <button id="cfgShare">共有URLをコピー</button>
        <button id="cfgImport">上のJSONを適用</button>
        <label class="button">ファイルから適用
          <input id="cfgFile" type="file" accept=".json,application/json"
                 style="display:none"></label>
        <button id="cfgShowNotes">説明文を再表示</button>
        <button id="cfgReset">デフォルトに戻す</button>
        <button id="cfgClose">閉じる</button>
      </div>
      <p class="note" id="cfgNote"></p>`;
    document.body.append(dialog);
    const note = text => { dialog.querySelector("#cfgNote").textContent = text; };
    const refresh = () => {
      dialog.querySelector("#cfgJson").value =
        JSON.stringify(ClientConfig.current(), null, 2);
    };
    dialog.querySelector("#cfgCopy").onclick = async () => {
      await navigator.clipboard.writeText(
        dialog.querySelector("#cfgJson").value);
      note("JSONをコピーしました");
    };
    dialog.querySelector("#cfgDownload").onclick = () => {
      const blob = new Blob([dialog.querySelector("#cfgJson").value],
                            { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "ismviz-client-config.json";
      a.click();
      URL.revokeObjectURL(a.href);
    };
    dialog.querySelector("#cfgShare").onclick = async () => {
      const cfg = await ClientConfig.encodeQuery();
      const url = location.origin + location.pathname + "?cfg=" + cfg;
      await navigator.clipboard.writeText(url);
      note(`共有URLをコピーしました (${url.length}文字)`);
    };
    const importText = text => {
      let doc;
      try { doc = JSON.parse(text); }
      catch { note("JSONとして読めません"); return; }
      const applied = ClientConfig.apply(doc);
      if (!applied) { note("設定として不正です (v:1 が必要)"); return; }
      note("適用しました: " + Object.keys(applied).join(", "));
      refresh();
      if (onApply) onApply(applied);
    };
    dialog.querySelector("#cfgImport").onclick = () =>
      importText(dialog.querySelector("#cfgJson").value);
    dialog.querySelector("#cfgFile").onchange = async event => {
      const file = event.target.files[0];
      if (file) importText(await file.text());
      event.target.value = "";
    };
    dialog.querySelector("#cfgShowNotes").onclick = () => {
      ClientConfig.setNotesHidden([]);
      note("説明文を再表示します");
      refresh();
      if (onApply) onApply(null);
    };
    dialog.querySelector("#cfgReset").onclick = () => {
      ClientConfig.reset();
      note("デフォルトに戻しました");
      refresh();
      if (onApply) onApply(null);
    };
    dialog.querySelector("#cfgClose").onclick = () => dialog.close();
    dialog._refresh = refresh;
  }
  dialog._refresh();
  dialog.showModal();
};


/* Lower/Higher slider pair for the palette conversion range
 * (floor-relative dB).  onInput receives {lower, higher} with
 * higher kept above lower. */
ClientConfig.rangeSliders = (container, pair, onInput) => {
  container.innerHTML = "";
  const fields = [["lower", "Lower (下限)", -10, 40],
                  ["higher", "Higher (上限)", 0, 60]];
  const inputs = {}, labels = {};
  const emit = changed => {
    let lower = +inputs.lower.value, higher = +inputs.higher.value;
    if (higher <= lower) {
      if (changed === "lower") higher = lower + 1;
      else lower = higher - 1;
      inputs.lower.value = lower; inputs.higher.value = higher;
    }
    labels.lower.textContent = "フロア+" + lower + " dB";
    labels.higher.textContent = "フロア+" + higher + " dB";
    onInput({ lower, higher });
  };
  for (const [key, label, min, max] of fields) {
    const row = document.createElement("div");
    row.style.cssText =
      "display:flex;align-items:center;gap:8px;padding:2px 0";
    const name = document.createElement("span");
    name.textContent = label; name.style.width = "110px";
    const range = document.createElement("input");
    range.type = "range"; range.min = min; range.max = max;
    range.step = 0.5; range.value = pair[key];
    range.style.flex = "1";
    const value = document.createElement("span");
    value.textContent = "フロア+" + pair[key] + " dB";
    value.style.width = "104px";
    range.oninput = () => emit(key);
    inputs[key] = range; labels[key] = value;
    row.append(name, range, value);
    container.append(row);
  }
  return { set: next => {
    inputs.lower.value = next.lower;
    inputs.higher.value = next.higher;
    labels.lower.textContent = "フロア+" + next.lower + " dB";
    labels.higher.textContent = "フロア+" + next.higher + " dB";
  } };
};

/* Per-band Lower/Higher override editor.  Moving a slider creates
 * the override; the reset button returns the band to Global. */
ClientConfig.openRangeEditor = (band, label, onChange) => {
  let dialog = document.getElementById("rangeDialog");
  if (!dialog) {
    dialog = document.createElement("dialog");
    dialog.id = "rangeDialog";
    dialog.style.width = "min(460px,94vw)";
    dialog.innerHTML = `
      <h3 style="margin:0 0 8px" id="rangeTitle"></h3>
      <p class="note" id="rangeNote"></p>
      <div id="rangeSliders"></div>
      <div style="display:flex;gap:8px;margin-top:10px">
        <button id="rangeReset">Globalに戻す</button>
        <button id="rangeClose">閉じる</button>
      </div>`;
    document.body.append(dialog);
    dialog.querySelector("#rangeClose").onclick = () => dialog.close();
  }
  const note = dialog.querySelector("#rangeNote");
  const describe = () => {
    const cfg = ClientConfig.paletteRange();
    const override = cfg.bands[band];
    note.textContent = override
      ? `この帯域だけ上書き中 (Globalは フロア+${cfg.global.lower}` +
        `〜+${cfg.global.higher} dB)。振幅モードと両Δtモードの振幅軸の` +
        "両方に効きます。"
      : `Global適用中 (フロア+${cfg.global.lower}` +
        `〜+${cfg.global.higher} dB)。バーを動かすとこの帯域だけ` +
        "上書きになります。";
  };
  dialog.querySelector("#rangeTitle").textContent =
    `表示範囲 Lower/Higher — ${label || band}`;
  const sliders = ClientConfig.rangeSliders(
    dialog.querySelector("#rangeSliders"),
    ClientConfig.rangeFor(band),
    pair => {
      ClientConfig.saveBandRange(band, pair);
      describe();
      if (onChange) onChange();
    });
  dialog.querySelector("#rangeReset").onclick = () => {
    ClientConfig.saveBandRange(band, null);
    sliders.set(ClientConfig.rangeFor(band));
    describe();
    if (onChange) onChange();
  };
  describe();
  dialog.showModal();
};

/* Shared palette editor: amplitude-mode stops and diff-mode
 * (amplitude -> hue stops, delta -> luminance curve) in one
 * dialog with a tab per mode.  Both palettes live in localStorage
 * and apply to the main page and the wall; onChange is called
 * after every edit so the page can re-render its waterfalls. */
ClientConfig.openPaletteEditor = onChange => {
  let dialog = document.getElementById("paletteDialog");
  if (!dialog) {
    dialog = document.createElement("dialog");
    dialog.id = "paletteDialog";
    dialog.style.width = "min(520px,94vw)";
    dialog.innerHTML = `
      <h3 style="margin:0 0 8px">カラーパレット</h3>
      <p class="note" style="margin:0 0 4px">表示範囲 Lower/Higher
        (Global、振幅モードと両Δtモードの振幅軸の両方に効く。
        帯域ごとの上書きは各パネルの「範囲」から)</p>
      <div id="palRange"></div>
      <button id="palRangeReset" style="margin:2px 0 10px">
        範囲をデフォルト (フロア+2〜+32 dB) に戻す</button>
      <div style="display:flex;gap:8px;margin-bottom:8px">
        <button id="palTabAmp">振幅モード</button>
        <button id="palTabDiff">Δtモード (色相×輝度)</button>
        <button id="palTabDiffHue">Δt色相モード (輝度×色相)</button>
      </div>
      <div id="palAmpPane">
        <p class="note">振幅 (フロアからのdB) → 色。メイン画面と
          全帯域ウォーターフォールの両方に効きます。</p>
        <label>プリセット <select id="palPreset">
          <option value="default">デフォルト (テーマ)</option>
          <option value="viridis">viridis (知覚均一系)</option>
          <option value="inferno">inferno (知覚均一系)</option>
          <option value="gray">グレースケール</option>
          <option value="rainbow">レインボー</option>
          <option value="jet">jet (虹色系・SDR定番)</option>
          <option value="turbo">turbo (虹色系・改良版)</option>
          <option value="magma">magma (知覚均一系)</option>
          <option value="custom">カスタム</option>
        </select></label>
        <canvas id="palAmpPreview" width="440" height="18"
          style="width:100%;height:18px;margin:8px 0"></canvas>
        <div id="palStops"></div>
        <button id="palAdd">ストップ追加</button>
      </div>
      <div id="palDiffPane" hidden>
        <p class="note">振幅 → 色相 (色ストップ)、前行からのΔ →
          輝度 (下のカーブ)。静止した信号は基準輝度、出現で明るく、
          消滅で暗くなります。プレビューは横=振幅、縦=Δ
          (上が増加、下が減少)。</p>
        <label>プリセット <select id="diffPreset">
          <option value="default">デフォルト (青→赤)</option>
          <option value="redmap">赤色立体地図風</option>
          <option value="viridis">viridis</option>
          <option value="inferno">inferno</option>
          <option value="gray">グレースケール</option>
          <option value="turbo">turbo (虹色系)</option>
          <option value="jet">jet (虹色系)</option>
          <option value="magma">magma (知覚均一系)</option>
          <option value="contrast">高コントラスト</option>
          <option value="subtle">穏やか</option>
          <option value="custom">カスタム</option>
        </select></label>
        <canvas id="palDiffPreview" width="440" height="110"
          style="width:100%;height:110px;margin:8px 0"></canvas>
        <div id="diffStops"></div>
        <button id="diffAdd">ストップ追加</button>
        <div id="diffCurve" style="margin-top:10px"></div>
      </div>
      <div id="palDiffHuePane" hidden>
        <p class="note">輝度が振幅 (Power)、色相が前行からのΔ。
          デフォルトは下降=青、静止=灰、上昇=赤で、静止した強い信号は
          明るい灰、出現で赤く、消滅で青く抜けます。色ストップは
          Δ軸上 (0%=下降最大、50%=静止、100%=上昇最大)。
          プレビューは横=Δ (左が減少、右が増加)、縦=振幅
          (上が強い)。</p>
        <label>プリセット <select id="diffHuePreset">
          <option value="default">デフォルト (青=下降/灰=静止/赤=上昇)</option>
          <option value="vivid">鮮やか</option>
          <option value="cyanmagenta">シアン=下降/マゼンタ=上昇</option>
          <option value="greenred">緑=下降/赤=上昇</option>
          <option value="contrast">高コントラスト</option>
          <option value="subtle">穏やか</option>
          <option value="custom">カスタム</option>
        </select></label>
        <canvas id="palDiffHuePreview" width="440" height="110"
          style="width:100%;height:110px;margin:8px 0"></canvas>
        <div id="diffHueStops"></div>
        <button id="diffHueAdd">ストップ追加</button>
        <div id="diffHueCurve" style="margin-top:10px"></div>
      </div>
      <div style="margin-top:10px">
        <button id="palClose">閉じる</button>
      </div>`;
    document.body.append(dialog);
    const $id = id => dialog.querySelector("#" + id);
    const notify = () => { if (onChange) onChange(); };
    const readJson = key => {
      try { return JSON.parse(localStorage.getItem(key) || "null"); }
      catch { return null; }
    };
    /* --- amplitude palette --- */
    const ampStops = () => {
      const palette = ClientConfig.cleanPalette(
        readJson(ClientConfig.KEYS.palette));
      return palette && palette.stops ? palette.stops
        : [[0, "#ffffff"], [0.33, "#cce3fd"], [0.67, "#338ced"],
           [1, "#0e3d7e"]];
    };
    const saveAmpCustom = stops => {
      localStorage.setItem(ClientConfig.KEYS.palette, JSON.stringify(
        { v: 1, name: "custom", stops }));
      $id("palPreset").value = "custom";
      drawAmpPreview(); notify();
    };
    const drawAmpPreview = () => {
      const canvas = $id("palAmpPreview"), g = canvas.getContext("2d");
      const ramp = ClientConfig.rampFromStops(ampStops());
      for (let x = 0; x < canvas.width; x++) {
        g.fillStyle = `rgb(${ramp(x / (canvas.width - 1)).join(",")})`;
        g.fillRect(x, 0, 1, canvas.height);
      }
    };
    /* --- diff palette --- */
    const diffCfg = () => ClientConfig.cleanDiffPalette(
      readJson(ClientConfig.KEYS.diffPalette)) ||
      { v: 1, name: "default", stops: null,
        curve: { ...ClientConfig.DIFF_CURVE_DEFAULT } };
    const diffStops = () =>
      diffCfg().stops || ClientConfig.DIFF_HUE_STOPS;
    const saveDiffCustom = (stops, curve) => {
      localStorage.setItem(ClientConfig.KEYS.diffPalette,
        JSON.stringify({ v: 1, name: "custom",
                         stops: stops || diffStops(),
                         curve: curve || diffCfg().curve }));
      $id("diffPreset").value = "custom";
      drawDiffPreview(); notify();
    };
    const drawDiffPreview = () => {
      const canvas = $id("palDiffPreview"), g = canvas.getContext("2d");
      const cfg = diffCfg(), span = cfg.curve.span + cfg.curve.deadband;
      const img = g.createImageData(canvas.width, canvas.height);
      for (let y = 0; y < canvas.height; y++) {
        const d = span * (1 - 2 * y / (canvas.height - 1));
        for (let x = 0; x < canvas.width; x++) {
          const rgb = ClientConfig.diffColor(
            x / (canvas.width - 1), d, cfg);
          img.data.set([...rgb, 255], (y * canvas.width + x) * 4);
        }
      }
      g.putImageData(img, 0, 0);
    };
    /* --- diff-hue palette (luminance = amplitude) --- */
    const diffHueCfg = () => ClientConfig.cleanDiffHuePalette(
      readJson(ClientConfig.KEYS.diffHuePalette)) ||
      { v: 1, name: "default", stops: ClientConfig.DIFFHUE_STOPS,
        curve: { ...ClientConfig.DIFFHUE_CURVE_DEFAULT } };
    const diffHueStops = () =>
      diffHueCfg().stops || ClientConfig.DIFFHUE_STOPS;
    const saveDiffHueCustom = (stops, curve) => {
      localStorage.setItem(ClientConfig.KEYS.diffHuePalette,
        JSON.stringify({ v: 1, name: "custom",
                         stops: stops || diffHueStops(),
                         curve: curve || diffHueCfg().curve }));
      $id("diffHuePreset").value = "custom";
      drawDiffHuePreview(); notify();
    };
    const drawDiffHuePreview = () => {
      const canvas = $id("palDiffHuePreview"), g = canvas.getContext("2d");
      const cfg = diffHueCfg(), span = cfg.curve.span + cfg.curve.deadband;
      const img = g.createImageData(canvas.width, canvas.height);
      for (let y = 0; y < canvas.height; y++) {
        const rel = 1 - y / (canvas.height - 1);
        for (let x = 0; x < canvas.width; x++) {
          const d = span * (2 * x / (canvas.width - 1) - 1);
          const rgb = ClientConfig.diffHueColor(rel, d, cfg);
          img.data.set([...rgb, 255], (y * canvas.width + x) * 4);
        }
      }
      g.putImageData(img, 0, 0);
    };
    /* --- shared stop-list widget --- */
    const renderStops = (el, stops, save) => {
      el.innerHTML = "";
      stops.forEach(([pos, color], i) => {
        const row = document.createElement("div");
        row.style.cssText =
          "display:flex;align-items:center;gap:8px;padding:2px 0";
        const range = document.createElement("input");
        range.type = "range"; range.min = 0; range.max = 100;
        range.value = Math.round(pos * 100); range.style.flex = "1";
        const label = document.createElement("span");
        label.textContent = range.value + "%";
        label.style.width = "44px";
        const picker = document.createElement("input");
        picker.type = "color"; picker.value = color;
        const del = document.createElement("button");
        del.textContent = "削除";
        del.disabled = stops.length <= 2;
        const update = () => {
          const next = stops.map(s => [...s]);
          next[i] = [+range.value / 100, picker.value];
          label.textContent = range.value + "%";
          save(next.sort((a, b) => a[0] - b[0]));
        };
        range.oninput = update;
        picker.oninput = update;
        del.onclick = () => {
          const next = stops.map(s => [...s]);
          next.splice(i, 1);
          save(next);
          renderStops(el, next, save);
        };
        row.append(range, label, picker, del);
        el.append(row);
      });
    };
    const renderAmpStops = () =>
      renderStops($id("palStops"), ampStops(), saveAmpCustom);
    const renderDiffStops = () => renderStops(
      $id("diffStops"), diffStops(),
      stops => saveDiffCustom(stops, null));
    const renderDiffHueStops = () => renderStops(
      $id("diffHueStops"), diffHueStops(),
      stops => saveDiffHueCustom(stops, null));
    /* --- diff luminance curve sliders --- */
    const CURVE_FIELDS = [
      ["base", "基準輝度 (静止時)", 0, 60, 1, v => v + "%",
       v => v / 100, v => Math.round(v * 100)],
      ["up", "上昇ゲイン", 0, 100, 1, v => "+" + v + "%",
       v => v / 100, v => Math.round(v * 100)],
      ["down", "下降ゲイン", 0, 60, 1, v => "-" + v + "%",
       v => v / 100, v => Math.round(v * 100)],
      ["deadband", "デッドバンド", 0, 10, 0.5, v => v + " dB",
       v => v, v => v],
      ["span", "飽和Δ (デッドバンド超過分)", 0.5, 30, 0.5,
       v => v + " dB", v => v, v => v],
    ];
    const renderCurve = () => {
      const el = $id("diffCurve"), curve = diffCfg().curve;
      el.innerHTML = "";
      for (const [key, label, min, max, step, fmt, toVal, fromVal]
           of CURVE_FIELDS) {
        const row = document.createElement("div");
        row.style.cssText =
          "display:flex;align-items:center;gap:8px;padding:2px 0";
        const name = document.createElement("span");
        name.textContent = label; name.style.width = "190px";
        const range = document.createElement("input");
        range.type = "range"; range.min = min; range.max = max;
        range.step = step; range.value = fromVal(curve[key]);
        range.style.flex = "1";
        const value = document.createElement("span");
        value.textContent = fmt(+range.value);
        value.style.width = "64px";
        range.oninput = () => {
          value.textContent = fmt(+range.value);
          const next = { ...diffCfg().curve,
                         [key]: toVal(+range.value) };
          saveDiffCustom(null, next);
        };
        row.append(name, range, value);
        el.append(row);
      }
    };
    const DIFFHUE_CURVE_FIELDS = [
      ["base", "基準輝度 (振幅0)", 0, 60, 1, v => v + "%",
       v => v / 100, v => Math.round(v * 100)],
      ["gain", "輝度ゲイン (振幅フルで加算)", 0, 100, 1,
       v => "+" + v + "%", v => v / 100, v => Math.round(v * 100)],
      ["deadband", "デッドバンド", 0, 10, 0.5, v => v + " dB",
       v => v, v => v],
      ["span", "飽和Δ (デッドバンド超過分)", 0.5, 30, 0.5,
       v => v + " dB", v => v, v => v],
    ];
    const renderDiffHueCurve = () => {
      const el = $id("diffHueCurve"), curve = diffHueCfg().curve;
      el.innerHTML = "";
      for (const [key, label, min, max, step, fmt, toVal, fromVal]
           of DIFFHUE_CURVE_FIELDS) {
        const row = document.createElement("div");
        row.style.cssText =
          "display:flex;align-items:center;gap:8px;padding:2px 0";
        const name = document.createElement("span");
        name.textContent = label; name.style.width = "190px";
        const range = document.createElement("input");
        range.type = "range"; range.min = min; range.max = max;
        range.step = step; range.value = fromVal(curve[key]);
        range.style.flex = "1";
        const value = document.createElement("span");
        value.textContent = fmt(+range.value);
        value.style.width = "64px";
        range.oninput = () => {
          value.textContent = fmt(+range.value);
          const next = { ...diffHueCfg().curve,
                         [key]: toVal(+range.value) };
          saveDiffHueCustom(null, next);
        };
        row.append(name, range, value);
        el.append(row);
      }
    };
    /* --- wiring --- */
    const showTab = tab => {
      $id("palAmpPane").hidden = tab !== "amp";
      $id("palDiffPane").hidden = tab !== "diff";
      $id("palDiffHuePane").hidden = tab !== "diffhue";
      $id("palTabAmp").style.fontWeight = tab === "amp" ? "bold" : "";
      $id("palTabDiff").style.fontWeight = tab === "diff" ? "bold" : "";
      $id("palTabDiffHue").style.fontWeight =
        tab === "diffhue" ? "bold" : "";
      if (tab === "diff") drawDiffPreview();
      else if (tab === "diffhue") drawDiffHuePreview();
      else drawAmpPreview();
    };
    $id("palTabAmp").onclick = () => showTab("amp");
    $id("palTabDiff").onclick = () => showTab("diff");
    $id("palTabDiffHue").onclick = () => showTab("diffhue");
    $id("palPreset").onchange = event => {
      const name = event.target.value;
      if (name === "custom") saveAmpCustom(ampStops());
      else {
        localStorage.setItem(ClientConfig.KEYS.palette, JSON.stringify(
          { v: 1, name, stops: ClientConfig.PALETTE_PRESETS[name] }));
        drawAmpPreview(); notify();
      }
      renderAmpStops();
    };
    $id("palAdd").onclick = () => {
      const stops = [...ampStops(), [0.5, "#ff0000"]]
        .sort((a, b) => a[0] - b[0]);
      saveAmpCustom(stops); renderAmpStops();
    };
    $id("diffPreset").onchange = event => {
      const name = event.target.value;
      if (name === "custom") saveDiffCustom(diffStops(), null);
      else {
        const preset = ClientConfig.DIFF_PRESETS[name];
        localStorage.setItem(ClientConfig.KEYS.diffPalette,
          JSON.stringify({ v: 1, name, stops: preset.stops,
                           curve: preset.curve }));
        drawDiffPreview(); notify();
      }
      renderDiffStops(); renderCurve();
    };
    $id("diffAdd").onclick = () => {
      const stops = [...diffStops(), [0.5, "#ff0000"]]
        .sort((a, b) => a[0] - b[0]);
      saveDiffCustom(stops, null); renderDiffStops();
    };
    $id("diffHuePreset").onchange = event => {
      const name = event.target.value;
      if (name === "custom") saveDiffHueCustom(diffHueStops(), null);
      else {
        const preset = ClientConfig.DIFFHUE_PRESETS[name];
        localStorage.setItem(ClientConfig.KEYS.diffHuePalette,
          JSON.stringify({ v: 1, name, stops: preset.stops,
                           curve: preset.curve }));
        drawDiffHuePreview(); notify();
      }
      renderDiffHueStops(); renderDiffHueCurve();
    };
    $id("diffHueAdd").onclick = () => {
      const stops = [...diffHueStops(), [0.5, "#ff0000"]]
        .sort((a, b) => a[0] - b[0]);
      saveDiffHueCustom(stops, null); renderDiffHueStops();
    };
    $id("palClose").onclick = () => dialog.close();
    const rangeWidget = ClientConfig.rangeSliders(
      $id("palRange"), ClientConfig.paletteRange().global,
      pair => { ClientConfig.saveGlobalRange(pair); notify(); });
    $id("palRangeReset").onclick = () => {
      ClientConfig.saveGlobalRange(ClientConfig.RANGE_DEFAULT);
      rangeWidget.set(ClientConfig.RANGE_DEFAULT);
      notify();
    };
    dialog._rangeWidget = rangeWidget;
    dialog._render = () => {
      const palette = ClientConfig.cleanPalette(
        readJson(ClientConfig.KEYS.palette));
      $id("palPreset").value = palette ? palette.name : "default";
      $id("diffPreset").value = diffCfg().name;
      $id("diffHuePreset").value = diffHueCfg().name;
      renderAmpStops(); renderDiffStops(); renderCurve();
      renderDiffHueStops(); renderDiffHueCurve();
      dialog._rangeWidget.set(ClientConfig.paletteRange().global);
      const mode = localStorage.getItem("ismviz-wf-mode");
      showTab(mode === "diff" ? "diff"
              : mode === "diffhue" ? "diffhue" : "amp");
    };
  }
  dialog._render();
  dialog.showModal();
};

/* Past data is static files, decoded/aggregated in the browser.
 *
 * Waterfall rows: the recorded .wfl daily files are fetched as-is
 * from /data/waterfall/YYYY-MM-DD.<lossless|lossy>.wfl (Range tail
 * fetch: only the last blocks are needed for backfill) and decoded
 * here.  Format: appended blocks, header magic "WFB1" + mode byte +
 * payload length + CRC32 (big-endian), payload is zlib-compressed
 * varint records delta-encoded against the last record with the
 * same band/gain/kind/cell-count (see ismviz/waterfall_log.py).
 * DecompressionStream("deflate") handles the zlib payload where
 * available; a small bundled inflate covers older browsers.
 *
 * Occupancy history: /data/history/YYYY-MM-DD.json.gz daily files
 * (see ismviz/static_export.py) are fetched and aggregated here,
 * replicating the old /api/history and /api/hourly semantics. */
const Wfl = (() => {
  const BAND_IDS = ["2g4", "5g", "dect", "lte_b40", "lte_b41", "lte_b1",
    "lte_b1_ul", "lte_b3", "lte_b3_ul", "lte_b8", "lte_b8_ul",
    "lte_b42", "survey"];
  const KIND_NAMES = ["now", "avg10", "maxmin"];
  const STEP = [0.25, 1.0];  // mode code -> quantization step dB

  const CRC_TABLE = (() => {
    const table = new Int32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++)
        c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
      table[n] = c;
    }
    return table;
  })();
  function crc32(bytes) {
    let c = -1;
    for (let i = 0; i < bytes.length; i++)
      c = CRC_TABLE[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
    return (c ^ -1) >>> 0;
  }

  /* Minimal RFC 1951 inflate (raw deflate), fallback for browsers
   * without DecompressionStream.  Input excludes the 2-byte zlib
   * header and the trailing Adler-32. */
  function inflateRaw(data) {
    let pos = 0, bitBuf = 0, bitLen = 0;
    const bits = need => {
      while (bitLen < need) {
        bitBuf |= data[pos++] << bitLen;
        bitLen += 8;
      }
      const value = bitBuf & ((1 << need) - 1);
      bitBuf >>>= need; bitLen -= need;
      return value;
    };
    const buildHuffman = lengths => {
      const counts = new Array(16).fill(0);
      for (const len of lengths) if (len) counts[len]++;
      const offsets = new Array(16).fill(0);
      for (let i = 1; i < 16; i++)
        offsets[i] = offsets[i - 1] + counts[i - 1];
      const symbols = new Array(lengths.length);
      lengths.forEach((len, sym) => {
        if (len) symbols[offsets[len]++] = sym;
      });
      return { counts, symbols };
    };
    const decodeSym = huff => {
      let code = 0, first = 0, index = 0;
      for (let len = 1; len < 16; len++) {
        code |= bits(1);
        const count = huff.counts[len];
        if (code - first < count) return huff.symbols[index + code - first];
        index += count; first = (first + count) << 1; code <<= 1;
      }
      throw new Error("bad huffman code");
    };
    const LEN_BASE = [3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,
      51,59,67,83,99,115,131,163,195,227,258];
    const LEN_EXTRA = [0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,
      4,5,5,5,5,0];
    const DIST_BASE = [1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,
      257,385,513,769,1025,1537,2049,3073,4097,6145,8193,12289,
      16385,24577];
    const DIST_EXTRA = [0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,
      9,10,10,11,11,12,12,13,13];
    const out = [];
    let final = false;
    while (!final) {
      final = bits(1) === 1;
      const type = bits(2);
      if (type === 0) {
        bitBuf = 0; bitLen = 0;
        const len = data[pos] | (data[pos + 1] << 8);
        pos += 4;
        for (let i = 0; i < len; i++) out.push(data[pos++]);
        continue;
      }
      let litHuff, distHuff;
      if (type === 1) {
        const litLen = [...new Array(144).fill(8),
          ...new Array(112).fill(9), ...new Array(24).fill(7),
          ...new Array(8).fill(8)];
        litHuff = buildHuffman(litLen);
        distHuff = buildHuffman(new Array(32).fill(5));
      } else if (type === 2) {
        const hlit = bits(5) + 257, hdist = bits(5) + 1,
              hclen = bits(4) + 4;
        const order = [16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15];
        const codeLen = new Array(19).fill(0);
        for (let i = 0; i < hclen; i++) codeLen[order[i]] = bits(3);
        const codeHuff = buildHuffman(codeLen);
        const lengths = [];
        while (lengths.length < hlit + hdist) {
          const sym = decodeSym(codeHuff);
          if (sym < 16) lengths.push(sym);
          else if (sym === 16) {
            const prev = lengths[lengths.length - 1];
            for (let i = 0, n = 3 + bits(2); i < n; i++)
              lengths.push(prev);
          } else if (sym === 17) {
            for (let i = 0, n = 3 + bits(3); i < n; i++) lengths.push(0);
          } else {
            for (let i = 0, n = 11 + bits(7); i < n; i++)
              lengths.push(0);
          }
        }
        litHuff = buildHuffman(lengths.slice(0, hlit));
        distHuff = buildHuffman(lengths.slice(hlit));
      } else {
        throw new Error("bad deflate block type");
      }
      for (;;) {
        const sym = decodeSym(litHuff);
        if (sym < 256) { out.push(sym); continue; }
        if (sym === 256) break;
        const li = sym - 257;
        const length = LEN_BASE[li] + bits(LEN_EXTRA[li]);
        const di = decodeSym(distHuff);
        const dist = DIST_BASE[di] + bits(DIST_EXTRA[di]);
        let from = out.length - dist;
        for (let i = 0; i < length; i++) out.push(out[from++]);
      }
    }
    return new Uint8Array(out);
  }

  async function inflateZlib(payload) {
    if (typeof DecompressionStream !== "undefined") {
      const stream = new Blob([payload]).stream()
        .pipeThrough(new DecompressionStream("deflate"));
      return new Uint8Array(await new Response(stream).arrayBuffer());
    }
    return inflateRaw(payload.subarray(2, payload.length - 4));
  }

  function decodeBlock(data) {
    let pos = 0;
    const uvarint = () => {
      let result = 0, shift = 0, byte;
      do {
        byte = data[pos++];
        result += (byte & 0x7F) * 2 ** shift;
        shift += 7;
      } while (byte & 0x80);
      return result;
    };
    const svarint = () => {
      const raw = uvarint();
      return raw % 2 ? -(raw + 1) / 2 : raw / 2;
    };
    const records = [], refs = new Map();
    let prevTsMs = 0;
    const count = uvarint();
    for (let r = 0; r < count; r++) {
      const tsMs = prevTsMs + svarint();
      prevTsMs = tsMs;
      const band = BAND_IDS[uvarint()];
      const gain = svarint();
      const kind = uvarint();
      const cells = uvarint();
      const flags = data[pos++];
      let valid = null;
      if (flags & 1) {
        valid = new Array(cells);
        for (let i = 0; i < cells; i++)
          valid[i] = (data[pos + (i >> 3)] >> (i & 7)) & 1;
        pos += (cells + 7) >> 3;
      }
      const key = band + "/" + gain + "/" + kind + "/" + cells;
      const ref = flags & 2 ? refs.get(key) : null;
      const q = new Array(cells);
      for (let i = 0; i < cells; i++)
        q[i] = (ref ? ref[i] : 0) + svarint();
      refs.set(key, q);
      records.push({ tsMs, band, gain, kind, q, valid });
    }
    return records;
  }

  /* Decode every complete block in bytes (a tail slice may start
   * mid-block: scanning for the magic + CRC validation resyncs).
   * Returns rows {t, band, gain, kind, mode, values_db}. */
  async function decode(bytes) {
    const rows = [];
    const view = new DataView(bytes.buffer, bytes.byteOffset,
                              bytes.byteLength);
    let pos = 0;
    while (pos + 13 <= bytes.length) {
      if (bytes[pos] !== 0x57 || bytes[pos + 1] !== 0x46 ||
          bytes[pos + 2] !== 0x42 || bytes[pos + 3] !== 0x31) {
        pos++;
        continue;
      }
      const mode = bytes[pos + 4];
      const length = view.getUint32(pos + 5);
      const crc = view.getUint32(pos + 9);
      if (mode > 1 || pos + 13 + length > bytes.length) {
        pos++;
        continue;
      }
      const payload = bytes.subarray(pos + 13, pos + 13 + length);
      if (crc32(payload) !== crc) { pos++; continue; }
      pos += 13 + length;
      let records;
      try {
        records = decodeBlock(await inflateZlib(payload));
      } catch (e) {
        continue;  // corrupt block: skip, like the Python reader
      }
      const step = STEP[mode];
      for (const record of records) {
        rows.push({
          t: record.tsMs / 1000, band: record.band, gain: record.gain,
          kind: KIND_NAMES[record.kind] || String(record.kind),
          mode: mode ? "lossy" : "lossless",
          values_db: record.q.map((q, i) =>
            record.valid && !record.valid[i] ? null : q * step),
        });
      }
    }
    rows.sort((a, b) => a.t - b.t);
    return rows;
  }
  return { decode, inflateRaw, crc32, BAND_IDS };
})();

const HistoryData = (() => {
  /* Expand one daily export document into flat minute rows. */
  function decodeDay(doc) {
    const rows = [];
    if (!doc || doc.v !== 1) return rows;
    for (const [band, gain, channel, t0, dts, ns, means, maxs]
         of doc.series || []) {
      let t = t0;
      for (let i = 0; i < dts.length; i++) {
        t += dts[i];
        rows.push({ band, gain, channel, t, n: ns[i],
                    mean: means[i] / 10000, max: maxs[i] / 10000 });
      }
    }
    return rows;
  }
  const gainSet = (gainSel, preset) =>
    gainSel === "all" ? null
    : gainSel === "" || gainSel === null || gainSel === undefined
      ? new Set([preset, -1])
      : new Set([+gainSel]);
  function select(rows, band, gainSel, preset, start, end) {
    const gains = gainSet(gainSel, preset);
    return rows.filter(r => r.band === band && r.t >= start &&
      r.t < end && (gains === null || gains.has(r.gain)));
  }
  const channelsOf = rows =>
    [...new Set(rows.map(r => r.channel))].sort((a, b) => a - b);
  /* Same shape/semantics as the old /api/history: mean/max per
   * bucket, gaps absent. */
  function series(rows, { band, gainSel, preset, start, end, bucket,
                          fallbackChannels }) {
    const picked = select(rows, band, gainSel, preset, start, end);
    const channels = channelsOf(picked).length
      ? channelsOf(picked) : (fallbackChannels || []);
    const index = new Map(channels.map((c, i) => [c, i]));
    const points = new Map();
    for (const r of picked) {
      const b = r.t - (r.t % bucket);
      let point = points.get(b);
      if (!point) {
        point = { t: b, util: new Array(channels.length).fill(null),
                  max: new Array(channels.length).fill(null), n: 0,
                  _sum: new Array(channels.length).fill(0),
                  _n: new Array(channels.length).fill(0) };
        points.set(b, point);
      }
      const i = index.get(r.channel);
      point._sum[i] += r.mean * r.n;
      point._n[i] += r.n;
      point.max[i] = point.max[i] === null
        ? r.max : Math.max(point.max[i], r.max);
      point.n = Math.max(point.n, point._n[i]);
    }
    const out = [...points.values()].sort((a, b) => a.t - b.t);
    for (const point of out) {
      point.util = point._sum.map((sum, i) =>
        point._n[i] ? Math.round(sum / point._n[i] * 10000) / 10000
                     : null);
      point.max = point.max.map(v =>
        v === null ? null : Math.round(v * 10000) / 10000);
      delete point._sum; delete point._n;
    }
    return { band, channels, bucket, points: out };
  }
  /* Same shape/semantics as the old /api/hourly. */
  function hourly(rows, { band, gainSel, preset, start, end, tzMin,
                          fallbackChannels }) {
    const picked = select(rows, band, gainSel, preset, start, end);
    const channels = channelsOf(picked).length
      ? channelsOf(picked) : (fallbackChannels || []);
    const index = new Map(channels.map((c, i) => [c, i]));
    const offset = tzMin * 60;
    const hours = Array.from({ length: 24 }, (_, h) => ({
      hour: h, util: new Array(channels.length).fill(null),
      max: new Array(channels.length).fill(null), days: 0,
      _sum: new Array(channels.length).fill(0),
      _n: new Array(channels.length).fill(0),
      _days: channels.map(() => new Set()) }));
    for (const r of picked) {
      const local = r.t + offset;
      const h = Math.floor((local % 86400) / 3600);
      const i = index.get(r.channel), entry = hours[h];
      entry._sum[i] += r.mean * r.n;
      entry._n[i] += r.n;
      entry.max[i] = entry.max[i] === null
        ? r.max : Math.max(entry.max[i], r.max);
      entry._days[i].add(Math.floor(local / 86400));
    }
    for (const entry of hours) {
      entry.util = entry._sum.map((sum, i) =>
        entry._n[i] ? Math.round(sum / entry._n[i] * 10000) / 10000
                     : null);
      entry.max = entry.max.map(v =>
        v === null ? null : Math.round(v * 10000) / 10000);
      entry.days = Math.max(0, ...entry._days.map(s => s.size));
      delete entry._sum; delete entry._n; delete entry._days;
    }
    return { band, channels, hours };
  }
  return { decodeDay, series, hourly };
})();

/* Waterfall backfill from the recorded .wfl files.
 * Recorded rows are per-gain raw values at 1 s cadence, so a
 * simultaneous composite is impossible; instead rows are bucketed
 * into 3 s windows (one interleave period) and composited with
 * the same phase-independent rule as the live display: signal
 * bins (raw above the bucket floor estimate + 14 dB -- the peak
 * gate, above the raw noise peak -- and unsaturated)
 * take the maximum normalized candidate, background bins the
 * highest unsaturated gain, and bins saturated in every row of
 * the bucket keep the previous bucket's value instead of a
 * clipped reading, all normalized to preset gain.  That keeps
 * the interleave artifact out of the backfilled history too.
 * Lossy-era rows (10 s average / 1 min max) fall into their own
 * buckets; max rows are skipped when average/now rows exist. */
const Backfill = (() => {
  const PRESET = { "2g4": 20, dect: 25, lte_b40: 40, lte_b41: 40,
    lte_b1: 35, lte_b1_ul: 40, lte_b3: 35, lte_b3_ul: 40,
    lte_b8: 50, lte_b8_ul: 50, lte_b42: 50, "5g": 20 };
  // (below-preset, above-preset) dB per index, mirroring
  // GAIN_DB_PER_INDEX in server.py; keep the two in sync.
  const COEFF = { "2g4": [0.95, 0.95], dect: [0.67, 0.67],
    lte_b1: [0.52, 0.82], lte_b3: [0.42, 0.80],
    lte_b3_ul: [0.67, 0.67], lte_b41: [0.77, 0.77] };
  const offset = (band, gain) => {
    const preset = PRESET[band] ?? 20;
    const coeff = COEFF[band] ?? [0.8, 0.8];
    return (gain - preset) * (gain < preset ? coeff[0] : coeff[1]);
  };
  const percentile = (values, q) => {
    const sorted = values.filter(v => v !== null && isFinite(v))
      .sort((a, b) => a - b);
    return sorted.length
      ? sorted[Math.min(sorted.length - 1,
                        Math.floor(q * sorted.length))]
      : null;
  };
  function compositeRows(rows, band, gapS = 20) {
    const usable = rows.filter(r => r.band === band &&
      Array.isArray(r.values_db));
    const hasAvg = usable.some(r => r.kind !== "maxmin");
    const sorted = usable
      .filter(r => !hasAvg || r.kind !== "maxmin")
      .sort((a, b) => a.t - b.t);
    const buckets = new Map();
    for (const row of sorted) {
      const key = Math.floor(row.t / 3);
      if (!buckets.has(key)) buckets.set(key, []);
      buckets.get(key).push(row);
    }
    const out = [];
    let prevT = null, prevNow = null;
    for (const [key, group] of [...buckets.entries()]
         .sort((a, b) => a[0] - b[0])) {
      const t = Math.max(...group.map(r => r.t));
      if (prevT !== null && t - prevT > gapS) {
        out.push({ gap: true, t }); prevNow = null;
      }
      prevT = t;
      const cells = Math.max(...group.map(r => r.values_db.length));
      const floorRaw = percentile(
        group.flatMap(r => r.values_db), 0.2);
      const now = new Array(cells).fill(null);
      // Signal candidates: maximum normalized value, whichever
      // gain saw it -- the freshest row must not overwrite a peak
      // another gain in the bucket captured.
      for (const row of group) {
        const off = offset(band, row.gain);
        row.values_db.forEach((v, i) => {
          if (v !== null && v < -3 && floorRaw !== null
              && v > floorRaw + 14) {
            const value = v - off;
            if (now[i] === null || value > now[i]) now[i] = value;
          }
        });
      }
      // Background: highest unsaturated gain, as live.
      for (const row of [...group].sort((a, b) => b.gain - a.gain)) {
        const off = offset(band, row.gain);
        row.values_db.forEach((v, i) => {
          if (v !== null && v < -3 && now[i] === null)
            now[i] = v - off;
        });
      }
      // Saturated in every row: hold the previous bucket's value;
      // seed from the lowest gain only when there is none.
      for (let i = 0; i < cells; i++)
        if (now[i] === null && prevNow && prevNow[i] !== null
            && prevNow[i] !== undefined)
          now[i] = prevNow[i];
      for (const row of [...group].sort((a, b) => a.gain - b.gain)) {
        const o = offset(band, row.gain);
        row.values_db.forEach((v, i) => {
          if (v !== null && now[i] === null) now[i] = v - o;
        });
      }
      prevNow = now;
      // The floor is the raw digital floor estimate, matching the
      // live composite's floor trace; deriving it from the
      // composited background instead would shift the waterfall
      // palette by the highest gain's offset at the backfill/live
      // boundary.
      out.push({ t, now,
                 floor: new Array(cells).fill(floorRaw) });
    }
    return out;
  }
  const JST_MS = 9 * 3600 * 1000;
  const dayName = epochS =>
    new Date(epochS * 1000 + JST_MS).toISOString().slice(0, 10);
  /* Fetch one daily file's tail (Range) until it covers `from`;
   * the file is append-only with ~10 min blocks, so a 512 KB tail
   * covers well over an hour and usually suffices in one request. */
  async function fetchDayRows(day, from) {
    for (const mode of ["lossless", "lossy"]) {
      let tail = 512 * 1024;
      for (;;) {
        const response = await fetch(
          `/data/waterfall/${day}.${mode}.wfl`,
          { headers: { Range: `bytes=-${tail}` } });
        if (response.status === 404) break;
        if (!response.ok && response.status !== 206)
          throw new Error("HTTP " + response.status);
        const bytes = new Uint8Array(await response.arrayBuffer());
        const range = response.headers.get("Content-Range") || "";
        const total = +(range.split("/")[1] || bytes.length);
        const rows = await Wfl.decode(bytes);
        const earliest = rows.length ? rows[0].t : null;
        if (bytes.length >= total || tail >= total ||
            (earliest !== null && earliest <= from))
          return rows;
        tail *= 4;
      }
    }
    return [];
  }
  const cache = new Map();  // minutes -> {at, promise}
  function fetchRows(minutes) {
    const hit = cache.get(minutes);
    if (hit && Date.now() - hit.at < 60000) return hit.promise;
    const to = Date.now() / 1000, from = to - minutes * 60;
    const days = [...new Set([dayName(from), dayName(to)])];
    const promise = (async () => {
      const perDay = [];
      for (const day of days) perDay.push(await fetchDayRows(day, from));
      return { rows: perDay.flat().filter(r => r.t >= from && r.t < to),
               from, to };
    })();
    cache.set(minutes, { at: Date.now(), promise });
    promise.catch(() => cache.delete(minutes));
    return promise;
  }
  async function fetchBand(band, minutes, gapS) {
    const { rows, from, to } = await fetchRows(minutes);
    const bandRows = rows.filter(r => r.band === band);
    return { entries: compositeRows(bandRows, band, gapS),
             rows: bandRows.length, from, to };
  }
  return { compositeRows, fetchBand, fetchRows, PRESET };
})();


/* Command (指揮権) UI shared by index/wall: take confirmation,
 * toasts for take/loss/expiry warning.  Taking from the Logger
 * needs no confirmation (patrol just pauses); taking from another
 * operator asks first.  A 409 (holder changed since the last SSE
 * config) goes through the same confirmation before retrying
 * with _force. */
const CommandUI = (() => {
  let lastToast = { message: "", at: 0 };
  function toast(message, ms = 4500, anchor = null) {
    if (typeof document === "undefined") return;
    /* Identical toasts within 1.5 s are the same event reported
     * twice (operation side + transition watcher); show one. */
    const now = Date.now();
    if (message === lastToast.message && now - lastToast.at < 1500)
      return;
    lastToast = { message, at: now };
    let box = document.getElementById("commandToasts");
    if (!box) {
      box = document.createElement("div");
      box.id = "commandToasts";
      box.style.cssText = "position:fixed;left:50%;bottom:24px;" +
        "transform:translateX(-50%);z-index:9999;display:flex;" +
        "flex-direction:column;align-items:center;gap:8px;" +
        "pointer-events:none";
      document.body.append(box);
    }
    const el = document.createElement("div");
    el.textContent = message;
    el.style.cssText = "background:rgba(20,24,32,.92);color:#fff;" +
      "padding:10px 18px;border-radius:8px;font-size:14px;" +
      "box-shadow:0 4px 16px rgba(0,0,0,.4);opacity:0;" +
      "transition:opacity .25s;max-width:92vw;text-align:center";
    if (anchor && anchor.getBoundingClientRect) {
      /* Show next to the UI element that triggered the operation,
       * clamped into the viewport; below it unless near the bottom. */
      const r = anchor.getBoundingClientRect();
      el.style.position = "fixed";
      el.style.zIndex = "9999";
      el.style.pointerEvents = "none";
      document.body.append(el);
      const w = el.offsetWidth, h = el.offsetHeight;
      el.style.left = Math.max(8, Math.min(
        r.left + r.width / 2 - w / 2, innerWidth - w - 8)) + "px";
      el.style.top = (r.bottom + h + 12 <= innerHeight
        ? r.bottom + 8 : Math.max(8, r.top - h - 8)) + "px";
    } else {
      box.append(el);
    }
    requestAnimationFrame(() => { el.style.opacity = "1"; });
    setTimeout(() => {
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 300);
    }, ms);
  }
  const isLogger = config => config &&
    (config.command === "logger" ||
     (config.controller && config.controller.id === "logger"));
  const holderName = config => config && config.controller
    ? config.controller.name : null;
  const isMine = (config, clientId) => Boolean(config &&
    config.command === "operator" && config.controller &&
    config.controller.id === clientId);
  const isOther = (config, clientId) => Boolean(config &&
    config.command === "operator" && config.controller &&
    config.controller.id !== clientId);

  /* Tracks holder transitions from the SSE config stream and
   * toasts loss (taken / expired back to Logger / released) and
   * the expiry warning.  The first config after load is the
   * initial state and stays silent. */
  function createTracker(clientId) {
    let prev = null;          // {mine, logger, name}
    let warned = false;       // expiry warning shown this cycle
    let selfReleased = false; // next Logger transition is ours
    let pendingTake = false;  // our take is in flight; postControl toasts
    let takeToastAt = 0;      // suppress duplicate take toast
    function observe(config) {
      if (!config) return;
      const cur = { mine: isMine(config, clientId),
                    logger: isLogger(config),
                    name: holderName(config) };
      if (prev) {
        if (prev.mine && !cur.mine) {
          if (selfReleased) {
            /* Self-release: postControl already toasted it.  (The
             * old code fell through to the name branch here and
             * added a second "Loggerが指揮権を取りました" toast.) */
          } else if (cur.logger)
            toast("指揮権が切れてLoggerへ戻りました");
          else if (cur.name)
            toast(`${cur.name}が指揮権を取りました`);
          else
            toast("指揮権が切れました");
          selfReleased = false;
          warned = false;
        } else if (!prev.mine && cur.mine && !pendingTake &&
                   Date.now() - takeToastAt > 5000) {
          toast(prev.name
            ? `指揮権を${prev.name}から取りました`
            : "指揮権を取りました");
        }
      }
      if (cur.mine && typeof config.hold_in === "number") {
        if (config.hold_in > 90) warned = false;
        else if (config.hold_in > 0 && config.hold_in <= 60 && !warned) {
          warned = true;
          toast("あと約1分で指揮権が切れてLoggerへ戻ります。" +
                "操作すると延長されます", 8000);
        }
      }
      if (!cur.mine) warned = false;
      prev = cur;
    }
    return {
      observe,
      /* Intent flags are set before the POST is sent, so an SSE
       * transition arriving ahead of the POST response is still
       * recognised as ours and does not toast a second time. */
      noteTake() { takeToastAt = Date.now(); pendingTake = false; },
      noteTakeIntent() { pendingTake = true; },
      clearTakeIntent() { pendingTake = false; },
      noteRelease() { selfReleased = true; },
      clearRelease() { selfReleased = false; },
    };
  }

  async function send(clientId, name, change) {
    const res = await fetch("/config", { method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...change, _client: clientId,
                             _name: name }) });
    let body = null;
    try { body = await res.json(); } catch (e) { /* empty */ }
    return { status: res.status, body };
  }

  /* Post a control change, confirming before taking command from
   * another operator.  Returns {accepted, cancelled}.  On cancel
   * nothing is sent (or resent) and the caller reverts its UI. */
  async function postControl({ clientId, name, change, config,
                               tracker, anchor }) {
    const mine = isMine(config, clientId);
    const other = isOther(config, clientId);
    let prevName = holderName(config);
    if (change._release) {
      if (tracker && mine) tracker.noteRelease();
      const r = await send(clientId, name, change);
      if (r.status === 200 && mine)
        toast("指揮権を解放しました", 4500, anchor);
      else if (r.status !== 200) {
        if (tracker) tracker.clearRelease();
        toast("指揮権の解放に失敗しました", 4500, anchor);
      }
      return { accepted: r.status === 200, cancelled: false };
    }
    if (other && !confirm(
        `${prevName}が指揮権を持っています。指揮権を取りますか？`))
      return { accepted: false, cancelled: true };
    if (tracker && !mine) tracker.noteTakeIntent();
    /* Taking command needs _force server-side, including from
     * the Logger.  Another operator was just confirmed above, so
     * force immediately (the old code sent unforced, earned a
     * 409, and asked a second time).  From the Logger, send
     * unforced first: the 409 reply then proves the Logger still
     * holds it, and the handler below retries silently -- if an
     * operator grabbed it in the meantime, that 409 asks first
     * instead of stealing on a stale config. */
    let r = await send(clientId, name,
                       other ? { ...change, _force: true } : change);
    if (r.status === 409) {
      const holder = r.body && r.body.controller;
      const fromLogger = r.body && (r.body.command === "logger" ||
        holder === "Logger (巡回記録)");
      if (!fromLogger && !confirm(
          `${holder || "他の操作者"}が指揮権を持っています。` +
          "指揮権を取りますか？")) {
        if (tracker) tracker.clearTakeIntent();
        toast("指揮権の取得をやめました", 4500, anchor);
        return { accepted: false, cancelled: true };
      }
      prevName = holder || prevName;
      r = await send(clientId, name, { ...change, _force: true });
    }
    if (r.status !== 200) {
      if (tracker) tracker.clearTakeIntent();
      toast("指揮権の取得に失敗しました", 4500, anchor);
      return { accepted: false, cancelled: false };
    }
    if (!mine) {
      if (tracker) tracker.noteTake();
      toast(prevName ? `指揮権を${prevName}から取りました`
                     : "指揮権を取りました", 4500, anchor);
    }
    return { accepted: true, cancelled: false };
  }
  return { toast, createTracker, postControl, isMine, isOther, isLogger };
})();

if (typeof module !== "undefined" && module.exports)
  module.exports = { ClientConfig, Backfill, Wfl, HistoryData,
                     CommandUI };
