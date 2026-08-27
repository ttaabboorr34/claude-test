const drop = document.getElementById("drop");
const fileInput = document.getElementById("file");
const preview = document.getElementById("preview");
const dropLabel = document.getElementById("dropLabel");
const analyzeBtn = document.getElementById("analyze");
const hint = document.getElementById("hint");
const tickerInput = document.getElementById("ticker");
const engineBadge = document.getElementById("engineBadge");
const result = document.getElementById("result");
const errorBox = document.getElementById("error");

let currentFile = null;

function setFile(f) {
  if (!f || !f.type.startsWith("image/")) return;
  currentFile = f;
  const url = URL.createObjectURL(f);
  preview.src = url;
  preview.hidden = false;
  dropLabel.hidden = true;
  analyzeBtn.disabled = false;
}

drop.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", (e) => setFile(e.target.files[0]));
["dragenter", "dragover"].forEach((ev) =>
  drop.addEventListener(ev, (e) => {
    e.preventDefault();
    drop.classList.add("drag");
  })
);
["dragleave", "drop"].forEach((ev) =>
  drop.addEventListener(ev, (e) => {
    e.preventDefault();
    drop.classList.remove("drag");
  })
);
drop.addEventListener("drop", (e) => setFile(e.dataTransfer.files[0]));
document.addEventListener("paste", (e) => {
  const item = [...(e.clipboardData?.items || [])].find((i) => i.type.startsWith("image/"));
  if (item) setFile(item.getAsFile());
});

analyzeBtn.addEventListener("click", async () => {
  if (!currentFile) return;
  analyzeBtn.disabled = true;
  analyzeBtn.textContent = "Analysiere...";
  errorBox.hidden = true;
  result.hidden = true;
  const fd = new FormData();
  fd.append("screenshot", currentFile);
  fd.append("hint", hint.value);
  fd.append("ticker", tickerInput.value);
  try {
    const res = await fetch("/api/analyze", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Unbekannter Fehler");
    renderResult(data);
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.hidden = false;
  } finally {
    analyzeBtn.disabled = false;
    analyzeBtn.textContent = "Analysieren";
  }
});

function renderResult(d) {
  const recEl = document.getElementById("rec");
  recEl.textContent = d.recommendation || "WAIT";
  recEl.className = "rec " + (d.recommendation || "WAIT");
  document.getElementById("confidence").textContent =
    d.confidence != null ? `Confidence ${d.confidence}%` : "";
  document.getElementById("risk").textContent = d.risk ? `Risiko ${d.risk}` : "";
  document.getElementById("ticker").textContent = d.ticker || "";
  document.getElementById("timeframe").textContent = d.timeframe || "";
  document.getElementById("reasoning").textContent = d.reasoning || "";
  const sig = document.getElementById("signals");
  sig.innerHTML = "";
  (d.signals || []).forEach((s) => {
    const li = document.createElement("li");
    li.textContent = s;
    sig.appendChild(li);
  });
  const levels = document.getElementById("levels");
  levels.innerHTML = "";
  const pairs = [
    ["Entry", d.entry],
    ["Stop", d.stop_loss],
    ["Ziel", d.target],
  ];
  pairs.forEach(([k, v]) => {
    if (!v) return;
    const wrap = document.createElement("div");
    wrap.innerHTML = `<dt>${k}</dt><dd>${v}</dd>`;
    levels.appendChild(wrap);
  });
  const comp = document.getElementById("components");
  if (d.components) {
    const c = d.components;
    const parts = [
      `Engine: ${d.engine || "?"}`,
      `Bild ${fmt(c.image)}`,
      `News ${fmt(c.news)} (${c.headlines_fetched} Headlines)`,
      `Event ${fmt(c.event)}`,
      `Σ ${fmt(c.combined)}`,
    ];
    if (c.days_to_earnings != null) parts.push(`Earnings in ${c.days_to_earnings}d`);
    comp.textContent = parts.join(" · ");
    comp.hidden = false;
  } else {
    comp.hidden = true;
  }
  result.hidden = false;
}

function fmt(n) {
  if (n == null || isNaN(n)) return "–";
  const s = n > 0 ? "+" : "";
  return s + n.toFixed(2);
}

async function loadEngine() {
  try {
    const res = await fetch("/api/status");
    const data = await res.json();
    engineBadge.textContent = data.engine === "claude" ? "Claude Vision" : "Heuristik (offline)";
    engineBadge.className = "engine-badge " + data.engine;
  } catch {}
}
loadEngine();

// --- Calendar ---
const cal = document.getElementById("calendar");
const addForm = document.getElementById("addForm");

async function loadCalendar() {
  const res = await fetch("/api/earnings");
  const items = await res.json();
  cal.innerHTML = "";
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const soonMs = 7 * 24 * 60 * 60 * 1000;
  items.forEach((it) => {
    const li = document.createElement("li");
    const d = new Date(it.date + "T00:00:00");
    const diff = d - today;
    if (diff < 0) li.classList.add("past");
    else if (diff === 0) li.classList.add("today");
    else if (diff <= soonMs) li.classList.add("soon");
    li.innerHTML = `
      <span class="date">${formatDate(d)}</span>
      <span class="ticker">${it.ticker}</span>
      <span class="name">${it.name || ""}</span>
      <span class="note">${it.note || ""}</span>
      <button class="del" title="Löschen">×</button>`;
    li.querySelector(".del").addEventListener("click", async () => {
      await fetch(`/api/earnings/${it.ticker}/${it.date}`, { method: "DELETE" });
      loadCalendar();
    });
    cal.appendChild(li);
  });
}

function formatDate(d) {
  return d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "2-digit" });
}

addForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    ticker: document.getElementById("e-ticker").value,
    name: document.getElementById("e-name").value,
    date: document.getElementById("e-date").value,
    note: document.getElementById("e-note").value,
  };
  const res = await fetch("/api/earnings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (res.ok) {
    addForm.reset();
    loadCalendar();
  }
});

loadCalendar();
