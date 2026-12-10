(() => {
  "use strict";
  const mapNode = document.getElementById("map");
  const titleNode = document.getElementById("mapTitle");
  if (!mapNode || !titleNode) return;
  let enabled = false;
  let frame = null;
  let key = "";
  const style = document.createElement("style");
  style.textContent = ".roam-google-map{position:absolute;inset:0;width:100%;height:100%;border:0;border-radius:inherit;background:#0b1422;z-index:5}.roam-google-credit{position:absolute;z-index:6;right:10px;bottom:10px;padding:5px 8px;border-radius:7px;background:#101b2ecc;color:#dce8f6;font:10px sans-serif}.roam-google-credit a{color:#a7f2d7}";
  document.head.appendChild(style);
  function render() {
    const place = window.activeDestination;
    if (!enabled || !place || !Number.isFinite(Number(place.lat)) || !Number.isFinite(Number(place.lon))) return;
    if (!frame) {
      frame = document.createElement("iframe");
      frame.className = "roam-google-map";
      frame.title = "Google Maps destination map";
      frame.loading = "lazy";
      frame.allowFullscreen = true;
      frame.referrerPolicy = "strict-origin-when-cross-origin";
      mapNode.appendChild(frame);
      const credit = document.createElement("div");
      credit.className = "roam-google-credit";
      credit.innerHTML = '<a href="https://www.google.com/maps" target="_blank" rel="noopener noreferrer">Google Maps</a>';
      mapNode.appendChild(credit);
    }
    const query = encodeURIComponent(Number(place.lat) + "," + Number(place.lon));
    frame.src = "https://www.google.com/maps/embed/v1/place?key=" + encodeURIComponent(key) + "&q=" + query;
  }
  fetch("/api/maps/config").then(r => r.ok ? r.json() : Promise.reject()).then(config => {
    if (config.provider !== "google" || !config.api_key) return;
    key = config.api_key;
    enabled = true;
    render();
    new MutationObserver(render).observe(titleNode, { childList: true, characterData: true, subtree: true });
    window.addEventListener("roam:destination-changed", render);
  }).catch(() => { /* Leaflet remains available when Google Maps is not configured. */ });
})();