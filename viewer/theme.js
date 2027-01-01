import {svg} from './track.js';

const key = 'cheyenne:world-theme';
const sun = 'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2';
const moon = 'M21 13A9 9 0 1 1 11 3a8 8 0 0 0 10 10z';
const root = document.documentElement;
const controls = new Set();

function label(control) {
  const day = root.hasAttribute('data-day');
  control.title = root.lang === 'es' ? (day ? 'Usar tema oscuro' : 'Usar tema claro') :
    (day ? 'Use night theme' : 'Use day theme');
  control.setAttribute('aria-label',control.title);
  control.querySelector('path').setAttribute('d',day ? moon : sun);
}

function apply(day) {
  const changed = day !== root.hasAttribute('data-day');
  root.toggleAttribute('data-day',day);
  const bar = document.querySelector('meta[name="theme-color"]');
  if (bar) bar.content = day ? '#faf9f5' : '#15141f';
  controls.forEach(label);
  if (changed) window.dispatchEvent(new Event('cheyenne-theme'));
}

function restore() {
  let value;
  try {value = localStorage.getItem(key);} catch {return;}
  apply(value === 'day');
}

export function themeButton(id) {
  if (!controls.size) restore();
  const button = document.createElement('button');
  button.id = id;
  button.type = 'button';
  button.className = 'theme-toggle';
  const icon = svg('svg',{viewBox:'0 0 24 24','aria-hidden':'true'});
  icon.append(svg('path',{}));
  button.append(icon);
  button.onclick = () => {
    const day = !root.hasAttribute('data-day');
    apply(day);
    try {localStorage.setItem(key,day ? 'day' : 'night');} catch {}
  };
  controls.add(button);
  label(button);
  return button;
}

window.addEventListener('storage',event => {
  if (event.key === key || event.key === null) restore();
});
window.addEventListener('pageshow',event => {if (event.persisted) restore();});
new MutationObserver(() => controls.forEach(label)).observe(root,{attributes:true,attributeFilter:['lang']});
