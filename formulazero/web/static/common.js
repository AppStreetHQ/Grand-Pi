// Shared helpers for the FormulaZero pages.
const FZ = {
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
    const items = [["/live", "Live timing"], ["/championship", "Championship"], ["/race", "Start a race"]];
    document.getElementById("nav").innerHTML = items.map(([h, t]) =>
      `<a href="${h}" class="${h === active ? "on" : ""}">${t}</a>`).join("") +
      `<span class="soon" title="Coming next: edit teams and drivers">Teams &amp; drivers (soon)</span>`;
  },
};
