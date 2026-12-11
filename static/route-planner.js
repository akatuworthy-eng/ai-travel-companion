(() => {
  'use strict';
  const planner = document.querySelector('#planner');
  const map = window.map;
  if (!planner || !map || !window.L) return;

  const section = document.createElement('section');
  section.className = 'route-planner';
  section.id = 'routePlanner';
  section.innerHTML = `
    <div class="route-head">
      <div><span class="route-kicker">MOVE THROUGH THE CITY</span><h3>Smart route planner</h3><p>Connect your saved stops and see an estimated route on the map.</p></div>
      <span class="route-compass" aria-hidden="true">↗</span>
    </div>
    <div class="route-controls">
      <label>TRAVEL MODE
        <select id="routeMode">
          <option value="drive">Driving</option>
          <option value="walk">Walking</option>
          <option value="bicycle">Cycling</option>
        </select>
      </label>
      <div class="route-buttons">
        <button type="button" class="route-secondary" id="optimiseRoute">Optimise stop order</button>
        <button type="button" class="route-primary" id="buildRoute">Show route ↗</button>
      </div>
    </div>
    <div class="route-stop-summary" id="routeStopSummary" aria-live="polite">Add at least two places to your trip to plan a route.</div>
    <div class="route-result" id="routeResult" hidden>
      <div class="route-metrics"><div><small>TOTAL DISTANCE</small><strong id="routeDistance">—</strong></div><div><small>ESTIMATED TIME</small><strong id="routeDuration">—</strong></div></div>
      <div class="route-source" id="routeSource"></div>
      <details class="route-directions"><summary>View turn-by-turn directions</summary><ol id="routeSteps"></ol></details>
    </div>
    <p class="route-disclaimer">Route estimates are not live traffic or road-condition updates. Check local conditions and follow road signs. Stop ordering is an approximate planning suggestion, not a guaranteed shortest route.</p>
  `;
  const studio = planner.querySelector('.atlas-studio');
  if (studio) studio.insertAdjacentElement('afterend', section);
  else planner.append(section);

  const $ = selector => section.querySelector(selector);
  const routeLayer = window.L.layerGroup().addTo(map);
  let lastRoute = null;
  const getStops = () => Array.isArray(window.currentTrip?.places) ? window.currentTrip.places : [];
  const validStops = () => getStops().filter(p => Number.isFinite(Number(p.lat)) && Number.isFinite(Number(p.lon)));
  const distance = (a,b) => {
    const rad = n => n * Math.PI / 180;
    const dLat=rad(Number(b.lat)-Number(a.lat)), dLon=rad(Number(b.lon)-Number(a.lon));
    const x=Math.sin(dLat/2)**2+Math.cos(rad(Number(a.lat)))*Math.cos(rad(Number(b.lat)))*Math.sin(dLon/2)**2;
    return 6371*2*Math.atan2(Math.sqrt(x),Math.sqrt(1-x));
  };
  function updateSummary() {
    const all=getStops(), valid=validStops();
    $('#routeStopSummary').textContent = valid.length + ' of ' + all.length + ' trip stops have map coordinates. ' +
      (valid.length < 2 ? 'Add at least two mapped places to plan a route.' : valid.length > 10 ? 'Use no more than 10 stops per route.' : 'The first stop is your starting point.');
    $('#buildRoute').disabled = valid.length < 2 || valid.length > 10;
    $('#optimiseRoute').disabled = valid.length < 3 || valid.length > 10;
  }
  function clearRoute() {
    routeLayer.clearLayers();
    lastRoute=null;
    $('#routeResult').hidden=true;
  }
  $('#optimiseRoute').addEventListener('click', () => {
    const stops=getStops();
    if(stops.length<3 || stops.length>10 || validStops().length!==stops.length) {
      $('#routeStopSummary').textContent='Optimisation needs 3–10 trip stops, each with valid map coordinates.';
      return;
    }
    const remaining=stops.slice(1), ordered=[stops[0]];
    while(remaining.length) {
      const current=ordered[ordered.length-1];
      let best=0, bestDistance=Infinity;
      remaining.forEach((candidate,index)=>{const d=distance(current,candidate);if(d<bestDistance){bestDistance=d;best=index;}});
      ordered.push(remaining.splice(best,1)[0]);
    }
    stops.splice(0,stops.length,...ordered);
    if(typeof window.renderRoamStops==='function') window.renderRoamStops();
    clearRoute();
    $('#routeStopSummary').textContent='Stop order updated using a nearest-neighbour estimate. The first stop stays fixed; review the order before routing.';
    updateSummary();
  });
  $('#buildRoute').addEventListener('click', async () => {
    const stops=validStops();
    if(stops.length<2 || stops.length>10) return;
    const button=$('#buildRoute'), mode=$('#routeMode').value;
    button.disabled=true; button.textContent='Calculating…';
    $('#routeStopSummary').textContent='Requesting an estimated route…';
    try {
      const response=await fetch('/api/route',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({mode,waypoints:stops.map(p=>({lat:Number(p.lat),lon:Number(p.lon),name:String(p.name||'Place').slice(0,160)}))})
      });
      const data=await response.json().catch(()=>({}));
      if(!response.ok) throw new Error(data.detail||'Route service is temporarily unavailable.');
      if(!data.geometry) throw new Error('The route provider did not return map geometry.');
      routeLayer.clearLayers();
      const line=window.L.geoJSON(data.geometry,{style:{color:'#c4ff74',weight:5,opacity:.92,lineCap:'round',lineJoin:'round'}}).addTo(routeLayer);
      const bounds=line.getBounds();
      if(bounds.isValid()) map.fitBounds(bounds.pad(.16),{maxZoom:15});
      lastRoute=data;
      $('#routeDistance').textContent=Number(data.distance_km).toLocaleString(undefined,{maximumFractionDigits:2})+' km';
      const mins=Math.max(0,Number(data.duration_minutes)||0);
      $('#routeDuration').textContent=mins>=60?Math.floor(mins/60)+'h '+(mins%60)+'m':mins+' min';
      $('#routeSource').textContent=(data.source||'Routing provider')+' · '+mode;
      const steps=$('#routeSteps');steps.replaceChildren();
      (data.steps||[]).forEach(step=>{
        const li=document.createElement('li');
        const instruction=document.createElement('span');instruction.textContent=step.instruction||'Continue';
        const meta=document.createElement('small');
        const metres=Number(step.distance_m)||0, seconds=Number(step.duration_s)||0;
        meta.textContent=(metres>=1000?(metres/1000).toFixed(1)+' km':Math.round(metres)+' m')+(seconds?' · '+Math.max(1,Math.round(seconds/60))+' min':'');
        li.append(instruction,meta);steps.append(li);
      });
      $('#routeResult').hidden=false;
      const current=window.currentTrip||{places:stops};
      window.currentTrip={...current,route:{mode,distance_km:data.distance_km,duration_minutes:data.duration_minutes,waypoints:data.waypoints||stops.map(p=>({name:p.name,lat:p.lat,lon:p.lon})),source:data.source}};
      $('#routeStopSummary').textContent='Route ready for '+stops.length+' stops. The route summary is attached to this trip in the current browser session.';
    } catch(error) {
      routeLayer.clearLayers();lastRoute=null;
      $('#routeStopSummary').textContent=error.message||'Could not calculate this route.';
      $('#routeResult').hidden=true;
    } finally {
      button.disabled=false;button.textContent='Show route ↗';updateSummary();
    }
  });
  const stopList=planner.querySelector('.atlas-stop-list');
  if(stopList && 'MutationObserver' in window) new MutationObserver(()=>{updateSummary();if(!getStops().length)clearRoute();}).observe(stopList,{childList:true,subtree:true,characterData:true});
  window.addEventListener('roam:trip-stops-changed',updateSummary);
  updateSummary();
})();
