const listEl = document.getElementById("pass-list");
const packageEl = document.getElementById("pass-package");
const sessionsEl = document.getElementById("pass-sessions");
const linesEl = document.getElementById("pass-lines");
const printLink = document.getElementById("print-link");
let passes = [];
let filter = "active";

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = value == null ? "" : String(value);
  return div.innerHTML;
}

// Egyptian numbers typed as 01xxxxxxxxx become 201xxxxxxxxx for wa.me.
function waNumber(phone) {
  if (!phone) return "";
  if (phone.startsWith("0")) return "20" + phone.slice(1);
  return phone;
}

function waLink(p) {
  const text =
    `أهلاً ${p.name} 🐎\n` +
    `ده الـ QR بتاعك في خيال (${p.total_sessions} سيشن).\n` +
    `افتح اللينك ووريه للكوتش كل مرة تيجي:\n${p.link}`;
  return `https://wa.me/${waNumber(p.phone)}?text=${encodeURIComponent(text)}`;
}

function render() {
  const shown = passes.filter((p) =>
    filter === "active" ? !p.expired && p.approved : filter === "waiting" ? !p.approved : filter === "expired" ? p.expired : true
  );
  const waiting = passes.filter((p) => !p.approved).length;
  document.getElementById("waiting-count").textContent = waiting ? ` (${waiting})` : "";
  printLink.href = "/dashboard/passes/print" + (shown.length ? "?ids=" + shown.map((p) => p.id).join(",") : "");
  if (!shown.length) {
    listEl.innerHTML = `<p class="empty-state">No ${filter} passes.</p>`;
    return;
  }
  listEl.innerHTML = shown
    .map((p) => {
      const dots = Array.from({ length: p.total_sessions }, (_, i) => (i < p.used ? "●" : "○")).join(" ");
      return `
      <div class="campaign-card reservation-card pass-card">
        <img class="campaign-thumb" src="${escapeHtml(p.qr_url)}" alt="QR" style="background:#fff" />
        <div class="campaign-main">
          <div><strong><bdi>${escapeHtml(p.name)}</bdi></strong>${p.self_registered ? " · 📝 signed up online" : ""}${p.package_label ? " · " + escapeHtml(p.package_label) : ""}</div>
          <div class="campaign-keywords">${dots} &nbsp; ${p.remaining} of ${p.total_sessions} left</div>
          <div class="campaign-post-id">
            ${p.phone ? `${escapeHtml(p.phone)} · ` : ""}
            ${p.prior_used ? `${p.prior_used} before sign-up · ` : ""}${p.redeemed_dates.length ? "Scanned: " + p.redeemed_dates.map(escapeHtml).join(", ") : "No scans yet"}
          </div>
        </div>
        ${
          !p.approved
            ? `<span class="badge badge-pending">not paid yet</span>`
            : `<span class="badge ${p.expired ? "badge-inactive" : "badge-active"}">${p.expired ? "expired" : "active"}</span>`
        }
        <div class="reservation-actions">
          ${!p.approved ? `<button class="btn btn-primary" data-approve="${p.id}">Paid ✓ Approve</button>` : ""}
          <a class="btn btn-filter" href="${escapeHtml(p.link)}" target="_blank" rel="noopener">Open</a>
          <button class="btn btn-filter" data-copy="${escapeHtml(p.link)}">Copy link</button>
          ${p.phone ? `<a class="btn btn-filter" href="${escapeHtml(waLink(p))}" target="_blank" rel="noopener">WhatsApp</a>` : ""}
          ${p.used ? `<button class="btn btn-filter" data-undo="${p.id}">Undo last</button>` : ""}
          <button class="btn btn-danger" data-delete="${p.id}">Delete</button>
        </div>
      </div>`;
    })
    .join("");
}

async function load() {
  try {
    passes = await apiFetch("/api/passes");
    render();
  } catch (e) {
    listEl.innerHTML = `<p class="empty-state">Could not load passes: ${escapeHtml(e.message)}</p>`;
  }
}

packageEl.addEventListener("change", () => {
  const opt = packageEl.selectedOptions[0];
  if (opt && opt.dataset.sessions) sessionsEl.value = opt.dataset.sessions;
});

document.getElementById("create-passes").addEventListener("click", async () => {
  try {
    const created = await apiFetch("/api/passes/bulk", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        lines: linesEl.value,
        package: packageEl.value,
        total_sessions: Number(sessionsEl.value) || 4,
      }),
    });
    linesEl.value = "";
    showToast(`Created ${created.length} QR code${created.length === 1 ? "" : "s"}`);
    filter = "active";
    document.querySelectorAll("[data-filter]").forEach((b) => b.classList.toggle("active", b.dataset.filter === "active"));
    await load();
  } catch (e) {
    showToast(e.message, true);
  }
});

document.querySelectorAll("[data-filter]").forEach((btn) =>
  btn.addEventListener("click", () => {
    filter = btn.dataset.filter;
    document.querySelectorAll("[data-filter]").forEach((b) => b.classList.toggle("active", b === btn));
    render();
  })
);

listEl.addEventListener("click", async (event) => {
  const target = event.target.closest("button");
  if (!target) return;
  try {
    if (target.dataset.approve) {
      await apiFetch(`/api/passes/${target.dataset.approve}/approve`, { method: "POST" });
      showToast("Approved");
      await load();
    } else if (target.dataset.copy) {
      await navigator.clipboard.writeText(target.dataset.copy);
      showToast("Link copied");
    } else if (target.dataset.undo) {
      if (!confirm("Give back the last used session?")) return;
      await apiFetch(`/api/passes/${target.dataset.undo}/undo`, { method: "POST" });
      showToast("Session given back");
      await load();
    } else if (target.dataset.delete) {
      if (!confirm("Delete this pass? Its QR code will stop working.")) return;
      await apiFetch(`/api/passes/${target.dataset.delete}`, { method: "DELETE" });
      showToast("Pass deleted");
      await load();
    }
  } catch (e) {
    showToast(e.message, true);
  }
});

load();

document.getElementById("copy-join").addEventListener("click", async () => {
  await navigator.clipboard.writeText(document.getElementById("join-link").value);
  showToast("Sign-up link copied");
});
