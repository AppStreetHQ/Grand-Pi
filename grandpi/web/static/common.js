// Shared helpers for the Grand Pi pages.
// what this browser saved under the project's old name (a team's pit wall key above all) moves to the new one
try {
  for (const k of Object.keys(localStorage).filter(k => /^fz[A-Z]/.test(k))) {
    const n = "gp" + k.slice(2);
    if (localStorage.getItem(n) === null) localStorage.setItem(n, localStorage.getItem(k));
    localStorage.removeItem(k);
  }
} catch (e) { /* storage blocked: nothing saved to move */ }
const GP = {
  lap(t) {
    if (t == null) return "-";
    const m = Math.floor(t / 60), s = t - m * 60;
    return `${m}:${s.toFixed(3).padStart(6, "0")}`;
  },
  gap(r, interval) {
    if (r.status === "out") return "OUT";
    if (r.pit) return "PIT";
    if (r.pos === 1) return interval ? "INTERVAL" : "LEADER";
    if (r.laps_down) return `+${r.laps_down} LAP${r.laps_down > 1 ? "S" : ""}`;
    const v = interval ? r.interval : r.gap;
    return v == null ? "-" : `+${v.toFixed(3)}`;
  },
  // track status as the TV tower shows it: square flag (green / yellow / chequered) + yellow SC/VSC label
  trackFlag(el, s, note) {
    const sq = s.flag === "chequered" ? "chequered" : s.yellow || s.flag_label ? "yellow" : "green";
    const label = s.flag_label ? `<span class="tlabel">${GP.esc(s.flag_label)}</span>` : "";
    const wx = GP.sky(s), sky = wx ? `<span class="tlabel wx ${s.weather.sky}">${wx}</span>` : "";
    el.className = "tstatus";
    el.innerHTML = (note ? `<span class="tnote">${GP.esc(note)}</span>` : "") + GP.skyIcon(s) + sky + label + `<span class="tflag ${sq}"></span>`;
  },
  // the weather, while there is any: RAIN, WET (stopped, still soaked) or DRYING
  sky(s) {
    if (!s.weather || s.phase === "finished" || s.phase === "standings") return "";
    return { rain: "RAIN", wet: "WET", drying: "DRYING" }[s.weather.sky] || "";
  },
  // the forecast symbol, as on the TV tower (render/skyicon.py): clear, chance, close (dark cloud), rain, snow
  skyIcon(s) {
    const w = s.weather, o = w && w.outlook;
    if (!o || s.phase === "finished" || s.phase === "standings") return "";
    const sun = (x, y, r) => w.night
      ? `<path d="M${x + r * .3} ${y - r * 1.2}A${r * 1.25} ${r * 1.25} 0 1 0 ${x + r * 1.2} ${y + r * .5}A${r * 1.1} ${r * 1.1} 0 0 1 ${x + r * .3} ${y - r * 1.2}Z" fill="#e1e4f5"/>`
      : `<circle cx="${x}" cy="${y}" r="${r}" fill="#ffcd3c"/><path stroke="#ffcd3c" stroke-width=".8" d="${[...Array(8)].map((_, i) => {
          const a = i * Math.PI / 4, p = k => `${(x + Math.cos(a) * r * k).toFixed(2)} ${(y + Math.sin(a) * r * k).toFixed(2)}`;
          return `M${p(1.4)}L${p(1.85)}`; }).join("")}"/>`;
    const cloud = (x, y, col, rim) => `<g fill="${col}"${rim ? ' stroke="var(--bg)" stroke-width="1.4" paint-order="stroke"' : ""}>
      <path d="M${x + 2.3} ${y + 6.6}a2.3 2.3 0 0 1 0-4.6a2.9 2.9 0 0 1 5.6-.1a2.4 2.4 0 0 1 .7 4.7Z"/></g>`;
    const [body, tip] = {
      clear: [sun(6.5, 5, 2.6), "Set fair"],
      chance: [sun(8.7, 3.7, 2) + cloud(0, 3.2, "#e1e6f2", true), "Chance of rain"],
      close: [cloud(1, 1.7, "#707892"), "Dark clouds: rain looks close"],
      snow: ['<path stroke="#f6faff" stroke-width=".6" stroke-linecap="round" d="' + [...Array(6)].map((_, i) => {
          const a = i * Math.PI / 3 + Math.PI / 2, P = (r, b = a) => [6.5 + Math.cos(b) * r, 5 + Math.sin(b) * r];
          const [ex, ey] = P(4.4), [bx, by] = P(4.4 * .58), v = s => `M${bx.toFixed(2)} ${by.toFixed(2)}l${(Math.cos(a + s) * 1.5).toFixed(2)} ${(Math.sin(a + s) * 1.5).toFixed(2)}`;
          return `M6.5 5L${ex.toFixed(2)} ${ey.toFixed(2)}` + v(-.75) + v(.75); }).join("") + '"/>', "Snow"],
      rain: [cloud(1, 0, "#96a2c0") + '<path stroke="#5faaff" stroke-width="1" d="M4.2 7.4l-1 2.4M7.1 7.4l-1 2.4M10 7.4l-1 2.4"/>', "Raining"],
    }[o];
    return `<svg class="skyicon" viewBox="0 0 13 10" role="img" aria-label="Forecast: ${tip}"><title>Forecast: ${tip}</title>${body}</svg>`;
  },
  // a carrot-stop venue's feeds (North Pole GP), in place of soft, medium and hard
  feeds: { soft: ["S", "Sugar lumps"], medium: ["C", "Carrots"], hard: ["O", "Oats"] },
  // the tyres a car is on: S red, M yellow, H white, I green, W blue
  wetTyre(r) {
    if (r.tyre && r.tyre.carrots) {           // carrot stops (North Pole GP): the reindeer's energy, not a tyre
      const e = Math.max(0, Math.min(1, 1 - r.tyre.wear)), f = GP.feeds[r.tyre.compound] || GP.feeds.medium;
      return `<span class="wt feed ${r.tyre.compound}" title="On ${f[1].toLowerCase()}, reindeer energy ${Math.round(e * 100)}%"><i class="tl"><i style="height:${Math.round(e * 100)}%"></i></i>${f[0]}</span>`;
    }
    const k = r.tyre && r.tyre.compound;
    const t = { soft: ["S", "softs"], medium: ["M", "mediums"], hard: ["H", "hards"], inter: ["I", "intermediates"], wet: ["W", "wets"] }[k];
    if (!t) return "";
    const life = Math.max(0, Math.min(100, Math.round(100 * (1 - (r.tyre.wear || 0)))));   // empty = at the cliff
    return `<span class="wt ${k}" title="On ${t[1]}, ${life}% life left"><i class="tl"><i style="height:${life}%"></i></i>${t[0]}</span>`;
  },
  // strengths as coloured chips, levels 1-5 ranked within the field (Ambition on its own blue scale)
  chips(levels, traits) {
    const word = ["", "very weak", "weak", "average", "strong", "very strong"];
    const racy = ["", "settles for position", "cautious", "balanced", "ambitious", "goes for the win"];
    return `<div class="chips">${traits.map(t => {
      const lv = (levels || {})[t.key], b = t.key === "aggression";
      return lv ? `<span class="chip ${b ? "b" : "g"}${lv}" title="${GP.esc(t.label)}: ${b ? racy[lv] : word[lv]} (${GP.esc(t.about)})">${GP.esc(t.label)}</span>` : "";
    }).join("")}</div>`;
  },
  // the TV's championship standings screen: Drivers' table, Constructors' table, champions or next round
  standings(st) {
    const arrow = m => m > 0 ? `<span class="up">▲</span>` : m < 0 ? `<span class="down">▼</span>` : "";
    const table = (rows, team) => `<table class="stand">${rows.map((r, i) => `<tr class="${st.final && i === 0 ? "gold" : ""}">
      <td class="r mono b">${r.pos}</td><td class="mv">${arrow(r.moved)}</td>
      <td><span class="tbar" style="background:${GP.esc(r.colour)}"></span>${team ? GP.esc(r.name.toUpperCase())
        : `<b>${GP.esc(r.code)}</b> <span class="muted">${GP.esc(r.name.toUpperCase())}</span>`}</td>
      <td class="r mono gain">${r.gained ? "+" + r.gained : ""}</td><td class="r mono pts">${r.points}</td></tr>`).join("")}</table>`;
    const foot = st.champions ? `<h3 class="gold">World champions</h3>
        <div><span class="tbar" style="background:${GP.esc(st.champions.driver_colour)}"></span><b>${GP.esc(st.champions.driver.toUpperCase())}</b></div>
        <div><span class="tbar" style="background:${GP.esc(st.champions.team_colour)}"></span><b>${GP.esc(st.champions.team.toUpperCase())}</b></div>`
      : st.next ? `<div class="muted small">NEXT &nbsp;ROUND ${st.done + 1}/${st.total}</div><div><b>${GP.esc(st.next.toUpperCase())}</b></div>` : "";
    return `<div class="standhead"><b>${GP.esc(st.season.toUpperCase())} &nbsp;${st.final ? "FINAL STANDINGS" : "CHAMPIONSHIP"}</b>
        <span class="muted">AFTER ROUND ${st.done}/${st.total}${st.last ? " &nbsp;" + GP.esc(st.last.toUpperCase()) : ""}</span></div>
      <div class="standcols"><div><h3>Drivers</h3>${table(st.drivers, false)}</div>
        <div><h3>Constructors</h3>${table(st.constructors, true)}<div class="standfoot">${foot}</div></div></div>`;
  },
  // a live stream that looks after itself: reconnects when it drops, and also when it goes silent (a phone
  // that changed network or slept often isn't told). A healthy one says something every 5 s (web/cast.py). If one
  // opens but nothing ever comes through, the next try asks for it uncompressed.
  stream(url, fn, lost) {
    let es, heard, got = false, plain = false, retry = null;
    const open = () => {
      retry = null; heard = Date.now();
      es = new EventSource(plain ? url + "?plain=1" : url);
      es.onmessage = ev => { heard = Date.now(); got = true; fn(JSON.parse(ev.data)); };
      es.addEventListener("ping", () => { heard = Date.now(); });
      es.onerror = again;
    };
    const again = () => {
      if (retry) return;
      es.close();
      if (lost) lost();
      retry = setTimeout(open, 2000 + Math.random() * 2000);    // spread out: everyone comes back after a restart
    };
    const check = () => { if (!retry && Date.now() - heard > 12000) { if (!got) plain = !plain; again(); } };
    setInterval(check, 3000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) check(); });
    open();
  },
  esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  },
  clock(t) {
    const m = Math.floor(t / 60), s = Math.floor(t % 60);
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  },
  async post(url, body) {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
    return j;
  },
  nav(active) {
    const items = [["/live", "Live timing"], ["/view", "Race view"], ["/championship", "Championship"], ["/race", "Start a race"], ["/team", "Pit wall"],
                   ["/setup", "Teams &amp; drivers"], ["/settings", "Settings"]];
    const draw = guest => document.getElementById("nav").innerHTML = items
      .filter(([h]) => !guest || GP.GUEST_PAGES.includes(h) || (h === "/team" && active.startsWith("/team/")))
      .map(([h, t]) =>
      `<a href="${h === "/team" && guest ? location.pathname + location.search : h}" class="${h === active || (h === "/team" && active.startsWith("/team")) ? "on" : ""}">${t}</a>`).join("");
    draw(false);
    GP.whoami.then(w => { if (!w.home) { document.body.classList.add("guest"); draw(true); } });
  },
  // Visitors from outside the home network can only watch (the server refuses the rest); controls
  // marked .home-only, or listed in style.css under .guest, are hidden for them.
  GUEST_PAGES: ["/live", "/view", "/championship"],
  whoami: fetch("/api/whoami").then(r => r.json()).catch(() => ({ home: false })),
};

// Lap chart: position (1 at the top) against lap, one line per driver in team colour (second team-mate
// dashed). chart = {grid: [code...], laps: [[code...] per lap], out: {code: laps}}; meta = {code: {colour, team}};
// total = laps in the race (the x axis spans the whole race so it fills in lap by lap).
GP.lapChart = function (el, chart, meta, total) {
  const n = chart.grid.length, done = chart.laps.length;
  total = Math.max(total || done, done, 1);
  const W = Math.max(el.clientWidth || 800, 320), rowH = 20, top = 14, H = top * 2 + rowH * (n - 1);
  const left = 46, right = 46, x = k => left + (W - left - right) * k / total, y = p => top + rowH * (p - 1);
  const seen = {}, dash = {};
  chart.grid.forEach(c => { const t = (meta[c] || {}).team; dash[c] = !!seen[t]; seen[t] = true; });
  const pos = {};                                  // code -> [[lap, position]...]
  chart.grid.forEach((c, i) => pos[c] = [[0, i + 1]]);
  chart.laps.forEach((lap, k) => lap.forEach((c, i) => (pos[c] = pos[c] || []).push([k + 1, i + 1])));
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" style="display:block;font:11px var(--mono)">`;
  const step = total > 40 ? 10 : total > 20 ? 5 : 1;
  for (let k = 0; k <= total; k++) {
    const on = k % step === 0 || k === total;
    s += `<line x1="${x(k)}" x2="${x(k)}" y1="${top - 6}" y2="${H - top + 6}" stroke="${k <= done ? "#2c3150" : "#1f2337"}" stroke-width="${on ? 1 : 0.5}"/>`;
  }
  for (let p = 1; p <= n; p++) s += `<text x="${left - 30}" y="${y(p) + 4}" fill="#5a6080" text-anchor="end">${p}</text>`;
  for (const c of chart.grid) {
    const pts = pos[c], col = GP.visible((meta[c] || {}).colour || "#888");
    const d = pts.map(([k, p], i) => `${i ? "L" : "M"}${x(k).toFixed(1)},${y(p)}`).join("");
    const last = pts[pts.length - 1], out = chart.out && c in chart.out;
    s += `<g class="lc" data-c="${GP.esc(c)}"><path d="${d}" fill="none" stroke="${col}" stroke-width="2.4"
      stroke-dasharray="${dash[c] ? "6 4" : ""}" stroke-linejoin="round"/>
      <path d="${d}" fill="none" stroke="transparent" stroke-width="10"/>
      <text x="${left - 4}" y="${y(pts[0][1]) + 4}" fill="${col}" text-anchor="end" font-weight="700">${GP.esc(c)}</text>
      ${out ? `<text x="${x(last[0]) + 4}" y="${y(last[1]) + 4}" fill="#f05050">✕</text>`
             : `<text x="${x(last[0]) + 5}" y="${y(last[1]) + 4}" fill="${col}" font-weight="700">${GP.esc(c)}</text>`}</g>`;
  }
  for (let k = 0; k <= total; k += step) s += `<text x="${x(k)}" y="${H}" fill="#5a6080" text-anchor="middle">${k || "G"}</text>`;
  el.innerHTML = s + "</svg>";
  el.querySelectorAll(".lc").forEach(g => {
    g.onmouseenter = () => el.querySelectorAll(".lc").forEach(o => o.style.opacity = o === g ? 1 : 0.15);
    g.onmouseleave = () => el.querySelectorAll(".lc").forEach(o => o.style.opacity = 1);
  });
};

// A team colour too dark to see on the dark page (e.g. a black livery) is lifted towards grey.
GP.visible = function (hex) {
  const v = parseInt(hex.slice(1), 16), r = v >> 16, g = (v >> 8) & 255, b = v & 255;
  if (0.2126 * r + 0.7152 * g + 0.0722 * b > 70) return hex;
  const k = 0.55, mix = ch => Math.round(ch + (150 - ch) * k);
  return `rgb(${mix(r)},${mix(g)},${mix(b)})`;
};

// Copy text. navigator.clipboard only exists on https (Safari has none on http://grandpi.local), so
// fall back to a selected textarea + execCommand, which works over plain http from a button press.
GP.copy = function (text) {
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
  const t = document.createElement("textarea");
  t.value = text; t.setAttribute("readonly", ""); t.style.cssText = "position:fixed;top:0;left:0;opacity:0";
  document.body.appendChild(t);
  t.focus(); t.select(); t.setSelectionRange(0, text.length);          // iOS needs the range
  const ok = document.execCommand("copy");
  t.remove();
  return ok ? Promise.resolve() : Promise.reject(new Error("copy failed"));
};

// Each team's private pit wall link (home only: /api/teamkeys is refused from outside), on the
// address friends use: Settings > Pit wall links, learnt from their first visit, else this page's own.
GP.pitLinks = async function () {
  const [keys, s] = await Promise.all([fetch("/api/teamkeys").then(r => r.ok ? r.json() : []),
                                       fetch("/api/settings").then(r => r.ok ? r.json() : {})]);
  const base = (s.public_address || localStorage.getItem("gpPublicAddress") || location.origin).replace(/\/+$/, "");
  return Object.fromEntries(keys.map(t => [t.id, `${base}/team/${t.id}?key=${encodeURIComponent(t.key)}`]));
};
// A Copy button: copies at once on the press (Safari only allows it there, so the text is ready first).
GP.copyButton = function (b, text, label) {
  b.onclick = () => GP.copy(text)
    .then(() => { b.textContent = "Copied"; setTimeout(() => b.textContent = label, 1500); })
    .catch(() => window.prompt("Copy this link:", text));
};
