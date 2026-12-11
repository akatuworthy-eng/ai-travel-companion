(() => {
  'use strict';
  const form = document.querySelector('#destinationForm');
  const input = document.querySelector('#destinationInput');
  document.querySelector('.inspiration-chips')?.addEventListener('click', event => {
    const chip = event.target.closest('[data-destination]');
    if (!chip || !form || !input) return;
    input.value = chip.dataset.destination || '';
    form.requestSubmit();
  });
  const navItems = [...document.querySelectorAll('.nav button')];
  const sections = [
    ['exploreNav', document.querySelector('.hero')],
    ['savedNav', document.querySelector('#savedPanel')],
    ['plannerNav', document.querySelector('#planner')]
  ];
  sections.forEach(([id, target]) => {
    const button = document.getElementById(id);
    button?.addEventListener('click', () => {
      navItems.forEach(item => item.classList.toggle('active', item === button));
      target?.scrollIntoView({behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block:'start'});
    });
  });
  const observed = sections.filter(([, node]) => node);
  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver(entries => {
      const visible = entries.filter(entry => entry.isIntersecting).sort((a,b) => b.intersectionRatio-a.intersectionRatio)[0];
      if (!visible) return;
      const match = observed.find(([,node]) => node === visible.target);
      if (match) navItems.forEach(item => item.classList.toggle('active', item.id === match[0]));
    }, {rootMargin:'-15% 0px -65% 0px',threshold:[0,.15,.4]});
    observed.forEach(([,node]) => observer.observe(node));
  }
})();