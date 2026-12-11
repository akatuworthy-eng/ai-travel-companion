(() => {
  'use strict';
  const main=document.querySelector('main');
  if(!main) return;
  const page=document.body.dataset.page||'home';
  const topbar=main.querySelector('.topbar');
  const hero=main.querySelector('.hero');
  const search=main.querySelector('.search-panel');
  const inspiration=main.querySelector('.inspiration');
  const workspace=main.querySelector('.workspace');
  const mapCard=workspace?.querySelector('.map-card');
  const sideStack=workspace?.querySelector('.side-stack');
  const discoverPanel=sideStack?.querySelector(':scope > .panel:not(#planner):not(#savedPanel)');
  const planner=main.querySelector('#planner');
  const saved=main.querySelector('#savedPanel');
  const results=main.querySelector('.results-section');
  const tools=main.querySelector('#roamTools');

  const makePage=(name,title,description)=>{
    const section=document.createElement('section');
    section.className='roam-page-view';
    section.dataset.view=name;
    section.setAttribute('aria-label',title);
    if(title){
      const heading=document.createElement('header');
      heading.className='roam-page-heading';
      const copy=document.createElement('div');
      const eyebrow=document.createElement('span');eyebrow.className='roam-page-eyebrow';eyebrow.textContent='ROAM / '+title.toUpperCase();
      const h=document.createElement('h1');h.textContent=title;
      const p=document.createElement('p');p.textContent=description;
      copy.append(eyebrow,h,p);heading.append(copy);section.append(heading);
    }
    main.append(section);
    return section;
  };
  const home=makePage('home','Find your somewhere','A thoughtful space to discover destinations, collect inspiration and start planning your next journey.');
  const explore=makePage('explore','Explore places','Discover real places, explore the map and find something worth adding to your journey.');
  const plan=makePage('plan','Plan a trip','Build your itinerary, organise stops and calculate a route for your journey.');
  const trips=makePage('trips','My trips','Your saved journeys, trip budget and tools — together in one place.');
  const assistant=makePage('assistant','Your AI travel companion','Ask for ideas, compare options and get help shaping a more thoughtful itinerary.');
  const profile=makePage('profile','Travel profile','Set your travel preferences so Roam can tailor planning suggestions.');

  [hero,search,inspiration,results].forEach(node=>{if(node)home.append(node)});
  if(mapCard)explore.append(mapCard);
  if(discoverPanel)explore.append(discoverPanel);
  if(planner)plan.append(planner);
  if(saved)trips.append(saved);
  if(tools)trips.append(tools);
  if(workspace)workspace.remove();
  if(sideStack)sideStack.remove();

  const cta=(label,tool)=>{
    const button=document.createElement('button');button.type='button';button.className='roam-page-cta';button.textContent=label;
    button.addEventListener('click',()=>{
      const target=document.querySelector('#roamTools [data-tool="'+tool+'"]');
      if(target)target.click();
    });
    return button;
  };
  const assistantCard=document.createElement('div');assistantCard.className='roam-feature-card';
  const assistantMark=document.createElement('span');assistantMark.className='roam-feature-mark';assistantMark.textContent='✦';
  const assistantTitle=document.createElement('h2');assistantTitle.textContent='Let’s shape your next adventure.';
  const assistantText=document.createElement('p');assistantText.textContent='Tell Roam where you want to go, what you enjoy and what you need help deciding. It can help brainstorm and organise ideas, while reminding you to verify live details with official providers.';
  assistantCard.append(assistantMark,assistantTitle,assistantText,cta('Open Roam AI ↗','assistant'));assistant.append(assistantCard);
  const profileCard=document.createElement('div');profileCard.className='roam-feature-card';
  const profileMark=document.createElement('span');profileMark.className='roam-feature-mark';profileMark.textContent='◎';
  const profileTitle=document.createElement('h2');profileTitle.textContent='Make every plan feel more like yours.';
  const profileText=document.createElement('p');profileText.textContent='Choose your preferred travel pace, interests, group type and currency. Preferences are currently stored in this browser.';
  profileCard.append(profileMark,profileTitle,profileText,cta('Edit travel preferences ↗','profile'));profile.append(profileCard);

  const labels={home:'Home',explore:'Explore',plan:'Plan a trip',trips:'My trips',assistant:'AI assistant',profile:'Travel profile'};
  const crumb=topbar?.querySelector('.crumb');
  if(crumb)crumb.textContent='Roam  /  '+(labels[page]||'Home');
  document.querySelectorAll('[data-page-link]').forEach(link=>{
    const active=link.dataset.pageLink===page;
    link.classList.toggle('active',active);
    if(active)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');
  });
  document.querySelectorAll('.roam-page-view').forEach(view=>{view.hidden=view.dataset.view!==page});
  document.title=(labels[page]||'Home')+' — Roam';

  // A destination search started on Home should land on the dedicated Explore page.
  const destinationForm=document.querySelector('#destinationForm');
  const destinationInput=document.querySelector('#destinationInput');
  if(destinationForm&&destinationInput&&page==='home'){
    destinationForm.addEventListener('submit',event=>{
      const query=destinationInput.value.trim();
      if(!query)return;
      event.preventDefault();
      event.stopImmediatePropagation();
      location.assign('/explore?destination='+encodeURIComponent(query));
    },true);
  }
  if(destinationForm&&destinationInput&&page==='explore'){
    const destination=new URLSearchParams(location.search).get('destination');
    if(destination){
      destinationInput.value=destination;
      destinationForm.requestSubmit();
    }
  }

  // Keep an in-progress trip while navigating between the separate pages.
  const shared=new URLSearchParams(location.search).has('shared');
  if(!shared){
    try{
      const snapshot=sessionStorage.getItem('roam.active-trip.v1');
      if(snapshot){
        const data=JSON.parse(snapshot);
        if(data&&data.trip&&typeof data.trip==='object')window.currentTrip=data.trip;
        if(data&&data.destination)window.activeDestination=data.destination;
        if(typeof window.renderRoamStops==='function')window.renderRoamStops();
        window.dispatchEvent(new Event('roam:trip-stops-changed'));
      }
    }catch(_){}
  }
  window.addEventListener('pagehide',()=>{
    try{
      sessionStorage.setItem('roam.active-trip.v1',JSON.stringify({trip:window.currentTrip||null,destination:window.activeDestination||null}));
    }catch(_){}
  });
  if(page==='explore'&&window.map){
    requestAnimationFrame(()=>window.map.invalidateSize(true));
  }
})();
