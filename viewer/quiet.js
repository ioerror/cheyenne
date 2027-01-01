export function quietMode(ctx) {
  const page = document.body.classList;
  const sky = document.getElementById('sky-viewer');
  let start, focus;
  function set(on) {
    if (on) {
      ctx.close();
      focus = document.activeElement;
      document.getElementById('sky-dismiss')?.click();
    }
    page.toggle('quiet',on);
    start = null;
    if (!on) focus?.focus({preventScroll:true});
    requestAnimationFrame(() => {ctx.map()?.resize?.();ctx.draw();});
  }
  ctx.tool('Quiet mode',() => set(true));
  if (sky) {
    const control = ctx.button('Quiet mode',() => set(true));
    control.id = 'sky-quiet';
    document.querySelector('#sky-drawer .sv-row')?.insertBefore(control,document.getElementById('sky-dismiss'));
    sky.addEventListener('close',() => {if (page.contains('quiet')) set(false);});
  }
  document.addEventListener('pointerdown',e => {
    if (!page.contains('quiet')) return;
    start = e.isPrimary && [e.clientX,e.clientY];
  },true);
  document.addEventListener('pointermove',e => {
    if (start && Math.hypot(start[0]-e.clientX,start[1]-e.clientY)>6) start = null;
  },true);
  document.addEventListener('pointercancel',() => {start=null;},true);
  document.addEventListener('click',e => {
    if (!page.contains('quiet')) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    if (start || !e.detail) set(false);
  },true);
  document.addEventListener('keydown',e => {
    const open = page.contains('quiet');
    if (e.key==='Escape' && document.getElementById('atlas-panel').open) {
      ctx.close();
    } else if (e.key==='Escape' && open) set(false);
    else if (e.key==='q' && !e.altKey && !e.metaKey && !e.ctrlKey && !e.repeat &&
        !e.target.closest('input,textarea,select,[contenteditable]') &&
        !document.querySelector('dialog[open]:not(#sky-viewer,#atlas-panel)')) set(!open);
    else return;
    e.stopImmediatePropagation();
    e.preventDefault();
  },true);
  window.addEventListener('hashchange',() => {if (page.contains('quiet')) set(false);});
}
