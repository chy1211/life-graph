import React, { useEffect, useRef, useState } from 'react';
import { api } from '../lib/api';
import { REL_COLOR } from '../lib/constants';
import { fmt, personLink, relColor } from '../lib/format';
import { Avatar, PerChip, RelChip } from '../components/Avatar';

function loadCytoscape(): Promise<unknown> {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  if ((window as any).cytoscape) return Promise.resolve((window as any).cytoscape);
  return new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = 'https://cdnjs.cloudflare.com/ajax/libs/cytoscape/3.30.4/cytoscape.min.js';
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    s.onload = () => resolve((window as any).cytoscape);
    s.onerror = reject;
    document.head.appendChild(s);
  });
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type SideState = { kind: 'hint' } | { kind: 'circle'; circle: any } | { kind: 'node'; node: any; circle: any; neighbors: string[] };

export function GraphPage({ params }: { params: URLSearchParams }) {
  const n = params.get('n') || '60';
  const period = params.get('period') || '全期';
  const by = params.get('by') === 'rel' ? 'rel' : 'circle';
  const focusCircle = params.get('c') || '';
  const focusPerson = params.get('focus') || '';

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [g, setG] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [side, setSide] = useState<SideState>({ kind: 'hint' });
  const cyContainerRef = useRef<HTMLDivElement | null>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const cyInstanceRef = useRef<any>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setSide({ kind: 'hint' });
    api(`graph?n=${n}&period=${encodeURIComponent(period)}`).then(data => {
      if (cancelled) return;
      setG(data);
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [n, period]);

  const showCircle = (id: string) => {
    if (!g || !cyInstanceRef.current) return;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const c = (g.circles || []).find((x: any) => x.id === id);
    if (!c) return;
    const cy = cyInstanceRef.current;
    cy.elements().addClass('faded');
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const ns = cy.nodes().filter((nd: any) => nd.data('circle') === id);
    ns.removeClass('faded');
    ns.edgesWith(ns).removeClass('faded');
    setSide({ kind: 'circle', circle: c });
  };

  useEffect(() => {
    if (loading || !g || !cyContainerRef.current) return;
    let cancelled = false;
    let cy: { destroy: () => void } | null = null;

    loadCytoscape().then(() => {
      if (cancelled || !cyContainerRef.current) return;
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const cytoscape = (window as any).cytoscape;
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const cmap: Record<string, any> = Object.fromEntries((g.circles || []).map((c: any) => [c.id, c]));
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const circleOf: Record<string, string> = Object.fromEntries((g.nodes || []).map((x: any) => [x.id, x.circle]));
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const colorOf = (x: any) => by === 'rel' ? relColor(x.relation) : (cmap[x.circle] ? cmap[x.circle].color : '#475569');
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const max = Math.max(1, ...(g.nodes || []).map((x: any) => x.total));
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const wmax = Math.max(1, ...(g.edges || []).map((e: any) => e.g + e.m));

      const els = [
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        ...(g.nodes || []).map((x: any) => ({
          data: { id: x.id, label: x.id, size: 16 + 34 * Math.sqrt(x.total / max), color: colorOf(x), circle: x.circle },
        })),
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        ...(g.edges || []).map((e: any) => {
          const same = by === 'circle' && circleOf[e.a] && circleOf[e.a] === circleOf[e.b];
          return {
            data: {
              source: e.a,
              target: e.b,
              wn: Math.sqrt((e.g + e.m) / wmax),
              g: e.g,
              m: e.m,
              color: same ? cmap[circleOf[e.a]].color : '#64748b',
            },
            classes: 'link',
          };
        }),
      ];

      const instance = cytoscape({
        container: cyContainerRef.current,
        elements: els,
        wheelSensitivity: 0.2,
        style: [
          {
            selector: 'node',
            style: {
              'min-zoomed-font-size': n === 'all' ? 9 : 0,
              'background-color': 'data(color)',
              width: 'data(size)',
              height: 'data(size)',
              label: 'data(label)',
              color: '#e2e8f0',
              'font-size': 10,
              'text-valign': 'bottom',
              'text-margin-y': 3,
              'text-outline-color': '#0b1120',
              'text-outline-width': 2,
            },
          },
          { selector: 'node.focus', style: { 'border-width': 3, 'border-color': '#f8fafc' } },
          { selector: 'edge.link', style: { width: 'mapData(wn, 0, 1, 0.6, 6)', 'line-color': 'data(color)', opacity: 0.55, 'curve-style': 'bezier' } },
          { selector: '.faded', style: { opacity: 0.1 } },
        ],
        layout: { name: 'cose', animate: false, idealEdgeLength: 70, nodeRepulsion: 12000, componentSpacing: 60, padding: 24 },
      });

      cy = instance;
      cyInstanceRef.current = instance;

      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      instance.on('tap', 'node', (ev: any) => {
        const d = ev.target.data();
        instance.elements().addClass('faded');
        ev.target.closedNeighborhood().removeClass('faded');
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const x = (g.nodes || []).find((k: any) => k.id === d.id);
        if (!x) return;
        const c = cmap[x.circle];
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const neighbors: string[] = ev.target.connectedEdges('.link').map((e: any) =>
          e.source().id() === x.id ? e.target().id() : e.source().id(),
        );
        setSide({ kind: 'node', node: x, circle: c, neighbors });
      });

      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      instance.on('tap', (ev: any) => {
        if (ev.target === instance) {
          instance.elements().removeClass('faded');
          setSide({ kind: 'hint' });
        }
      });

      if (focusPerson) instance.getElementById(focusPerson).addClass('focus');
      if (focusCircle && cmap[focusCircle]) {
        instance.elements().addClass('faded');
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const ns = instance.nodes().filter((nd: any) => nd.data('circle') === focusCircle);
        ns.removeClass('faded');
        ns.edgesWith(ns).removeClass('faded');
        setSide({ kind: 'circle', circle: cmap[focusCircle] });
      }
    });

    return () => {
      cancelled = true;
      cy?.destroy();
      cyInstanceRef.current = null;
    };
  }, [loading, g, by, n, focusCircle, focusPerson]);

  if (loading || !g) return <div className="muted text-sm p-6">載入中…</div>;

  const link = (o: Record<string, string>) =>
    '#/graph?' + new URLSearchParams(Object.entries({ n, period, by, ...o }).filter(([, v]) => v)).toString();

  return (
    <>
      <div className="flex items-baseline justify-between flex-wrap gap-2 mb-3">
        <h1 className="text-lg font-semibold text-white">關係圖</h1>
        <span className="text-sm">
          {['30', '60', '100', 'all'].map(k => (
            <a key={k} href={link({ n: k })} className={`px-2 ${k === n ? 'text-sky-300' : 'muted'}`}>
              {k === 'all' ? `不限${n === 'all' ? `（${g.nodes.length} 人）` : ''}` : `前 ${k} 人`}
            </a>
          ))}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-3 text-sm">
        <span>
          {(g.periods || []).map((s: string) => (
            <a key={s} href={link({ period: s })} className={`px-2 ${s === g.period ? 'text-sky-300' : 'muted'}`}>{s}</a>
          ))}
        </span>
        <span className="muted">｜</span>
        <span>
          顏色：
          <a href={link({ by: 'circle' })} className={`px-1 ${by === 'circle' ? 'text-sky-300' : 'muted'}`}>社交圈</a>
          <a href={link({ by: 'rel' })} className={`px-1 ${by === 'rel' ? 'text-sky-300' : 'muted'}`}>關係</a>
        </span>
      </div>

      <div className="flex flex-wrap gap-2 mb-3">
        {by === 'circle' ? (
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          (g.circles || []).map((c: any) => (
            <button
              key={c.id}
              type="button"
              onClick={() => showCircle(c.id)}
              className="chip"
              style={{ background: `${c.color}22`, color: c.color }}
            >
              ● {c.label}（{c.shown}）
            </button>
          ))
        ) : (
          Object.entries(REL_COLOR).filter(([k]) => k).map(([k, c]) => (
            <span key={k} className="chip" style={{ background: `${c}22`, color: c }}>● {k}</span>
          ))
        )}
      </div>

      <div className="md:flex gap-4">
        <div ref={cyContainerRef} id="cy" className="panel flex-1" style={{ height: '70vh', minHeight: '420px' }} />
        <aside id="cy-side" className="panel p-4 md:w-64 mt-3 md:mt-0">
          {side.kind === 'hint' && (
            <div className="text-sm muted">
              圓越大＝私訊越多<br />
              顏色＝{by === 'circle' ? '社交圈（灰＝未分圈）' : '關係'}<br />
              線越粗＝越常一起出現<br /><br />
              {by === 'circle' ? '點人看連線，點圈子看整圈，點空白重設。' : '點人看連線，點空白重設。'}
            </div>
          )}
          {side.kind === 'circle' && (
            <>
              <div className="flex items-center gap-2">
                <span style={{ width: '12px', height: '12px', borderRadius: '9999px', background: side.circle.color, display: 'inline-block', flex: 'none' }} />
                <div className="font-semibold text-white">{side.circle.label}</div>
              </div>
              <div className="text-xs muted mt-1">{g.period}｜這個圈子共 {side.circle.size} 人，圖上 {side.circle.shown} 人</div>
              {(side.circle.groups || []).length > 0 && (
                <div className="text-xs muted mt-3">常一起出現的群組：{side.circle.groups.join('／')}</div>
              )}
              {side.circle.from ? (
                <div className="text-xs muted mt-2">
                  延續上一個時期的圈子（重疊 {Math.round(side.circle.from.jaccard * 100)}%）：{side.circle.from.kept.join('、')}
                </div>
              ) : (
                g.period !== '全期' && g.period !== '國小' && <div className="text-xs muted mt-2">這個時期新出現的圈子</div>
              )}
              <div className="text-xs muted mt-3">
                圖上的成員：
                {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                {(g.nodes || []).filter((x: any) => x.circle === side.circle.id).map((x: any, i: number) => (
                  <React.Fragment key={x.id}>
                    {i > 0 && '、'}
                    <a className="text-sky-300" href={personLink(x.id)}>{x.id}</a>
                  </React.Fragment>
                ))}
              </div>
            </>
          )}
          {side.kind === 'node' && (
            <>
              <div className="flex items-center gap-2">
                <Avatar name={side.node.id} relation={side.node.relation} size={32} />
                <div>
                  <div className="font-semibold text-white">{side.node.id}</div>
                  <div>
                    <RelChip relation={side.node.relation} />{' '}
                    {(side.node.periods || []).map((p: string) => <PerChip key={p} period={p} />)}
                  </div>
                </div>
              </div>
              <div className="text-sm muted mt-3">{g.period}私訊 {fmt(side.node.total)} 則</div>
              {side.circle ? (
                <div className="text-xs mt-2">
                  社交圈：
                  <button type="button" onClick={() => showCircle(side.circle.id)} style={{ color: side.circle.color }}>
                    ● {side.circle.label}
                  </button>
                </div>
              ) : (
                <div className="text-xs muted mt-2">沒有分到社交圈</div>
              )}
              <div className="text-xs muted mt-2">
                相連的人：
                {side.neighbors.length ? side.neighbors.map((o, i) => (
                  <React.Fragment key={o}>
                    {i > 0 && '、'}
                    <a className="text-sky-300" href={personLink(o)}>{o}</a>
                  </React.Fragment>
                )) : '無'}
              </div>
              <a href={personLink(side.node.id)} className="inline-block mt-4 px-3 py-1.5 rounded-lg bg-sky-500 text-slate-900 text-sm font-medium">
                打開人物頁
              </a>
            </>
          )}
        </aside>
      </div>
    </>
  );
}
