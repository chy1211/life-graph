import React, { useEffect, useState } from 'react';
import { api } from '../lib/api';
import { L3Q } from '../lib/constants';
import { useApp } from '../context/AppContext';
import { RefIds, RefText } from '../components/EventCard';

export function ManualPage() {
  const { setCitedBrief } = useApp();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [m, setM] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api('manual').then(data => {
      if (cancelled) return;
      setCitedBrief({}, data.brief || {});
      setM(data);
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [setCitedBrief]);

  if (loading) return <div className="muted text-sm p-6">載入中…</div>;
  const f = m?.final;
  if (!f) return <div className="panel p-6 muted">思維說明書還沒產生。</div>;

  return (
    <>
      <div className="flex items-baseline justify-between">
        <h1 className="text-xl font-semibold text-white">思維說明書</h1>
        <span className="text-xs muted">Level 3 草稿｜根據 L1–L2 整理</span>
      </div>

      <section className="panel p-5 mt-4">
        <h2 className="font-semibold text-white mb-3">一段話介紹</h2>
        <div className="text-sm leading-relaxed"><RefText text={f.portrait} /></div>
      </section>

      <section className="panel p-5 mt-4">
        <h2 className="font-semibold text-white mb-3">從小到大沒變的特質</h2>
        <div className="grid md:grid-cols-2 gap-3">
          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
          {(f.core_traits || []).map((t: any, i: number) => (
            <div key={i} className="panel2 p-4 text-sm leading-relaxed">
              <div className="font-medium text-white">{t.trait}</div>
              <div className="mt-1"><RefText text={t.how} /></div>
              <div className="mt-1"><RefIds ids={t.event_ids} /></div>
              {t.exceptions && (
                <div className="mt-2 text-xs muted">
                  <span className="text-amber-300">例外：</span>
                  <RefText text={t.exceptions} /> <RefIds ids={t.exception_ids} />
                </div>
              )}
            </div>
          ))}
        </div>
      </section>

      <section className="panel p-5 mt-4">
        <h2 className="font-semibold text-white mb-3">思考路徑</h2>
        <div className="grid md:grid-cols-2 gap-3">
          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
          {(f.thinking_paths || []).map((t: any, i: number) => (
            <div key={i} className="panel2 p-4 text-sm">
              <div className="font-medium text-white">{t.situation}</div>
              <ol className="mt-2 space-y-1">
                {(t.steps || []).map((x: string, j: number) => (
                  <li key={j} className="flex gap-2">
                    <span className="text-sky-300 font-mono">{j + 1}</span>
                    <span><RefText text={x} /></span>
                  </li>
                ))}
              </ol>
              <div className="mt-2"><RefIds ids={t.event_ids} /></div>
            </div>
          ))}
        </div>
      </section>

      <section className="panel p-5 mt-4">
        <h2 className="font-semibold text-white mb-3">各時期的變化</h2>
        {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
        {(f.changes || []).map((c: any, i: number) => (
          <div key={i} className="relative pl-5 pb-4 border-l" style={{ borderColor: '#334155' }}>
            <span className="absolute -left-1.5 top-1 w-3 h-3 rounded-full" style={{ background: '#a78bfa' }} />
            <div className="text-xs text-violet-300">{c.from} → {c.to}</div>
            <div className="text-sm mt-1 leading-relaxed"><RefText text={c.what} /></div>
            <div className="mt-1"><RefIds ids={c.event_ids} /></div>
          </div>
        ))}
      </section>

      <section className="panel p-5 mt-4">
        <h2 className="font-semibold text-white mb-3">各領域</h2>
        <div className="space-y-2">
          {L3Q.filter(([k]) => (f.domains || {})[k]).map(([k, t]) => (
            <details key={k} className="panel2 px-4 py-3">
              <summary className="font-medium text-white">{t}</summary>
              <div className="mt-2 text-sm leading-relaxed"><RefText text={f.domains[k]} /></div>
            </details>
          ))}
        </div>
      </section>

      <section className="panel p-5 mt-4">
        <h2 className="font-semibold text-white mb-3">不確定、需要本人確認</h2>
        <ul className="text-sm space-y-1 list-disc pl-5">
          {(f.uncertain || []).map((u: string, i: number) => (
            <li key={i}><RefText text={u} /></li>
          ))}
        </ul>
        {(m.user_notes || []).length > 0 && (
          <>
            <div className="mt-4 text-sm font-semibold text-white">本人的回答</div>
            <div className="mt-2 space-y-2">
              {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
              {m.user_notes.map((n: any, i: number) => (
                <div key={i} className="panel2 p-3 text-sm">
                  <div className="muted text-xs">{n.q}</div>
                  <div className="mt-1"><span className="text-emerald-300">本人：</span>{n.a}</div>
                </div>
              ))}
            </div>
          </>
        )}
      </section>

      <h2 className="font-semibold text-white mt-6">各時期</h2>
      {(m.order || []).filter((p: string) => m.periods?.[p]).map((p: string) => {
        const r = m.periods[p];
        return (
          <details key={p} className="panel p-4 mt-3">
            <summary className="font-semibold text-white">{p}</summary>
            <div className="mt-3 text-sm leading-relaxed"><RefText text={r.overview} /></div>
            <div className="mt-3 space-y-2">
              {L3Q.map(([k, t]) => {
                const a = (r.answers || {})[k] || {};
                return (
                  <details key={k} className="panel2 px-4 py-3">
                    <summary className="text-white">
                      {t}
                      {a.enough_data === false && <span className="text-xs muted">（資料不足）</span>}
                    </summary>
                    <div className="mt-2 text-sm leading-relaxed space-y-2">
                      <div><RefText text={a.summary || ''} /></div>
                      {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                      {(a.patterns || []).map((x: any, i: number) => (
                        <div key={i}><span className="text-sky-300">模式：</span><RefText text={x.text} /> <RefIds ids={x.event_ids} /></div>
                      ))}
                      {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                      {(a.counterexamples || []).map((x: any, i: number) => (
                        <div key={i}><span className="text-amber-300">反例：</span><RefText text={x.text} /> <RefIds ids={x.event_ids} /></div>
                      ))}
                    </div>
                  </details>
                );
              })}
            </div>
          </details>
        );
      })}

      <div className="text-xs muted mt-4">藍色日期是證據，點開可看事件。</div>
    </>
  );
}
