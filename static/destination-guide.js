(() => {
'use strict';
const page=document.querySelector('[data-view="explore"]');
if(!page||document.querySelector('#roamDestinationGuide'))return;
const section=document.createElement('section');section.id='roamDestinationGuide';section.className='rdg-card';
section.innerHTML='<div class="rdg-heading"><div><small>DESTINATION INTELLIGENCE</small><h2>Get to know the place</h2><p>Read a short background guide based on a nearby Wikipedia article.</p></div><span>✦</span></div><button type="button" id="rdgLoad">Load destination guide ↗</button><div id="rdgContent" aria-live="polite"><p>Search for and select a destination, then load its guide.</p></div><p class="rdg-disclaimer">General background only. Check official sources for entry rules, opening hours, prices and current conditions.</p>';
page.append(section);
const button=section.querySelector('#rdgLoad'),content=section.querySelector('#rdgContent');
button.addEventListener('click',async()=>{
 const d=window.activeDestination||{};
 if(!d.name||!Number.isFinite(Number(d.lat))||!Number.isFinite(Number(d.lon))){content.textContent='Select a destination on Explore first.';return}
 button.disabled=true;button.textContent='Finding destination information…';content.textContent='Searching nearby reference articles…';
 try{
  const params=new URLSearchParams({name:d.name,lat:String(d.lat),lon:String(d.lon)});
  const res=await fetch('/api/destination-guide?'+params.toString()),data=await res.json();
  if(!res.ok)throw Error(data.detail||'Guide unavailable');
  if(!data.found){content.textContent='No suitable reference article was found for this location.';return}
  content.replaceChildren();
  if(data.image){const img=document.createElement('img');img.src=data.image;img.alt='';img.loading='lazy';content.append(img)}
  const title=document.createElement('h3');title.textContent=data.title||d.name;
  const desc=document.createElement('small');desc.textContent=data.description||'Background information';
  const summary=document.createElement('p');summary.textContent=data.summary||'No summary is available.';
  content.append(title,desc,summary);
  if(data.url){const link=document.createElement('a');link.href=data.url;link.target='_blank';link.rel='noopener noreferrer';link.textContent='Read the full reference ↗';content.append(link)}
  const source=document.createElement('small');source.textContent='Source: '+(data.source||'Wikimedia Wikipedia');content.append(source);
 }catch(error){content.textContent=error.message||'Could not load the destination guide.'}
 finally{button.disabled=false;button.textContent='Load destination guide ↗'}
});
})();