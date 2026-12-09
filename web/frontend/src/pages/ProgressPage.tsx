import React, { useEffect, useState } from 'react';
import { ago, fmt, personLink } from '../lib/format';
import { StateChip } from '../components/Avatar';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function RunCard({ r }: { r: any }) {
  const p = r.progress || {};
  const total = p.total || 0;
  const done = p.done || 0;
  const pct = total ? Math.round((done / total) * 100) : 0;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const routes = Object.entries(p.routes || {}).filter(([, v]: [string, any]) => v.ok || v.fail || v.timeout);

  return (
    <div className="panel p-4">
      <div className="flex items-center gap-2 flex-wrap">
        <span className="font-semibold text-white">{r.title}</span>
        <StateChip state={r.alive ? 'running' : p.failed ? 'error' : 'done'} />
        <span className="text-xs muted font-mono">{r.id}</span>
        <span className="ml-auto text-xs muted">更新 {ago(r.age_s)}</span>
      </div>
      <div className="mt-3 h-2 rounded-full overflow-hidden" style={{ background: 'rgba(255,255,255,.08)' }}>
        <div
          className="h-full rounded-full"
          style={{
            width: `${pct}%`,
            background: 'linear-gradient(90deg,#64d2ff,#0a84ff)',
            boxShadow: '0 0 12px rgba(100,210,255,.6)',
          }}
        />
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-1 mt-2 text-xs muted tabular-nums">
        <span><b className="text-white">{fmt(done)}</b> / {fmt(total)}（{pct}%）</span>
        {p.failed ? <span className="text-rose-300">失敗 {fmt(p.failed)}</span> : null}
        {r.alive ? (
          <>
            <span>進行中 {p.inflight || 0}、排隊 {p.queued || 0}</span>
            <span>每小時 {fmt(Math.round(p.rate_per_hour || 0))}</span>
            <span>
              預估還要{' '}
              {p.eta_hours != null
                ? p.eta_hours < 1
                  ? `${Math.round(p.eta_hours * 60)} 分鐘`
                  : `${p.eta_hours.toFixed(1)} 小時`
                : '—'}
            </span>
          </>
        ) : (
          <span>跑了 {p.running_minutes != null ? `${p.running_minutes} 分鐘` : '—'}</span>
        )}
        {routes.length > 0 && (
          <span>
            {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
            {routes.map(([k, v]: [string, any]) => `${k} ${v.ok}✓${v.fail ? ' ' + v.fail + '✗' : ''}`).join('・')}
          </span>
        )}
      </div>
      {(r.recent || []).length > 0 && (
        <details className="mt-3">
          <summary className="text-xs muted hover:text-white">最近的紀錄</summary>
          <pre className="mt-2 text-[11px] muted whitespace-pre-wrap break-all">{r.recent.join('\n')}</pre>
        </details>
      )}
    </div>
  );
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function JobCard({ j }: { j: any }) {
  return (
    <div className="panel p-4">
      <div className="flex items-center gap-2 flex-wrap">
        <span className="font-semibold text-white">{j.title}</span>
        <StateChip state={j.state} />
        <span className="ml-auto text-xs muted">{j.started}</span>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
        {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
        {(j.stages || []).map((s: any, i: number) => (
          <React.Fragment key={i}>
            {i > 0 && <span className="muted">→</span>}
            <span className={`flex items-center gap-1.5 ${s.state === 'running' ? 'text-amber-300' : s.state === 'error' ? 'text-rose-300' : 'text-white/80'}`}>
              {s.state === 'running' ? <span className="pulse" style={{ background: '#ffd60a' }} /> : s.state === 'error' ? '✕' : '✓'}
              {s.name}
            </span>
          </React.Fragment>
        ))}
      </div>
      {j.models && <div className="mt-2 text-xs muted">模型：{j.models.join(' → ')}</div>}
      {j.note && <div className="mt-2 text-xs muted">{j.note}</div>}
      {j.error && <div className="mt-2 text-xs text-rose-300">{j.error}</div>}
    </div>
  );
}

export function ProgressPage() {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const res = await fetch('/api/v2/jobs', { cache: 'no-store' });
        if (res.status === 401) {
          location.href = '/login';
          return;
        }
        const d = await res.json();
        if (active) setData(d);
      } catch { /* empty */ }
    };
    load();
    const timer = setInterval(load, 4000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  const live = (data?.runs || []).filter((r: { alive: boolean }) => r.alive);
  const past = (data?.runs || []).filter((r: { alive: boolean }) => !r.alive);

  return (
    <>
      <div className="flex items-baseline justify-between mb-4">
        <h1 className="text-lg font-semibold text-white">萃取進度</h1>
        <span className="text-xs muted">每 4 秒更新</span>
      </div>
      {!data ? (
        <div className="muted text-sm">載入中…</div>
      ) : (
        <div>
          <section>
            <h2 className="font-semibold text-white mb-3">正在跑的萃取</h2>
            <div className="space-y-3">
              {live.length ? (
                // eslint-disable-next-line @typescript-eslint/no-explicit-any
                live.map((r: any) => <RunCard key={r.id} r={r} />)
              ) : (
                <div className="panel p-4 text-sm muted">目前沒有在跑的萃取。</div>
              )}
            </div>
          </section>

          <section className="mt-8">
            <h2 className="font-semibold text-white mb-3">網站上的變更</h2>
            <div className="space-y-3">
              {(data.site_jobs || []).length ? (
                // eslint-disable-next-line @typescript-eslint/no-explicit-any
                data.site_jobs.map((j: any) => <JobCard key={j.id} j={j} />)
              ) : (
                <div className="panel p-4 text-sm muted">還沒有。合併、拆分、改名後的處理進度會出現在這裡。</div>
              )}
            </div>
          </section>

          {(data.l2_stale || []).length > 0 && (
            <section className="mt-8">
              <h2 className="font-semibold text-white mb-1">關係整理待重跑（{data.l2_stale.length}）</h2>
              <div className="text-xs muted mb-3">身分變更處理完會自動重跑，模型在「模型設定」選。</div>
              <div className="panel p-4 flex flex-wrap gap-2">
                {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                {data.l2_stale.map((x: any) => (
                  <a key={x.name} href={personLink(x.name)} className="chip chip-glass" style={{ fontSize: '12px', padding: '3px 10px' }}>
                    {x.name}<span className="muted">{x.why || ''}</span>
                  </a>
                ))}
              </div>
            </section>
          )}

          {past.length > 0 && (
            <section className="mt-8">
              <h2 className="font-semibold text-white mb-3">跑完的萃取</h2>
              <div className="space-y-3">
                {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                {past.map((r: any) => <RunCard key={r.id} r={r} />)}
              </div>
            </section>
          )}
        </div>
      )}
    </>
  );
}
