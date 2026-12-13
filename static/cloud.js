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


  let sharedChannels = new Map();
  let pendingInviteToken = new URLSearchParams(location.search).get("invite");

  function sharedTripsPanel() {
    let panel = $("#roamSharedTripsPanel");
    if (panel) return panel;
    const tripsPage = $('.roam-page-view[data-view="trips"]');
    if (!tripsPage) return null;
    panel = document.createElement("section");
    panel.id = "roamSharedTripsPanel";
    panel.className = "roam-shared-panel";
    panel.innerHTML = `
      <div class="roam-shared-heading">
        <div><span class="roam-shared-eyebrow">TRAVEL TOGETHER</span><h2>Shared trips</h2><p>Plan with people you invite. Private saved journeys stay private until you create a shared copy.</p></div>
        <button type="button" class="cloud-account" id="roamRefreshShared">Refresh</button>
      </div>
      <div class="roam-shared-create">
        <label for="roamSharedSource">Choose a saved journey to share</label>
        <select id="roamSharedSource"></select>
        <button type="button" class="primary" id="roamCreateShared">Create shared copy ↗</button>
      </div>
      <div id="roamSharedStatus" class="roam-shared-status" role="status"></div>
      <div id="roamSharedList" class="roam-shared-list"></div>`;
    const savedPanel = $("#savedPanel", tripsPage);
    if (savedPanel) savedPanel.after(panel); else tripsPage.append(panel);
    return panel;
  }

  function sharedStyles() {
    if ($("#roamSharedStyles")) return;
    const style = document.createElement("style");
    style.id = "roamSharedStyles";
    style.textContent = `
      .roam-shared-panel{margin:18px 0 26px;padding:clamp(18px,3vw,28px);border:1px solid #dfe8dc;border-radius:22px;background:linear-gradient(145deg,#fffef9,#eef5e9);color:#153d2c}
      .roam-shared-heading{display:flex;justify-content:space-between;align-items:flex-start;gap:14px}.roam-shared-eyebrow{font-size:9px;font-weight:900;letter-spacing:2px;color:#52745e}.roam-shared-heading h2{margin:7px 0;color:#153d2c;font:800 23px Manrope,sans-serif}.roam-shared-heading p{margin:0;max-width:600px;color:#68796e;font-size:11px;line-height:1.65}
      .roam-shared-create{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:9px;align-items:end;margin:18px 0;padding:14px;border:1px solid #dce7d8;border-radius:15px;background:#ffffffa8}.roam-shared-create label{grid-column:1/-1;font-size:10px;font-weight:700;color:#52745e}.roam-shared-create select,.roam-shared-card input,.roam-shared-card textarea,.roam-shared-card select{min-width:0;width:100%;padding:10px;border:1px solid #d3dfd0;border-radius:9px;background:#fff;color:#173b2b;font:inherit;font-size:11px}.roam-shared-create button{min-height:39px;padding:0 14px;border:0;border-radius:10px;background:#c7f451;color:#173b2b;font-size:10px;font-weight:800}
      .roam-shared-status{min-height:18px;color:#52745e;font-size:10px}.roam-shared-list{display:grid;gap:12px}.roam-shared-card{padding:15px;border:1px solid #dce7d8;border-radius:15px;background:#fff}.roam-shared-card-head{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}.roam-shared-card h3{margin:0 0 5px;font:800 16px Manrope,sans-serif;color:#173b2b}.roam-shared-meta{font-size:10px;color:#68796e}.roam-shared-role{font-size:9px;font-weight:800;color:#426a4f;background:#edf6e6;padding:6px 9px;border-radius:99px}.roam-shared-actions{display:flex;gap:7px;flex-wrap:wrap;margin:12px 0}.roam-shared-actions button{padding:8px 10px;border:1px solid #d3dfd0;border-radius:9px;background:#f5f8f1;color:#315b40;font-size:10px;font-weight:700}.roam-shared-actions button:disabled{opacity:.5}.roam-shared-editor{display:grid;gap:8px;margin-top:12px}.roam-shared-editor label,.roam-shared-subtitle{font-size:10px;font-weight:800;color:#52745e}.roam-shared-editor textarea{min-height:150px;font:10px/1.5 ui-monospace,monospace;resize:vertical}.roam-shared-invite{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:7px;margin:12px 0}.roam-shared-invite input,.roam-shared-invite select{padding:9px;border:1px solid #d3dfd0;border-radius:9px;background:#fff;color:#173b2b;font-size:10px}.roam-shared-invite button{border:0;border-radius:9px;background:#c7f451;color:#173b2b;padding:0 12px;font-size:10px;font-weight:800}.roam-shared-members,.roam-shared-invitations{display:grid;gap:7px;margin-top:10px}.roam-shared-person{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:8px 10px;border-radius:9px;background:#f5f8f1;color:#315b40;font-size:10px}.roam-shared-person button{border:0;background:none;color:#8b4c3d;font-size:10px}.roam-shared-presence{margin-top:10px;color:#52745e;font-size:10px}.roam-shared-empty{padding:18px;border:1px dashed #cbd9c6;border-radius:13px;color:#68796e;font-size:11px;line-height:1.6}
      @media(max-width:600px){.roam-shared-create{grid-template-columns:1fr}.roam-shared-invite{grid-template-columns:1fr 1fr}.roam-shared-invite input{grid-column:1/-1}.roam-shared-heading{flex-direction:column}}
    `;
    document.head.appendChild(style);
  }

  function setSharedStatus(message) {
    const node = $("#roamSharedStatus");
    if (node) node.textContent = message || "";
  }

  function sharedJourneyOptions() {
    const select = $("#roamSharedSource");
    if (!select) return;
    let journeys = [];
    try { journeys = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]"); } catch {}
    if (window.currentTrip?.destination) {
      journeys = [{ ...window.currentTrip, id: "__active__", title: window.currentTrip.destination }, ...journeys];
    }
    const unique = new Map();
    journeys.forEach((journey, index) => {
      if (journey && journey.destination) unique.set(String(journey.id || journey.destination + index), journey);
    });
    select.innerHTML = "";
    if (!unique.size) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "No saved journeys yet — save a journey first";
      select.append(option);
      return;
    }
    for (const [id, journey] of unique) {
      const option = document.createElement("option");
      option.value = id;
      option.textContent = journey.title || journey.destination;
      select.append(option);
    }
  }

  function selectedSharedJourney() {
    let journeys = [];
    try { journeys = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]"); } catch {}
    if (window.currentTrip?.destination) journeys.unshift({ ...window.currentTrip, id: "__active__", title: window.currentTrip.destination });
    return journeys.find((journey) => String(journey.id || "") === $("#roamSharedSource")?.value) || null;
  }

  async function clearSharedChannels() {
    const channels = [...sharedChannels.values()];
    sharedChannels.clear();
    if (!supabase || !channels.length) return;
    await Promise.allSettled(channels.map((channel) => supabase.removeChannel(channel)));
  }

  async function refreshSharedTrips() {
    if (!session) return;
    const list = $("#roamSharedList");
    if (!list) return;
    setSharedStatus("Loading your shared trips…");
    try {
      const trips = await api("/api/shared-trips");
      // Cards are rebuilt below, so remove their old subscriptions first.
      // Otherwise callbacks keep references to detached cards and the new
      // cards never receive a Realtime listener.
      await clearSharedChannels();
      list.innerHTML = "";
      if (!trips.length) {
        list.innerHTML = '<div class="roam-shared-empty">No shared trips yet. Choose one of your saved journeys above to create a shared copy. Your original private journey will not be changed.</div>';
      }
      for (const trip of trips) await renderSharedTrip(trip, list);
      setSharedStatus(trips.length + " shared trip" + (trips.length === 1 ? "" : "s") + " available to your account.");
    } catch (error) {
      setSharedStatus(error.message || "Could not load shared trips.");
    }
  }

  async function renderSharedTrip(trip, list) {
    const card = document.createElement("article");
    card.className = "roam-shared-card";
    card.dataset.tripId = trip.id;
    const isOwner = trip.owner_id === session?.user?.id;
    const journey = trip.journey || {};
    const title = escapeText(trip.title || journey.destination || "Shared trip");
    const destination = escapeText(journey.destination || "Destination not specified");
    const days = Number(journey.days) || 0;
    card.innerHTML = `
      <div class="roam-shared-card-head"><div><h3>${title}</h3><div class="roam-shared-meta">${destination}${days ? " · " + days + " days" : ""}</div></div><span class="roam-shared-role">${isOwner ? "OWNER" : "MEMBER"}</span></div>
      <div class="roam-shared-actions"><button type="button" data-refresh>Refresh trip</button>${isOwner ? '<button type="button" data-delete-trip>Delete shared trip</button>' : '<button type="button" data-leave>Leave trip</button>'}</div>
      <div class="roam-shared-presence" data-presence>Live collaboration status: connecting…</div>
      <div class="roam-shared-editor" hidden><label>SHARED ITINERARY DATA (JSON)</label><textarea data-journey spellcheck="false" aria-label="Shared itinerary JSON"></textarea><button type="button" data-save>Save shared changes</button></div>
      ${isOwner ? '<div class="roam-shared-subtitle">INVITE SOMEONE</div><form class="roam-shared-invite" data-invite-form><input type="email" name="email" required maxlength="254" placeholder="Their email address" aria-label="Invite email"><select name="role" aria-label="Invitation role"><option value="viewer">Viewer</option><option value="editor">Editor</option></select><button type="submit">Create invite</button></form><div class="roam-shared-subtitle">MEMBERS</div><div class="roam-shared-members" data-members></div><div class="roam-shared-subtitle">INVITATIONS</div><div class="roam-shared-invitations" data-invitations></div>' : '<div class="roam-shared-subtitle">MEMBERS</div><div class="roam-shared-members" data-members></div>'}
    `;
    card.querySelector("[data-journey]").value = JSON.stringify(journey, null, 2);
    list.append(card);
    card.querySelector("[data-refresh]").addEventListener("click", async () => {
      try {
        const latest = await api("/api/shared-trips/" + encodeURIComponent(trip.id));
        card.querySelector("[data-journey]").value = JSON.stringify(latest.journey || {}, null, 2);
        card.querySelector("h3").textContent = latest.title;
        setSharedStatus("Shared trip refreshed.");
      } catch (error) { showMessage(error.message); }
    });
    card.querySelector("[data-save]").addEventListener("click", async () => {
      const button = card.querySelector("[data-save]");
      button.disabled = true;
      try {
        const parsed = JSON.parse(card.querySelector("[data-journey]").value);
        await api("/api/shared-trips/" + encodeURIComponent(trip.id), {
          method: "PATCH", body: JSON.stringify({ journey: parsed })
        });
        const channel = sharedChannels.get(trip.id);
        if (channel) await channel.send({ type: "broadcast", event: "trip-updated", payload: { updated_at: new Date().toISOString() } });
        showMessage("Shared trip changes saved.");
        await refreshSharedTrips();
      } catch (error) { showMessage(error instanceof SyntaxError ? "The itinerary must be valid JSON." : error.message); }
      finally { button.disabled = false; }
    });
    card.querySelector("[data-delete-trip]")?.addEventListener("click", async () => {
      if (!confirm("Delete this shared trip for everyone?")) return;
      try { await api("/api/shared-trips/" + encodeURIComponent(trip.id), { method: "DELETE" }); await refreshSharedTrips(); }
      catch (error) { showMessage(error.message); }
    });
    card.querySelector("[data-leave]")?.addEventListener("click", async () => {
      if (!confirm("Leave this shared trip?")) return;
      try { await api("/api/shared-trips/" + encodeURIComponent(trip.id) + "/members/" + encodeURIComponent(session.user.id), { method: "DELETE" }); await refreshSharedTrips(); }
      catch (error) { showMessage(error.message); }
    });
    card.querySelector("[data-invite-form]")?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const button = form.querySelector("button");
      button.disabled = true;
      try {
        const invite = await api("/api/shared-trips/" + encodeURIComponent(trip.id) + "/invitations", {
          method: "POST",
          body: JSON.stringify({ email: form.email.value, role: form.role.value, expires_in_days: 7 })
        });
        await copyInvitationLink(invite.invite_url);
        await loadSharedTripPeople(trip.id, card, isOwner);
      } catch (error) { showMessage(error.message || "Could not create invitation."); }
      finally { button.disabled = false; }
    });
    const members = await loadSharedTripPeople(trip.id, card, isOwner);
    const currentMember = (members || []).find((member) => member.user_id === session.user.id);
    const canEdit = isOwner || currentMember?.role === "editor";
    card.querySelector(".roam-shared-editor").hidden = !canEdit;
    subscribeSharedTrip(trip, card);
  }

  async function loadSharedTripPeople(tripId, card, isOwner) {
    try {
      const members = await api("/api/shared-trips/" + encodeURIComponent(tripId) + "/members");
      const memberBox = card.querySelector("[data-members]");
      if (memberBox) {
        memberBox.innerHTML = members.length ? "" : '<div class="roam-shared-meta">No additional members yet.</div>';
        members.forEach((member) => {
          const row = document.createElement("div");
          row.className = "roam-shared-person";
          const label = document.createElement("span");
          label.textContent = member.user_id === session.user.id ? "You · " + member.role : member.user_id.slice(0, 8) + "… · " + member.role;
          row.append(label);
          if (isOwner) {
            const controls = document.createElement("span");
            const select = document.createElement("select");
            select.setAttribute("aria-label", "Member role");
            select.innerHTML = '<option value="viewer">Viewer</option><option value="editor">Editor</option>';
            select.value = member.role;
            select.addEventListener("change", async () => {
              try {
                await api("/api/shared-trips/" + encodeURIComponent(tripId) + "/members/" + encodeURIComponent(member.user_id), { method: "PATCH", body: JSON.stringify({ role: select.value }) });
                showMessage("Member permission updated.");
              } catch (error) { showMessage(error.message); }
            });
            const remove = document.createElement("button");
            remove.type = "button"; remove.textContent = "Remove";
            remove.addEventListener("click", async () => {
              if (!confirm("Remove this member from the shared trip?")) return;
              try { await api("/api/shared-trips/" + encodeURIComponent(tripId) + "/members/" + encodeURIComponent(member.user_id), { method: "DELETE" }); await loadSharedTripPeople(tripId, card, isOwner); }
              catch (error) { showMessage(error.message); }
            });
            controls.append(select, remove); row.append(controls);
          }
          memberBox.append(row);
        });
      }
      if (isOwner) {
        const invites = await api("/api/shared-trips/" + encodeURIComponent(tripId) + "/invitations");
        const inviteBox = card.querySelector("[data-invitations]");
        inviteBox.innerHTML = invites.length ? "" : '<div class="roam-shared-meta">No invitations yet.</div>';
        invites.forEach((invite) => {
          const row = document.createElement("div");
          row.className = "roam-shared-person";
          const label = document.createElement("span");
          label.textContent = invite.invited_email + " · " + invite.role + (invite.accepted_at ? " · accepted" : invite.revoked_at ? " · revoked" : new Date(invite.expires_at) < new Date() ? " · expired" : " · pending");
          row.append(label);
          if (!invite.accepted_at && !invite.revoked_at && new Date(invite.expires_at) > new Date()) {
            const revoke = document.createElement("button");
            revoke.type = "button"; revoke.textContent = "Revoke";
            revoke.addEventListener("click", async () => {
              try {
                await api("/api/shared-trips/" + encodeURIComponent(tripId) + "/invitations/" + encodeURIComponent(invite.id) + "/revoke", { method: "POST" });
                await loadSharedTripPeople(tripId, card, isOwner);
              } catch (error) { showMessage(error.message); }
            });
            row.append(revoke);
          }
          inviteBox.append(row);
        });
      }
      return members;
    } catch (error) {
      showMessage(error.message || "Could not load trip members.");
      return [];
    }
  }

  async function copyInvitationLink(url) {
    const absoluteUrl = new URL(url, location.origin).href;
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(absoluteUrl);
      showMessage("Invitation link copied. Share it only with the invited email address.");
    } catch {
      window.prompt("Copy this invitation link and send it only to the invited email address:", absoluteUrl);
    }
  }

  function subscribeSharedTrip(trip, card) {
    if (!supabase || sharedChannels.has(trip.id)) return;
    const channel = supabase.channel("shared-trip:" + trip.id, {
      config: { private: true, presence: { key: session.user.id } }
    });
    channel.on("broadcast", { event: "trip-updated" }, async () => {
      try {
        const latest = await api("/api/shared-trips/" + encodeURIComponent(trip.id));
        const editor = card.querySelector("[data-journey]");
        if (editor && document.activeElement !== editor) editor.value = JSON.stringify(latest.journey || {}, null, 2);
        const heading = card.querySelector("h3");
        if (heading) heading.textContent = latest.title;
        setSharedStatus("A collaborator updated this trip.");
      } catch {}
    });
    channel.on("presence", { event: "sync" }, () => {
      const state = channel.presenceState();
      const count = Object.values(state).reduce((total, entries) => total + entries.length, 0);
      const status = card.querySelector("[data-presence]");
      if (status) status.textContent = count + " collaborator" + (count === 1 ? "" : "s") + " currently viewing · live updates";
    });
    channel.subscribe(async (status) => {
      const node = card.querySelector("[data-presence]");
      if (status === "SUBSCRIBED") {
        try { await channel.track({ user_id: session.user.id, joined_at: new Date().toISOString() }); } catch {}
        if (node) node.textContent = "Live collaboration connected.";
      } else if (status === "CHANNEL_ERROR" || status === "TIMED_OUT" || status === "CLOSED") {
        if (node) node.textContent = "Live updates unavailable. Use Refresh to check for changes.";
      }
    });
    sharedChannels.set(trip.id, channel);
  }

  async function processPendingInvite() {
    if (!pendingInviteToken || !session) return;
    const token = pendingInviteToken;
    pendingInviteToken = null;
    try {
      const result = await api("/api/shared-trip-invitations/accept", {
        method: "POST", body: JSON.stringify({ token })
      });
      history.replaceState({}, "", location.pathname);
      showMessage("Invitation accepted. The shared trip is now in your trips.");
      await refreshSharedTrips();
      setSharedStatus("Invitation accepted for shared trip " + result.trip_id + ".");
    } catch (error) {
      showMessage(error.message || "Could not accept this invitation. Sign in with the invited email address.");
      pendingInviteToken = token;
    }
  }

  function initSharedTrips() {
    if (!session) return;
    sharedStyles();
    const panel = sharedTripsPanel();
    if (!panel) return;
    if (panel.dataset.initialized === "true") {
      refreshSharedTrips();
      processPendingInvite();
      return;
    }
    panel.dataset.initialized = "true";
    sharedJourneyOptions();
    $("#roamCreateShared")?.addEventListener("click", async () => {
      const source = selectedSharedJourney();
      if (!source?.destination) { showMessage("Save a journey before creating a shared copy."); return; }
      const button = $("#roamCreateShared");
      button.disabled = true;
      try {
        await api("/api/shared-trips", {
          method: "POST",
          body: JSON.stringify({ title: source.title || source.destination, journey: source })
        });
        showMessage("Shared copy created. Your original saved journey remains private.");
        await refreshSharedTrips();
      } catch (error) { showMessage(error.message || "Could not create shared trip."); }
      finally { button.disabled = false; }
    });
    $("#roamRefreshShared")?.addEventListener("click", refreshSharedTrips);
    refreshSharedTrips();
    processPendingInvite();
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
        if (session) {
          await refreshJourneys();
          initSharedTrips();
        }
        supabase.auth.onAuthStateChange(async (_event, nextSession) => {
          session = nextSession;
          setAccountButton();
          window.dispatchEvent(new Event("roam:auth-changed"));
          if (session) {
            await refreshJourneys();
            initSharedTrips();
          } else {
            await clearSharedChannels();
            $("#roamSharedTripsPanel")?.remove();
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