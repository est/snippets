(() => {
  "use strict";

  const NS = "http://www.w3.org/2000/svg";
  const ASSETS = window.CHAR_ASSETS || {};
  const RECORDS = window.WATCH_RECORDS || [];
  const INITIAL = Math.min(window.INITIAL_VISIBLE || 3, RECORDS.length);
  const BASELINE = 690;
  const VIEW_H = 760;

  const $ = (sel) => document.querySelector(sel);

  const stage = $("#stage");
  const defs = $("#stage-defs");
  const deco = $("#deco");
  const shadows = $("#shadows");
  const charLayer = $("#chars");
  const badges = $("#badges");
  const wall = $(".wall");
  const viewport = $("#viewport");
  const countEl = $("#count");
  const totalEl = $("#total");
  const pipsEl = $("#pips");
  const tip = $("#tip");
  const addBtn = $("#add");
  const fillBtn = $("#fill");
  const resetBtn = $("#reset");
  const noteEl = $("#note");
  const scrim = $("#scrim");
  const ticket = $("#ticket");

  const clips = new Map();
  let current = 0;
  let hovered = null;
  let isFilling = false;
  let runId = 0;
  let newTimer = 0;
  let resizeTimer = 0;
  let lastFocus = null;

  function svg(tag, attrs) {
    const el = document.createElementNS(NS, tag);
    if (attrs) {
      for (const key of Object.keys(attrs)) el.setAttribute(key, attrs[key]);
    }
    return el;
  }

  function buildPips() {
    pipsEl.replaceChildren();
    RECORDS.forEach((rec, i) => {
      const pip = document.createElement("span");
      pip.className = "pip";
      pip.dataset.index = String(i);
      pip.title = rec.name + " · " + rec.work;
      pipsEl.appendChild(pip);
    });
  }

  function neededWidth() {
    let right = 940;
    for (let i = 0; i < current; i++) {
      const rec = RECORDS[i];
      const asset = ASSETS[rec.id];
      if (!asset) continue;
      const w = (asset.w / asset.h) * rec.slot.h;
      right = Math.max(right, rec.slot.cx + w / 2);
    }
    return right + 170;
  }

  function drawDeco(W) {
    deco.replaceChildren();

    const beams = [
      { x: W * 0.34, w: W * 0.1, o: 0.055 },
      { x: W * 0.62, w: W * 0.13, o: 0.04 }
    ];
    for (const b of beams) {
      deco.appendChild(svg("polygon", {
        points: [
          b.x + " 0",
          (b.x + b.w) + " 0",
          (b.x + b.w * 2.1) + " " + BASELINE,
          (b.x - b.w * 0.4) + " " + BASELINE
        ].join(" "),
        fill: "url(#beamGrad)",
        opacity: b.o
      }));
    }

    let seed = 20260214;
    const rnd = () => {
      seed = (seed * 16807) % 2147483647;
      return seed / 2147483647;
    };
    for (let i = 0; i < 130; i++) {
      const x = rnd() * W;
      const y = 24 + rnd() * (BASELINE - 120);
      const r = 0.55 + rnd() * 1.5;
      deco.appendChild(svg("circle", {
        cx: x.toFixed(1),
        cy: y.toFixed(1),
        r: r.toFixed(2),
        fill: "#f2e6ca",
        opacity: (0.07 + rnd() * 0.42).toFixed(2)
      }));
    }

    deco.appendChild(svg("ellipse", {
      cx: W / 2,
      cy: BASELINE + 26,
      rx: W * 0.46,
      ry: 108,
      fill: "url(#floorGlow)"
    }));
    deco.appendChild(svg("line", {
      x1: 36,
      y1: BASELINE + 8,
      x2: Math.max(36, W - 36),
      y2: BASELINE + 8,
      stroke: "#e6d3a4",
      "stroke-opacity": "0.16",
      "stroke-dasharray": "1 7"
    }));
  }

  function refreshSize() {
    const W = Math.round(neededWidth());
    stage.setAttribute("viewBox", "0 0 " + W + " " + VIEW_H);
    const displayH = Math.max(340, Math.min(620, window.innerHeight * 0.62));
    stage.style.height = displayH + "px";
    stage.style.width = ((W * displayH) / VIEW_H).toFixed(2) + "px";
    drawDeco(W);
  }

  function insertByZ(node, z) {
    const nodes = Array.from(charLayer.querySelectorAll(".char"));
    const before = nodes.find((n) => Number(n.dataset.z) > z);
    if (before) charLayer.insertBefore(node, before);
    else charLayer.appendChild(node);
  }

  function restoreOrder() {
    const nodes = Array.from(charLayer.querySelectorAll(".char"));
    nodes.sort((a, b) => Number(a.dataset.z) - Number(b.dataset.z));
    for (const node of nodes) charLayer.appendChild(node);
  }

  function showTip(node, rec) {
    const rect = node.getBoundingClientRect();
    tip.replaceChildren();

    const strong = document.createElement("strong");
    strong.textContent = rec.name;
    const meta = document.createElement("span");
    const dot = document.createElement("i");
    dot.className = "accent-dot";
    dot.style.background = rec.accent;
    meta.append(dot, document.createTextNode(rec.work + " · " + rec.year));

    tip.append(strong, meta);
    tip.style.left = Math.max(96, Math.min(window.innerWidth - 96, rect.left + rect.width / 2)) + "px";
    tip.style.top = Math.max(86, rect.top + 12) + "px";
    tip.classList.add("show");
  }

  function hideTip() {
    tip.classList.remove("show");
  }

  function hoverOn(node, rec, raise) {
    if (hovered === node) return;
    if (hovered) hovered.classList.remove("is-hover");
    hovered = node;
    node.classList.add("is-hover");
    stage.classList.add("has-hover");
    if (raise) charLayer.appendChild(node);
    showTip(node, rec);
  }

  function hoverOff(node) {
    if (hovered !== node) return;
    node.classList.remove("is-hover");
    stage.classList.remove("has-hover");
    hovered = null;
    hideTip();
    restoreOrder();
  }

  function openTicket(rec) {
    lastFocus = document.activeElement;
    hideTip();

    ticket.style.setProperty("--ticket-accent", rec.accent);
    $("#t-mark").textContent = rec.mark;
    $("#t-name").textContent = rec.name;
    $("#t-role").textContent = rec.role;
    $("#t-work").textContent = "《" + rec.work + "》";
    $("#t-sub").textContent = [rec.year, rec.kind].join(" · ");
    $("#t-rating").textContent = Number(rec.rating).toFixed(1);
    $("#t-date").textContent = rec.date;
    $("#t-venue").textContent = rec.venue;
    $("#t-kind").textContent = rec.kind;
    $("#t-year").textContent = String(rec.year);
    $("#t-memo").textContent = rec.memo;
    $("#t-no").textContent = "NO." + String(RECORDS.indexOf(rec) + 1).padStart(3, "0");

    const tags = $("#t-tags");
    tags.replaceChildren();
    for (const tag of rec.tags) {
      const span = document.createElement("span");
      span.className = "tag";
      span.textContent = tag;
      tags.appendChild(span);
    }

    const stars = $("#t-stars");
    stars.replaceChildren();
    const full = Math.max(0, Math.min(5, Math.round(rec.rating / 2)));
    for (let i = 1; i <= 5; i++) {
      const star = document.createElement("span");
      star.textContent = "★";
      if (i > full) star.className = "off";
      stars.appendChild(star);
    }

    scrim.hidden = false;
    ticket.hidden = false;
    document.body.classList.add("modal-open");
    ticket.querySelector(".ticket-close").focus();
  }

  function closeTicket() {
    if (ticket.hidden) return;
    scrim.hidden = true;
    ticket.hidden = true;
    document.body.classList.remove("modal-open");
    if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
  }

  function addCharacter(rec, animate) {
    const asset = ASSETS[rec.id];
    if (!asset) {
      console.warn("Missing cut-out asset:", rec.id);
      return null;
    }

    const slot = rec.slot;
    const scale = slot.h / asset.h;
    const w = asset.w * scale;
    const left = slot.cx - w / 2;
    const top = BASELINE - slot.h;

    const clip = svg("clipPath", { id: "clip-" + rec.id });
    clip.appendChild(svg("path", { d: asset.d }));
    defs.appendChild(clip);
    clips.set(rec.id, clip);

    const g = svg("g", {
      class: "char",
      "data-id": rec.id,
      "data-z": String(slot.z),
      role: "button",
      tabindex: "0",
      "aria-label": rec.name + "，《" + rec.work + "》，评分 " + rec.rating + " 分，查看观影档案",
      transform: "translate(" + left.toFixed(2) + " " + top + ") scale(" + scale.toFixed(4) + ")"
    });

    const move = svg("g", { class: "char-move" });
    const art = svg("g", { class: "char-art" });
    const clipG = svg("g", { class: "char-clip", "clip-path": "url(#clip-" + rec.id + ")" });
    const image = svg("image", {
      href: asset.file,
      x: 0,
      y: 0,
      width: asset.w,
      height: asset.h,
      preserveAspectRatio: "none"
    });

    clipG.appendChild(image);
    art.appendChild(clipG);
    move.appendChild(art);
    g.appendChild(move);
    insertByZ(g, slot.z);

    const shadow = svg("ellipse", {
      cx: slot.cx,
      cy: BASELINE + 1,
      rx: Math.max(55, w * 0.44),
      ry: 13,
      fill: "#000000",
      opacity: "0.42",
      filter: "url(#softBlur)"
    });
    shadow.dataset.id = rec.id;
    shadows.appendChild(shadow);

    g.addEventListener("pointerenter", (event) => {
      if (event.pointerType === "touch") return;
      hoverOn(g, rec, true);
    });
    g.addEventListener("pointerleave", (event) => {
      if (event.pointerType === "touch") return;
      hoverOff(g);
    });
    g.addEventListener("focus", () => hoverOn(g, rec, false));
    g.addEventListener("blur", () => hoverOff(g));
    g.addEventListener("click", () => openTicket(rec));
    g.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openTicket(rec);
      }
    });

    if (animate) {
      const animation = move.animate([
        { opacity: 0, transform: "translateY(100px)" },
        { opacity: 1, transform: "translateY(-9px)", offset: 0.72 },
        { opacity: 1, transform: "translateY(0)" }
      ], {
        duration: 820,
        easing: "cubic-bezier(0.2, 0.85, 0.24, 1)",
        delay: 20
      });
      animation.onfinish = () => { move.style.opacity = ""; };
    }

    return g;
  }

  function starPoints(outer, inner, spikes) {
    const points = [];
    for (let i = 0; i < spikes * 2; i++) {
      const angle = (Math.PI / spikes) * i - Math.PI / 2;
      const radius = i % 2 === 0 ? outer : inner;
      points.push((Math.cos(angle) * radius).toFixed(1) + "," + (Math.sin(angle) * radius).toFixed(1));
    }
    return points.join(" ");
  }

  function showBadge(rec) {
    badges.replaceChildren();
    const outer = svg("g", {
      transform: "translate(" + rec.slot.cx + " " + (BASELINE - rec.slot.h - 40) + ")"
    });
    const inner = svg("g");
    inner.style.transformBox = "fill-box";
    inner.style.transformOrigin = "50% 50%";

    const burst = svg("polygon", {
      points: starPoints(41, 25, 12),
      fill: "#f2cf82",
      stroke: "#0b1120",
      "stroke-width": "2"
    });
    const label = svg("text", {
      x: 0,
      y: 5,
      "text-anchor": "middle",
      "font-family": "Helvetica Neue, Arial, sans-serif",
      "font-size": "12",
      "font-weight": "700",
      "letter-spacing": "1.2",
      fill: "#1b1508"
    });
    label.textContent = "NEW";

    inner.append(burst, label);
    outer.appendChild(inner);
    badges.appendChild(outer);

    inner.animate([
      { opacity: 0, transform: "scale(0.2) rotate(-40deg)" },
      { opacity: 1, transform: "scale(1.12) rotate(5deg)", offset: 0.68 },
      { opacity: 1, transform: "scale(1) rotate(0deg)" }
    ], { duration: 620, easing: "cubic-bezier(0.2, 1.4, 0.4, 1)" });

    window.setTimeout(() => {
      if (!outer.isConnected) return;
      const fade = outer.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 360 });
      fade.onfinish = () => outer.remove();
    }, 4300);
  }

  function updatePips(justIndex) {
    Array.from(pipsEl.children).forEach((pip, i) => {
      pip.classList.toggle("active", i < current);
      pip.classList.remove("just-added");
      if (i === justIndex) {
        void pip.offsetWidth;
        pip.classList.add("just-added");
      }
    });
  }

  function updateButtons() {
    const full = current >= RECORDS.length;
    addBtn.disabled = full || isFilling;
    fillBtn.disabled = full || isFilling;
    addBtn.textContent = full ? "全员已入卷" : isFilling ? "正在入卷…" : "＋ 再添一位";
    fillBtn.textContent = full ? "已经铺满" : "一键铺满";
  }

  function updateUI(rec, isNew) {
    countEl.textContent = String(current);
    totalEl.textContent = "/ " + RECORDS.length + " 位";
    updatePips(isNew ? current - 1 : -1);
    updateButtons();

    if (rec) {
      noteEl.textContent = current >= RECORDS.length
        ? "全员到齐 · " + RECORDS.length + " 位主角已入卷。"
        : "第 " + current + " 位入卷 · " + rec.name + "《" + rec.work + "》";
    } else if (current === 0) {
      noteEl.textContent = "长卷还是空的，等你放入第一位主角。";
    } else {
      noteEl.textContent = "长卷已展开 · 已有 " + current + " 位主角入卷。";
    }

    if (isNew) {
      countEl.animate([
        { transform: "scale(1.35)", color: "#fff3d2" },
        { transform: "scale(1)", color: "#f2cf82" }
      ], { duration: 480, easing: "ease-out" });
    }
  }

  function flashWall() {
    wall.classList.remove("flash");
    void wall.offsetWidth;
    wall.classList.add("flash");
    window.setTimeout(() => wall.classList.remove("flash"), 700);
  }

  function addNext(animate) {
    if (current >= RECORDS.length) return false;
    const rec = RECORDS[current];
    const g = addCharacter(rec, animate !== false);
    current += 1;

    if (g) {
      refreshSize();
      updateUI(rec, animate !== false);

      if (animate !== false) {
        window.clearTimeout(newTimer);
        stage.classList.add("spotlight");
        g.classList.add("is-new");
        showBadge(rec);
        flashWall();
        newTimer = window.setTimeout(() => {
          stage.classList.remove("spotlight");
          g.classList.remove("is-new");
        }, 1150);
      }

      window.requestAnimationFrame(() => {
        viewport.scrollTo({ left: viewport.scrollWidth, behavior: "smooth" });
      });
    } else {
      updateUI(rec, false);
    }
    return true;
  }

  async function fillAll() {
    if (isFilling || current >= RECORDS.length) return;
    isFilling = true;
    const token = ++runId;
    updateButtons();

    while (current < RECORDS.length && token === runId) {
      addNext(true);
      await new Promise((resolve) => window.setTimeout(resolve, 300));
    }

    if (token === runId) {
      isFilling = false;
      updateButtons();
    }
  }

  function resetAll(announce) {
    runId += 1;
    isFilling = false;
    current = 0;
    hovered = null;

    window.clearTimeout(newTimer);
    charLayer.replaceChildren();
    shadows.replaceChildren();
    badges.replaceChildren();
    clips.forEach((node) => node.remove());
    clips.clear();
    stage.classList.remove("has-hover", "spotlight");
    hideTip();

    for (let i = 0; i < INITIAL; i++) {
      addCharacter(RECORDS[i], false);
      current += 1;
    }

    refreshSize();
    updateUI(null, false);
    viewport.scrollTo({ left: 0, behavior: "auto" });
    if (announce) noteEl.textContent = "长卷已重置 · 从最初的三位主角开始。";
  }

  addBtn.addEventListener("click", () => addNext(true));
  fillBtn.addEventListener("click", () => fillAll());
  resetBtn.addEventListener("click", () => resetAll(true));

  scrim.addEventListener("click", closeTicket);
  ticket.querySelector(".ticket-close").addEventListener("click", closeTicket);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeTicket();
  });

  viewport.addEventListener("scroll", hideTip, { passive: true });
  window.addEventListener("scroll", hideTip, { passive: true });
  window.addEventListener("resize", () => {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(() => {
      const atEnd = viewport.scrollLeft + viewport.clientWidth >= viewport.scrollWidth - 12;
      refreshSize();
      if (atEnd) viewport.scrollLeft = viewport.scrollWidth;
    }, 120);
  });

  buildPips();
  totalEl.textContent = "/ " + RECORDS.length + " 位";
  resetAll(false);
})();
