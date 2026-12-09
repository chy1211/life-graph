import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api } from '../lib/api';
import { fmt } from '../lib/format';
import { lensify } from '../lib/lens';

const TABS: readonly [string, string][] = [
  ['months', '每月在關心什麼'],
  ['search', '搜尋原始紀錄'],
  ['trips', '旅行與航班'],
  ['interests', '追蹤與訂閱'],
];

const PRODUCT_OPTS: readonly [string, string][] = [
  ['', '全部'],
  ['Search', 'Google 搜尋'],
  ['YouTube', 'YouTube'],
  ['Maps', '地圖'],
  ['Image Search', '圖片搜尋'],
  ['Google News', '新聞'],
  ['Assistant', 'Google 助理'],
  ['Google Play Store', 'Play 商店'],
  ['Google Lens', 'Lens'],
  ['Google Translate', '翻譯'],
  ['Chrome', 'Chrome'],
];

export function GooglePage({ params }: { params: URLSearchParams }) {
  const tab = params.get('tab') || 'months';
  const year = params.get('year') || '';
  const q = params.get('q') || '';
  const from = params.get('from') || '';
  const to = params.get('to') || '';
  const product = params.get('product') || '';
  const offset = +(params.get('offset') || 0);

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  const [fq, setFq] = useState(q);
  const [ffrom, setFfrom] = useState(from);
  const [fto, setFto] = useState(to);
  const [fprod, setFprod] = useState(product);

  const yearBarRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setFq(q);
    setFfrom(from);
    setFto(to);
    setFprod(product);
  }, [q, from, to, product]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const req = tab === 'search'
      ? api('gsearch?' + new URLSearchParams({ q, from, to, product, offset: String(offset), limit: '100' }))
      : tab === 'trips'
        ? api('gtrips')
        : tab === 'interests'
          ? api('gmonths')
          : api('gmonths?year=' + year);

    req.then(d => {
      if (cancelled) return;
      setData(d);
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [tab, year, q, from, to, product, offset]);

  useLayoutEffect(() => {
    if (!loading && tab === 'months' && yearBarRef.current) {
      lensify(yearBarRef.current, 'yr:google', '.yearbtn', false);
    }
  }, [loading, tab, year, data]);

  const link = (o: Record<string, string>) =>
    '#/google?' + new URLSearchParams(Object.entries({ tab, year, ...o }).filter(([, v]) => v)).toString();

  const slink = (o: Record<string, string | number>) =>
    '#/google?' +
    new URLSearchParams(
      Object.entries<string | number>({ tab: 'search', q, from, to, product, ...o })
        .filter(([, v]) => v !== '' && v !== 0)
        .map(([k, v]) => [k, String(v)]),
    ).toString();

  return (
    <>
      <div className="flex items-baseline justify-between flex-wrap gap-2 mb-3">
        <h1 className="text-lg font-semibold text-white">Google 紀錄</h1>
        <span className="text-xs muted">Google Takeout 匯出紀錄・只有你看得到</span>
      </div>
      <div className="flex flex-wrap gap-1 mb-3">
        {TABS.map(([k, t]) => (
          <a key={k} href={link({ tab: k, q: '', offset: '' })} className={`navlink ${k === tab ? 'active' : ''}`}>
            {t}
          </a>
        ))}
      </div>

      {loading || !data ? (
        <div className="muted text-sm p-6">載入中…</div>
      ) : tab === 'search' ? (
        <>
          <form
            className="flex flex-wrap gap-2 text-sm"
            onSubmit={ev => {
              ev.preventDefault();
              window.location.hash = slink({
                q: fq.trim(),
                from: ffrom.trim(),
                to: fto.trim(),
                product: fprod,
                offset: 0,
              });
            }}
          >
            <input value={fq} onChange={e => setFq(e.target.value)} placeholder="關鍵字（空白分隔，全部符合）" className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 w-64" />
            <input value={ffrom} onChange={e => setFfrom(e.target.value)} placeholder="從 2020-01" className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 w-28" />
            <input value={fto} onChange={e => setFto(e.target.value)} placeholder="到 2020-12" className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 w-28" />
            <select value={fprod} onChange={e => setFprod(e.target.value)} className="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5">
              {PRODUCT_OPTS.map(([v, s]) => <option key={v} value={v}>{s}</option>)}
            </select>
            <button type="submit" className="px-3 py-1.5 rounded-lg bg-sky-500 text-slate-900 font-medium">搜尋</button>
          </form>
          <div className="text-xs muted mt-2">
            共 {fmt(data.total)} 筆{data.total > 100 ? `，顯示 ${fmt(offset + 1)}–${fmt(Math.min(data.total, offset + 100))}` : ''}　
            {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
            {(data.facets || []).map((f: any, i: number) => (
              <React.Fragment key={f.product}>
                {i > 0 && '・'}
                <a href={slink({ product: f.product, offset: 0 })} className="text-sky-300">
                  {f.zh} {fmt(f.n)}
                </a>
              </React.Fragment>
            ))}
          </div>
          <div className="panel p-3 mt-2">
            {(data.rows || []).length ? (
              // eslint-disable-next-line @typescript-eslint/no-explicit-any
              data.rows.map((x: any, i: number) => (
                <div key={i} className="py-1.5 border-b text-sm" style={{ borderColor: 'var(--line)' }}>
                  <span className="font-mono text-xs muted">{x.time}</span>{' '}
                  <span className="chip chip-glass">{x.product_zh}・{x.kind_zh}</span>{' '}
                  {x.url ? (
                    <a href={x.url} target="_blank" rel="noopener noreferrer" className="text-sky-200">{x.text}</a>
                  ) : (
                    x.text
                  )}
                  {x.channel && <span className="muted text-xs"> — {x.channel}</span>}
                </div>
              ))
            ) : (
              <div className="muted text-sm">沒有符合的紀錄</div>
            )}
          </div>
          <div className="flex justify-between mt-2 text-sm">
            {offset > 0 ? <a href={slink({ offset: Math.max(0, offset - 100) })} className="navlink">← 較新</a> : <span />}
            {offset + 100 < data.total && <a href={slink({ offset: offset + 100 })} className="navlink">較舊 →</a>}
          </div>
        </>
      ) : tab === 'trips' ? (
        <>
          <div className="space-y-2">
            {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
            {[...(data.trips || [])].reverse().map((t: any, i: number) => (
              <div
                key={i}
                className="panel p-3 text-sm"
                style={{ borderLeft: `3px solid ${t.place.startsWith('日本') || t.place.startsWith('香港') ? '#fbbf24' : '#34d399'}` }}
              >
                <div className="text-white">
                  {t.start}{t.end !== t.start ? ' ～ ' + t.end : ''}　{t.place}{' '}
                  <a href={`#/map?year=${t.start.slice(0, 4)}&trip=${t.start}`} className="text-xs text-sky-300">地圖 →</a>
                </div>
                {(t.flights || []).map((f: string, j: number) => <div key={j} className="text-xs muted">✈ {f}</div>)}
                <div className="text-xs muted mt-1">{t.status}｜{t.evidence}</div>
              </div>
            ))}
          </div>
          {(data.flights || []).length > 0 && (
            <div className="text-xs muted mt-3">
              航班紀錄（{(data.flights || []).length} 個航段）
            </div>
          )}
        </>
      ) : tab === 'interests' ? (
        <div className="space-y-3">
          {([
            ['discover_follow', 'Google 探索：追蹤的主題'],
            ['youtube_subscription', 'YouTube 訂閱的頻道'],
            ['news_source', 'Google 新聞：追蹤的來源'],
            ['discover_not_interested', 'Google 探索：標了「不感興趣」'],
          ] as const).map(([k, title]) => {
            const list: string[] = data.interests?.[k] || [];
            if (!list.length) return null;
            return (
              <div key={k} className="panel p-4">
                <div className="text-sm font-semibold text-white mb-2">{title}（{list.length}）</div>
                <div className="flex flex-wrap gap-1">
                  {list.map((n, i) => <span key={i} className="chip chip-glass">{n}</span>)}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <>
          <div ref={yearBarRef} className="panel p-2 overflow-x-auto scroll-thin whitespace-nowrap">
            <a href={link({ year: '' })} className={`yearbtn inline-block px-3 py-1 rounded-lg text-sm ${!year ? 'active' : 'muted hover:text-white'}`}>全部</a>
            {Object.keys(data.years || {}).sort().map(y => (
              <a key={y} href={link({ year: y })} className={`yearbtn inline-block px-3 py-1 rounded-lg text-sm ${y === year ? 'active' : 'muted hover:text-white'}`}>{y}</a>
            ))}
          </div>
          <div className="grid md:grid-cols-2 gap-2 mt-3">
            {(data.months || []).length ? (
              // eslint-disable-next-line @typescript-eslint/no-explicit-any
              data.months.map((m: any) => (
                <div key={m.month} className="panel p-3">
                  <div className="text-sm text-white font-semibold">
                    {m.month.replace('-', ' 年 ')} 月{' '}
                    <a href={`#/google?tab=search&from=${m.month}&to=${m.month}`} className="text-xs text-sky-300 font-normal">原始紀錄 →</a>
                  </div>
                  <ul className="mt-1 space-y-0.5 text-sm">
                    {(m.summary || []).map((s: string, i: number) => <li key={i}>・{s}</li>)}
                  </ul>
                  <div className="flex flex-wrap gap-1 mt-2">
                    {(m.topics || []).map((t: string, i: number) => (
                      <a
                        key={i}
                        href={`#/google?tab=search&q=${encodeURIComponent(t)}`}
                        className="chip"
                        style={{ background: '#0c4a6e55', color: '#7dd3fc' }}
                      >
                        {t}
                      </a>
                    ))}
                  </div>
                </div>
              ))
            ) : (
              <div className="muted text-sm">還沒有月摘要</div>
            )}
          </div>
        </>
      )}
    </>
  );
}
