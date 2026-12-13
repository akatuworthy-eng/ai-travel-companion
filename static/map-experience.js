(() => {
'use strict';
const $=(s,r=document)=>r.querySelector(s);
const safe=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function mapControls(){
 const map=window.map,stage=$('.map-stage');if(!map||!stage||$('.roam-map-controls'))return;
 const box=document.createElement('div');box.className='roam-map-controls';
 box.innerHTML='<label for="roamMapStyle">MAP</label><select id="roamMapStyle" aria-label="Map style"><option value="positron">Clean</option><option value="osm-bright">Detailed</option><option value="dark-matter">Night</option></select><button type="button" data-map-action="fit">Fit places</button><button type="button" data-map-action="home">Destination</button>';
 stage.append(box);
 const attribution='Powered by <a href="https://www.geoapify.com/" target="_blank" rel="noopener">Geoapify</a> · © OpenMapTiles · © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>';
 function setStyle(style){
  if(!['positron','osm-bright','dark-matter'].includes(style))return;
  const proxy=String(window.ROAM_TILE_URL||'').startsWith('/api/tiles/');
  const url=proxy?'/api/tiles/{z}/{x}/{y}.png?style='+style:(style==='dark-matter'?'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png':(style==='positron'?'https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png':'https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png'));
  map.eachLayer(layer=>{if(layer instanceof L.TileLayer)map.removeLayer(layer)});
  L.tileLayer(url,{subdomains:'abcd',maxZoom:20,keepBuffer:3,updateWhenIdle:true,attribution:proxy?attribution:'© OpenStreetMap contributors · © CARTO'}).addTo(map);
  window.roamCurrentMapStyle=style;
 }
 $('#roamMapStyle',box).addEventListener('change',e=>setStyle(e.target.value));
 box.addEventListener('click',e=>{const action=e.target.closest('[data-map-action]')?.dataset.mapAction;if(action==='home'&&window.activeDestination)map.flyTo([window.activeDestination.lat,window.activeDestination.lon],13,{duration:.8});if(action==='fit'){const layers=window.markerLayer?.getLayers()||[];if(layers.length){const bounds=L.featureGroup(layers).getBounds();if(bounds.isValid())map.fitBounds(bounds.pad(.2),{maxZoom:15})}else if(window.activeDestination)map.flyTo([window.activeDestination.lat,window.activeDestination.lon],13,{duration:.8})}});
 setStyle('positron');
}
function travelPanel(){
 const root=$('#roamTools');if(!root||$('#roamLiveTravel'))return;
 const section=document.createElement('section');section.id='roamLiveTravel';section.className='roam-live-travel';
 section.innerHTML='<div class="roam-live-travel-head"><div><span class="roam-kicker">FLIGHTS & STAYS</span><h3>Find your way there.</h3><p>Search provider-supplied offers. Roam is search-only; it does not book or collect payments.</p></div><span class="roam-travel-mark">✈</span></div><div class="roam-travel-tabs"><button type="button" class="active" data-tab="flights">Flights</button><button type="button" data-tab="stays">Hotels & stays</button></div><div id="roamTravelStatus" class="roam-travel-status" role="status">Checking provider connection…</div><form id="roamFlightForm" class="roam-travel-form"><div class="roam-travel-fields"><label>From airport (IATA)<input name="origin" required minlength="3" maxlength="3" placeholder="LOS"></label><label>To airport (IATA)<input name="destination" required minlength="3" maxlength="3" placeholder="LHR"></label><label>Departure<input name="departure_date" type="date" required></label><label>Return (optional)<input name="return_date" type="date"></label><label>Passengers<input name="passengers" type="number" min="1" max="8" value="1"></label><label>Cabin<select name="cabin_class"><option value="economy">Economy</option><option value="premium_economy">Premium economy</option><option value="business">Business</option><option value="first">First</option></select></label></div><button class="roam-travel-submit" type="submit">Search flights ↗</button></form><form id="roamStayForm" class="roam-travel-form" hidden><p id="roamStayLocation" class="roam-travel-location">Search for a destination in Explore first.</p><div class="roam-travel-fields"><label>Check-in<input name="check_in_date" type="date" required></label><label>Check-out<input name="check_out_date" type="date" required></label><label>Guests<input name="guests" type="number" min="1" max="8" value="1"></label><label>Rooms<input name="rooms" type="number" min="1" max="5" value="1"></label><label>Radius<select name="radius_km"><option value="3">3 km</option><option value="5" selected>5 km</option><option value="10">10 km</option><option value="20">20 km</option></select></label></div><button class="roam-travel-submit" type="submit">Search hotels & stays ↗</button></form><div id="roamTravelResults" class="roam-travel-results" aria-live="polite"></div><p class="roam-travel-disclaimer">Prices and availability can change. These results are not reservations. Confirm details with the provider.</p>';
 root.append(section);
 const today=new Date();const date=(n)=>{const d=new Date(today);d.setDate(d.getDate()+n);return d.toISOString().slice(0,10)};
 section.querySelectorAll('input[type=date]').forEach((input)=>{input.min=date(0);input.value=date(input.name==='return_date'||input.name==='check_out_date'?18:14)});
 fetch('/api/travel/providers').then(r=>r.json()).then(data=>{const ready=!!data.flights?.configured;$('#roamTravelStatus').textContent=ready?'Duffel connection detected. Results are labelled test or live.':'Duffel is not connected yet. Add DUFFEL_ACCESS_TOKEN to the server environment to enable provider searches.';$('#roamTravelStatus').classList.toggle('is-ready',ready)}).catch(()=>{$('#roamTravelStatus').textContent='Provider status is unavailable.'});
 section.querySelectorAll('[data-tab]').forEach(btn=>btn.addEventListener('click',()=>{const stays=btn.dataset.tab==='stays';section.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b===btn));$('#roamFlightForm').hidden=stays;$('#roamStayForm').hidden=!stays;$('#roamTravelResults').replaceChildren();const d=window.activeDestination;$('#roamStayLocation').textContent=d?'Searching near '+d.name:'Search for a destination in Explore first.'}));
 $('#roamFlightForm').addEventListener('submit',async e=>{e.preventDefault();const f=e.currentTarget,d=Object.fromEntries(new FormData(f));d.origin=d.origin.toUpperCase();d.destination=d.destination.toUpperCase();d.passengers=Number(d.passengers);if(!d.return_date)d.return_date=null;await submitSearch('/api/travel/flights/search',d,f,'Search flights ↗')});
 $('#roamStayForm').addEventListener('submit',async e=>{e.preventDefault();const d=window.activeDestination;if(!d){$('#roamTravelResults').textContent='Choose a destination in Explore first.';return}const f=e.currentTarget,p=Object.fromEntries(new FormData(f));p.latitude=d.lat;p.longitude=d.lon;['guests','rooms','radius_km'].forEach(k=>p[k]=Number(p[k]));await submitSearch('/api/travel/stays/search',p,f,'Search hotels & stays ↗')});
}
async function submitSearch(path,payload,form,label){
 const out=$('#roamTravelResults'),button=form.querySelector('button[type=submit]');button.disabled=true;button.textContent='Searching…';out.textContent='Searching provider inventory…';
 try{const res=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const data=await res.json();if(!res.ok)throw new Error(data.detail||'Search failed');renderResults(data,out)}
 catch(err){out.textContent=err.message}finally{button.disabled=false;button.textContent=label}
}
function renderResults(data,out){
 out.replaceChildren();const list=data.offers||data.stays||[];const meta=document.createElement('p');meta.className='roam-travel-result-meta';meta.textContent=list.length+' results · '+data.provider+' · '+String(data.mode||'').toUpperCase()+' MODE';out.append(meta);
 if(!list.length){const p=document.createElement('p');p.textContent='No results for those dates and details. Try another search.';out.append(p);return}
 list.forEach(item=>{const card=document.createElement('article');card.className='roam-travel-result';const top=document.createElement('div');top.className='roam-travel-result-top';const title=document.createElement('strong');title.textContent=item.airline||item.name||'Travel option';const price=document.createElement('b');price.textContent=item.price?(item.currency||'')+' '+item.price:'Price unavailable';top.append(title,price);const detail=document.createElement('p');detail.textContent=item.segments?item.segments.map(s=>(s.from||'?')+' → '+(s.to||'?')).join(' · '):[item.type,item.city,item.country,item.review_score?'Guest score '+item.review_score:''].filter(Boolean).join(' · ');card.append(top,detail);out.append(card)});
 const note=document.createElement('small');note.textContent=data.notice||'';out.append(note)
}
function boot(){mapControls();travelPanel();setTimeout(()=>{mapControls();travelPanel()},600)}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
})();