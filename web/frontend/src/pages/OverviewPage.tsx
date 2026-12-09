import React, { useEffect, useRef, useState } from 'react';
import { api, clearCache, PersonSummary, post } from '../lib/api';
import { REL_CHOICES } from '../lib/constants';
import { fmt, personLink, relColor } from '../lib/format';
import { useApp } from '../context/AppContext';
import { Avatar, StatIcon } from '../components/Avatar';
import { Heatmap } from '../components/Charts';

function CountUp({ value }: { value: number }) {
  const [display, setDisplay] = useState(0);
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setDisplay(value);
      return;
    }
    const t0 = performance.now();
    const dur = 1100;
    let raf = 0;
    const step = (t: number) => {
      const k = Math.min(1, (t - t0) / dur);
      const e = 1 - Math.pow(1 - k, 3);
      setDisplay(Math.round(value * e));
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value]);
  return <>{fmt(display)}</>;
}

const pendingList = (persons: PersonSummary[]) =>
  persons
    .filter(p => p.suggested && !p.relation && !p.relation_skipped && !p.unknown)
    .sort((a, b) => b.total - a.total);

export function OverviewPage() {
  const { periods } = useApp();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [overview, setOverview] = useState<any>(null);
  const [persons, setPersons] = useState<PersonSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reviewErr, setReviewErr] = useState('');
  const [reviewKey, setReviewKey] = useState(0);
  const reviewSelectRef = useRef<HTMLSelectElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([api('overview'), api<{ persons: PersonSummary[] }>('persons')])
      .then(([o, p]) => {
        if (cancelled) return;
        setOverview(o);
        setPersons(p.persons || []);
        setLoading(false);
      })
      .catch(e => {
        if (cancelled) return;
        setError(e.message || String(e));
        setLoading(false);
      });
    return () => { cancelled = true; };
  }, []);

  if (loading) return <div className="muted text-sm p-6">載入中…</div>;
  if (error) return <div className="panel p-6 text-rose-300">載入失敗：{error}</div>;
  if (!overview) return null;

  const years = Object.keys(overview.years || {});
  const maxY = Math.max(1, ...Object.values(overview.years || {}) as number[]);
  const span = years.length ? `${years[0]}–${years[years.length - 1]}` : '';
  const topYear = years.reduce((a, y) => (overview.years[y] > overview.years[a] ? y : a), years[0]);
  const rels = (overview.relations as [string, number][]).filter(([r]) => r !== '未標記');
  const relMax = Math.max(1, ...rels.map(x => x[1]));
  const unl = ((overview.relations as [string, number][]).find(([r]) => r === '未標記') || ['', 0])[1];
  const top = persons.filter(p => !p.unknown).slice(0, 24);
  const pending = pendingList(persons);
  const curPending = pending[0];

  const handleReview = async (how: 'accept' | 'pick' | 'skip', pickedRel?: string) => {
    if (!curPending) return;
    setReviewErr('');
    const rel = how === 'accept' ? curPending.suggested! : how === 'pick' ? (pickedRel || '') : '';
    const r = await post(
      'annotate',
      how === 'skip'
        ? { name: curPending.name, skip: true }
        : { name: curPending.name, relation: rel, periods: curPending.periods, confirmed: how === 'accept' },
    );
    if (r.status !== 200) {
      setReviewErr('儲存失敗：' + (r.error || r.status));
      return;
    }
    if (how === 'skip') {
      curPending.relation_skipped = true;
    } else {
      curPending.relation = rel;
      curPending.relation_confirmed = how === 'accept';
    }
    clearCache('persons');
    setPersons([...persons]);
    setReviewKey(k => k + 1);
    if (reviewSelectRef.current) reviewSelectRef.current.value = '';
  };

  const statCards: ['users' | 'chat' | 'spark' | 'clock', string, number | null, string][] = [
    ['users', '人物', overview.n_people, '有私訊往來'],
    ['chat', '訊息', overview.n_msgs, (overview.n_chars / 1e4).toFixed(0) + ' 萬字'],
    [
      'spark',
      '已整理事件',
      overview.n_events,
      overview.n_events_30d ? `最近 30 天 +${fmt(overview.n_events_30d)}` : `最新到 ${overview.last_event || '—'}`,
    ],
    ['clock', '時間跨度', null, span],
  ];

  const confColor: Record<string, string> = { '高': '#30d158', '中': '#ffd60a', '低': '#ff9f0a' };

  return (
    <>
      <section className="fade-up text-center pt-8 pb-10 md:pt-14 md:pb-14">
        <span className="glass badge">
          <span className="pulse" />
          {span}・{years.length} 年的數位足跡
        </span>
        <h1 className="shine mt-6 text-5xl md:text-7xl font-bold tracking-tight">人生圖譜</h1>
        <p className="muted mt-5 max-w-xl mx-auto leading-relaxed">
          從 Facebook、Instagram、Discord、LINE 的私訊裡，整理出{' '}
          <span className="text-white">{fmt(overview.n_people)}</span> 位朋友、
          <span className="text-white">{fmt(overview.n_events)}</span> 個事件，以及每段關係的來龍去脈。
        </p>
        <div className="flex justify-center gap-2 mt-7 text-sm">
          <a href="#/people" className="px-5 py-2.5 bg-sky-500 text-slate-900 font-semibold">看人物</a>
          <a href="#/timeline" className="glass px-5 py-2.5 text-white font-medium">時間軸 →</a>
        </div>
      </section>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {statCards.map(([ic, k, v, sub], i) => (
          <div key={k} className="panel p-4 fade-up" style={{ animationDelay: `${60 * i}ms` }}>
            <div className="flex items-center justify-between">
              <span className="text-xs muted">{k}</span>
              <span className="statico"><StatIcon kind={ic} size={16} /></span>
            </div>
            <div className="text-2xl md:text-3xl font-semibold text-white mt-2 tabular-nums">
              {v === null ? `${years.length} 年` : <CountUp value={v} />}
            </div>
            <div className="text-xs muted mt-1">{sub}</div>
          </div>
        ))}
      </div>

      {pending.length > 0 && curPending && (
        <section className="panel p-5 mt-3">
          <div className="flex items-baseline justify-between mb-4">
            <h2 className="font-semibold text-white">待確認的關係</h2>
            <a href="#/people?rel=__pending" className="text-xs muted hover:text-white">看全部 →</a>
          </div>
          <div id="review" key={reviewKey} className="fade-up">
            <div className="flex items-center gap-3">
              <Avatar name={curPending.name} relation={curPending.suggested} size={44} />
              <div className="min-w-0 flex-1">
                <a href={personLink(curPending.name)} className="font-semibold text-white hover:underline">
                  {curPending.name}
                </a>
                <div className="text-xs muted truncate">
                  {fmt(curPending.total)} 則・{curPending.first} ～ {curPending.last}
                  {curPending.periods.length ? '・' + curPending.periods.join('、') : ''}
                </div>
              </div>
              <span className="text-xs muted shrink-0 tabular-nums">還有 {pending.length} 位</span>
            </div>
            <div className="mt-4 text-sm">
              AI 建議：
              <span
                className="chip"
                style={{
                  background: `${relColor(curPending.suggested)}22`,
                  color: relColor(curPending.suggested),
                  fontSize: '13px',
                  padding: '2px 10px',
                }}
              >
                {curPending.suggested}
              </span>
              <span className="text-xs ml-1" style={{ color: confColor[curPending.suggested_conf || ''] || '#a1a1aa' }}>
                信心{curPending.suggested_conf || '—'}
              </span>
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-2">
              {REL_CHOICES.includes(curPending.suggested || '') ? (
                <button
                  type="button"
                  onClick={() => handleReview('accept')}
                  className="px-4 py-1.5 bg-sky-500 text-slate-900 text-sm font-semibold"
                >
                  採用「{curPending.suggested}」
                </button>
              ) : (
                <span className="text-xs muted">這個建議不在關係清單裡，請選一個或略過</span>
              )}
              <select
                ref={reviewSelectRef}
                defaultValue=""
                onChange={e => { if (e.target.value) handleReview('pick', e.target.value); }}
                className="bg-slate-900 border border-slate-700 px-2 py-1.5 text-sm"
              >
                <option value="">改成…</option>
                {REL_CHOICES.map(r => <option key={r} value={r}>{r}</option>)}
              </select>
              <button
                type="button"
                onClick={() => handleReview('skip')}
                className="glass px-4 py-1.5 text-sm text-white"
              >
                略過
              </button>
              {reviewErr && <span className="text-xs text-rose-300">{reviewErr}</span>}
            </div>
          </div>
        </section>
      )}

      <div className="marquee mt-5 py-1">
        <div>
          {[0, 1].map(dup =>
            top.map(p => (
              <a
                key={`${dup}-${p.name}`}
                href={personLink(p.name)}
                className="flex items-center gap-2 pl-1 pr-3 py-1 rounded-full panel2 text-sm shrink-0 hover:text-white"
              >
                <Avatar name={p.name} relation={p.relation} size={26} />
                <span>{p.name}</span>
                <span className="text-[10px] muted">{fmt(p.total)}</span>
              </a>
            )),
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 mt-5">
        <section className="panel p-5 md:col-span-2 flex flex-col min-w-0">
          <div className="flex items-baseline justify-between">
            <h2 className="font-semibold text-white">每年的訊息量</h2>
            <span className="text-xs muted">私訊，全部平台｜最多是 {topYear} 年</span>
          </div>
          <div className="flex items-end gap-1.5 flex-1 min-h-[11rem] mt-5">
            {years.map(y => {
              const v = overview.years[y];
              const pct = Math.max(2, (v / maxY) * 100);
              return (
                <div key={y} className="relative flex-1 min-w-0 flex flex-col items-center justify-end h-full group" title={`${y}：${fmt(v)} 則`}>
                  <div
                    className="absolute left-1/2 -translate-x-1/2 whitespace-nowrap text-[10px] text-sky-200 opacity-0 group-hover:opacity-100 transition-opacity pointer-events-none"
                    style={{ bottom: `calc(${pct}% + 18px)` }}
                  >
                    {fmt(v)}
                  </div>
                  <div className="bar w-full" style={{ height: `${pct}%` }} />
                  <div className="text-[10px] muted mt-1.5 font-mono">{y.slice(2)}</div>
                </div>
              );
            })}
          </div>
        </section>

        <section className="panel p-5 min-w-0">
          <div className="flex items-baseline justify-between">
            <h2 className="font-semibold text-white">關係分布</h2>
            <a href="#/people" className="text-xs muted hover:text-white">全部 →</a>
          </div>
          <div className="space-y-2.5 mt-4">
            {rels.slice(0, 9).map(([r, n]) => (
              <a key={r} href={`#/people?rel=${encodeURIComponent(r)}`} className="block group">
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-white/80 group-hover:text-white">{r}</span>
                  <span className="muted tabular-nums">{n}</span>
                </div>
                <div className="h-1.5 rounded-full" style={{ background: 'rgba(255,255,255,.08)' }}>
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${(n / relMax) * 100}%`,
                      background: relColor(r),
                      boxShadow: `0 0 10px ${relColor(r)}88`,
                    }}
                  />
                </div>
              </a>
            ))}
          </div>
          {unl > 0 && (
            <a href={`#/people?rel=${encodeURIComponent('未標記')}`} className="block text-xs muted mt-4 hover:text-white">
              另有 {unl} 人未標記關係
            </a>
          )}
        </section>
      </div>

      {overview.months && (
        <section className="panel p-5 mt-3">
          <div className="flex items-baseline justify-between mb-4">
            <h2 className="font-semibold text-white">每個月的私訊</h2>
            <span className="text-xs muted">越亮越多，滑過看數字</span>
          </div>
          <Heatmap months={overview.months} />
        </section>
      )}

      <section className="mt-10">
        <div className="flex items-baseline justify-between mb-4">
          <h2 className="font-semibold text-white text-lg">人生時期</h2>
          <span className="text-xs muted">數字只算該時期的私訊</span>
        </div>
        <div className="hidden md:block relative h-6 mb-2">
          <div
            className="absolute left-[10%] right-[10%] top-1/2 h-px"
            style={{ background: 'linear-gradient(90deg,transparent,rgba(155,231,255,.7),rgba(224,179,255,.7),transparent)' }}
          />
          <div className="grid grid-cols-5 h-full">
            {periods.map(p => (
              <div key={p} className="flex items-center justify-center"><span className="tl-dot" /></div>
            ))}
          </div>
        </div>
        <div className="grid md:grid-cols-5 gap-3">
          {periods.map((p, i) => {
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            const items: any[] = overview.periods?.[p] || [];
            return (
              <div key={p} className="panel p-4 fade-up" style={{ animationDelay: `${80 * i}ms` }}>
                <div className="flex items-baseline justify-between">
                  <span className="text-sm font-semibold text-white">{p}</span>
                  <span className="text-[10px] font-mono muted">0{i + 1}</span>
                </div>
                <div className="text-[11px] muted mb-3">{items.length ? '依訊息量排序' : '尚未標記'}</div>
                <div className="space-y-1">
                  {items.map(x => (
                    <a key={x.name} href={personLink(x.name)} className="row flex items-center gap-2 text-sm rounded-lg px-1.5 py-1 -mx-1.5">
                      <Avatar name={x.name} relation={x.relation} size={24} />
                      <span className="truncate">{x.name}</span>
                      <span className="ml-auto text-[10px] muted tabular-nums">{fmt(x.total)}</span>
                    </a>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </>
  );
}
