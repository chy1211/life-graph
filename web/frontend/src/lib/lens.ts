interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

export const LENS_AT: Record<string, Box> = {};

const noMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const boxOf = (el: HTMLElement): Box => ({
  x: el.offsetLeft,
  y: el.offsetTop,
  w: el.offsetWidth,
  h: el.offsetHeight,
});

function lensBox(lens: HTMLElement, b: Box): void {
  Object.assign(lens.style, {
    left: b.x + 'px',
    top: b.y + 'px',
    width: b.w + 'px',
    height: b.h + 'px',
  });
}

function lensMove(lens: HTMLElement, from: Box | undefined, to: Box): void {
  lensBox(lens, to);
  lens.style.opacity = '1';
  if (!from || noMotion() || (Math.abs(from.x - to.x) < 1 && Math.abs(from.w - to.w) < 1)) return;
  const dx = to.x - from.x;
  const dir = Math.sign(dx) || 1;
  const d = Math.abs(dx);
  const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
  lens.getAnimations().forEach(x => x.cancel());
  lens.classList.add('lift');
  const T = (x: number, w: number, sy = 1) => `translateX(${x - to.x}px) scale(${w / to.w}, ${sy})`;
  lens.style.transformOrigin = '0 50%';
  const an = lens.animate(
    [
      { transform: T(from.x, from.w) },
      { transform: T(lerp(from.x, to.x, 0.5) - d * 0.14, lerp(from.w, to.w, 0.5) + d * 0.28, 0.88), offset: 0.42 },
      { transform: T(to.x + dir * Math.min(6, d * 0.08), to.w - 3, 1.06), offset: 0.74 },
      { transform: 'none' },
    ],
    { duration: Math.min(650, 420 + d * 0.4), easing: 'cubic-bezier(.25,.8,.3,1)' },
  );
  an.onfinish = an.oncancel = () => lens.classList.remove('lift');
}

export function lensify(
  nav: HTMLElement | null,
  key: string,
  sel: string,
  anywhere: boolean,
  onNavigate?: () => void,
): void {
  if (!nav) return;
  nav.classList.add('lensnav');
  let lens = nav.querySelector(':scope > .lens') as HTMLElement | null;
  if (!lens) {
    lens = document.createElement('span');
    lens.className = 'lens';
    nav.prepend(lens);
  }
  const act = nav.querySelector(sel + '.active') as HTMLElement | null;
  if (!act || !act.offsetWidth) {
    lens.style.opacity = '0';
    return;
  }
  if (act.scrollIntoView && nav.scrollWidth > nav.clientWidth) {
    act.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
  const to = boxOf(act);
  lensMove(lens, LENS_AT[key], to);
  LENS_AT[key] = to;

  const navAny = nav as HTMLElement & { _lens?: boolean; _eat?: boolean };
  if (navAny._lens) return;
  navAny._lens = true;

  nav.addEventListener('dragstart', e => e.preventDefault());
  nav.addEventListener('click', e => {
    if (navAny._eat) {
      e.preventDefault();
      e.stopPropagation();
      navAny._eat = false;
    }
  }, true);

  nav.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    const cur = nav.querySelector(sel + '.active') as HTMLElement | null;
    if (!anywhere && !(cur && cur.contains(e.target as Node))) return;
    const st: { x0: number; on: boolean; lx: number; lt: number; v: number; near: HTMLElement | null } = {
      x0: e.clientX,
      on: false,
      lx: e.clientX,
      lt: e.timeStamp,
      v: 0,
      near: null,
    };
    const items = () => Array.from(nav.querySelectorAll(':scope > ' + sel)) as HTMLElement[];
    const nearest = (cx: number) => items().reduce((best, a) =>
      Math.abs(a.offsetLeft + a.offsetWidth / 2 - cx) < Math.abs(best.offsetLeft + best.offsetWidth / 2 - cx) ? a : best,
    );
    const activeLens = nav.querySelector(':scope > .lens') as HTMLElement;

    const move = (ev: PointerEvent) => {
      if (!st.on) {
        if (Math.abs(ev.clientX - st.x0) < 6) return;
        st.on = true;
        nav.setPointerCapture(e.pointerId);
        nav.classList.add('dragging');
        activeLens.getAnimations().forEach(x => x.cancel());
        activeLens.classList.add('drag');
        activeLens.style.opacity = '1';
        activeLens.style.transformOrigin = '50% 50%';
      }
      ev.preventDefault();
      const its = items();
      if (!its.length) return;
      const r = nav.getBoundingClientRect();
      const cx = ev.clientX - r.left - nav.clientLeft + nav.scrollLeft;
      const near = (st.near = nearest(cx));
      const w = near.offsetWidth;
      const first = its[0];
      const last = its[its.length - 1];
      const x = Math.max(first.offsetLeft - 6, Math.min(last.offsetLeft + last.offsetWidth - w + 6, cx - w / 2));
      lensBox(activeLens, { x, y: near.offsetTop, w, h: near.offsetHeight });
      const dt = Math.max(8, ev.timeStamp - st.lt);
      st.v = st.v * 0.6 + ((ev.clientX - st.lx) / dt) * 0.4;
      st.lx = ev.clientX;
      st.lt = ev.timeStamp;
      const k = Math.min(0.28, Math.abs(st.v) * 0.12);
      activeLens.style.transform = `scale(${1.14 + k}, ${1.22 - k * 0.7})`;
      its.forEach(a => a.classList.toggle('hot', a === near));
    };

    const up = () => {
      nav.removeEventListener('pointermove', move);
      nav.removeEventListener('pointerup', up);
      nav.removeEventListener('pointercancel', up);
      if (!st.on) return;
      navAny._eat = true;
      setTimeout(() => { navAny._eat = false; }, 400);
      nav.classList.remove('dragging');
      items().forEach(a => a.classList.remove('hot'));
      const from: Box = {
        x: parseFloat(activeLens.style.left),
        y: parseFloat(activeLens.style.top),
        w: parseFloat(activeLens.style.width),
        h: parseFloat(activeLens.style.height),
      };
      activeLens.classList.remove('drag');
      activeLens.style.transform = '';
      const near = st.near || cur;
      if (!near) return;
      LENS_AT[key] = from;
      if (near.classList.contains('active')) {
        lensMove(activeLens, from, boxOf(near));
        LENS_AT[key] = boxOf(near);
      } else if (near.getAttribute('href')) {
        onNavigate?.();
        window.location.hash = near.getAttribute('href')!.replace(/^#/, '');
      } else {
        near.click();
      }
    };

    nav.addEventListener('pointermove', move);
    nav.addEventListener('pointerup', up);
    nav.addEventListener('pointercancel', up);
  });
}

export function initGlobalLiquidGlass(): () => void {
  const onPointerMove = (e: PointerEvent) => {
    const fe = document.activeElement;
    if (fe && /^(SELECT|INPUT|TEXTAREA)$/.test(fe.tagName)) return;
    const target = e.target as HTMLElement | null;
    const el = target?.closest?.('.panel') as HTMLElement | null;
    if (!el || el.querySelector('select')) return;
    const r = el.getBoundingClientRect();
    el.style.setProperty('--mx', (e.clientX - r.left) + 'px');
    el.style.setProperty('--my', (e.clientY - r.top) + 'px');
  };

  const onWheel = (e: WheelEvent) => {
    const target = e.target as HTMLElement | null;
    const bar = target?.closest?.('.panel.overflow-x-auto') as HTMLElement | null;
    if (!bar || bar.scrollWidth <= bar.clientWidth || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
    bar.scrollLeft += e.deltaY;
    e.preventDefault();
  };

  const onResize = () => {
    ([
      ['#topnav', 'top', '.navlink'],
      ['#bottomnav', 'bottom', 'a'],
    ] as const).forEach(([q, k, sel]) => {
      const a = document.querySelector(`${q} ${sel}.active`) as HTMLElement | null;
      const l = document.querySelector(`${q} > .lens`) as HTMLElement | null;
      if (a && l && a.offsetWidth) {
        lensBox(l, boxOf(a));
        l.style.opacity = '1';
        LENS_AT[k] = boxOf(a);
      }
    });
  };

  if ((window as unknown as { chrome?: unknown }).chrome && CSS.supports('backdrop-filter', 'url(#lg-refract)')) {
    document.documentElement.classList.add('refract');
  }

  document.addEventListener('pointermove', onPointerMove, { passive: true });
  document.addEventListener('wheel', onWheel, { passive: false });
  window.addEventListener('resize', onResize);
  document.fonts?.ready.then(() => onResize());

  return () => {
    document.removeEventListener('pointermove', onPointerMove);
    document.removeEventListener('wheel', onWheel);
    window.removeEventListener('resize', onResize);
  };
}
