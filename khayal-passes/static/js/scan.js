const video = document.getElementById("scan-video");
const canvas = document.getElementById("scan-canvas");
const ctx = canvas.getContext("2d", { willReadFrequently: true });
const statusEl = document.getElementById("scan-status");
const resultEl = document.getElementById("scan-result");
const startBtn = document.getElementById("scan-start");

let busy = false;
let lastText = "";
let lastAt = 0;

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = value == null ? "" : String(value);
  return div.innerHTML;
}

function beep(ok) {
  try {
    const ac = new (window.AudioContext || window.webkitAudioContext)();
    const osc = ac.createOscillator();
    osc.frequency.value = ok ? 880 : 220;
    osc.connect(ac.destination);
    osc.start();
    osc.stop(ac.currentTime + (ok ? 0.15 : 0.4));
  } catch (e) {
    // no sound available
  }
  if (navigator.vibrate) navigator.vibrate(ok ? 80 : [80, 60, 80]);
}

function showResult(data) {
  const p = data.pass;
  const MESSAGES = {
    redeemed: ["scan-ok", "✅ Session used"],
    already_today: ["scan-warn", "⚠️ Already used today, nothing taken"],
    expired: ["scan-bad", "⛔ Expired: no sessions left"],
    not_approved: ["scan-warn", "💳 Signed up online, payment not confirmed yet"],
    not_found: ["scan-bad", "❌ Not a Khayal pass"],
  };
  const [cls, msg] = MESSAGES[data.result] || ["scan-bad", data.result];
  resultEl.className = "scan-result " + cls;
  resultEl.innerHTML = `
    <div class="scan-msg">${msg}</div>
    ${
      p
        ? `<div class="scan-name"><bdi>${escapeHtml(p.name)}</bdi></div>
           ${p.package_label ? `<div class="hint">${escapeHtml(p.package_label)}</div>` : ""}
           <div class="scan-left">${p.remaining} of ${p.total_sessions} sessions left</div>
           ${p.phone ? `<div class="hint">${escapeHtml(p.phone)}</div>` : ""}
           ${
             data.result === "not_approved"
               ? `<button class="btn btn-primary" style="margin-top:12px" id="approve-btn" data-id="${p.id}" data-code="${escapeHtml(p.code)}">Paid ✓ approve and use today's session</button>`
               : ""
           }`
        : ""
    }`;
  const approveBtn = document.getElementById("approve-btn");
  if (approveBtn)
    approveBtn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/passes/${approveBtn.dataset.id}/approve`, { method: "POST" });
        redeem(approveBtn.dataset.code);
      } catch (e) {
        showToast(e.message, true);
      }
    });
  beep(data.result === "redeemed");
}

async function redeem(text) {
  busy = true;
  try {
    const data = await apiFetch("/api/passes/redeem", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scanned: text }),
    });
    showResult(data);
  } catch (e) {
    showToast(e.message, true);
  } finally {
    // Short pause so the same QR held in front of the camera isn't sent again at once.
    setTimeout(() => (busy = false), 1500);
  }
}

function tick() {
  if (video.readyState === video.HAVE_ENOUGH_DATA && !busy) {
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const code = jsQR(img.data, img.width, img.height, { inversionAttempts: "dontInvert" });
    if (code && code.data) {
      const now = Date.now();
      // Ignore the same QR for 15 seconds (it stays in view after a scan).
      if (code.data !== lastText || now - lastAt > 15000) {
        lastText = code.data;
        lastAt = now;
        redeem(code.data);
      }
    }
  }
  requestAnimationFrame(tick);
}

async function startCamera() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    statusEl.textContent = "This browser can't open the camera here. The site must be opened over https.";
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
    video.srcObject = stream;
    await video.play();
    startBtn.classList.add("hidden");
    statusEl.textContent = "Camera on. Hold the QR code inside the square.";
    requestAnimationFrame(tick);
  } catch (e) {
    statusEl.textContent = "Camera blocked: " + e.message + ". Allow camera access for this site and try again.";
  }
}

startBtn.addEventListener("click", startCamera);
document.getElementById("scan-manual-go").addEventListener("click", () => {
  const value = document.getElementById("scan-manual").value.trim();
  if (value) redeem(value);
});
startCamera();
