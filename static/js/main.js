const socket = typeof io !== "undefined" ? io() : null;
if (socket) {
  socket.on("connect", () => {
    if (document.body.dataset.admin === "true") socket.emit("join_admin");
  });
  socket.on("balance_update", data => {
    document.querySelectorAll("[data-live-balance]").forEach(el => {
      el.textContent = "₹" + Number(data.balance).toLocaleString("en-IN", {minimumFractionDigits:2});
    });
  });
  socket.on("transfer_toast", data => {
    showToast(`₹${Number(data.amount).toLocaleString("en-IN")} Received from ${data.sender}`);
  });
  socket.on("new_transaction", data => {
    const feed = document.getElementById("live-feed");
    if (feed) {
      const item = document.createElement("div");
      item.className = "txn-row";
      const isCredit = data.type === "Deposit";
      item.innerHTML = `<div class="txn-icon">${data.type[0]}</div><div><strong>${data.note || data.type}</strong><small>${data.txn_id} · ${data.date} ${data.time}</small></div><div class="txn-amount ${isCredit?"credit":"debit"}">${isCredit?"+":"-"}₹${Number(data.amount).toLocaleString("en-IN")}<small>Bal ₹${Number(data.balance_after).toLocaleString("en-IN")}</small></div>`;
      feed.prepend(item);
    }
  });
  socket.on("admin_update", () => {
    if (window.location.pathname.startsWith("/admin")) setTimeout(() => window.location.reload(), 400);
  });
}

function showToast(message) {
  let container = document.getElementById("toast-container");
  if (!container) return;
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 5000);
}

function quickSend(account) {
  const input = document.querySelector("[name=destination]");
  if (input) { input.value = account; input.focus(); }
}

function fillDemoLogin(email, password) {
  const emailInput = document.querySelector("[name=email]");
  const passwordInput = document.querySelector("[name=password]");
  if (emailInput) emailInput.value = email;
  if (passwordInput) passwordInput.value = password;
  passwordInput?.focus();
}

function showPaymentTab(tab) {
  document.getElementById("bill-form").hidden = tab !== "bill";
  document.getElementById("recharge-form").hidden = tab !== "recharge";
  document.querySelectorAll(".tab").forEach((el,i) => el.classList.toggle("active", (tab==="bill" ? i===0 : i===1)));
}

async function loadCharts() {
  if (!document.getElementById("monthlyChart")) return;
  const response = await fetch("/api/dashboard-data");
  if (!response.ok) return;
  const data = await response.json();
  const months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
  const expense = data.monthly_expense;
  new Chart(document.getElementById("monthlyChart"), {
    type:"bar",
    data:{labels:months,datasets:[{label:"Expense (₹)",data:expense,backgroundColor:"#1264a3",borderRadius:5}]},
    options:{responsive:true,plugins:{legend:{display:false}}}
  });
  new Chart(document.getElementById("sixMonthChart"), {
    type:"bar",
    data:{labels:months.slice(6),datasets:[{label:"Expense (₹)",data:expense.slice(6),backgroundColor:"#18a7b5",borderRadius:5}]},
    options:{responsive:true,plugins:{legend:{display:false}}}
  });
  new Chart(document.getElementById("categoryChart"), {
    type:"pie",
    data:{labels:Object.keys(data.category_totals),datasets:[{data:Object.values(data.category_totals),backgroundColor:["#1264a3","#18a7b5","#f0a44b","#8e67c5","#65b7a7","#d84a4a"]}]},
    options:{responsive:true}
  });
}

loadCharts();

const adminSearch = document.getElementById("admin-search");
if (adminSearch) {
  let timer;
  adminSearch.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const q = adminSearch.value.trim();
      if (!q) return;
      const response = await fetch(`/api/admin/search?q=${encodeURIComponent(q)}`);
      const data = await response.json();
      showToast(`${data.customers.length} customers · ${data.transactions.length} transactions found`);
    }, 350);
  });
}
