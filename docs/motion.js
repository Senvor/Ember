/* Motion for the Ember page. Each piece comes from something Ember already is:
   - the hero: the Windows screenshot settles out of the desk in 3D as you scroll, the phone drifts on its own layer
   - headings: letters come in through a mask, tied to the scroll, so scrolling back rewinds them;
     they lean forward when you scroll down (fast-forward) and back when you scroll up (rewind)
   - a cassette beside Side A and Side B: the reels spin with the music and with your scroll speed,
     tape moves from one reel to the other as you read, and it turns over for Side B
   - the page recolours from the playing cover: a disc of the new colour grows out of the cover
   - the equalizer and the cover glow follow the real sound of the small player (Web Audio analyser)
   - the stats run like an old system monitor: a dual-core CPU graph, a RAM meter, a defrag map
   - primary buttons follow the mouse on a spring
   With reduced motion nothing moves and every part sits in its final, readable state.
   No element is hidden unless this script is running. */
(function () {
  "use strict";
  var doc = document, root = doc.documentElement, W = window;
  var mq = function (q) { return W.matchMedia && matchMedia(q).matches; };
  var still = mq("(prefers-reduced-motion: reduce)");
  var finePointer = mq("(hover: hover) and (pointer: fine)");
  var $ = function (s, c) { return (c || doc).querySelector(s); };
  var $$ = function (s, c) { return [].slice.call((c || doc).querySelectorAll(s)); };
  var clamp = function (x, a, b) { return x < a ? a : x > b ? b : x; };
  var lerp = function (a, b, t) { return a + (b - a) * t; };
  var phone = false, vh = W.innerHeight;
  function measure() { vh = W.innerHeight; phone = W.innerWidth <= 720; }
  measure();

  /* cubic-bezier easing, solved with Newton steps */
  function bez(a, b, c, d) {
    return function (x) {
      if (x <= 0) return 0; if (x >= 1) return 1;
      var t = x;
      for (var i = 0; i < 8; i++) {
        var cx = 3 * a * t * (1 - t) * (1 - t) + 3 * c * t * t * (1 - t) + t * t * t - x;
        var dx = 3 * a * (1 - t) * (1 - t) + 6 * (c - a) * t * (1 - t) + 3 * (1 - c) * t * t;
        if (Math.abs(cx) < 1e-5 || Math.abs(dx) < 1e-6) break;
        t -= cx / dx;
      }
      t = clamp(t, 0, 1);
      return 3 * b * t * (1 - t) * (1 - t) + 3 * d * t * t * (1 - t) + t * t * t;
    };
  }
  var expo = bez(0.16, 1, 0.3, 1), inout = bez(0.65, 0, 0.35, 1);

  /* one animation loop for the whole page; each part adds a job */
  var jobs = [], last = 0;
  var sy = W.scrollY, ss = sy, vel = 0;   /* real scroll, smoothed scroll, smoothed speed in px/s */
  function loop(t) {
    var dt = last ? Math.min(0.05, (t - last) / 1000) : 0.016; last = t;
    var y = W.scrollY, raw = (y - sy) / dt; sy = y;
    vel = lerp(vel, raw, 1 - Math.exp(-dt * 10));
    ss = lerp(ss, y, 1 - Math.exp(-dt * 14));
    if (Math.abs(ss - y) < 0.2) ss = y;
    for (var i = 0; i < jobs.length; i++) jobs[i](dt, t);
    requestAnimationFrame(loop);
  }
  function pageTop(el) { return el.getBoundingClientRect().top + W.scrollY; }

  /* ---------------- headings: letters in masks ---------------- */
  function split(el) {
    var chars = [];
    el.setAttribute("aria-label", el.textContent.replace(/\s+/g, " ").trim());
    [].slice.call(el.childNodes).forEach(function (n) {
      var frag = doc.createDocumentFragment();
      if (n.nodeType === 3) {
        n.nodeValue.split(/(\s+)/).forEach(function (part) {
          if (!part) return;
          if (/^\s+$/.test(part)) { frag.appendChild(doc.createTextNode(" ")); return; }
          var w = doc.createElement("span"); w.className = "w"; w.setAttribute("aria-hidden", "true");
          for (var i = 0; i < part.length; i++) {
            var c = doc.createElement("span"); c.className = "ch"; c.textContent = part[i];
            w.appendChild(c); chars.push(c);
          }
          frag.appendChild(w);
        });
        el.replaceChild(frag, n);
      }
    });
    el.classList.add("split");
    return chars;
  }

  var h1 = $("h1");
  if (h1 && !still) {
    split(h1).forEach(function (c, i) {
      if (!c.animate) return;
      c.animate([
        { transform: "translate3d(0,112%,0) rotate(14deg)" },
        { transform: "none" }
      ], { duration: 1150, delay: 120 + i * 24, easing: "cubic-bezier(.16,1,.3,1)", fill: "backwards" });
    });
  } else if (h1) h1.classList.add("split");

  var heads = [];
  if (!still) {
    $$(".sidebox h2, .notes h2, #download h2, #questions h2").forEach(function (el) {
      heads.push({ el: el, chars: split(el), top: 0, p: -1, k: 0 });
    });
  }
  function headJob() {
    heads.forEach(function (h) {
      var top = h.top - ss;
      var p = clamp((vh * 0.96 - top) / (vh * 0.42), 0, 1);
      var lean = p > 0 && p < 1 ? clamp(vel / 180, -9, 9) : 0;
      h.k = lerp(h.k, lean, 0.18);
      if (Math.abs(h.k) < 0.02) h.k = 0;
      h.el.style.transform = h.k ? "skewX(" + (-h.k).toFixed(2) + "deg)" : "";
      if (Math.abs(p - h.p) < 0.0005) return;
      h.p = p;
      var n = h.chars.length, spread = 0.55;
      for (var i = 0; i < n; i++) {
        var local = clamp((p - spread * i / Math.max(1, n - 1)) / (1 - spread), 0, 1), e = expo(local);
        h.chars[i].style.transform = e >= 1 ? "" :
          "translate3d(0," + ((1 - e) * 112).toFixed(2) + "%,0) rotate(" + ((1 - e) * 14).toFixed(2) + "deg)";
      }
    });
  }

  /* ---------------- hero: the screenshot settles, the phone drifts ---------------- */
  var pc = $(".pc"), ph = $(".ph"), pcTop = 0, pcH = 1;
  function heroJob() {
    if (!pc) return;
    var reach = Math.max(240, pcTop - vh * 0.1), p = clamp(ss / reach, 0, 1), e = inout(p);
    if (ss > pcTop + pcH + vh) return;  /* far below: leave it where it settled */
    var amp = phone ? 0.5 : 1;
    pc.style.transform = "rotateX(" + ((1 - e) * 16 * amp).toFixed(3) + "deg) scale(" + (0.93 + 0.07 * e).toFixed(4) + ")";
    var q = clamp(ss / (pcTop + pcH * 0.8), 0, 1);
    ph.style.transform = "translate3d(0," + (lerp(110, -50, q) * (phone ? 0.3 : 1)).toFixed(2) + "px,0) rotate(" + ((1 - e) * 7 * amp).toFixed(3) + "deg)";
  }

  /* ---------------- the cassette ---------------- */
  var clipN = 0;
  function cassette(letter) {
    var id = "tw" + (clipN++), k, teeth = "";
    for (k = 0; k < 6; k++) teeth += '<rect x="-1.6" y="-9" width="3.2" height="4" fill="#141210" transform="rotate(' + k * 60 + ')"/>';
    var hub = '<circle r="10" fill="#f6f1e7"/><circle r="4.2" fill="#141210"/>' + teeth;
    return '<svg viewBox="0 0 200 128" aria-hidden="true">' +
      '<defs><clipPath id="' + id + '"><rect x="36" y="46" width="128" height="42" rx="21"/></clipPath></defs>' +
      '<rect x="1" y="1" width="198" height="126" rx="10" fill="#141210"/>' +
      '<rect class="lbl" x="11" y="9" width="178" height="88" rx="5"/>' +
      '<text x="21" y="29" font-family="Space Grotesk,sans-serif" font-weight="700" font-size="15" fill="#141210">Ember</text>' +
      '<text x="179" y="33" text-anchor="end" font-family="Space Grotesk,sans-serif" font-weight="700" font-size="26" fill="#141210">' + letter + "</text>" +
      '<path d="M21 38h120" stroke="#141210" stroke-width="1.2"/>' +
      '<rect x="36" y="46" width="128" height="42" rx="21" fill="#221c18"/>' +
      '<g clip-path="url(#' + id + ')"><circle class="pl" cx="70" cy="67" r="26" fill="#6b4330"/><circle class="pr" cx="130" cy="67" r="12" fill="#6b4330"/></g>' +
      '<rect x="36" y="46" width="128" height="42" rx="21" fill="none" stroke="#141210" stroke-width="2"/>' +
      '<g class="hl" transform="translate(70 67)">' + hub + "</g>" +
      '<g class="hr" transform="translate(130 67)">' + hub + "</g>" +
      '<path d="M46 126 56 104h88l10 22" fill="#221c18"/>' +
      '<circle cx="70" cy="115" r="3.5" fill="#000"/><circle cx="130" cy="115" r="3.5" fill="#000"/>' +
      '<circle cx="9" cy="9" r="2.5" fill="#3a332e"/><circle cx="191" cy="9" r="2.5" fill="#3a332e"/><circle cx="9" cy="119" r="2.5" fill="#3a332e"/><circle cx="191" cy="119" r="2.5" fill="#3a332e"/>' +
      "</svg>";
  }
  var decks = [], app = $("#app");
  $$(".sidebox").forEach(function (box, i) {
    var letterEl = $(".letter", box); if (!letterEl) return;
    var col = doc.createElement("div"); col.className = "lcol";
    box.insertBefore(col, letterEl); col.appendChild(letterEl);
    var deck = doc.createElement("div"); deck.className = "deck"; deck.setAttribute("aria-hidden", "true");
    var flip = i === 1;
    deck.innerHTML = '<div class="tape"><div class="face front">' + cassette(flip ? "B" : "A") + "</div>" +
      (flip ? '<div class="face back">' + cassette("A") + "</div>" : "") + "</div>";
    col.appendChild(deck);
    decks.push({ box: box, tape: $(".tape", deck), flip: flip, top: 0, h: 1, a: 0, b: 0, f: -1,
      pl: $$(".pl", deck), pr: $$(".pr", deck), hl: $$(".hl", deck), hr: $$(".hr", deck) });
  });
  var RMIN = 12, RMAX = 27;
  function deckJob(dt) {
    var playing = app && app.classList.contains("playing");
    decks.forEach(function (d) {
      var rel = d.top - ss;
      if (rel > vh * 1.2 || rel + d.h < -vh * 0.2) return;   /* off screen */
      var prog = clamp((vh * 0.5 - rel) / d.h, 0, 1);
      var rl = Math.sqrt(RMIN * RMIN + (1 - prog) * (RMAX * RMAX - RMIN * RMIN));
      var rr = Math.sqrt(RMIN * RMIN + prog * (RMAX * RMAX - RMIN * RMIN));
      /* tape speed: the music plays it, scrolling winds it (both reels turn the same way) */
      var v = (playing ? 30 : 0) + (still ? 0 : clamp(vel * 0.09, -400, 400));
      d.a += v / rl * dt * 57.3; d.b += v / rr * dt * 57.3;
      d.pl.forEach(function (c) { c.setAttribute("r", rl.toFixed(2)); });
      d.pr.forEach(function (c) { c.setAttribute("r", rr.toFixed(2)); });
      d.hl.forEach(function (g) { g.setAttribute("transform", "translate(70 67) rotate(" + (d.a % 360).toFixed(1) + ")"); });
      d.hr.forEach(function (g) { g.setAttribute("transform", "translate(130 67) rotate(" + (d.b % 360).toFixed(1) + ")"); });
      if (d.flip && !still) {   /* turn the tape over as Side B arrives */
        var f = inout(clamp((vh * 0.92 - rel) / (vh * 0.4), 0, 1));
        if (Math.abs(f - d.f) > 0.0005) {
          d.f = f;
          d.tape.style.transform = f >= 1 ? "" : "rotateY(" + ((1 - f) * -180).toFixed(2) + "deg) translateZ(0)";
        }
      }
    });
  }

  /* ---------------- the page recolours from the cover ---------------- */
  var paper = getComputedStyle(root).getPropertyValue("--paper").trim(), wipe = null;
  function settleWipe() {
    if (!wipe) return;
    root.style.setProperty("--bg", wipe.to);
    if (wipe.anim) wipe.anim.cancel();
    wipe.el.remove(); wipe = null;
  }
  if (W.MutationObserver) new MutationObserver(function () {
    var now = root.style.getPropertyValue("--paper").trim();
    if (!now || now === paper) return;
    var old = paper; paper = now;
    settleWipe();
    if (still || !doc.body.animate) { root.style.setProperty("--bg", now); return; }
    var cv = $("#bcv"), r = cv ? cv.getBoundingClientRect() : null, ww = W.innerWidth;
    var cx = r && r.bottom > 0 && r.top < vh ? r.left + r.width / 2 : ww / 2;
    var cy = r && r.bottom > 0 && r.top < vh ? r.top + r.height / 2 : vh / 2;
    var R = Math.ceil(Math.hypot(Math.max(cx, ww - cx), Math.max(cy, vh - cy))) + 2;
    root.style.setProperty("--bg", old);
    var el = doc.createElement("div"); el.className = "wipe";
    el.style.cssText = "left:" + (cx - R) + "px;top:" + (cy - R) + "px;width:" + 2 * R + "px;height:" + 2 * R + "px;background:" + now;
    doc.body.appendChild(el);
    wipe = { el: el, to: now };
    wipe.anim = el.animate([{ transform: "scale(.02)" }, { transform: "scale(1)" }],
      { duration: phone ? 750 : 950, easing: "cubic-bezier(.76,0,.18,1)", fill: "forwards" });
    wipe.anim.onfinish = settleWipe;
  }).observe(root, { attributes: true, attributeFilter: ["style"] });

  /* ---------------- equalizer and cover glow from the real sound ---------------- */
  var now = $(".bar .now .tx"), barEq = [], an = null, bins = null, lvl = [0, 0, 0, 0, 0], lv = 0;
  if (now) {
    var eqEl = doc.createElement("span"); eqEl.className = "bar-eq"; eqEl.setAttribute("aria-hidden", "true");
    eqEl.innerHTML = "<u></u><u></u><u></u><u></u><u></u>";
    now.parentNode.insertBefore(eqEl, now.nextSibling);
    barEq = $$("u", eqEl);
  }
  W.addEventListener("ember:audio", function (e) {
    try {
      var c = e.detail.ctx; an = c.createAnalyser();
      an.fftSize = 512; an.smoothingTimeConstant = 0.55;
      e.detail.out.connect(an);
      var sink = c.createGain(); sink.gain.value = 0; an.connect(sink); sink.connect(c.destination);
      bins = new Uint8Array(an.frequencyBinCount);
      if (!still) app.classList.add("live");
    } catch (x) { an = null; }
  });
  var BANDS = [[1, 3], [4, 8], [9, 20], [21, 50], [51, 120]], nowNode = $(".bar .now");
  function eqJob(dt) {
    if (!an || still) return;
    var playing = app.classList.contains("playing"), k, i;
    if (playing) an.getByteFrequencyData(bins);
    for (k = 0; k < 5; k++) {
      var s = 0, b = BANDS[k];
      if (playing) { for (i = b[0]; i <= b[1]; i++) s += bins[i]; s = s / (b[1] - b[0] + 1) / 255; s = Math.pow(s, 1.6 - k * 0.15) * (1 + k * 0.35); }
      var target = clamp(s, 0, 1);
      lvl[k] = lerp(lvl[k], target, target > lvl[k] ? 0.6 : 1 - Math.exp(-dt * 9));
      if (barEq[k]) barEq[k].style.transform = "scaleY(" + (0.12 + 0.88 * lvl[k]).toFixed(3) + ")";
    }
    lv = lerp(lv, playing ? clamp(lvl[0] * 1.6, 0, 1) : 0, 0.3);
    nowNode.style.setProperty("--lv", lv.toFixed(3));
    $$(".songs li.on .eq u").forEach(function (u, j) { u.style.transform = "scaleY(" + (0.2 + 0.8 * lvl[j * 2]).toFixed(3) + ")"; });
  }

  /* ---------------- the stats as an old system monitor ---------------- */
  var mons = [], rows = $$(".credits > div");
  function addMon(row, html) { var m = doc.createElement("div"); m.className = "mon"; m.setAttribute("aria-hidden", "true"); m.innerHTML = html; row.appendChild(m); return m; }
  function rnd(a, b) { return a + Math.random() * (b - a); }
  /* Made on: a dual-core CPU history, scrolling like Task Manager */
  if (rows[0]) {
    var N = 24, STEP = 6, grid = "";
    for (var gx = 0; gx <= N + 1; gx++) grid += '<path class="gl" d="M' + gx * 12 + ' 0v30"/>';
    var graph = '<svg viewBox="0 0 120 30" preserveAspectRatio="none"><path class="gl" d="M0 10h120M0 20h120"/><g class="gg">' + grid +
      '</g><g class="gd"><path class="ar"/><path class="ln" vector-effect="non-scaling-stroke"/></g></svg>';
    var m0 = addMon(rows[0], graph + graph);
    $$("svg", m0).forEach(function (svg, c) {
      var data = [], v = 40;
      for (var i = 0; i < N + 2; i++) { v = clamp(v + rnd(-14, 14), 8, 88); data.push(v); }
      mons.push({ type: "cpu", el: svg, data: data, ph: 0, c: c, gg: $(".gg", svg), gd: $(".gd", svg), ln: $(".ln", svg), ar: $(".ar", svg) });
    });
  }
  function drawCpu(m) {
    var d = "", pts = m.data;
    for (var i = 0; i < pts.length; i++) d += (i ? "L" : "M") + (i * 6).toFixed(1) + " " + (30 - pts[i] * 0.3).toFixed(2);
    m.ln.setAttribute("d", d); m.ar.setAttribute("d", d + "L" + (pts.length - 1) * 6 + " 30L0 30Z");
  }
  /* Memory while playing: a RAM meter that stays between 60 and 120 MB, on a 0 to 150 MB scale */
  var ram = null;
  if (rows[1]) {
    var segs = ""; for (var s2 = 0; s2 < 30; s2++) segs += "<i></i>";
    var m1 = addMon(rows[1], '<span class="ram">' + segs + "</span><b>120 MB</b>");
    ram = { type: "ram", segs: $$(".ram i", m1), out: $("b", m1), v: 90, pk: 0, pkT: 0, t: 0 };
    mons.push(ram);
  }
  function drawRam(m, v) {
    var lit = Math.round(v / 5);
    if (lit > m.pk || m.pkT <= 0) { m.pk = lit; m.pkT = 1.2; }
    m.segs.forEach(function (el, i) { el.className = i < lit ? "on" : i === m.pk - 1 ? "pk" : ""; });
    m.out.textContent = ("00" + Math.round(v)).slice(-3) + " MB";
  }
  /* Disk: a defrag map that packs the blocks together once it is on screen */
  var frag = null;
  if (rows[3]) {
    var cells = ""; for (var c3 = 0; c3 < 60; c3++) cells += "<i></i>";
    var m3 = addMon(rows[3], '<span class="frag">' + cells + "</span>");
    var used = [], pool = [];
    for (var u = 0; u < 60; u++) pool.push(u);
    for (u = 0; u < 22; u++) used.push(pool.splice(Math.floor(Math.random() * pool.length), 1)[0]);
    frag = { type: "frag", cells: $$(".frag i", m3), used: {}, t: 0, done: false, go: false };
    used.forEach(function (x) { frag.used[x] = 1; });
    mons.push(frag);
  }
  function drawFrag(m, mv) { m.cells.forEach(function (el, i) { el.className = i === mv ? "mv" : m.used[i] ? "u" : ""; }); }
  function fragStep(m) {   /* move the last block outside the packed run into the first gap */
    var first = -1, lastU = -1, i;
    for (i = 0; i < 60; i++) if (!m.used[i]) { first = i; break; }
    for (i = 59; i >= 0; i--) if (m.used[i]) { lastU = i; break; }
    if (first < 0 || lastU < first) { m.done = true; drawFrag(m, -1); return; }
    delete m.used[lastU]; m.used[first] = 1; drawFrag(m, first);
  }
  var monsOn = false;
  if (still) {   /* final, still states */
    mons.forEach(function (m) {
      if (m.type === "cpu") drawCpu(m);
      if (m.type === "ram") drawRam(m, 120);
      if (m.type === "frag") { while (!m.done) fragStep(m); }
    });
  } else {
    mons.forEach(function (m) { if (m.type === "cpu") drawCpu(m); if (m.type === "ram") drawRam(m, 60); if (m.type === "frag") drawFrag(m, -1); });
    var cr = $(".credits");
    if (cr && W.IntersectionObserver) new IntersectionObserver(function (es) {
      monsOn = es[0].isIntersecting;
      if (monsOn && frag) frag.go = true;
    }, { rootMargin: "0px 0px -15% 0px" }).observe(cr);
  }
  function monJob(dt) {
    if (!monsOn) return;
    mons.forEach(function (m) {
      if (m.type === "cpu") {
        m.ph += dt / 0.32;
        if (m.ph >= 1) {
          m.ph -= 1; m.data.shift();
          var v = m.data[m.data.length - 1] + rnd(-16, 16) + (Math.random() < 0.08 ? 30 : 0);
          m.data.push(clamp(v, 6, 92)); drawCpu(m);
        }
        var x = (-m.ph * 6).toFixed(2);
        m.gd.setAttribute("transform", "translate(" + x + " 0)");
        m.off = ((m.off || 0) + dt / 0.32 * 6) % 12;
        m.gg.setAttribute("transform", "translate(" + (-m.off).toFixed(2) + " 0)");
      } else if (m.type === "ram") {
        m.t -= dt; m.pkT -= dt;
        if (m.t <= 0) {
          m.t = 0.16;
          m.v = clamp(m.v + rnd(-9, 9) + (Math.random() < 0.06 ? 18 : 0), 60, 120);
          drawRam(m, m.v);
        }
      } else if (m.type === "frag" && m.go && !m.done) {
        m.t -= dt;
        if (m.t <= 0) { m.t = 0.07; fragStep(m); }
      }
    });
  }

  /* ---------------- magnetic buttons on a spring ---------------- */
  var mags = [];
  if (finePointer && !still) {
    $$("#main-dl, .os .btn, .cable").forEach(function (el) {
      var m = { el: el, x: 0, y: 0, vx: 0, vy: 0, tx: 0, ty: 0, s: 1, vs: 0, ts: 1, rest: true };
      el.addEventListener("pointermove", function (e) {
        var r = el.getBoundingClientRect();
        m.tx = clamp((e.clientX - (r.left + r.width / 2)) * 0.28, -14, 14);
        m.ty = clamp((e.clientY - (r.top + r.height / 2)) * 0.4, -10, 10);
        m.rest = false;
      });
      el.addEventListener("pointerleave", function () { m.tx = m.ty = 0; m.ts = 1; });
      el.addEventListener("pointerdown", function () { m.ts = 0.94; m.rest = false; });
      el.addEventListener("pointerup", function () { m.ts = 1; });
      mags.push(m);
    });
  }
  function magJob(dt) {
    mags.forEach(function (m) {
      if (m.rest) return;
      var k = 260, c = 17;   /* stiffness and damping: a small overshoot when it lets go */
      m.vx += (k * (m.tx - m.x) - c * m.vx) * dt; m.x += m.vx * dt;
      m.vy += (k * (m.ty - m.y) - c * m.vy) * dt; m.y += m.vy * dt;
      m.vs += (600 * (m.ts - m.s) - 26 * m.vs) * dt; m.s += m.vs * dt;
      if (Math.abs(m.x - m.tx) + Math.abs(m.y - m.ty) + Math.abs(m.vx) + Math.abs(m.vy) < 0.02 && Math.abs(m.s - m.ts) < 0.001 && !m.tx && !m.ty && m.ts === 1) {
        m.rest = true; m.x = m.y = 0; m.s = 1; m.el.style.transform = ""; return;
      }
      m.el.style.transform = "translate3d(" + m.x.toFixed(2) + "px," + m.y.toFixed(2) + "px,0) scale(" + m.s.toFixed(4) + ")";
    });
  }

  /* ---------------- positions, and start ---------------- */
  function layout() {
    measure();
    var y = W.scrollY;
    heads.forEach(function (h) { h.top = h.el.getBoundingClientRect().top + y; h.p = -1; });
    if (pc) { var t = pc.style.transform; pc.style.transform = ""; pcTop = pageTop(pc); pcH = pc.offsetHeight; pc.style.transform = t; }
    decks.forEach(function (d) { d.top = pageTop(d.box); d.h = Math.max(1, d.box.offsetHeight); });
  }
  layout();
  W.addEventListener("resize", layout);
  W.addEventListener("load", layout);
  if (W.ResizeObserver) new W.ResizeObserver(function () { layout(); }).observe(doc.body);

  if (!still) jobs.push(heroJob, headJob, monJob, magJob);
  jobs.push(deckJob, eqJob);   /* with reduced motion these only draw their still state */
  if (still) { deckJob(0); return; }
  requestAnimationFrame(loop);
})();
