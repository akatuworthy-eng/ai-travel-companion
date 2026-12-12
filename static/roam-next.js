(() => {
  'use strict';
  const $ = (s, root=document) => root.querySelector(s);
  const KEY = 'roam.trip-tools.v1';
  const PREF = 'roam.preferences.v1';
  const read = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch (_) { return fallback; } };
  const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch (_) { toast('Browser storage is unavailable.'); } };
  const safe = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const toast = message => {
    let node = $('.roam-next-toast');
    if (!node) { node=document.createElement('div'); node.className='roam-next-toast'; node.setAttribute('role','status'); document.body.append(node); }
    node.textContent=message; node.classList.add('show'); clearTimeout(node._timer); node._timer=setTimeout(()=>node.classList.remove('show'),3000);
  };
  const trip = () => window.currentTrip || {destination:window.activeDestination?.name || '',days:3,interests:'general',itinerary:'',places:[]};
  const getBudget = () => read(KEY, {currency:'NGN',items:[]});
  const money = (amount,currency) => { try { return new Intl.NumberFormat(undefined,{style:'currency',currency,maximumFractionDigits:0}).format(amount); } catch (_) { return currency+' '+Number(amount||0).toLocaleString(); } };
  const shell = () => {
    if ($('#roamTools')) return $('#roamTools');
    const root=document.createElement('section'); root.id='roamTools'; root.className='roam-tools';
    root.innerHTML=`
      <div class="roam-tools-head"><div><span class="roam-kicker">YOUR TRIP, YOUR WAY</span><h2>Trip tools</h2><p>Keep the details, costs and decisions together.</p></div><span class="roam-tools-mark">✦</span></div>
      <div class="roam-tools-grid">
        <button type="button" data-tool="assistant"><b>✧</b><strong>Ask Roam AI</strong><small>Get destination-specific planning help</small></button>
        <button type="button" data-tool="budget"><b>₦</b><strong>Trip budget</strong><small>Track estimated travel costs</small></button>
        <button type="button" data-tool="weather"><b>☼</b><strong>Destination weather</strong><small>View a three-day forecast</small></button>
        <button type="button" data-tool="profile"><b>◎</b><strong>Travel preferences</strong><small>Save your planning preferences</small></button>
        <button type="button" data-tool="share"><b>↗</b><strong>Share trip</strong><small>Create a read-only trip link</small></button>
        <button type="button" data-tool="export"><b>⇩</b><strong>Export itinerary</strong><small>Print or save as PDF</small></button>
      </div>
      <div class="roam-booking-links"><div><strong>Continue your research</strong><small>Search providers directly; Roam does not book or take payment.</small></div><button type="button" data-tool="flights">Find flights ↗</button><button type="button" data-tool="stays">Find stays ↗</button></div>`;
    const planner=$('#planner') || $('#tripOutput')?.parentElement || $('main');
    planner.append(root);
    root.addEventListener('click',e=>{const btn=e.target.closest('[data-tool]');if(btn)handle(btn.dataset.tool)});
    return root;
  };
  const modal = (title, body, actions='') => {
    let dialog=$('#roamNextDialog');
    if(!dialog){dialog=document.createElement('dialog');dialog.id='roamNextDialog';dialog.className='roam-next-dialog';document.body.append(dialog);}
    dialog.innerHTML=`<form method="dialog" class="roam-next-card"><button class="roam-next-close" value="cancel" aria-label="Close">×</button><span class="roam-kicker">ROAM TRIP STUDIO</span><h2>${safe(title)}</h2><div class="roam-next-body">${body}</div><div class="roam-next-actions">${actions}<button class="roam-next-secondary" value="cancel">Close</button></div></form>`;
    if(!dialog.open)dialog.showModal();
    return dialog;
  };
  const handle = async tool => {
    const t=trip();
    if(tool==='budget') return budgetDialog();
    if(tool==='profile') return profileDialog();
    if(tool==='assistant') return assistantDialog();
    if(tool==='share') return shareTrip();
    if(tool==='export') return exportTrip();
    if(tool==='flights'||tool==='stays'){
      if(!t.destination){toast('Search for a destination first.');return;}
      const q=encodeURIComponent(t.destination);
      const url=tool==='flights'?'https://www.google.com/travel/flights?q='+q:'https://www.google.com/travel/hotels?q='+q;
      window.open(url,'_blank','noopener,noreferrer');return;
    }
    if(tool==='weather') return weatherDialog();
  };
  function budgetDialog(){
    const state=getBudget();
    const rows=state.items.map((item,i)=>`<div class="roam-budget-row"><span>${safe(item.label)}</span><b>${money(item.amount,state.currency)}</b><button type="button" data-remove="${i}" aria-label="Remove ${safe(item.label)}">×</button></div>`).join('') || '<p class="roam-muted">No costs added yet.</p>';
    const total=state.items.reduce((sum,item)=>sum+Number(item.amount||0),0);
    const d=modal('Trip budget',`<p class="roam-muted">These are your own estimates, not live provider prices.</p><label>Currency<select id="roamCurrency"><option>NGN</option><option>USD</option><option>EUR</option><option>GBP</option><option>ZAR</option><option>KES</option><option>GHS</option></select></label><div class="roam-budget-form"><label>Cost category<input id="roamCostLabel" maxlength="60" placeholder="e.g. Transport"></label><label>Estimated amount<input id="roamCostAmount" type="number" min="0" max="1000000000" step="1" placeholder="Amount"></label><button type="button" class="roam-next-primary" id="roamAddCost">Add cost</button></div><div class="roam-budget-list">${rows}</div><div class="roam-budget-total"><span>Estimated total</span><strong>${money(total,state.currency)}</strong></div>`);
    $('#roamCurrency',d).value=state.currency;
    $('#roamCurrency',d).addEventListener('change',e=>{state.currency=e.target.value;write(KEY,state);window.dispatchEvent(new CustomEvent('roam:budget-changed',{detail:state}));budgetDialog()});
    $('#roamAddCost',d).addEventListener('click',()=>{const label=$('#roamCostLabel',d).value.trim(),amount=Number($('#roamCostAmount',d).value);if(!label||!Number.isFinite(amount)||amount<0){toast('Enter a category and a valid amount.');return;}state.items.push({label,amount});write(KEY,state);window.dispatchEvent(new CustomEvent('roam:budget-changed',{detail:state}));budgetDialog()});
    d.querySelectorAll('[data-remove]').forEach(btn=>btn.addEventListener('click',()=>{state.items.splice(Number(btn.dataset.remove),1);write(KEY,state);window.dispatchEvent(new CustomEvent('roam:budget-changed',{detail:state}));budgetDialog()}));
  }
  function profileDialog(){
    const p=read(PREF,{pace:'balanced',interests:'food, culture, nature',currency:'NGN',group:'solo'});
    const d=modal('Travel preferences',`<p class="roam-muted">Preferences are saved on this device and sync across your signed-in devices when cloud storage is configured.</p><label>Travel pace<select id="roamPace"><option value="relaxed">Relaxed</option><option value="balanced">Balanced</option><option value="packed">Packed</option></select></label><label>Interests<input id="roamInterests" maxlength="200" value="${safe(p.interests)}"></label><label>Usual budget currency<select id="roamPrefCurrency"><option>NGN</option><option>USD</option><option>EUR</option><option>GBP</option><option>ZAR</option><option>KES</option><option>GHS</option></select></label><label>Travel group<select id="roamGroup"><option value="solo">Solo</option><option value="couple">Two travellers</option><option value="family">Family</option><option value="friends">Friends</option></select></label><button class="roam-next-primary" id="roamSavePrefs" type="button">Save preferences</button>`);
    $('#roamPace',d).value=p.pace;$('#roamPrefCurrency',d).value=p.currency;$('#roamGroup',d).value=p.group;
    $('#roamSavePrefs',d).addEventListener('click',()=>{const prefs={pace:$('#roamPace',d).value,interests:$('#roamInterests',d).value.trim(),currency:$('#roamPrefCurrency',d).value,group:$('#roamGroup',d).value};write(PREF,prefs);window.dispatchEvent(new CustomEvent('roam:preferences-changed',{detail:prefs}));toast('Travel preferences saved.');d.close()});
  }
  function assistantDialog(){
    const d=modal('Ask Roam AI',`<p class="roam-muted">Ask about pacing, neighbourhoods, local customs, itinerary ideas or how to organise your selected stops. AI answers may be incomplete; verify time-sensitive details.</p><div class="roam-chat-log" id="roamChatLog"><div class="roam-chat-bubble bot">Hi! What would you like to know about ${safe(trip().destination||'your destination')}?</div></div><label>Your question<textarea id="roamQuestion" maxlength="1200" rows="3" placeholder="How should I organise my days?"></textarea></label><button class="roam-next-primary" id="roamAsk" type="button">Ask Roam ↗</button>`);
    $('#roamAsk',d).addEventListener('click',async()=>{const question=$('#roamQuestion',d).value.trim();if(question.length<2){toast('Write a question first.');return;}const log=$('#roamChatLog',d),send=$('#roamAsk',d);send.disabled=true;const user=document.createElement('div');user.className='roam-chat-bubble user';user.textContent=question;log.append(user);const pending=document.createElement('div');pending.className='roam-chat-bubble bot';pending.textContent='Thinking…';log.append(pending);try{const res=await fetch('/api/assistant',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({destination:trip().destination||'Unspecified destination',question,days:Number(trip().days)||3,interests:trip().interests||'general',places:(trip().places||[]).slice(0,30)})});const data=await res.json();if(!res.ok)throw Error(data.detail||'Assistant unavailable');pending.textContent=data.answer||'No answer returned.'; }catch(err){pending.textContent=err.message||'Could not reach Roam AI.';}finally{send.disabled=false;$('#roamQuestion',d).value='';log.scrollTop=log.scrollHeight;}});
  }
  async function weatherDialog(){
    const dest=window.activeDestination||{};
    if(!Number.isFinite(Number(dest.lat))||!Number.isFinite(Number(dest.lon))){toast('Search and select a destination first.');return;}
    const d=modal('Destination weather','<p class="roam-muted">Loading the latest available forecast…</p>');
    try{
      const res=await fetch('/api/weather?lat='+encodeURIComponent(dest.lat)+'&lon='+encodeURIComponent(dest.lon));
      const data=await res.json();if(!res.ok)throw Error(data.detail||'Weather unavailable');
      const c=data.current||{},daily=data.daily||{},labels=(daily.time||[]);
      const codes={0:'Clear',1:'Mostly clear',2:'Partly cloudy',3:'Overcast',45:'Fog',48:'Fog',51:'Light drizzle',53:'Drizzle',55:'Heavy drizzle',61:'Light rain',63:'Rain',65:'Heavy rain',71:'Light snow',73:'Snow',75:'Heavy snow',80:'Rain showers',81:'Rain showers',82:'Heavy showers',95:'Thunderstorm'};
      const days=labels.map((date,i)=>`<div class="roam-weather-day"><b>${safe(date)}</b><span>${safe(codes[daily.weather_code?.[i]]||'Variable conditions')}</span><strong>${safe(daily.temperature_2m_min?.[i])}° – ${safe(daily.temperature_2m_max?.[i])}°</strong><small>Rain chance: ${safe(daily.precipitation_probability_max?.[i]??'—')}%</small></div>`).join('');
      $('.roam-next-body',d).innerHTML=`<p class="roam-muted">Forecast for ${safe(dest.name||'your destination')} · ${safe(data.timezone)}</p><div class="roam-weather-now"><strong>${safe(c.temperature_2m??'—')}°C</strong><span>${safe(codes[c.weather_code]||'Current conditions')} · feels like ${safe(c.apparent_temperature??'—')}°C</span><small>Wind ${safe(c.wind_speed_10m??'—')} km/h · humidity ${safe(c.relative_humidity_2m??'—')}%</small></div><div class="roam-weather-days">${days}</div><p class="roam-muted">${safe(data.notice)} Source: Open-Meteo.</p>`;
    }catch(err){$('.roam-next-body',d).textContent=err.message||'Weather is unavailable right now.';}
  }
  async function shareTrip(){
    const t=trip();if(!t.destination){toast('Create a trip before sharing it.');return;}
    const snapshot={destination:t.destination,days:t.days,interests:t.interests,itinerary:t.itinerary,places:(t.places||[]).slice(0,40).map(p=>({id:p.id,name:p.name,lat:p.lat,lon:p.lon,category:p.category,address:p.address,day:p.day,startTime:p.startTime,endTime:p.endTime}))};
    const encoded=btoa(unescape(encodeURIComponent(JSON.stringify(snapshot)))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
    if(encoded.length>6000){toast('This trip is too large to share as a link. Export it instead.');return;}
    const url=new URL(location.href);url.searchParams.set('shared',encoded);
    const d=modal('Share this trip',`<p class="roam-muted">This link contains a read-only snapshot of your itinerary and selected places. Anyone with the link can view its contents. It does not share account details or private profile information.</p><input id="roamShareUrl" readonly value="${safe(url.toString())}"><button class="roam-next-primary" id="roamCopyShare" type="button">Copy share link</button>`);
    $('#roamCopyShare',d).addEventListener('click',async()=>{try{await navigator.clipboard.writeText(url.toString());toast('Trip link copied.');}catch(_){$('#roamShareUrl',d).select();toast('Select and copy the link.')}});
  }
  function exportTrip(){
    const t=trip();if(!t.destination){toast('Create a trip before exporting.');return;}
    const w=window.open('','_blank');if(!w){toast('Allow pop-ups to export this trip.');return;}
    const stops=(t.places||[]).map((p)=>'<li>'+safe(p.name)+' — '+safe(p.address||p.category||'Place')+(p.day?' · Day '+safe(p.day):'')+(p.startTime&&p.endTime?' · '+safe(p.startTime)+'–'+safe(p.endTime):'')+'</li>').join('');
    w.document.write('<!doctype html><html><head><title>'+safe(t.destination)+' — Roam itinerary</title><meta name="viewport" content="width=device-width"><style>body{font:16px/1.6 Arial,sans-serif;max-width:800px;margin:40px auto;padding:0 20px;color:#183b2b}h1{font-size:32px}pre{white-space:pre-wrap;font:14px/1.7 Arial}li{margin:8px 0}.note{color:#66776d;font-size:12px}@media print{button{display:none}}</style></head><body><h1>'+safe(t.destination)+'</h1><p>'+safe(t.days)+' days · '+safe(t.interests)+'</p><h2>Itinerary</h2><pre>'+safe(t.itinerary||'No generated itinerary yet.')+'</pre><h2>Selected places</h2><ul>'+stops+'</ul><p class="note">Generated with Roam. Verify opening hours, prices, availability and local conditions before travel.</p><button onclick="window.print()">Print / Save as PDF</button></body></html>');
    w.document.close();setTimeout(()=>w.print(),350);
  }
  function loadShared(){
    const raw=new URL(location.href).searchParams.get('shared');if(!raw)return;
    try{
      const normalized=raw.replace(/-/g,'+').replace(/_/g,'/');
      const json=decodeURIComponent(escape(atob(normalized)));
      const data=JSON.parse(json);
      if(!data||typeof data.destination!=='string'||!Array.isArray(data.places))throw Error('Invalid');
      window.currentTrip={destination:data.destination,days:Math.max(1,Math.min(30,Number(data.days)||1)),interests:String(data.interests||'general'),itinerary:String(data.itinerary||''),places:data.places.slice(0,40)};
      window.activeDestination={...(window.activeDestination||{}),name:data.destination};
      toast('Read-only shared trip loaded. Save it locally if you want to edit it.');
      const output=$('#tripOutput');if(output&&data.itinerary)output.textContent=data.itinerary;
    }catch(_){toast('This shared trip link is invalid or incomplete.');}
  }
  function addBookingHint(){
    const links=$('.roam-booking-links');
    if(links)links.title='External search only. Roam does not confirm prices, availability or reservations.';
  }
  loadShared();shell();addBookingHint();
  document.addEventListener('click',e=>{const btn=e.target.closest('#generateTrip');if(btn)setTimeout(()=>{const p=read(PREF,null);if(p?.interests){const field=$('#interestsInput');if(field&&!field.value)field.value=p.interests;}},0)});
})();