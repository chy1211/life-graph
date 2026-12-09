import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api } from '../lib/api';
import { fmt } from '../lib/format';
import { lensify } from '../lib/lens';
import { DayBars } from '../components/Charts';

export function HealthPage({ params }: { params: URLSearchParams }) {
  const yearParam = params.get('year') || '';
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [d, setD] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [medical, setMedical] = useState<any>(null);
  const [medLoading, setMedLoading] = useState(false);
  const yearBarRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api('health?year=' + yearParam).then(data => {
      if (cancelled) return;
      setD(data);
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [yearParam]);

  useLayoutEffect(() => {
    if (!loading && d && !d.error && yearBarRef.current) {
      lensify(yearBarRef.current, 'yr:health', '.yearbtn', false);
    }
  }, [loading, d]);

  const loadMedical = async () => {
    if (medical || medLoading) return;
    setMedLoading(true);
    const m = await api('health_medical');
    setMedical(m);
    setMedLoading(false);
  };

  if (loading || !d) return <div className="muted text-sm p-6">載入中…</div>;
  if (d.error) return <div className="panel p-6 muted">還沒有健康資料。</div>;

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const days: any[] = d.days || [];
  const avg = (k: string) => {
    const v = days.filter(x => x[k] != null).map(x => Number(x[k]));
    return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
  };

  const stats: [string, string | number | null, string][] = [
    ['平均步數', avg('steps') == null ? null : fmt(Math.round(avg('steps')!)), '步／天'],
    ['平均睡眠', avg('sleep_h') == null ? null : avg('sleep_h')!.toFixed(1), '小時'],
    ['靜息心率', avg('resting_hr') == null ? null : Math.round(avg('resting_hr')!), 'bpm'],
    ['HRV', avg('hrv_ms') == null ? null : Math.round(avg('hrv_ms')!), 'ms'],
    ['血氧', avg('spo2') == null ? null : avg('spo2')!.toFixed(1), '%'],
    ['運動', avg('exercise_min') == null ? null : Math.round(avg('exercise_min')!), '分／天'],
  ];

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const ecgSummary: [string, number][] = medical && !medical.error
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    ? Object.entries((medical.ecg || []).reduce((a: Record<string, number>, e: any) => {
        a[e.result] = (a[e.result] || 0) + 1;
        return a;
      }, {}))
    : [];

  return (
    <>
      <div className="flex items-baseline justify-between flex-wrap gap-2 mb-3">
        <h1 className="text-lg font-semibold text-white">健康</h1>
        <span className="text-xs muted">Google Fit・Apple 健康</span>
      </div>

      <div ref={yearBarRef} className="panel p-2 overflow-x-auto scroll-thin whitespace-nowrap">
        {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
        {(d.years || []).map((y: any) => (
          <a
            key={y.year}
            href={`#/health?year=${y.year}`}
            className={`yearbtn inline-block px-3 py-1 rounded-lg text-sm ${y.year === d.year ? 'active' : 'muted hover:text-white'}`}
          >
            {y.year}<span className="text-[10px] ml-1 opacity-70">{fmt(y.steps)}步</span>
          </a>
        ))}
      </div>

      <div className="grid grid-cols-2 md:grid-cols-6 gap-2 mt-3">
        {stats.map(([t, v, u]) =>
          v == null ? null : (
            <div key={t} className="panel2 p-3">
              <div className="text-xs muted">{t}</div>
              <div className="text-lg text-white">
                {v}<span className="text-xs muted ml-1">{u}</span>
              </div>
            </div>
          ),
        )}
      </div>

      <div className="panel p-4 mt-3">
        <div className="text-sm text-white mb-1">
          每天步數 <span className="text-xs muted">（{d.year}，{days.length} 天有資料；滑過看數字）</span>
        </div>
        <DayBars days={days} field="steps" color="#38bdf8" max={25000} unit="步" />
        {days.some(x => x.sleep_h) && (
          <>
            <div className="text-sm text-white mt-4 mb-1">
              每晚睡眠 <span className="text-xs muted">（Apple Watch；算在起床那天）</span>
            </div>
            <DayBars days={days} field="sleep_h" color="#a78bfa" max={12} unit="小時" />
          </>
        )}
        {days.some(x => x.resting_hr) && (
          <>
            <div className="text-sm text-white mt-4 mb-1">靜息心率</div>
            <DayBars days={days} field="resting_hr" color="#fb7185" max={100} unit="bpm" />
          </>
        )}
      </div>

      {(d.workouts || []).length > 0 && (
        <div className="panel p-4 mt-3">
          <div className="text-sm text-white mb-2">{d.year} 體能訓練（{d.workouts.length}）</div>
          <div className="text-xs space-y-0.5">
            {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
            {d.workouts.map((w: any, i: number) => (
              <div key={i}>
                {w.start.slice(0, 16).replace('T', ' ')}　{w.type}　{Math.round(w.minutes)} 分
                {w.kcal ? `・${w.kcal} 大卡` : ''}{w.km ? `・${w.km} 公里` : ''}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="panel p-4 mt-3">
        <div className="text-sm text-white mb-2">每年平均</div>
        <div className="text-xs grid grid-cols-6 gap-1">
          <div className="muted">年</div>
          <div className="muted">天數</div>
          <div className="muted">步數</div>
          <div className="muted">睡眠</div>
          <div className="muted">靜息心率</div>
          <div className="muted">來源</div>
          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
          {(d.years || []).map((y: any) => (
            <React.Fragment key={y.year}>
              <div>{y.year}</div>
              <div>{y.days}</div>
              <div>{fmt(y.steps)}</div>
              <div>{y.sleep_h ?? '—'}</div>
              <div>{y.resting_hr ?? '—'}</div>
              <div className="muted">{y.source}</div>
            </React.Fragment>
          ))}
        </div>
      </div>

      <details
        className="panel p-4 mt-3"
        onToggle={e => {
          if ((e.currentTarget as HTMLDetailsElement).open) loadMedical();
        }}
      >
        <summary className="text-sm text-white cursor-pointer">
          醫療紀錄（心電圖、心情、心理評估）
        </summary>
        <div className="mt-3 text-sm muted">
          {!medical ? (
            '載入中…'
          ) : medical.error ? (
            <div className="muted">沒有資料</div>
          ) : (
            <>
              <div className="text-xs muted mb-2">手錶心電圖是篩檢，不是診斷。</div>
              <div className="grid md:grid-cols-2 gap-4 text-xs">
                <div>
                  <div className="text-sm text-white mb-1">心電圖（{(medical.ecg || []).length}）</div>
                  {ecgSummary.map(([k, n]) => <div key={k}>{k}：{n} 次</div>)}
                  <div className="mt-1 max-h-40 overflow-y-auto scroll-thin muted">
                    {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                    {(medical.ecg || []).map((e: any, i: number) => (
                      <div key={i}>
                        {e.time.slice(0, 16).replace('T', ' ')}　{e.result}{e.avg_hr ? `・心率 ${e.avg_hr}` : ''}
                      </div>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="text-sm text-white mb-1">心情紀錄（{(medical.mood || []).length}）</div>
                  {(medical.mood || []).length ? (
                    // eslint-disable-next-line @typescript-eslint/no-explicit-any
                    medical.mood.map((x: any, i: number) => (
                      <div key={i}>{x.time.slice(0, 10)} {x.kind}・愉悅度 {x.valence}</div>
                    ))
                  ) : (
                    <div className="muted">沒有</div>
                  )}
                  <div className="text-sm text-white mt-3 mb-1">心理評估（{(medical.assessments || []).length}）</div>
                  {(medical.assessments || []).length ? (
                    // eslint-disable-next-line @typescript-eslint/no-explicit-any
                    medical.assessments.map((x: any, i: number) => (
                      <div key={i}>{x.time.slice(0, 10)}　分數 {x.score}{x.risk != null ? `・風險等級 ${x.risk}` : ''}</div>
                    ))
                  ) : (
                    <div className="muted">沒有</div>
                  )}
                  <div className="text-sm text-white mt-3 mb-1">健康紀錄</div>
                  {(medical.records || []).length ? (
                    // eslint-disable-next-line @typescript-eslint/no-explicit-any
                    medical.records.map((x: any, i: number) => (
                      <div key={i}>{x.time.slice(0, 10)}　{x.kind}</div>
                    ))
                  ) : (
                    <div className="muted">沒有</div>
                  )}
                </div>
              </div>
            </>
          )}
        </div>
      </details>
    </>
  );
}
