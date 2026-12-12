(() => {
  const STORAGE_KEY = "roam.savedJourneys.v1";
  const configUrl = "/api/cloud/config";
  let supabase = null;
  let session = null;
  let routeLayer = null;
  const $ = (selector) => document.querySelector(selector);
  const escapeText = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);

  function showMessage(message) {
    const node = document.createElement("div");
    node.className = "roam-cloud-message";
    node.setAttribute("role", "status");
    node.textContent = message;
    document.body.appendChild(node);
    window.setTimeout(() => node.remove(), 3600);
  }

  function authDialog() {
    if ($("#roamAuthDialog")) return $("#roamAuthDialog");
    const dialog = document.createElement("dialog");
    dialog.id = "roamAuthDialog";
    dialog.innerHTML = `
      <form method="dialog" class="roam-auth-card" id="roamAuthForm">
        <button class="roam-auth-close" type="button" aria-label="Close">×</button>
        <span class="roam-auth-kicker">YOUR TRAVEL SPACE</span>
        <h2 id="roamAuthTitle">Welcome back</h2>
        <p id="roamAuthDescription">Sign in to sync your journeys across your devices.</p>
        <label for="roamAuthEmail">Email address</label>
        <input id="roamAuthEmail" type="email" autocomplete="email" required maxlength="254">
        <label for="roamAuthPassword">Password</label>
        <input id="roamAuthPassword" type="password" autocomplete="current-password" required minlength="8" maxlength="128">
        <button class="primary roam-auth-submit" id="roamAuthSubmit" type="button">Sign in</button>
        <button class="roam-auth-switch" id="roamAuthSwitch" type="button">New to Roam? Create an account</button>
        <p class="roam-auth-note">Use an email address you control. If email confirmation is enabled, check your inbox before signing in.</p>
      </form>`;
    document.body.appendChild(dialog);
    let signUpMode = false;
    const title = $("#roamAuthTitle");
    const description = $("#roamAuthDescription");
    const submit = $("#roamAuthSubmit");
    const switcher = $("#roamAuthSwitch");
    const password = $("#roamAuthPassword");
    function renderMode() {
      title.textContent = signUpMode ? "Create your Roam account" : "Welcome back";
      description.textContent = signUpMode ? "Save your plans and pick them up on another device." : "Sign in to sync your journeys across your devices.";
      submit.textContent = signUpMode ? "Create account" : "Sign in";
      switcher.textContent = signUpMode ? "Already have an account? Sign in" : "New to Roam? Create an account";
      password.autocomplete = signUpMode ? "new-password" : "current-password";
    }
    switcher.addEventListener("click", () => { signUpMode = !signUpMode; renderMode(); });
    $(".roam-auth-close").addEventListener("click", () => dialog.close());
    submit.addEventListener("click", async () => {
      const email = $("#roamAuthEmail").value.trim();
      const pass = password.value;
      if (!email || pass.length < 8) { showMessage("Enter a valid email and a password with at least 8 characters."); return; }
      submit.disabled = true;
      submit.textContent = signUpMode ? "Creating…" : "Signing in…";
      try {
        if (signUpMode) {
          const { data, error } = await supabase.auth.signUp({ email, password: pass });
          if (error) throw error;
          if (!data.session) {
            showMessage("Account created. Check your email to confirm it, then sign in.");
            dialog.close();
          } else {
            showMessage("Your Roam account is ready.");
            dialog.close();
          }
        } else {
          const { error } = await supabase.auth.signInWithPassword({ email, password: pass });
          if (error) throw error;
          dialog.close();
          showMessage("Signed in. Your saved journeys are syncing.");
        }
      } catch (error) {
        showMessage(error.message || "Could not complete sign in.");
      } finally {
        submit.disabled = false;
        renderMode();
      }
    });
    renderMode();
    return dialog;
  }

  function ensureAuthStyles() {
    if ($("#roamCloudStyles")) return;
    const style = document.createElement("style");
    style.id = "roamCloudStyles";
    style.textContent = `
      #roamAuthDialog{border:1px solid #365047;border-radius:22px;background:#101a20;color:#edf5f2;padding:0;width:min(92vw,430px);box-shadow:0 28px 90px #000b}
      #roamAuthDialog::backdrop{background:#03090bd9;backdrop-filter:blur(8px)}
      .roam-auth-card{padding:28px;display:grid;gap:10px;font-family:inherit}
      .roam-auth-close{justify-self:end;border:0;background:none;color:#9aadaa;font-size:25px}
      .roam-auth-kicker{color:#a8efc8;font-size:10px;letter-spacing:2px;font-weight:800}
      .roam-auth-card h2{font:800 24px Manrope;margin:0}
      .roam-auth-card p{color:#9aadaa;font-size:12px;line-height:1.6;margin:0 0 8px}
      .roam-auth-card label{font-size:10px;color:#aabbb5;margin-top:6px}
      .roam-auth-card input{width:100%;padding:12px;border:1px solid #26363d;border-radius:10px;background:#0a1015;color:#edf5f2}
      .roam-auth-submit{margin-top:8px}
      .roam-auth-switch{border:0;background:none;color:#a8efc8;font-size:11px;padding:8px}
      .roam-auth-note{font-size:10px!important;color:#7e918b!important}
      .roam-cloud-message{position:fixed;z-index:5000;bottom:22px;left:50%;transform:translateX(-50%);max-width:min(90vw,480px);padding:12px 18px;border-radius:12px;background:#d6f27b;color:#132018;font-size:12px;font-weight:700;box-shadow:0 18px 50px #0008}
      .cloud-account{border:1px solid #365047;background:#172820;color:#a8efc8;border-radius:999px;padding:9px 13px;font-size:11px;font-weight:700}.cloud-account-danger{border-color:#875b51;background:#33201d;color:#ffd3c9}.cloud-account:disabled{opacity:.55}.cloud-data-menu{position:relative;color:#d8e8e0;font-size:11px}.cloud-data-menu summary{list-style:none;cursor:pointer;border:1px solid #365047;background:#172820;color:#a8efc8;border-radius:999px;padding:9px 13px;font-weight:700}.cloud-data-menu summary::-webkit-details-marker{display:none}.cloud-data-actions{position:absolute;right:0;top:calc(100% + 8px);z-index:6000;display:grid;gap:7px;min-width:180px;padding:10px;border:1px solid #365047;border-radius:13px;background:#101a20;box-shadow:0 16px 40px #0008}.cloud-data-actions button{border:1px solid #365047;border-radius:9px;background:#172820;color:#a8efc8;padding:9px 10px;text-align:left;font-size:10px}.cloud-data-actions button:last-child{border-color:#875b51;background:#33201d;color:#ffd3c9}.cloud-data-actions button:disabled{opacity:.55}
      .roam-route-panel{margin-top:12px;padding:13px;border:1px solid #365047;border-radius:12px;background:#0c171a;color:#d6e6df;font-size:11px;line-height:1.6}
      .roam-route-panel ol{padding-left:18px;margin:8px 0 0;max-height:145px;overflow:auto}
      .roam-route-panel li{padding:3px 0;color:#aabbb5}
    `;
    document.head.appendChild(style);
  }

  async function api(path, options = {}, requireSession = true) {
    if (requireSession && !session?.access_token) throw new Error("Sign in to use cloud journeys.");
    const response = await fetch(path, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(session?.access_token ? { Authorization: "Bearer " + session.access_token } : {}),
        ...(options.headers || {})
      }
    });
    if (response.status === 204) return null;
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Request failed.");
    return data;
  }

  function cacheCloudJourneys(rows) {
    const journeys = rows.map((row) => ({
      ...(row.journey || {}),
      id: row.id,
      title: row.title,
      savedAt: row.updated_at || row.created_at
    }));
    localStorage.setItem(STORAGE_KEY, JSON.stringify(journeys));
    if (typeof renderSaved === "function") renderSaved();
  }

  async function refreshJourneys() {
    try {
      const legacy = (() => { try { return JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]"); } catch { return []; } })();
      const rows = await api("/api/journeys");
      if (rows.length === 0 && legacy.length > 0) {
        for (const trip of legacy.slice(0, 30)) {
          if (!trip?.destination) continue;
          await api("/api/journeys", {
            method: "POST",
            body: JSON.stringify({ title: trip.destination, journey: trip })
          });
        }
        cacheCloudJourneys(await api("/api/journeys"));
        showMessage("Your existing browser-saved journeys were imported into your account.");
      } else {
        cacheCloudJourneys(rows);
      }
    } catch (error) {
      showMessage(error.message || "Could not load your cloud journeys.");
    }
  }

  function setCloudDataControls() {
    const top = $(".top-actions");
    if (!top) return;
    let menu = $("#roamCloudDataMenu");
    if (!session) {
      menu?.remove();
      return;
    }
    if (menu) return;
    menu = document.createElement("details");
    menu.id = "roamCloudDataMenu";
    menu.className = "cloud-data-menu";
    menu.innerHTML = '<summary>Data</summary><div class="cloud-data-actions"><button type="button" id="roamExportCloudData">Export cloud data</button><button type="button" id="roamDeleteCloudData">Delete cloud trip data</button></div>';
    top.appendChild(menu);
    $("#roamExportCloudData", menu).addEventListener("click", async () => {
      const button = $("#roamExportCloudData", menu);
      button.disabled = true;
      try {
        const data = await api("/api/account-data/export");
        const blob = new Blob([JSON.stringify({ app: "Roam", schemaVersion: 1, ...data }, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "roam-cloud-export-" + new Date().toISOString().slice(0, 10) + ".json";
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
        showMessage("Your cloud data export is ready. Keep the file private.");
        menu.open = false;
      } catch (error) {
        showMessage(error.message || "Could not export cloud data.");
      } finally {
        button.disabled = false;
      }
    });
    $("#roamDeleteCloudData", menu).addEventListener("click", async () => {
      const button = $("#roamDeleteCloudData", menu);
      if (!confirm("Delete all cloud-saved journeys and synced notes, checklists, reminders, preferences and budgets from your Roam account? This does not delete your login or the local copy on this device.")) return;
      button.disabled = true;
      try {
        await api("/api/account-data", { method: "DELETE" });
        localStorage.removeItem(STORAGE_KEY);
        if (typeof renderSaved === "function") renderSaved();
        showMessage("Cloud trip data deleted. Your Roam login and device-local data remain.");
        menu.open = false;
      } catch (error) {
        showMessage(error.message || "Could not delete cloud trip data.");
      } finally {
        button.disabled = false;
      }
    });
  }

  function setAccountButton() {
    let button = $("#roamAccountButton");
    if (!button) {
      button = document.createElement("button");
      button.id = "roamAccountButton";
      button.className = "cloud-account";
      $(".top-actions")?.appendChild(button);
    }
    button.textContent = session ? "Account · " + (session.user?.email || "Signed in") : "Sign in to sync";
    setCloudDataControls();
    button.onclick = async () => {
      if (!session) {
        const dialog = authDialog();
        dialog.showModal();
        return;
      }
      if (confirm("Sign out of Roam on this browser? Cloud journeys remain in your account.")) {
        await supabase.auth.signOut();
      }
    };
  }

  function replaceLocalSaveHandler() {
    const original = $("#saveTrip");
    if (!original) return;
    const replacement = original.cloneNode(true);
    original.replaceWith(replacement);
    replacement.addEventListener("click", async () => {
      if (!session) {
        const dialog = authDialog();
        dialog.showModal();
        showMessage("Sign in to save this journey to your account.");
        return;
      }
      if (!window.currentTrip && typeof currentTrip === "undefined") {
        showMessage("Create an itinerary or add places before saving.");
        return;
      }
      const trip = currentTrip;
      if (!trip?.destination) return;
      replacement.disabled = true;
      replacement.textContent = "Saving…";
      try {
        await api("/api/journeys", {
          method: "POST",
          body: JSON.stringify({ title: trip.destination, journey: trip })
        });
        await refreshJourneys();
        showMessage("Journey saved to your Roam account.");
      } catch (error) {
        showMessage(error.message || "Could not save this journey.");
      } finally {
        replacement.disabled = false;
        replacement.textContent = "Save this journey ↗";
      }
    });
  }

  function connectDeleteHandler() {
    const list = $("#savedList");
    if (!list) return;
    list.addEventListener("click", async (event) => {
      const button = event.target.closest("[data-delete]");
      if (!button || !session) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      try {
        await api("/api/journeys/" + encodeURIComponent(button.dataset.delete), { method: "DELETE" });
        await refreshJourneys();
        showMessage("Journey deleted from your account.");
      } catch (error) {
        showMessage(error.message || "Could not delete this journey.");
      }
    }, true);
  }

  function addRoutePlanner() {
    const planner = $("#planner");
    if (!planner || $("#roamRouteButton")) return;
    const button = document.createElement("button");
    button.id = "roamRouteButton";
    button.className = "primary";
    button.type = "button";
    button.style.cssText = "width:100%;margin-top:10px";
    button.textContent = "↗ Build a road route from my saved stops";
    const output = document.createElement("div");
    output.id = "roamRouteOutput";
    output.className = "roam-route-panel";
    output.hidden = true;
    $("#saveTrip")?.after(button);
    button.after(output);
    button.addEventListener("click", async () => {
      const stops = currentTrip?.places || [];
      if (stops.length < 2) {
        showMessage("Add at least two places to your journey from the nearby places list.");
        return;
      }
      button.disabled = true;
      button.textContent = "Finding a route…";
      try {
        const data = await api("/api/route", {
          method: "POST",
          body: JSON.stringify({ waypoints: stops.slice(0, 10).map((place) => ({
            lat: place.lat, lon: place.lon, name: place.name
          })) })
        }, false);
        if (routeLayer) map.removeLayer(routeLayer);
        routeLayer = L.geoJSON(data.geometry, {
          style: { color: "#a8efc8", weight: 5, opacity: 0.9 }
        }).addTo(map);
        map.fitBounds(routeLayer.getBounds().pad(0.12));
        const steps = data.steps.map((step) => "<li>" + escapeText(step.instruction) +
          (step.distance_m ? " · " + Math.round(step.distance_m) + " m" : "") + "</li>").join("");
        output.innerHTML = "<strong>" + data.distance_km + " km · " +
          data.duration_minutes + " min estimated driving</strong><br><span>Driving route · estimates can change with traffic and road conditions.</span>" +
          "<ol>" + steps + "</ol><small>Route data: OSRM / OpenStreetMap. Follow local signs and current road guidance.</small>";
        output.hidden = false;
        showMessage("Your route is ready.");
      } catch (error) {
        showMessage(error.message || "Could not build this route.");
      } finally {
        button.disabled = false;
        button.textContent = "↗ Build a road route from my saved stops";
      }
    });
  }

  async function init() {
    ensureAuthStyles();
    connectDeleteHandler();
    addRoutePlanner();
    try {
      const response = await fetch(configUrl);
      const config = await response.json();
      if (!config.enabled) {
        const button = $("#roamAccountButton");
        if (button) button.disabled = true;
        showMessage("Cloud journeys will be available after the app's Supabase settings are connected.");
        return;
      }
      const script = document.createElement("script");
      script.src = "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.95.0/dist/umd/supabase.min.js";
      script.onload = async () => {
        supabase = window.supabase.createClient(config.url, config.publishable_key);
        replaceLocalSaveHandler();
        const { data } = await supabase.auth.getSession();
        session = data.session;
        window.roamCloud = {
          isSignedIn: () => Boolean(session?.access_token),
          getTravelData: () => api("/api/travel-data"),
          saveTravelData: (data) => api("/api/travel-data", { method: "PUT", body: JSON.stringify({ data }) })
        };
        setAccountButton();
        window.dispatchEvent(new Event("roam:auth-changed"));
        if (session) await refreshJourneys();
        supabase.auth.onAuthStateChange(async (_event, nextSession) => {
          session = nextSession;
          setAccountButton();
          window.dispatchEvent(new Event("roam:auth-changed"));
          if (session) {
            await refreshJourneys();
          } else {
            localStorage.removeItem(STORAGE_KEY);
            if (typeof renderSaved === "function") renderSaved();
          }
        });
      };
      script.onerror = () => showMessage("Could not load the secure sign-in library. Refresh and try again.");
      document.head.appendChild(script);
      setAccountButton();
    } catch {
      showMessage("Cloud journey settings could not be loaded.");
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();