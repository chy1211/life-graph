import React from 'react';
import { fmt } from '../lib/format';

export function Spark({
  yearly,
  years,
  w = 120,
  h = 24,
}: {
  yearly: Record<string, number>;
  years: string[];
  w?: number;
  h?: number;
}) {
  const vals = years.map(y => yearly[y] || 0);
  const max = Math.max(1, ...vals);
  const bw = w / Math.max(1, years.length);
  return (
    <svg width={w} height={h} className="shrink-0">
      {vals.map((v, i) =>
        v ? (
          <rect
            key={years[i]}
            x={i * bw + 0.5}
            y={h - Math.max(1.5, (v / max) * h)}
            width={Math.max(1, bw - 1)}
            height={Math.max(1.5, (v / max) * h)}
            rx="1"
            fill="#38bdf8"
            opacity={0.35 + (0.65 * v) / max}
          >
            <title>{`${years[i]}：${fmt(v)} 則`}</title>
          </rect>
        ) : null,
      )}
    </svg>
  );
}

export function BarChart({ yearly }: { yearly: Record<string, number> }) {
  const ys = Object.keys(yearly || {}).sort();
  if (!ys.length) return <div className="muted text-sm">沒有私訊紀錄</div>;
  const all: string[] = [];
  for (let y = +ys[0]; y <= +ys[ys.length - 1]; y++) all.push(String(y));
  const max = Math.max(1, ...all.map(y => yearly[y] || 0));

  return (
    <div className="flex items-end gap-1 h-32">
      {all.map(y => {
        const v = yearly[y] || 0;
        return (
          <div key={y} className="flex-1 flex flex-col items-center justify-end h-full group" title={`${y}：${fmt(v)} 則`}>
            <div className="text-[10px] muted opacity-0 group-hover:opacity-100">{v ? fmt(v) : ''}</div>
            <div
              className="w-full rounded-t"
              style={{
                height: `${v ? Math.max(3, (v / max) * 100) : 0}%`,
                background: 'linear-gradient(#38bdf8,#6366f1)',
              }}
            />
            <div className="text-[10px] muted mt-1">{y.slice(2)}</div>
          </div>
        );
      })}
    </div>
  );
}

export function Heatmap({ months }: { months?: Record<string, number> }) {
  const keys = Object.keys(months || {}).sort();
  if (!keys.length || !months) return null;
  const y0 = +keys[0].slice(0, 4);
  const y1 = +keys[keys.length - 1].slice(0, 4);
  const max = Math.max(1, ...Object.values(months));
  const years: number[] = [];
  for (let y = y1; y >= y0; y--) years.push(y);

  return (
    <>
      <div className="heat">
        <span />
        {Array.from({ length: 12 }, (_, i) => (
          <span key={i} className="text-[10px] muted text-center">{i + 1}</span>
        ))}
        {years.map(y => (
          <React.Fragment key={y}>
            <span className="text-[11px] muted self-center font-mono">{y}</span>
            {Array.from({ length: 12 }, (_, i) => {
              const m = i + 1;
              const k = `${y}-${String(m).padStart(2, '0')}`;
              const v = months[k] || 0;
              const a = v ? 0.1 + 0.9 * Math.pow(v / max, 0.8) : 0;
              return (
                <i
                  key={k}
                  title={`${y} 年 ${m} 月：${fmt(v)} 則`}
                  style={
                    v
                      ? {
                          background: `rgba(100,210,255,${a.toFixed(2)})`,
                          boxShadow: `inset 0 1px 0 rgba(255,255,255,${(a * 0.5).toFixed(2)})${a > 0.7 ? ',0 0 10px rgba(100,210,255,.5)' : ''}`,
                        }
                      : undefined
                  }
                />
              );
            })}
          </React.Fragment>
        ))}
      </div>
      <div className="flex items-center justify-end gap-1.5 mt-3 text-[11px] muted">
        少
        {[0, 0.25, 0.5, 0.75, 1].map((a, i) => (
          <i
            key={i}
            className="inline-block w-3 h-3 rounded-sm"
            style={{ background: a ? `rgba(100,210,255,${0.15 + 0.85 * a})` : 'rgba(255,255,255,.05)' }}
          />
        ))}
        多
      </div>
    </>
  );
}

export function DayBars({
  days,
  field,
  color,
  max,
  unit,
}: {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  days: Record<string, any>[];
  field: string;
  color: string;
  max?: number;
  unit: string;
}) {
  if (!days.length) return null;
  const w = 3;
  const H = 60;
  const vals = days.map(d => Number(d[field] || 0));
  const top = max || Math.max(1, ...vals);

  return (
    <svg viewBox={`0 0 ${days.length * w} ${H}`} preserveAspectRatio="none" style={{ width: '100%', height: `${H}px` }}>
      {days.map((d, i) => {
        const val = Number(d[field] || 0);
        if (!val) return null;
        const barH = Math.min(H, (val / top) * H);
        return (
          <rect key={d.date || i} x={i * w} y={H - barH} width={w - 0.6} height={barH} fill={color}>
            <title>{`${d.date}：${fmt(Math.round(val * 10) / 10)} ${unit}`}</title>
          </rect>
        );
      })}
    </svg>
  );
}
