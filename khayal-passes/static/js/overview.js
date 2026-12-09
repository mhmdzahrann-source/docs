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
            ${p.self_registered ? `<div class="hint">signed up online</div>` : ""}${p.renewals ? `<div class="hint">renewed ×${p.renewals}</div>` : ""}</td>
        <td dir="ltr">${p.phone ? `<a href="https://wa.me/${p.phone.startsWith("0") ? "20" + p.phone.slice(1) : p.phone}" target="_blank" rel="noopener">${escapeHtml(p.phone)}</a>` : "—"}</td>
        <td>${escapeHtml(p.package_label || "—")}</td>
        <td>${p.used} / ${p.total_sessions}<div class="dots">${dots(p)}</div></td>
        <td class="left-cell ${p.remaining === 0 ? "left-zero" : p.remaining === 1 ? "left-low" : ""}">${p.remaining}${p.remaining === 0 ? `<div><button class="btn btn-primary btn-sm" data-renew="${p.id}" data-name="${escapeHtml(p.name)}" data-package="${escapeHtml(p.package || "")}">↻ Renew</button></div>` : ""}</td>
        <td>${escapeHtml(p.last_visit || (p.prior_used ? "before app" : "—"))}</td>
        <td>${escapeHtml((p.created_at || "").slice(0, 10))}</td>
        <td><span class="badge ${cls}">${label}</span></td>
        <td><div class="row-actions">${!p.approved ? `<button class="btn btn-primary btn-sm" data-approve="${p.id}">Paid ✓</button>` : ""}
            <button class="btn btn-filter btn-sm" data-renew="${p.id}" data-name="${escapeHtml(p.name)}" data-package="${escapeHtml(p.package || "")}">↻ Renew</button>
            <button class="btn btn-danger btn-sm" data-delete="${p.id}" data-name="${escapeHtml(p.name)}">Delete</button></div></td>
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
  const btn = e.target.closest("[data-approve], [data-delete], [data-renew]");
  if (!btn) return;
  try {
    if (btn.dataset.renew) {
      openRenew(btn.dataset.renew, btn.dataset.name, btn.dataset.package);
      return;
    } else if (btn.dataset.delete) {
      if (!confirm(`Delete ${btn.dataset.name}? Their QR code will stop working. This can't be undone.`)) return;
      await apiFetch(`/api/passes/${btn.dataset.delete}`, { method: "DELETE" });
      showToast("Deleted");
    } else {
      await apiFetch(`/api/passes/${btn.dataset.approve}/approve`, { method: "POST" });
      showToast("Approved");
    }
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

// ---- Add trainee ----
const modal = document.getElementById("add-modal");
const addPkg = document.getElementById("add-package");
const addTaken = document.getElementById("add-taken");
function fillTaken() {
  const total = Number(addPkg.selectedOptions[0].dataset.sessions || 4);
  addTaken.innerHTML = Array.from({ length: total }, (_, i) => `<option value="${i}">${i === 0 ? "New (0)" : `${i} · ${total - i} left`}</option>`).join("");
}
addPkg.addEventListener("change", fillTaken);
document.getElementById("ov-add").addEventListener("click", () => {
  fillTaken();
  modal.classList.remove("hidden");
  document.getElementById("add-name").focus();
});
document.getElementById("add-close").addEventListener("click", () => modal.classList.add("hidden"));
modal.addEventListener("click", (e) => { if (e.target === modal) modal.classList.add("hidden"); });
document.getElementById("add-save").addEventListener("click", async () => {
  const name = document.getElementById("add-name").value.trim();
  if (!name) return showToast("Write the trainee's name", true);
  try {
    const p = await apiFetch("/api/passes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        phone: document.getElementById("add-phone").value,
        package: addPkg.value,
        total_sessions: Number(addPkg.selectedOptions[0].dataset.sessions || 4),
        already_taken: Number(addTaken.value || 0),
      }),
    });
    modal.classList.add("hidden");
    document.getElementById("add-name").value = "";
    document.getElementById("add-phone").value = "";
    showToast(`Added ${p.name}`);
    await load();
  } catch (err) {
    showToast(err.message, true);
  }
});

// ---- Renew (same QR code, new package) ----
const renewModal = document.getElementById("renew-modal");
let renewId = null;
function openRenew(id, name, pkg) {
  renewId = id;
  document.getElementById("renew-who").textContent = name;
  const sel = document.getElementById("renew-package");
  if (pkg && [...sel.options].some((o) => o.value === pkg)) sel.value = pkg;
  renewModal.classList.remove("hidden");
}
document.getElementById("renew-close").addEventListener("click", () => renewModal.classList.add("hidden"));
renewModal.addEventListener("click", (e) => { if (e.target === renewModal) renewModal.classList.add("hidden"); });
document.getElementById("renew-save").addEventListener("click", async () => {
  try {
    const p = await apiFetch(`/api/passes/${renewId}/renew`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ package: document.getElementById("renew-package").value }),
    });
    renewModal.classList.add("hidden");
    showToast(`Renewed ${p.name}: ${p.remaining} sessions, same QR code`);
    await load();
  } catch (err) {
    showToast(err.message, true);
  }
});
