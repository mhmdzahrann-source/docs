const body = document.getElementById("ov-body");
const searchEl = document.getElementById("ov-search");
const pkgEl = document.getElementById("ov-package");
const statusEl = document.getElementById("ov-status");
let passes = [];
let sortKey = "remaining";
let sortDir = 1;

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = value == null ? "" : String(value);
  return div.innerHTML;
}

function statusOf(p) {
  if (!p.approved) return "waiting";
  if (p.expired) return "expired";
  if (p.remaining === 1) return "low";
  return "active";
}

const STATUS = {
  active: ["badge-active", "Active"],
  low: ["badge-pending", "1 left"],
  waiting: ["badge-pending", "Not paid yet"],
  expired: ["badge-inactive", "Finished"],
};

function renderStats() {
  const count = (f) => passes.filter(f).length;
  const usedToday = passes.reduce((n, p) => n + p.redeemed_dates.filter((d) => d === window.TODAY).length, 0);
  const left = passes.filter((p) => p.approved).reduce((n, p) => n + p.remaining, 0);
  const cards = [
    ["Registered", passes.length],
    ["Active", count((p) => p.approved && !p.expired)],
    ["Not paid yet", count((p) => !p.approved)],
    ["Finished", count((p) => p.expired)],
    ["Came today", usedToday],
    ["Sessions left (all)", left],
  ];
  document.getElementById("stats").innerHTML = cards
    .map(([label, n]) => `<div class="stat"><div class="stat-n">${n}</div><div class="stat-l">${label}</div></div>`)
    .join("");
}

function filtered() {
  const q = searchEl.value.trim().toLowerCase();
  const pkg = pkgEl.value;
  const st = statusEl.value;
  return passes
    .filter((p) => !q || p.name.toLowerCase().includes(q) || (p.phone || "").includes(q))
    .filter((p) => !pkg || p.package === pkg)
    .filter((p) => !st || statusOf(p) === st || (st === "active" && statusOf(p) === "low"))
    .sort((a, b) => {
      const x = a[sortKey] ?? "";
      const y = b[sortKey] ?? "";
      return (x > y ? 1 : x < y ? -1 : 0) * sortDir;
    });
}

function dots(p) {
  return Array.from({ length: p.total_sessions }, (_, i) => `<span class="dot ${i < p.used ? "dot-on" : ""}"></span>`).join("");
}

function render() {
  renderStats();
  const rows = filtered();
  if (!rows.length) {
    body.innerHTML = `<tr><td colspan="9" class="empty-state">No trainees match.</td></tr>`;
    return;
  }
  body.innerHTML = rows
    .map((p) => {
      const [cls, label] = STATUS[statusOf(p)];
      return `<tr>
        <td><a href="${escapeHtml(p.link)}" target="_blank" rel="noopener"><strong><bdi>${escapeHtml(p.name)}</bdi></strong></a>
            ${p.self_registered ? `<div class="hint">signed up online</div>` : ""}</td>
        <td dir="ltr">${p.phone ? `<a href="https://wa.me/${p.phone.startsWith("0") ? "20" + p.phone.slice(1) : p.phone}" target="_blank" rel="noopener">${escapeHtml(p.phone)}</a>` : "—"}</td>
        <td>${escapeHtml(p.package_label || "—")}</td>
        <td>${p.used} / ${p.total_sessions}<div class="dots">${dots(p)}</div></td>
        <td class="left-cell ${p.remaining === 0 ? "left-zero" : p.remaining === 1 ? "left-low" : ""}">${p.remaining}</td>
        <td>${escapeHtml(p.last_visit || (p.prior_used ? "before app" : "—"))}</td>
        <td>${escapeHtml((p.created_at || "").slice(0, 10))}</td>
        <td><span class="badge ${cls}">${label}</span></td>
        <td>${!p.approved ? `<button class="btn btn-primary btn-sm" data-approve="${p.id}">Paid ✓</button>` : ""}</td>
      </tr>`;
    })
    .join("");
}

async function load() {
  try {
    passes = await apiFetch("/api/passes");
    render();
  } catch (e) {
    body.innerHTML = `<tr><td colspan="9" class="empty-state">Could not load: ${escapeHtml(e.message)}</td></tr>`;
  }
}

[searchEl, pkgEl, statusEl].forEach((el) => el.addEventListener("input", render));

document.querySelectorAll("th[data-sort]").forEach((th) =>
  th.addEventListener("click", () => {
    const key = th.dataset.sort;
    sortDir = sortKey === key ? -sortDir : 1;
    sortKey = key;
    render();
  })
);

body.addEventListener("click", async (e) => {
  const btn = e.target.closest("[data-approve]");
  if (!btn) return;
  try {
    await apiFetch(`/api/passes/${btn.dataset.approve}/approve`, { method: "POST" });
    showToast("Approved");
    await load();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("ov-export").addEventListener("click", () => {
  const head = ["Name", "Phone", "Package", "Taken", "Total", "Left", "Last visit", "Registered", "Status"];
  const lines = filtered().map((p) =>
    [p.name, p.phone, p.package_label, p.used, p.total_sessions, p.remaining, p.last_visit || "", (p.created_at || "").slice(0, 10), STATUS[statusOf(p)][1]]
      .map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`)
      .join(",")
  );
  // BOM so Excel opens Arabic names correctly.
  const blob = new Blob(["﻿" + [head.join(","), ...lines].join("\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `khayal-trainees-${window.TODAY}.csv`;
  a.click();
});

load();
setInterval(load, 30000); // keep it fresh while the coach scans
