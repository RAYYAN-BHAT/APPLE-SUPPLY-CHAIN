const $ = (selector) => document.querySelector(selector);
const message = $("#message");
let currentUser = null;

async function api(path, options) {
  options = options || {};
  const response = await fetch(path, {
    ...options,
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && path !== "/auth/login") showLogin();
    const error = new Error(
      typeof data.detail === "string" ? data.detail : "Request failed (" + response.status + ")"
    );
    error.status = response.status;
    throw error;
  }
  return data;
}

function safe(value) {
  return String(value === null || value === undefined ? "" : value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function renderRows(elementId, rows, columns) {
  const body = document.getElementById(elementId);
  if (!rows || rows.length === 0) {
    body.innerHTML = "<tr><td colspan=\"" + columns.length + "\">No records yet</td></tr>";
    return;
  }
  body.innerHTML = rows.map((row) =>
    "<tr>" + columns.map((column) => "<td>" + safe(row[column]) + "</td>").join("") + "</tr>"
  ).join("");
}

function setOptions(resource, rows, idField, labelFn) {
  document.querySelectorAll('[data-options="' + resource + '"]').forEach((select) => {
    const previous = select.value;
    const firstLabel = select.required ? "Choose…" : "None";
    select.innerHTML = "<option value=\"\">" + firstLabel + "</option>" + rows.map((row) =>
      "<option value=\"" + safe(row[idField]) + "\">" + safe(labelFn(row)) + "</option>"
    ).join("");
    if ([...select.options].some((option) => option.value === previous)) select.value = previous;
  });
}

function showMessage(text, kind) {
  message.textContent = text;
  message.className = kind;
}

function showLogin() {
  currentUser = null;
  $("#workspace").hidden = true;
  $("#main-nav").hidden = true;
  $("#account-bar").hidden = true;
  $("#login-panel").hidden = false;
  document.querySelectorAll("tbody").forEach((body) => { body.innerHTML = ""; });
}

function showSignedIn(user) {
  currentUser = user;
  $("#login-panel").hidden = true;
  $("#workspace").hidden = false;
  $("#main-nav").hidden = false;
  $("#account-bar").hidden = false;
  const owner = user.account_type === "owner";
  $("#account-label").textContent = (owner ? "Database owner: " : "Farmer: ") + user.email;

  document.querySelectorAll(".owner-only").forEach((element) => {
    element.hidden = !owner;
    element.querySelectorAll("input, select, button").forEach((control) => {
      control.disabled = !owner;
    });
  });
  document.querySelectorAll(".farmer-only").forEach((element) => {
    element.hidden = owner;
    element.disabled = owner;
    if (!owner && element.name === "farmer_id") element.value = user.farmer_id;
  });
}

async function loadAll() {
  const owner = currentUser.account_type === "owner";
  try {
    const requests = [
      owner ? api("/districts?limit=500") : Promise.resolve({ items: [] }),
      owner ? api("/farmers?limit=500") : Promise.resolve({ items: [] }),
      owner ? api("/users?limit=500") : Promise.resolve({ items: [] }),
      api("/orchards?limit=500"),
      api("/apple-boxes?limit=500"),
      api("/dispatches?limit=500"),
      api("/payments?limit=500"),
      api("/expenses?limit=500"),
      api("/inventory?limit=500"),
      api("/pending-dues"),
      api("/profit"),
    ];
    const results = await Promise.all(requests);
    const districts = results[0], farmers = results[1], users = results[2];
    const orchards = results[3], batches = results[4], dispatches = results[5];
    const payments = results[6], expenses = results[7], inventory = results[8];
    const dues = results[9], profit = results[10];

    renderRows("district-rows", districts.items, ["district_name"]);
    renderRows("farmer-rows", farmers.items, ["farmer_name", "phone_no", "village", "district_name"]);
    renderRows("user-rows", users.items, ["email", "account_type", "farmer_name"]);
    renderRows("orchard-rows", orchards.items, ["orchard_name", "area_kanals", "farmer_name"]);
    renderRows("batch-rows", batches.items, ["orchard_name", "variety_name", "grade", "layers", "box_count", "packed_date"]);
    renderRows("dispatch-rows", dispatches.items, ["farmer_name", "buyer_or_mandi", "truck_no", "boxes_sent", "rate_per_box", "dispatch_date"]);
    renderRows("payment-rows", payments.items, ["farmer_name", "buyer_or_mandi", "amount_paid", "payment_date", "payment_mode"]);
    renderRows("expense-rows", expenses.items, ["orchard_name", "farmer_name", "category", "amount", "expense_date", "notes"]);
    renderRows("inventory-rows", inventory.items, ["orchard_name", "variety_name", "total_boxes", "boxes_dispatched", "remaining_boxes"]);
    renderRows("dues-rows", dues, ["farmer_name", "buyer_or_mandi", "pending_amount"]);
    renderRows("profit-rows", profit, ["year", "orchard_name", "net_revenue", "total_expenses", "net_profit"]);

    setOptions("districts", districts.items, "district_id", (row) => row.district_name);
    setOptions("farmers", farmers.items, "farmer_id", (row) => row.farmer_name + " — " + row.village);
    setOptions("orchards", orchards.items, "orchard_id", (row) => row.orchard_name + " — " + row.farmer_name);
    setOptions("batches", inventory.items, "box_batch_id", (row) =>
      row.orchard_name + " — " + row.variety_name + " (" + row.remaining_boxes + " left)"
    );
    setOptions("dispatches", dispatches.items, "dispatch_id", (row) =>
      row.buyer_or_mandi + " — " + row.dispatch_date + " — " + row.truck_no + " — " + row.boxes_sent + " boxes"
    );
    $("#connection").textContent = "Connected. Lists show up to 500 records each.";
  } catch (error) {
    if (error.status === 401) {
      showLogin();
      showMessage("Your session expired. Please sign in again.", "error");
      return;
    }
    $("#connection").textContent = "Could not load records from the API.";
    showMessage(error.message, "error");
  }
}

$("#login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const body = Object.fromEntries(new FormData(form).entries());
  try {
    const user = await api("/auth/login", { method: "POST", body: JSON.stringify(body) });
    form.reset();
    showMessage("", "");
    showSignedIn(user);
    await loadAll();
  } catch (error) {
    showMessage(error.message, "error");
  }
});

$("#farmer-signup-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const body = Object.fromEntries(new FormData(form).entries());
  body.district_id = Number(body.district_id);
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    await api("/auth/signup", { method: "POST", body: JSON.stringify(body) });
    $("#login-form [name=email]").value = body.email;
    form.reset();
    showMessage("Account created. Sign in with your email and password.", "success");
  } catch (error) {
    showMessage(error.message, "error");
  } finally {
    button.disabled = false;
  }
});

$("#logout-button").addEventListener("click", async () => {
  try { await api("/auth/logout", { method: "POST" }); } catch (_) {}
  showLogin();
  showMessage("", "");
  $("#connection").textContent = "Sign in to load records.";
});

document.querySelectorAll("form[data-endpoint]").forEach((form) => {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      const body = {};
      for (const [key, value] of new FormData(form).entries()) {
        if (value === "") continue;
        const field = form.elements.namedItem(key);
        body[key] = field.type === "number" ? Number(value) : value;
      }
      if (form.dataset.endpoint === "/orchards" && currentUser.account_type === "farmer") {
        body.farmer_id = currentUser.farmer_id;
      }
      await api(form.dataset.endpoint, {
        method: "POST",
        body: JSON.stringify(body),
      });
      showMessage("Saved successfully.", "success");
      form.reset();
      await loadAll();
    } catch (error) {
      showMessage(error.message, "error");
    } finally {
      button.disabled = false;
    }
  });
});

async function start() {
  try {
    const districts = await api("/auth/districts");
    setOptions("signup-districts", districts, "district_id", (row) => row.district_name);
  } catch (error) {
    showMessage("Could not load districts for sign-up: " + error.message, "error");
  }
  try {
    const user = await api("/auth/me");
    showSignedIn(user);
    await loadAll();
  } catch (_) {
    showLogin();
    $("#connection").textContent = "Sign in to load records.";
  }
}

start();
