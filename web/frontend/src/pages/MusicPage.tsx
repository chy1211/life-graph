import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api } from '../lib/api';
import { fmt } from '../lib/format';
import { lensify } from '../lib/lens';

export function MusicPage({ params }: { params: URLSearchParams }) {
  const period = params.get('period') || '';
  const from = params.get('from') || '';
  const to = params.get('to') || '';
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [d, setD] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const barRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const query = new URLSearchParams({ period });
    if (from) query.set('from', from);
    if (to) query.set('to', to);
    api('music?' + query.toString()).then(data => {
      if (cancelled) return;
      setD(data);
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [period, from, to]);

  useLayoutEffect(() => {
    if (!loading && d && !d.error && barRef.current) {
      lensify(barRef.current, 'yr:music', '.yearbtn', false);
    }
  }, [loading, d]);

  if (loading || !d) return <div className="muted text-sm p-6">載入中…</div>;
  if (d.error) return <div className="panel p-6 muted">{d.error}</div>;

  const first = d.start.slice(0, 7);
  const last = d.end_exclusive;
  const months: { month: string; hours: number; plays: number }[] = [];
  for (let y = +first.slice(0, 4), m = +first.slice(5); `${y}-${String(m).padStart(2, '0')}-01` < last; ) {
    const key = `${y}-${String(m).padStart(2, '0')}`;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const found = (d.months || []).find((x: any) => x.month === key);
    months.push({ month: key, hours: found?.hours || 0, plays: found?.plays || 0 });
    m++;
    if (m > 12) { m = 1; y++; }
  }

  const W = 800;
  const H = 220;
  const pad = 35;
  const max = Math.max(1, ...months.map(x => x.hours));
  const px = (i: number) => pad + (i * (W - 2 * pad)) / Math.max(1, months.length - 1);
  const py = (h: number) => H - pad - (h / max) * (H - 2 * pad);
  const points = months.map((x, i) => `${px(i)},${py(x.hours)}`).join(' ');
  const choices: [string, string][] = [['', '最近 12 個月'], ...(d.years || []).map((y: string) => [y, y + ' 年'] as [string, string])];

  return (
    <>
      <div ref={barRef} className="flex flex-wrap gap-2 mb-4">
        {choices.map(([v, t]) => (
          <a key={v} className={`yearbtn ${!from && period === v ? 'active' : ''}`} href={`#/music?period=${v}`}>
            {t}
          </a>
        ))}
      </div>
      <h1 className="text-xl font-semibold text-white">音樂</h1>
      <div className="muted text-xs mt-2">
        Spotify {d.data_first}～{d.data_last}・台灣時間・只計至少 30 秒的播放，已排除無痕與重複。
      </div>
      <div className="panel p-4 mt-4">
        <div className="text-lg text-white">{Number(d.hours).toFixed(1)} 小時・{fmt(d.plays)} 次</div>
        <div className="muted text-xs mt-1">
          {d.start}～{d.end_exclusive}（末日不含）；含 podcast 與影片。深夜 0～5 點占 {(d.late_ratio * 100).toFixed(1)}%。
        </div>
      </div>

      <div className="panel p-4 mt-4">
        <h2 className="text-white font-semibold">每月播放時數</h2>
        <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: 'auto' }} role="img" aria-label="每月 Spotify 播放時數折線圖">
          <line x1={pad} y1={H - pad} x2={W - pad} y2={H - pad} stroke="#475569" />
          <text x={0} y={pad} fill="#94a3b8" fontSize={12}>{max.toFixed(0)}h</text>
          <polyline points={points} fill="none" stroke="#34d399" strokeWidth={3} />
          {months.map((x, i) => (
            <React.Fragment key={x.month}>
              <circle cx={px(i)} cy={py(x.hours)} r={4} fill="#34d399">
                <title>{`${x.month}：${x.hours.toFixed(1)} 小時、${fmt(x.plays)} 次`}</title>
              </circle>
              <text x={px(i)} y={H - 8} fill="#94a3b8" fontSize={11} textAnchor="middle">{x.month.slice(5)}</text>
            </React.Fragment>
          ))}
        </svg>
        <details className="text-xs muted">
          <summary>月份與數值</summary>
          {months.map(x => (
            <div key={x.month}>{x.month}：{x.hours.toFixed(1)} 小時、{fmt(x.plays)} 次</div>
          ))}
        </details>
      </div>

      <div className="panel p-4 mt-4">
        <h2 className="text-white font-semibold mb-2">Top 歌手</h2>
        {(d.artists || []).length ? (
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          d.artists.map((x: any, i: number) => (
            <div key={i} className="flex justify-between gap-3 py-1">
              <span>{i + 1}. {x.artist}</span>
              <span className="muted text-xs">{fmt(x.plays)} 次・{Number(x.minutes).toFixed(1)} 分鐘</span>
            </div>
          ))
        ) : (
          <div className="muted">這段期間沒有歌手資料</div>
        )}
      </div>
      <div className="muted text-xs mt-4">這只是聽歌紀錄，不代表當時心情。未匯出的月份不代表沒有聽歌。</div>
    </>
  );
}
