/* Small page animations: sections fade up as they scroll in, the stats count up,
   the download cards come in one after another, and nav links scroll smoothly.
   Nothing here runs when the visitor asks for reduced motion, and all text stays as written. */
(function () {
  "use strict";
  var still = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var root = document.documentElement;

  /* a little moving equalizer in the player bar; CSS only animates it while a song plays */
  var now = document.querySelector(".bar .now .tx");
  if (now) {
    var eq = document.createElement("span");
    eq.className = "bar-eq"; eq.setAttribute("aria-hidden", "true");
    eq.innerHTML = "<u></u><u></u><u></u><u></u>";
    now.parentNode.insertBefore(eq, now.nextSibling);
  }

  if (still || !("IntersectionObserver" in window)) return;

  /* ---------- fade up on scroll ---------- */
  var groups = [
    [".sides .sidebox", 0], [".trk", 0.05], [".under", 0], [".stage", 0],
    [".notes h2, .story p, .credits div", 0.07],
    ["#download h2", 0], [".dl .os", 0.09], [".pair > section", 0.1], [".src", 0], ["footer", 0]
  ];
  var items = [];
  groups.forEach(function (g) {
    /* go in the order they show on screen: the card for this visitor's system is moved first with CSS order */
    var list = [].slice.call(document.querySelectorAll(g[0])).map(function (el, i) {
      return { el: el, i: i, o: parseInt(getComputedStyle(el).order, 10) || 0 };
    }).sort(function (a, b) { return a.o - b.o || a.i - b.i; }).map(function (x) { return x.el; }), parentSeen = [];
    list.forEach(function (el) {
      /* stagger among siblings that share a parent, so each group starts from 0 */
      var p = el.parentNode, k = parentSeen.indexOf(p), n;
      if (k < 0) { parentSeen.push(p); p.__n = 0; }
      n = p.__n++;
      if (g[1]) el.style.setProperty("--d", Math.min(n * g[1], 0.5) + "s");
      el.classList.add("rv");
      items.push(el);
    });
  });
  root.classList.add("js-anim");

  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (!e.isIntersecting) return;
      e.target.classList.add("in");
      io.unobserve(e.target);
      var done = function () { e.target.style.removeProperty("--d"); e.target.removeEventListener("transitionend", done); };
      e.target.addEventListener("transitionend", done);
    });
  }, { rootMargin: "0px 0px -8% 0px", threshold: 0.12 });
  items.forEach(function (el) { io.observe(el); });

  /* ---------- count the stats up (only numbers of 10 and more, like 60, 120 and 150) ---------- */
  function countUp(dd) {
    var nodes = [], w = document.createTreeWalker(dd, NodeFilter.SHOW_TEXT, null), t;
    while ((t = w.nextNode())) if (/\b\d{2,}\b/.test(t.nodeValue)) nodes.push({ n: t, text: t.nodeValue });
    if (!nodes.length) return;
    var start = null, len = 1100;
    nodes.forEach(function (o) { o.n.nodeValue = o.text.replace(/\b\d{2,}\b/g, "0"); });
    function frame(ts) {
      if (start === null) start = ts;
      var p = Math.min(1, (ts - start) / len), e = 1 - Math.pow(1 - p, 3);
      nodes.forEach(function (o) {
        o.n.nodeValue = p < 1 ? o.text.replace(/\b\d{2,}\b/g, function (m) { return Math.round(+m * e); }) : o.text;
      });
      if (p < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }
  var sio = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (!e.isIntersecting) return;
      sio.unobserve(e.target);
      countUp(e.target);
    });
  }, { rootMargin: "0px 0px -8% 0px", threshold: 0.12 });
  [].forEach.call(document.querySelectorAll(".credits dd"), function (dd) { sio.observe(dd); });

  /* ---------- smooth scroll for links to a place on this page ---------- */
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest && ev.target.closest('a[href^="#"]');
    if (!a || ev.defaultPrevented || ev.button || ev.metaKey || ev.ctrlKey || ev.shiftKey) return;
    var id = a.getAttribute("href").slice(1), to = id && document.getElementById(id);
    if (!to) return;
    ev.preventDefault();
    to.scrollIntoView({ behavior: "smooth", block: "start" });
    if (history.pushState) history.pushState(null, "", "#" + id);
  });
})();
