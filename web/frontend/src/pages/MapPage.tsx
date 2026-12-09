import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api } from '../lib/api';
import { KIND_COLOR } from '../lib/constants';
import { fmt } from '../lib/format';
import { lensify } from '../lib/lens';

function loadLeaflet(): Promise<unknown> {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  if ((window as any).L) return Promise.resolve((window as any).L);
  return new Promise((resolve, reject) => {
    const css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css';
    document.head.appendChild(css);

    const fix = document.createElement('style');
    fix.textContent = '.leaflet-container img{max-width:none!important;max-height:none!important}.leaflet-container{background:#0b1120;font:inherit}.osm-dark{filter:invert(1) hue-rotate(180deg) brightness(.9) contrast(.9) saturate(.6)}';
    document.head.appendChild(fix);

    const s = document.createElement('script');
    s.src = 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js';
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    s.onload = () => resolve((window as any).L);
    s.onerror = reject;
    document.head.appendChild(s);
  });
}

const escHtml = (s: string) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c] || c));

export function MapPage({ params }: { params: URLSearchParams }) {
  const year = params.get('year') || '';
  const tripParam = params.get('trip') || '';

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [d, setD] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [selectedPlace, setSelectedPlace] = useState<{ place: any; detail: any; loading: boolean } | null>(null);
  const [activeTrip, setActiveTrip] = useState('');

  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const mapRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const routeLayerRef = useRef<any>(null);
  const yearBarRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setSelectedPlace(null);
    setActiveTrip('');
    api('mapdata?year=' + year).then(data => {
      if (cancelled) return;
      setD(data);
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [year]);

  useLayoutEffect(() => {
    if (!loading && d && !d.error && yearBarRef.current) {
      lensify(yearBarRef.current, 'yr:map', '.yearbtn', false);
    }
  }, [loading, d]);

  const drawTrip = async (start: string, end: string) => {
    const map = mapRef.current;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const L = (window as any).L;
    if (!map || !L) return;
    const r = await api(`maproute?start=${start}&end=${end}`);
    if (routeLayerRef.current) map.removeLayer(routeLayerRef.current);
    routeLayerRef.current = L.layerGroup(
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      (r.segments || []).map((sg: any) =>
        L.polyline(
          sg.pts,
          sg.flying
            ? { color: '#fbbf24', weight: 2, dashArray: '6 8', opacity: 0.8 }
            : { color: '#f472b6', weight: 3, opacity: 0.85 },
        ),
      ),
    ).addTo(map);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const all: [number, number][] = (r.segments || []).flatMap((sg: any) => (sg.flying ? [] : sg.pts));
    const inTW = ([la, lo]: [number, number]) => la > 21.8 && la < 25.4 && lo > 119.9 && lo < 122.1;
    const abroad = all.filter(x => !inTW(x));
    const frame = abroad.length ? abroad : all;
    if (frame.length) map.fitBounds(frame, { padding: [30, 30], maxZoom: 14 });
    setActiveTrip(start);
  };

  useEffect(() => {
    if (loading || !d || d.error || !mapContainerRef.current) return;
    let cancelled = false;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    let map: any = null;

    loadLeaflet().then(async () => {
      if (cancelled || !mapContainerRef.current) return;
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const L = (window as any).L;
      map = L.map(mapContainerRef.current, { preferCanvas: true, worldCopyJump: true });
      mapRef.current = map;

      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        className: 'osm-dark',
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      }).addTo(map);

      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const places: any[] = d.places || [];
      const maxH = Math.max(1, ...places.map(p => p.hours));
      [...places].sort((a, b) => a.hours - b.hours).forEach(p => {
        const color = KIND_COLOR[p.kind] || (p.named ? '#e2e8f0' : '#2dd4bf');
        const r = 3 + 14 * Math.sqrt(p.hours / maxH);
        const m = L.circleMarker([p.lat, p.lon], {
          radius: r,
          color,
          weight: 1,
          fillColor: color,
          fillOpacity: p.named ? 0.8 : 0.45,
        }).addTo(map);
        m.bindTooltip(`${escHtml(p.name)}${p.named && p.town ? `（${escHtml(p.town)}）` : ''}<br>${fmt(Math.round(p.hours))} 小時・${p.visits} 次`);
        m.on('click', async () => {
          setSelectedPlace({ place: p, detail: null, loading: true });
          const x = await api('mapplace?id=' + encodeURIComponent(p.id));
          setSelectedPlace({ place: p, detail: x, loading: false });
        });
      });

      const near = (a: { lat: number; lon: number }, b: { lat: number; lon: number }) =>
        Math.abs(a.lat - b.lat) < 2.7 && Math.abs(a.lon - b.lon) < 3;
      const core = places.slice(0, 40).filter(p => places.length && near(p, places[0])).map(p => [p.lat, p.lon]);
      if (core.length) map.fitBounds(core, { padding: [30, 30], maxZoom: 13 });

      const ph = await api('gphotos?year=' + year).catch(() => ({ photos: [] }));
      if (!cancelled && ph.photos && ph.photos.length) {
        const layer = L.layerGroup(
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          ph.photos.map((p: any) =>
            L.circleMarker([p.lat, p.lon], { radius: 4, color: '#f472b6', weight: 1, fillColor: '#f472b6', fillOpacity: 0.9 })
              .bindPopup(`<a href="${escHtml(p.src)}" target="_blank"><img src="${escHtml(p.thumb)}" style="width:220px;border-radius:8px" loading="lazy"></a><div style="font-size:11px;margin-top:4px">${escHtml(p.taken)}</div>`),
          ),
        ).addTo(map);
        L.control.layers(null, { [`📷 我傳到 Google 地圖的相片（${ph.photos.length}）`]: layer }, { collapsed: false }).addTo(map);
      }

      if (!cancelled && tripParam) {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const t = (d.trips || []).find((x: any) => x.start === tripParam);
        if (t) drawTrip(t.start, t.end);
      }
    });

    return () => {
      cancelled = true;
      routeLayerRef.current = null;
      if (map) map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loading, d, year, tripParam]);

  if (loading || !d) return <div className="muted text-sm p-6">載入中…</div>;
  if (d.error) return <div className="panel p-6 muted">還沒有地圖資料（Google 地圖時間軸）。</div>;

  const link = (o: Record<string, string>) =>
    '#/map?' + new URLSearchParams(Object.entries({ year, ...o }).filter(([, v]) => v)).toString();

  return (
    <>
      <div className="flex items-baseline justify-between mb-3">
        <h1 className="text-lg font-semibold text-white">地圖</h1>
        <span className="text-xs muted">Google 地圖時間軸・{d.places.length} 個地點・圓越大待越久</span>
      </div>

      <div ref={yearBarRef} className="panel p-2 overflow-x-auto scroll-thin whitespace-nowrap">
        <a href={link({ year: '' })} className={`yearbtn inline-block px-3 py-1 rounded-lg text-sm ${!year ? 'active' : 'muted hover:text-white'}`}>全部</a>
        {Object.keys(d.years || {}).sort().map(y => (
          <a key={y} href={link({ year: y })} className={`yearbtn inline-block px-3 py-1 rounded-lg text-sm ${y === year ? 'active' : 'muted hover:text-white'}`}>{y}</a>
        ))}
      </div>

      <div className="flex flex-wrap gap-2 my-3">
        {Object.entries(KIND_COLOR).map(([k, c]) => (
          <span key={k} className="chip" style={{ background: `${c}22`, color: c }}>● {k}</span>
        ))}
        <span className="chip" style={{ background: '#2dd4bf22', color: '#2dd4bf' }}>● 其他（以鄉鎮命名）</span>
      </div>

      <div className="md:flex gap-4">
        <div ref={mapContainerRef} id="map" className="panel flex-1" style={{ height: '72vh', minHeight: '420px' }} />
        <aside className="md:w-72 mt-3 md:mt-0 space-y-3">
          <div id="map-place" className="panel p-4 text-sm muted">
            {!selectedPlace ? (
              '點一個地點，看去過哪幾天、那天聊了什麼。'
            ) : (
              <>
                <div className="font-semibold text-white">{selectedPlace.place.name}</div>
                <div className="text-xs muted mt-1">
                  {selectedPlace.place.town}{selectedPlace.place.kind ? `・${selectedPlace.place.kind}` : ''}
                </div>
                <div className="text-sm mt-2 text-white">
                  {fmt(Math.round(selectedPlace.place.hours))} 小時・{selectedPlace.place.visits} 次
                </div>
                <div className="text-xs muted">{selectedPlace.place.first} ～ {selectedPlace.place.last}</div>
                {selectedPlace.loading ? (
                  <div className="text-xs muted mt-3">載入中…</div>
                ) : selectedPlace.detail ? (
                  <>
                    <div className="mt-3 text-xs muted">
                      去過 {selectedPlace.detail.n_days} 天{selectedPlace.detail.n_days > 60 ? '（只列最近 60 天）' : ''}
                    </div>
                    <div className="mt-1 space-y-1.5 text-xs max-h-80 overflow-y-auto scroll-thin">
                      {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                      {(selectedPlace.detail.days || []).map((dd: any) => (
                        <div key={dd.date}>
                          <a className="font-mono text-sky-300" href={`#/timeline?year=${dd.date.slice(0, 4)}`}>{dd.date}</a>
                          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                          {(dd.events || []).map((e: any, i: number) => (
                            <div key={i} className="muted pl-2">・{e.where}：{e.title}</div>
                          ))}
                        </div>
                      ))}
                    </div>
                  </>
                ) : null}
              </>
            )}
          </div>

          <div className="panel p-4">
            <div className="text-sm font-semibold text-white mb-2">
              旅行（{(d.trips || []).length}）<span className="text-xs muted font-normal">點一下畫路線</span>
            </div>
            <div className="space-y-1 text-xs max-h-96 overflow-y-auto scroll-thin">
              {(d.trips || []).length ? (
                // eslint-disable-next-line @typescript-eslint/no-explicit-any
                [...d.trips].reverse().map((x: any, i: number) => (
                  <button
                    key={`${x.start}-${i}`}
                    type="button"
                    onClick={() => drawTrip(x.start, x.end)}
                    className={`trip-row block w-full text-left hover:text-sky-300 ${activeTrip === x.start ? 'text-sky-300' : ''}`}
                  >
                    {x.country === '台灣' ? '◎' : '✈'} {x.start}{x.days > 1 ? `・${x.days} 天` : ''}{' '}
                    <span className="muted">
                      {(x.country === '台灣' ? '' : x.country + '：') + x.towns.split('、').slice(0, 2).join('、')}
                    </span>
                  </button>
                ))
              ) : (
                <div className="muted">沒有</div>
              )}
            </div>
          </div>
        </aside>
      </div>
    </>
  );
}
