/* The small Ember on the home page.
   The songs, words and covers are made up for this page. There are no audio files:
   each song is a few patterns that Web Audio plays while you listen. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };

  /* ---------- the songs ----------
     prog: one chord per bar, as notes above `key` (a MIDI note).
     bass, lead: 16 steps per bar; a number picks a note of the chord, "." is a rest.
     kick, snare, hat: 16 steps, "x" hits. */
  var MIN = [0, 3, 7, 10], MAJ = [0, 4, 7, 11], SUS = [0, 5, 7, 12];
  function ch(root, kind) { return kind.map(function (n) { return n + root; }); }
  var SONGS = [
    { t: "Fan Noise", a: "The Celerons", paper: "#ff6a1a", dark: "#2a1650", saved: true,
      bpm: 104, bars: 24, key: 45, pad: "sawtooth", voice: "square",
      prog: [ch(0, MIN), ch(8, MAJ), ch(3, MAJ), ch(10, MAJ)],
      bass: "0..0..0.0..0..2.", lead: "0.2.3.2.1.2.3...",
      kick: "x...x...x...x...", snare: "....x.......x...", hat: "..x...x...x...x.",
      words: ["Two cores and a cooling fan", "Doing everything they can", "The desk is warm, the night is long",
        "And nothing stutters in this song", "Two cores and a cooling fan", "Older than my favourite band"] },
    { t: "Four Gigs of Rain", a: "Low Memory", paper: "#7db9ff", dark: "#10275c", saved: false,
      bpm: 76, bars: 16, key: 50, pad: "triangle", voice: "sine",
      prog: [ch(0, MIN), ch(5, MIN), ch(8, MAJ), ch(3, MAJ)],
      bass: "0.......0.....2.", lead: "3...2...1...2.3.",
      kick: "x......x..x.....", snare: "....x.......x...", hat: "x.x.x.x.x.x.x.x.",
      words: ["Rain on the window, one tab open", "I closed all of the rest", "Four gigs of weather, softly spoken",
        "Doing its quiet best", "Let it come down, let it come down", "I've got room for one more song"] },
    { t: "Dial-Up Lullaby", a: "Modem Kids", paper: "#ffc42e", dark: "#7a1f12", saved: true,
      bpm: 88, bars: 20, key: 48, pad: "triangle", voice: "triangle",
      prog: [ch(0, MAJ), ch(9, MIN), ch(5, MAJ), ch(7, SUS)],
      bass: "0...2...0...2...", lead: "0.1.2.3.2.1.2.1.",
      kick: "x.......x.......", snare: "........x.......", hat: "....x.......x...",
      words: ["Hush now, the phone line is singing", "Nobody pick up the phone", "One little bit at a time, it's bringing",
        "Everything we've ever known", "Sleep while the picture is loading", "It'll be here when you're grown"] },
    { t: "Safely Remove", a: "Eject Button", paper: "#ff93b9", dark: "#4a0f3f", saved: false,
      bpm: 118, bars: 28, key: 43, pad: "sawtooth", voice: "sawtooth",
      prog: [ch(0, MIN), ch(3, MAJ), ch(8, MAJ), ch(7, SUS)],
      bass: "0.0.0.0.0.0.0.2.", lead: "0..2..3.0..2..1.",
      kick: "x...x...x...x...", snare: "....x.......x..x", hat: "..x...x...x...x.",
      words: ["You said it was safe to remove me", "You didn't even wait for the sound", "I was still writing you something",
        "When you pulled the connection out", "Next time, just click on the icon", "Next time, just let me wind down"] },
    { t: "Airplane Mode", a: "Nobody Online", paper: "#62d2a2", dark: "#0d3b42", saved: true,
      bpm: 92, bars: 20, key: 52, pad: "triangle", voice: "sine",
      prog: [ch(0, MAJ), ch(5, MAJ), ch(9, MIN), ch(7, SUS)],
      bass: "0..0....0..0..2.", lead: "2...3.2.1...0.1.",
      kick: "x.....x.x.......", snare: "....x.......x...", hat: "x.xxx.x.x.xxx.x.",
      words: ["No bars over the mountains", "No little dot by my name", "Everything I love is downloaded",
        "So it sounds just the same", "Nobody online, and I'm fine", "Nobody online, and I'm fine"] },
    { t: "Defrag at Midnight", a: "Blue Squares", paper: "#b7a3ff", dark: "#25145e", saved: false,
      bpm: 110, bars: 24, key: 47, pad: "sawtooth", voice: "square",
      prog: [ch(0, MIN), ch(10, MAJ), ch(8, MAJ), ch(10, MAJ)],
      bass: "0...0.0...0.0.0.", lead: "3.2.1.0.3.2.1.2.",
      kick: "x...x...x...x..x", snare: "....x.......x...", hat: "x.x.x.xxx.x.x.x.",
      words: ["Little blue squares in a row", "Moving the pieces around", "Nothing to do but to watch them go",
        "One at a time, settle down", "Everything's back where it started", "Everything's easier found"] }
  ];
  SONGS.forEach(function (s, i) {
    s.id = i; s.step = 60 / s.bpm / 4; s.len = s.bars * 16 * s.step; s.liked = i === 2;
    var from = s.len * 0.07, gap = s.len * 0.9 / s.words.length;
    s.at = s.words.map(function (_, k) { return from + k * gap; });
  });

  /* ---------- covers: two inks printed over each other ---------- */
  function cover(s) {
    var a = s.paper, b = s.dark, x = "", k;
    if (s.id === 0) {
      for (k = 0; k < 7; k++) x += '<path d="M50 50C46 24 64 6 88 14 86 34 72 48 50 50z" fill="' + a + '" transform="rotate(' + k * 51.43 + ' 50 50)"/>';
      x += '<circle cx="50" cy="50" r="12" fill="' + b + '"/><circle cx="50" cy="50" r="46" fill="none" stroke="' + b + '" stroke-width="3"/>';
    } else if (s.id === 1) {
      x = '<path d="M22 100V46a28 28 0 0 1 56 0v54z" fill="' + b + '"/>';
      for (k = 0; k < 11; k++) x += '<path d="M' + k * 13 + ' ' + (k % 2 ? -6 : 8) + 'l-26 ' + (k % 3 ? 74 : 96) + '" stroke="' + a + '" stroke-width="5"/>';
    } else if (s.id === 2) {
      for (k = 0; k < 6; k++) x += '<circle cx="14" cy="88" r="' + (12 + k * 15) + '" fill="none" stroke="' + (k % 2 ? b : a) + '" stroke-width="8"/>';
    } else if (s.id === 3) {
      x = '<circle cx="50" cy="44" r="38" fill="' + a + '"/><path d="M50 14 86 66H14zM14 76h72v12H14z" fill="' + b + '"/>';
    } else if (s.id === 4) {
      x = '<circle cx="58" cy="40" r="27" fill="' + a + '"/>';
      for (k = 0; k < 6; k++) x += '<path d="M0 ' + (52 + k * 9) + 'h100v' + (1.5 + k * 1.2) + 'H0z" fill="' + b + '"/>';
    } else {
      var map = "1110112011201110021101201110111201200110011100200101000000100000";
      for (k = 0; k < 64; k++) if (map[k] !== "0") x += '<rect x="' + (k % 8 * 11.5 + 5) + '" y="' + ((k >> 3) * 11.5 + 5) + '" width="9.5" height="9.5" fill="' + (map[k] === "1" ? a : b) + '"/>';
    }
    return '<svg viewBox="0 0 100 100" aria-hidden="true"><path d="M0 0h100v100H0z" fill="#f3ecdf"/><g class="print">' + x + "</g></svg>";
  }

  /* ---------- sound ---------- */
  var ctx = null, out = null, bus = null, noise = null, volume = 0.6, muted = false;
  function sound() {
    if (ctx) return;
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    try { ctx = new AC(); } catch (e) { ctx = null; return; }
    out = ctx.createGain();
    out.gain.value = muted ? 0 : volume * volume;
    var comp = ctx.createDynamicsCompressor();
    out.connect(comp); comp.connect(ctx.destination);
    /* motion.js listens for this to drive the equalizer from the real sound */
    try { window.dispatchEvent(new CustomEvent("ember:audio", { detail: { ctx: ctx, out: out } })); } catch (e) {}
    noise = ctx.createBuffer(1, ctx.sampleRate / 4, ctx.sampleRate);
    var d = noise.getChannelData(0);
    for (var i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  }
  function loud() { if (out) out.gain.setTargetAtTime(muted ? 0 : volume * volume, ctx.currentTime, 0.02); }
  function hz(n) { return 440 * Math.pow(2, (n - 69) / 12); }
  function note(type, n, when, len, vol, cut) {
    var o = ctx.createOscillator(), g = ctx.createGain(), f = ctx.createBiquadFilter();
    o.type = type; o.frequency.value = hz(n);
    f.type = "lowpass"; f.frequency.value = cut;
    g.gain.setValueAtTime(0, when);
    g.gain.linearRampToValueAtTime(vol, when + Math.min(0.02, len / 4));
    g.gain.exponentialRampToValueAtTime(0.0008, when + len);
    o.connect(f); f.connect(g); g.connect(bus);
    o.start(when); o.stop(when + len + 0.02);
  }
  function hit(when, len, vol, cut) {
    var b = ctx.createBufferSource(), g = ctx.createGain(), f = ctx.createBiquadFilter();
    b.buffer = noise; f.type = "highpass"; f.frequency.value = cut;
    g.gain.setValueAtTime(vol, when); g.gain.exponentialRampToValueAtTime(0.0008, when + len);
    b.connect(f); f.connect(g); g.connect(bus); b.start(when); b.stop(when + len);
  }
  function kick(when) {
    var o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.setValueAtTime(130, when); o.frequency.exponentialRampToValueAtTime(42, when + 0.12);
    g.gain.setValueAtTime(0.55, when); g.gain.exponentialRampToValueAtTime(0.0008, when + 0.26);
    o.connect(g); g.connect(bus); o.start(when); o.stop(when + 0.28);
  }
  function sing(s, n, when) {
    var bar = n >> 4, k = n & 15, c = s.prog[bar % s.prog.length], last = bar === s.bars - 1;
    var drums = bar >= 2 && !last && bar % 8 !== 7, soft = s.voice === "sine" || s.voice === "triangle";
    if (k === 0) c.forEach(function (x) { note(s.pad, s.key + 12 + x, when, s.step * 15.5, 0.05, 900); });
    if (s.bass[k] !== "." && bar >= 1 && !last) note("triangle", s.key - 12 + c[+s.bass[k]], when, s.step * 2.2, 0.3, 700);
    if (s.lead[k] !== "." && bar >= 4 && !last && bar % 8 < 6) note(s.voice, s.key + 24 + c[+s.lead[k]], when, s.step * 2.6, soft ? 0.11 : 0.045, 2200);
    if (drums && s.kick[k] === "x") kick(when);
    if (drums && s.snare[k] === "x") hit(when, 0.14, 0.2, 1400);
    if ((drums || bar === 1) && s.hat[k] === "x") hit(when, 0.04, 0.07, 7000);
  }

  /* ---------- playing ---------- */
  var cur = SONGS[0], playing = false, pos = 0, zero = 0, stepAt = 0, feed = 0;
  var queue = SONGS.slice(), before = null, shuffled = false, repeat = 0, offline = false, tab = "lyrics";
  function clock() { return ctx ? ctx.currentTime : performance.now() / 1000; }
  function where() { return playing ? Math.max(0, Math.min(cur.len, clock() - zero)) : pos; }
  function can(s) { return !offline || s.saved; }
  function hush() {
    if (!bus) return;
    var b = bus; bus = null;
    b.gain.setTargetAtTime(0, ctx.currentTime, 0.015);
    setTimeout(function () { b.disconnect(); }, 150);
  }
  function start(from) {
    hush();
    zero = clock() + 0.05 - from;
    stepAt = Math.ceil(from / cur.step - 0.001);
    if (ctx) { bus = ctx.createGain(); bus.connect(out); }
    playing = true;
  }
  function feedNotes() {          /* a little ahead, so a busy page doesn't make it stumble */
    if (!playing || !bus) return;
    var until = ctx.currentTime + (document.hidden ? 1.6 : 0.45), end = cur.bars * 16;
    while (stepAt < end && zero + stepAt * cur.step < until) {
      var when = zero + stepAt * cur.step;
      if (when > ctx.currentTime - 0.02) sing(cur, stepAt, Math.max(when, ctx.currentTime));
      stepAt++;
    }
  }
  function choose(s) { cur = s; pos = 0; dress(); panel(); }
  function play(s, from) {
    sound();
    if (ctx && ctx.state === "suspended") ctx.resume();
    if (s && s !== cur) { playing = false; choose(s); }
    start(from == null ? (pos >= cur.len - 0.1 ? 0 : pos) : from);
    feedNotes();
    if (!feed) feed = setInterval(beat, 150);
    marks(); tick();
  }
  function pause() {
    pos = where(); playing = false; hush();
    clearInterval(feed); feed = 0;
    marks(); tick();
  }
  function seek(to) { pos = to; if (playing) { start(to); feedNotes(); } tick(); }
  function step(d, auto) {
    var i = queue.indexOf(cur), n = queue.length;
    if (auto && repeat === 2 && can(cur)) return play(cur, 0);
    if (d < 0 && where() > 3) return seek(0);
    for (var k = 1; k < n; k++) {
      var j = i + d * k;
      if (auto && !repeat && j >= n) break;
      var s = queue[(j + n) % n];
      if (can(s)) return playing ? play(s, 0) : choose(s);
    }
    if (auto && repeat && can(cur)) return play(cur, 0);
    if (auto) { pause(); pos = 0; tick(); }
  }
  function beat() {
    if (where() >= cur.len) return step(1, true);
    feedNotes(); tick();
  }

  /* ---------- drawing ---------- */
  function icon(el, name) { el.querySelector("use").setAttribute("href", "#" + name); }
  function press(el, on) { el.setAttribute("aria-pressed", on ? "true" : "false"); }
  function fill(el, share) { el.style.setProperty("--v", share * 100 + "%"); }
  function clockText(t) { t = Math.floor(t + 0.05); return Math.floor(t / 60) + ":" + ("0" + t % 60).slice(-2); }
  function mix(a, b, t) {
    return "#" + [1, 3, 5].map(function (i) {
      var x = parseInt(a.substr(i, 2), 16), y = parseInt(b.substr(i, 2), 16);
      return ("0" + Math.round(x + (y - x) * t).toString(16)).slice(-2);
    }).join("");
  }
  function pick(s, more) {
    return '<button class="pick"><span class="cv">' + cover(s) + more + '</span><span class="tx"><b>' + s.t + "</b><i>" + s.a + "</i></span></button>";
  }

  var list = $("songs"), body = $("sidebody"), app = $("app"), toastJob = 0, line = -1, held = false, dragged = null;
  SONGS.forEach(function (s) {
    var li = document.createElement("li");
    li.innerHTML = pick(s, '<span class="eq"><u></u><u></u><u></u></span>') +
      '<button class="ib save"><svg class="i"><use href="#down"/></svg></button><span class="time">' + clockText(s.len) + "</span>";
    li.querySelector(".pick").onclick = function () {
      if (s === cur && playing) pause(); else if (can(s)) play(s); else say("“" + s.t + "” isn't saved");
    };
    li.querySelector(".save").onclick = function () {
      if (offline && !s.saved) return say("You need internet to download");
      if (offline && s === cur) return say("That one is playing right now");
      s.saved = !s.saved;
      say(s.saved ? "“" + s.t + "” is downloaded" : "Removed the download");
      marks(); if (tab === "queue") panel();
    };
    s.li = li; list.appendChild(li);
  });

  function say(text, stay, good) {
    var t = $("toast"); t.textContent = text; t.className = "toast show" + (good ? " good" : "");
    clearTimeout(toastJob);
    if (!stay) toastJob = setTimeout(function () { if (offline) away(); else t.className = "toast"; }, 1900);
  }
  function away() { say("You're offline. Playing your saved songs.", true); }

  function marks() {              /* what's on, saved and liked */
    SONGS.forEach(function (s) {
      s.li.className = (s === cur ? "on" : "") + (can(s) ? "" : " off");
      var b = s.li.querySelector(".save");
      icon(b, s.saved ? "check" : "down");
      b.setAttribute("aria-label", (s.saved ? "Remove the download of " : "Download ") + s.t);
    });
    app.classList.toggle("playing", playing);
    [["pp", "Play"], ["playall", "Play the EP"]].forEach(function (x) {
      icon($(x[0]), playing ? "pause" : "play"); $(x[0]).setAttribute("aria-label", playing ? "Pause" : x[1]);
    });
    press($("like"), cur.liked); icon($("like"), cur.liked ? "heartf" : "heart");
    press($("shuf"), shuffled);
    press($("rep"), repeat > 0); icon($("rep"), repeat === 2 ? "repeat1" : "repeat");
    $("rep").setAttribute("aria-label", "Repeat: " + ["off", "all", "one"][repeat]);
    var open = body.offsetParent !== null;
    press($("t-lyr"), tab === "lyrics"); press($("t-next"), tab === "queue");
    press($("lyrb"), open && tab === "lyrics"); press($("qb"), open && tab === "queue");
  }

  function dress() {              /* the page and the player take the song's colour */
    var r = document.documentElement.style, p = cur.paper;
    r.setProperty("--paper", p);
    r.setProperty("--win", mix("#0f0d0c", p, 0.13));
    r.setProperty("--panel", mix("#181513", p, 0.13));
    r.setProperty("--sel", mix("#26221f", p, 0.2));
    r.setProperty("--hot", mix(p, "#ffffff", 0.18));
    document.querySelector('meta[name="theme-color"]').content = p;
    $("head").style.background = "linear-gradient(" + mix("#181513", p, 0.45) + "," + mix("#181513", p, 0.13) + ")";
    $("hcv").innerHTML = $("bcv").innerHTML = cover(cur);
    $("bt").textContent = cur.t; $("ba").textContent = cur.a;
    $("t1").textContent = clockText(cur.len);
  }

  function lyrics() {
    var box = document.createElement("div"); box.className = "lyr";
    cur.words.forEach(function (w, k) {
      var b = document.createElement("button");
      b.textContent = w; b.onclick = function () { play(null, cur.at[k]); };
      box.appendChild(b);
    });
    return box;
  }
  function upNext() {
    var ul = document.createElement("ul"), rest = queue.slice(queue.indexOf(cur) + 1);
    ul.className = "next";
    if (!rest.length) ul.innerHTML = '<li class="none dim">That was the last song. The real Ember would carry on with similar ones.</li>';
    rest.forEach(function (s) {
      var li = document.createElement("li");
      li.draggable = true; li.className = can(s) ? "" : "off";
      li.innerHTML = pick(s, "") + '<span class="grip"><svg class="i"><use href="#grip"/></svg></span>';
      li.querySelector(".pick").onclick = function () { if (can(s)) play(s, 0); else say("“" + s.t + "” isn't saved"); };
      li.ondragstart = function (e) { e.dataTransfer.setData("text/plain", s.t); e.dataTransfer.effectAllowed = "move"; dragged = s; };
      li.ondragover = function (e) { if (dragged && dragged !== s) { e.preventDefault(); li.classList.add("over"); } };
      li.ondragleave = function () { li.classList.remove("over"); };
      li.ondragend = function () { dragged = null; };
      li.ondrop = function (e) {
        e.preventDefault();
        var from = queue.indexOf(dragged), to = queue.indexOf(s);
        if (from < 0 || from === to) return;
        queue.splice(from, 1); queue.splice(to, 0, dragged); dragged = null; panel();
      };
      ul.appendChild(li);
    });
    return ul;
  }
  function panel() {
    body.textContent = ""; line = -2;
    body.appendChild(tab === "lyrics" ? lyrics() : upNext());
    body.scrollTop = 0;
    marks(); tick();
  }

  function tick() {
    var t = where();
    if (!held) { $("seek").value = t / cur.len * 1000; fill($("seek"), t / cur.len); $("t0").textContent = clockText(t); }
    if (tab !== "lyrics") return;
    var now = -1;
    cur.at.forEach(function (x, k) { if (t >= x - 0.06) now = k; });
    if (now === line) return;
    line = now;
    [].forEach.call(body.querySelectorAll(".lyr button"), function (b, k) {
      b.className = k === now ? "at" : k < now ? "sung" : "";
      if (k === now) body.scrollTop = Math.max(0, b.offsetTop - body.clientHeight / 2 + b.offsetHeight);
    });
  }

  function show(name, toggle) {   /* on a phone the panel takes the list's place */
    app.classList.toggle("showside", !(toggle && tab === name && app.classList.contains("showside")));
    tab = name; panel();
  }
  function setShuffle(on) {
    shuffled = on;
    if (on) {
      before = before || queue.slice();
      var rest = queue.filter(function (s) { return s !== cur; });
      for (var i = rest.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)), x = rest[i]; rest[i] = rest[j]; rest[j] = x; }
      queue = [cur].concat(rest);
    } else { queue = before; before = null; }
    marks(); if (tab === "queue") panel();
  }
  function setOffline(on) {
    offline = on;
    press($("cable"), on); $("cable").textContent = on ? "Plug it back in" : "Pull the internet cable";
    if (on) { away(); if (!can(cur)) step(1); } else say("Back online", false, true);
    marks(); if (tab === "queue") panel();
  }

  /* ---------- buttons ---------- */
  $("pp").onclick = $("playall").onclick = function () { if (playing) pause(); else play(); };
  $("nextb").onclick = function () { step(1); };
  $("prevb").onclick = function () { step(-1); };
  $("like").onclick = function () { cur.liked = !cur.liked; marks(); };
  $("shuf").onclick = function () { setShuffle(!shuffled); };
  $("rep").onclick = function () { repeat = (repeat + 1) % 3; marks(); };
  $("lyrb").onclick = function () { show("lyrics", true); };
  $("qb").onclick = function () { show("queue", true); };
  $("t-lyr").onclick = function () { show("lyrics"); };
  $("t-next").onclick = function () { show("queue"); };
  $("cable").onclick = function () { setOffline(!offline); };
  $("seek").oninput = function () { held = true; fill(this, this.value / 1000); $("t0").textContent = clockText(this.value / 1000 * cur.len); };
  $("seek").onchange = function () { held = false; seek(Math.min(this.value / 1000 * cur.len, cur.len - 0.3)); };
  $("volume").oninput = function () { volume = this.value / 100; muted = false; fill(this, volume); press($("muteb"), false); icon($("muteb"), volume ? "vol" : "mute"); loud(); };
  $("muteb").onclick = function () { muted = !muted; press(this, muted); icon(this, muted ? "mute" : "vol"); loud(); };
  [].forEach.call(document.querySelectorAll("[data-show]"), function (b) {
    b.onclick = function () {
      var what = b.getAttribute("data-show");
      $("player").scrollIntoView({ block: "center" });
      if (what === "lyrics") { show("lyrics"); if (!playing) play(); }
      if (what === "queue") show("queue");
      if (what === "shuffle") { show("queue"); setShuffle(true); }
      if (what === "colour") step(1);
      if (what === "offline") { show("queue"); setOffline(true); }
    };
  });

  fill($("volume"), volume);
  dress(); panel();
})();
