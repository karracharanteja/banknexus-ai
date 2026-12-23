const state = {
  user: null,
  mode: "local_demo",
  dashboard: null,
  authMode: "login",
  cashflowChart: null,
  categoryChart: null,
};

const fmtINR = (val) =>
  "INR " + Number(val || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 3400);
}

function showView(name) {
  document.querySelectorAll(".view").forEach((v) => v.classList.add("hidden"));
  const target = document.getElementById(`view-${name}`);
  if (target) target.classList.remove("hidden");
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === name);
  });
  if (name === "admin" && state.user?.role === "admin") {
    loadAdminCustomers();
  }
}

function openAuthModal(mode = "login") {
  state.authMode = mode;
  document.getElementById("authModal").classList.remove("hidden");
  document.getElementById("authTitle").textContent = mode === "login" ? "Sign In to BANKNEXUS AI" : "Create Demo Account";
  document.getElementById("authSubmitBtn").textContent = mode === "login" ? "Sign In" : "Register";
  document.getElementById("nameField").classList.toggle("hidden", mode === "login");
  document.getElementById("authToggleLink").textContent =
    mode === "login" ? "Create new account" : "Already have an account?";
}

function closeAuthModal() {
  document.getElementById("authModal").classList.add("hidden");
}

function toggleAuthMode() {
  openAuthModal(state.authMode === "login" ? "register" : "login");
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

async function initApp() {
  initHeroCanvas();
  await loadPublicStats();
  try {
    const status = await api("/api/status");
    state.mode = status.mode;
    const badge = document.getElementById("modeBadge");
    badge.textContent = status.mode === "aws" ? "AWS Live" : "Local Demo";
    badge.classList.toggle("aws", status.mode === "aws");
    if (status.authenticated && status.user) {
      state.user = status.user;
      updateAuthUI();
      await loadDashboard();
    }
  } catch (e) {
    toast("Backend connection error: " + e.message);
  }
  updateEmiPreview();
}

async function loadPublicStats() {
  try {
    const s = await api("/api/public-stats");
    document.getElementById("pubAum").textContent = fmtINR(s.total_aum);
    document.getElementById("pubTxns").textContent = s.total_transactions;
    document.getElementById("pubAlerts").textContent = s.active_alerts;
    document.getElementById("pubUptime").textContent = `${s.uptime_pct}%`;
  } catch (_) {}
}

function updateAuthUI() {
  const loggedIn = Boolean(state.user);
  document.querySelectorAll(".auth-only").forEach((el) => el.classList.toggle("hidden", !loggedIn));
  document.querySelectorAll(".admin-only").forEach((el) =>
    el.classList.toggle("hidden", !loggedIn || state.user.role !== "admin")
  );
  document.getElementById("loginBtn").classList.toggle("hidden", loggedIn);
  document.getElementById("logoutBtn").classList.toggle("hidden", !loggedIn);
  const label = document.getElementById("userLabel");
  label.classList.toggle("hidden", !loggedIn);
  if (loggedIn) {
    label.textContent = `${state.user.name} (${state.user.role.toUpperCase()})`;
  }
}

async function demoLogin(email, password) {
  try {
    const data = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    state.user = data.user;
    updateAuthUI();
    await loadDashboard();
    showView("dashboard");
    toast(`Welcome back, ${state.user.name}!`);
  } catch (e) {
    toast(e.message);
  }
}

async function logout() {
  await api("/api/auth/logout", { method: "POST" });
  state.user = null;
  state.dashboard = null;
  updateAuthUI();
  showView("home");
  toast("Signed out safely.");
}

document.getElementById("authForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const email = document.getElementById("authEmail").value.trim();
  const password = document.getElementById("authPassword").value;
  const name = document.getElementById("authName").value.trim();
  try {
    const endpoint = state.authMode === "login" ? "/api/auth/login" : "/api/auth/register";
    const payload = state.authMode === "login" ? { email, password } : { name, email, password };
    const data = await api(endpoint, { method: "POST", body: JSON.stringify(payload) });
    state.user = data.user;
    closeAuthModal();
    updateAuthUI();
    await loadDashboard();
    showView("dashboard");
    toast(`Signed in as ${state.user.name}`);
  } catch (err) {
    toast(err.message);
  }
});

async function loadDashboard() {
  const data = await api("/api/dashboard");
  state.dashboard = data;
  const s = data.summary;

  document.getElementById("dashGreeting").textContent = `Welcome, ${data.user.name}`;
  document.getElementById("kpiBalance").textContent = fmtINR(s.total_balance);
  document.getElementById("kpiAccCount").textContent = `${s.account_count} Active Account(s)`;
  document.getElementById("kpiDeposits").textContent = fmtINR(s.total_deposits);
  document.getElementById("kpiWithdrawals").textContent = fmtINR(s.total_withdrawals);
  document.getElementById("kpiAlerts").textContent = s.open_alerts;

  renderAccounts();
  renderTransactions();
  renderFraudAlerts();
  renderLoans();
  renderNotifications();
  renderCharts();
  loadPublicStats();
}

function renderAccounts() {
  const accs = state.dashboard?.accounts || [];
  document.getElementById("accountsGrid").innerHTML = accs
    .map(
      (a) => `
    <div class="glass">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <span class="badge badge-blue">${a.account_type}</span>
        <span class="badge badge-green">${a.status}</span>
      </div>
      <div class="kpi-val" style="margin-top:12px;">${fmtINR(a.balance)}</div>
      <div style="font-size:0.84rem;color:var(--accent-cyan);margin-top:4px;">${a.account_number}</div>
      <div style="font-size:0.78rem;color:var(--text-secondary);margin-top:6px;">${a.branch} · ${a.interest_rate}% APY</div>
    </div>`
    )
    .join("");

  const sel = document.getElementById("fromAccountSelect");
  sel.innerHTML = accs
    .map((a) => `<option value="${a.account_id}">${a.account_type} — ${a.account_number} (${fmtINR(a.balance)})</option>`)
    .join("");
}

function statusBadge(st) {
  if (st === "Completed" || st === "Approved" || st === "Resolved" || st === "Cleared") return `<span class="badge badge-green">${st}</span>`;
  if (st === "Flagged" || st === "Critical" || st === "Rejected") return `<span class="badge badge-red">${st}</span>`;
  return `<span class="badge badge-amber">${st}</span>`;
}

function renderTransactions() {
  const txns = state.dashboard?.transactions || [];
  const q = (document.getElementById("txnSearch")?.value || "").toLowerCase();
  const stFilter = document.getElementById("txnStatusFilter")?.value || "";

  document.getElementById("recentTxnBody").innerHTML = txns
    .slice(0, 6)
    .map(
      (t) => `
    <tr>
      <td><code>${t.transaction_id}</code></td>
      <td>${t.category}</td>
      <td>${t.counterparty}</td>
      <td style="color:${t.type === "deposit" ? "#6ee7b7" : "#f1f5f9"}">${t.type === "deposit" ? "+" : "-"}${fmtINR(t.amount)}</td>
      <td>${t.risk_score}/100</td>
      <td>${statusBadge(t.status)}</td>
    </tr>`
    )
    .join("");

  const filtered = txns.filter((t) => {
    const matchQ = !q || `${t.transaction_id} ${t.counterparty} ${t.category}`.toLowerCase().includes(q);
    const matchSt = !stFilter || t.status === stFilter;
    return matchQ && matchSt;
  });

  document.getElementById("fullTxnBody").innerHTML = filtered
    .map(
      (t) => `
    <tr>
      <td><code>${t.transaction_id}</code></td>
      <td style="font-size:0.8rem;color:var(--text-secondary);">${(t.timestamp || "").slice(0, 19).replace("T", " ")}</td>
      <td style="text-transform:capitalize;">${t.type}</td>
      <td>${t.category}</td>
      <td>${t.counterparty}</td>
      <td>${fmtINR(t.amount)}</td>
      <td>${t.risk_score}/100</td>
      <td>${statusBadge(t.status)}</td>
    </tr>`
    )
    .join("");
}

function renderFraudAlerts() {
  const alerts = state.dashboard?.fraud_alerts || [];
  document.getElementById("fraudBody").innerHTML = alerts.length
    ? alerts
        .map(
          (a) => `
    <tr>
      <td><code>${a.alert_id}</code></td>
      <td><code>${a.transaction_id}</code></td>
      <td><strong>${a.risk_score}/100</strong></td>
      <td>${statusBadge(a.severity)}</td>
      <td style="max-width:260px;">${a.reason}</td>
      <td>${statusBadge(a.status)}</td>
      <td style="display:flex;gap:6px;">
        <button class="btn btn-secondary btn-sm" onclick="reviewAlert('${a.alert_id}','Investigating')">Investigate</button>
        <button class="btn btn-primary btn-sm" onclick="reviewAlert('${a.alert_id}','Resolved')">Resolve</button>
      </td>
    </tr>`
        )
        .join("")
    : `<tr><td colspan="7" style="color:var(--text-secondary);">No fraud alerts recorded.</td></tr>`;
}

async function reviewAlert(alertId, status) {
  try {
    await api(`/api/fraud-alerts/${alertId}/review`, {
      method: "POST",
      body: JSON.stringify({ status, reviewer_notes: `Marked ${status} via dashboard` }),
    });
    await loadDashboard();
    toast(`Alert ${alertId} updated to ${status}. SNS notification logged.`);
  } catch (e) {
    toast(e.message);
  }
}

function renderLoans() {
  const loans = state.dashboard?.loans || [];
  document.getElementById("loansBody").innerHTML = loans
    .map(
      (l) => `
    <tr>
      <td><code>${l.loan_id}</code></td>
      <td>${l.loan_type}</td>
      <td>${fmtINR(l.principal)}</td>
      <td>${fmtINR(l.emi)}</td>
      <td>${statusBadge(l.status)}</td>
    </tr>`
    )
    .join("");

  document.getElementById("adminLoansBody").innerHTML = loans
    .map(
      (l) => `
    <tr>
      <td><code>${l.loan_id}</code></td>
      <td>${l.loan_type}</td>
      <td>${fmtINR(l.principal)}</td>
      <td>${statusBadge(l.status)}</td>
      <td style="display:flex;gap:6px;">
        <button class="btn btn-primary btn-sm" onclick="decideLoan('${l.loan_id}','Approved')">Approve</button>
        <button class="btn btn-danger btn-sm" onclick="decideLoan('${l.loan_id}','Rejected')">Reject</button>
      </td>
    </tr>`
    )
    .join("");
}

async function decideLoan(loanId, status) {
  try {
    await api(`/api/loans/${loanId}/status`, { method: "POST", body: JSON.stringify({ status }) });
    await loadDashboard();
    toast(`Loan ${loanId} marked ${status}.`);
  } catch (e) {
    toast(e.message);
  }
}

function renderNotifications() {
  const notifs = state.dashboard?.notifications || [];
  document.getElementById("notifLog").innerHTML = notifs
    .map(
      (n) => `
    <div style="padding:10px 12px;border-radius:10px;background:rgba(4,8,20,0.65);border:1px solid rgba(56,189,248,0.18);">
      <div style="display:flex;justify-content:space-between;font-size:0.75rem;color:var(--accent-cyan);">
        <span>${n.event_type} · ${n.channel}</span>
        <span>${n.status}</span>
      </div>
      <div style="font-weight:600;font-size:0.86rem;margin-top:3px;">${n.subject}</div>
      <div style="font-size:0.8rem;color:var(--text-secondary);margin-top:2px;">${n.message}</div>
    </div>`
    )
    .join("");
}

function renderCharts() {
  if (!window.Chart || !state.dashboard) return;
  const s = state.dashboard.summary;
  const ctx1 = document.getElementById("cashflowChart").getContext("2d");
  if (state.cashflowChart) state.cashflowChart.destroy();
  state.cashflowChart = new Chart(ctx1, {
    type: "bar",
    data: {
      labels: ["Total Deposits", "Total Outflows", "Net Cashflow"],
      datasets: [
        {
          label: "INR",
          data: [s.total_deposits, s.total_withdrawals, s.net_flow],
          backgroundColor: ["rgba(16,185,129,0.7)", "rgba(244,63,94,0.7)", "rgba(34,211,238,0.75)"],
          borderRadius: 8,
        },
      ],
    },
    options: {
      responsive: true,
      plugins: { legend: { display: false } },
      scales: { x: { ticks: { color: "#94a3b8" } }, y: { ticks: { color: "#94a3b8" } } },
    },
  });

  const cats = state.dashboard.category_breakdown || {};
  const ctx2 = document.getElementById("categoryChart").getContext("2d");
  if (state.categoryChart) state.categoryChart.destroy();
  state.categoryChart = new Chart(ctx2, {
    type: "doughnut",
    data: {
      labels: Object.keys(cats),
      datasets: [
        {
          data: Object.values(cats),
          backgroundColor: ["#22d3ee", "#3b82f6", "#8b5cf6", "#10b981", "#f59e0b", "#f43f5e", "#6366f1"],
          borderWidth: 0,
        },
      ],
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom", labels: { color: "#cbd5e1", boxWidth: 12 } } },
    },
  });
}

async function loadAdminCustomers() {
  try {
    const data = await api("/api/admin/customers");
    document.getElementById("adminCustomersBody").innerHTML = data.customers
      .map(
        (c) => `
      <tr>
        <td><code>${c.customer_id}</code></td>
        <td>${c.name}</td>
        <td>${c.email}</td>
        <td style="text-transform:uppercase;font-size:0.78rem;">${c.role}</td>
        <td>${statusBadge(c.kyc_status)}</td>
      </tr>`
      )
      .join("");
  } catch (e) {
    toast(e.message);
  }
}

document.getElementById("createAccountForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  try {
    await api("/api/accounts", { method: "POST", body: JSON.stringify(Object.fromEntries(fd)) });
    await loadDashboard();
    toast("New bank account created!");
  } catch (err) {
    toast(err.message);
  }
});

document.getElementById("transferForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  try {
    const res = await api("/api/transfers", { method: "POST", body: JSON.stringify(Object.fromEntries(fd)) });
    await loadDashboard();
    if (res.fraud_alert) {
      toast(`Transaction FLAGGED (Score ${res.fraud_alert.risk_score}/100)! Fraud alert & SNS triggered.`);
    } else {
      toast(`Transaction ${res.transaction.transaction_id} completed successfully.`);
    }
    e.target.reset();
  } catch (err) {
    toast(err.message);
  }
});

function updateEmiPreview() {
  const rates = { "Home Loan": 8.4, "EV Auto Loan": 8.9, "Business Loan": 9.8, "Personal Loan": 10.9 };
  const type = document.getElementById("loanType").value;
  const p = Number(document.getElementById("loanPrincipal").value || 0);
  const n = Number(document.getElementById("loanTenure").value || 12);
  const r = (rates[type] || 10.5) / 1200;
  const emi = r === 0 ? p / n : (p * r * Math.pow(1 + r, n)) / (Math.pow(1 + r, n) - 1);
  document.getElementById("emiPreview").textContent = fmtINR(isFinite(emi) ? emi : 0);
}

document.getElementById("loanForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  try {
    await api("/api/loans", { method: "POST", body: JSON.stringify(Object.fromEntries(fd)) });
    await loadDashboard();
    toast("Loan application submitted & SNS notification logged.");
  } catch (err) {
    toast(err.message);
  }
});

document.getElementById("chatForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = document.getElementById("chatInput");
  const msg = input.value.trim();
  if (!msg) return;
  const box = document.getElementById("chatBox");
  box.innerHTML += `<div class="msg msg-user">${msg}</div>`;
  input.value = "";
  try {
    const res = await api("/api/ai-assistant", { method: "POST", body: JSON.stringify({ message: msg }) });
    box.innerHTML += `<div class="msg msg-ai">${res.reply}</div>`;
    box.scrollTop = box.scrollHeight;
  } catch (err) {
    box.innerHTML += `<div class="msg msg-ai">Error: ${err.message}</div>`;
  }
});

function initHeroCanvas() {
  const canvas = document.getElementById("heroCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const resize = () => {
    canvas.width = canvas.offsetWidth || 900;
    canvas.height = canvas.offsetHeight || 380;
  };
  resize();
  window.addEventListener("resize", resize);
  const pts = Array.from({ length: 38 }, () => ({
    x: Math.random() * canvas.width,
    y: Math.random() * canvas.height,
    vx: (Math.random() - 0.5) * 0.6,
    vy: (Math.random() - 0.5) * 0.6,
  }));
  function draw() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    pts.forEach((p, i) => {
      p.x += p.vx;
      p.y += p.vy;
      if (p.x < 0 || p.x > canvas.width) p.vx *= -1;
      if (p.y < 0 || p.y > canvas.height) p.vy *= -1;
      ctx.fillStyle = "rgba(34,211,238,0.8)";
      ctx.beginPath();
      ctx.arc(p.x, p.y, 2, 0, Math.PI * 2);
      ctx.fill();
      for (let j = i + 1; j < pts.length; j++) {
        const d = Math.hypot(p.x - pts[j].x, p.y - pts[j].y);
        if (d < 130) {
          ctx.strokeStyle = `rgba(56,189,248,${(1 - d / 130) * 0.25})`;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(pts[j].x, pts[j].y);
          ctx.stroke();
        }
      }
    });
    requestAnimationFrame(draw);
  }
  draw();
}

initApp();
