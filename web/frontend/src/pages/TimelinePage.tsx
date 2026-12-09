import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api, EventItem } from '../lib/api';
import { fmt } from '../lib/format';
import { lensify } from '../lib/lens';
import { EventCard } from '../components/EventCard';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function TimelineMusicPanel({ m }: { m: any }) {
  if (!m) return null;
  if (m.status !== 'ok') {
    return <div id="tl-music-empty" className="text-xs muted mt-3">{m.message}</div>;
  }
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const max = Math.max(1, ...(m.months || []).map((x: any) => x.plays ?? 0));
  const change = m.change_ratio == null
    ? '前一年沒有可比較的 Spotify 紀錄'
    : `較前一年 ${m.change_plays >= 0 ? '+' : ''}${fmt(m.change_plays)} 次（${m.change_ratio >= 0 ? '+' : ''}${(m.change_ratio * 100).toFixed(1)}%）`;

  return (
    <details id="tl-music" className="panel p-4 mt-3" open>
      <summary className="text-sm font-semibold text-white cursor-pointer">
        這一年聽了什麼 <span className="muted font-normal text-xs">（Spotify）</span>{' '}
        <a href={`#/music?period=${m.period}`} className="text-xs text-sky-300 font-normal ml-1">看音樂紀錄 →</a>
      </summary>
      <div className="text-white text-sm mt-3">{fmt(m.plays)} 次・{Number(m.hours).toFixed(1)} 小時</div>
      <div className="text-xs muted mt-1">深夜 0～5 點占 {(m.late_ratio * 100).toFixed(1)}%・{change}</div>
      <svg viewBox="0 0 720 120" style={{ width: '100%', height: 'auto', maxHeight: '160px' }} role="img" aria-label="每月 Spotify 次數；空白代表沒有紀錄">
        {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
        {(m.months || []).map((x: any, i: number) => (
          <g key={x.month || i}>
            {x.plays != null && (
              <rect
                x={i * 60 + 12}
                y={88 - (x.plays / max) * 78}
                width={36}
                height={(x.plays / max) * 78}
                rx={3}
                fill="#34d399"
              />
            )}
            <text x={i * 60 + 30} y={108} textAnchor="middle" fill="#94a3b8" fontSize={12}>{i + 1}月</text>
            <title>{`${x.month}：${x.plays == null ? '沒有紀錄' : fmt(x.plays) + ' 次'}`}</title>
          </g>
        ))}
      </svg>
      <div className="grid md:grid-cols-2 gap-4 mt-3 text-sm">
        <div>
          <div className="text-xs muted mb-1">Top 5 歌手</div>
          {(m.artists || []).length ? (
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            m.artists.map((x: any, i: number) => (
              <div key={i} className="flex justify-between gap-3">
                <span>{i + 1}. {x.artist}</span>
                <span className="muted">{fmt(x.plays)} 次</span>
              </div>
            ))
          ) : (
            <div className="muted">沒有歌手資料</div>
          )}
        </div>
        <div>
          <div className="text-xs muted mb-1">Top 5 歌曲</div>
          {(m.tracks || []).length ? (
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            m.tracks.map((x: any, i: number) => (
              <div key={i} className="flex justify-between gap-3">
                <span>{i + 1}. {x.track} <span className="muted">{x.artist}</span></span>
                <span className="muted">{fmt(x.plays)} 次</span>
              </div>
            ))
          ) : (
            <div className="muted">沒有歌曲資料</div>
          )}
        </div>
      </div>
      <div className="text-xs muted mt-3">
        {m.coverage_start}～{m.coverage_end}・台灣時間・只計至少 30 秒的播放，含 podcast 與影片；已排除無痕與重複。空白月份沒有紀錄；年度增減依已匯出資料比較，未滿全年不宜直接比較。這只是聽／看紀錄，不代表當時心情。
      </div>
    </details>
  );
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function GYearPanel({ gy, year }: { gy: any; year: string }) {
  if (!gy || (!(gy.months || []).length && !gy.health && !(gy.trips || []).length)) return null;
  const h = gy.health;

  return (
    <details className="panel p-4 mt-3">
      <summary className="text-sm font-semibold text-white cursor-pointer">
        這一年在關心什麼 <span className="muted font-normal text-xs">（Google 搜尋・YouTube・地圖，AI 每月整理）</span>{' '}
        <a href={`#/google?year=${year}`} className="text-xs text-sky-300 font-normal">Google 紀錄 →</a>{' '}
        {h && (
          <>
            <span className="muted font-normal text-xs">
              ｜每天平均 {fmt(h.steps)} 步{h.sleep_h ? `・睡 ${h.sleep_h} 小時` : ''}{h.resting_hr ? `・靜息心率 ${h.resting_hr}` : ''}
            </span>{' '}
            <a href={`#/health?year=${year}`} className="text-xs text-sky-300 font-normal">健康 →</a>
          </>
        )}
      </summary>
      {(gy.months || []).length > 0 && (
        <div className="grid md:grid-cols-2 gap-2 mt-3">
          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
          {gy.months.map((m: any) => (
            <div key={m.month} className="panel2 p-3">
              <div className="text-xs text-white font-semibold">
                {+m.month.slice(5)} 月{' '}
                <span className="muted font-normal">
                  搜尋 {fmt(m.counts?.search || 0)}・看片 {fmt(m.counts?.watch || 0)}・地圖 {fmt(m.counts?.maps || 0)}
                </span>
              </div>
              {(m.summary || []).length ? (
                <ul className="mt-1 space-y-0.5 text-xs">
                  {m.summary.map((s: string, i: number) => <li key={i}>・{s}</li>)}
                </ul>
              ) : (
                <div className="text-xs muted mt-1">（紀錄太少，沒有整理）</div>
              )}
            </div>
          ))}
        </div>
      )}
      <div className="grid md:grid-cols-3 gap-4 mt-3 text-sm">
        <div>
          <div className="text-xs muted mb-1">旅行紀錄（Google Takeout）</div>
          {(gy.trips || []).length ? (
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            gy.trips.map((t: any, i: number) => (
              <div key={i} className="mt-1">
                <span className="text-white">{t.start}{t.end !== t.start ? ' ～ ' + t.end : ''}</span> {t.place}
                {(t.flights || []).map((f: string, j: number) => (
                  <div key={j} className="text-xs muted">✈ {f}</div>
                ))}
              </div>
            ))
          ) : (
            <div className="muted text-xs">沒有</div>
          )}
        </div>
        <div>
          <div className="text-xs muted mb-1">Google 日曆</div>
          <div className="text-xs space-y-0.5">
            {(gy.calendar || []).length ? (
              // eslint-disable-next-line @typescript-eslint/no-explicit-any
              gy.calendar.map((e: any, i: number) => (
                <div key={i}>
                  {e.start.slice(5, 10)}{e.all_day ? '' : ' ' + e.start.slice(11, 16)} {e.summary}
                  {e.location && <span className="muted"> ＠{e.location.split('\n')[0].slice(0, 30)}</span>}
                </div>
              ))
            ) : (
              <div className="muted">沒有</div>
            )}
          </div>
        </div>
        <div>
          <div className="text-xs muted mb-1">自己上傳到 YouTube 的影片</div>
          <div className="text-xs space-y-0.5 max-h-60 overflow-y-auto scroll-thin">
            {(gy.uploads || []).length ? (
              // eslint-disable-next-line @typescript-eslint/no-explicit-any
              gy.uploads.map((u: any, i: number) => (
                <div key={i}>
                  {u.date.slice(5)} {u.title}{' '}
                  <span className="muted">{u.minutes >= 1 ? `${Math.round(u.minutes)} 分` : ''}</span>
                </div>
              ))
            ) : (
              <div className="muted">沒有</div>
            )}
          </div>
        </div>
      </div>
    </details>
  );
}

export function TimelinePage({ params }: { params: URLSearchParams }) {
  const yearParam = params.get('year') || '';
  const personParam = params.get('person') || '';
  const kindParam = params.get('kind') || '';
  const qParam = params.get('q') || '';

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [data, setData] = useState<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [md, setMd] = useState<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [gy, setGy] = useState<any>(null);
  const [events, setEvents] = useState<EventItem[]>([]);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [eventHints, setEventHints] = useState<Record<string, any>>({});
  const [nextOffset, setNextOffset] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);

  const [fPerson, setFPerson] = useState(personParam);
  const [fQ, setFQ] = useState(qParam);
  const [fKind, setFKind] = useState(kindParam);

  const yearBarRef = useRef<HTMLDivElement | null>(null);
  const sentinelRef = useRef<HTMLDivElement | null>(null);
  const loadingMoreRef = useRef(false);

  useEffect(() => {
    setFPerson(personParam);
    setFQ(qParam);
    setFKind(kindParam);
  }, [personParam, qParam, kindParam]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const qs = new URLSearchParams({ year: yearParam, person: personParam, kind: kindParam, q: qParam });
    api(`timeline?${qs}&offset=0&limit=80`).then(async t => {
      if (cancelled) return;
      const [mp, gyRes] = await Promise.all([
        api('maps?year=' + t.year).catch(() => null),
        api('gyear?year=' + t.year).catch(() => null),
      ]);
      if (cancelled) return;
      setData(t);
      setMd(mp && !mp.error ? mp : null);
      setGy(gyRes || null);
      setEvents(t.events || []);
      setEventHints(t.music?.event_hints || {});
      setNextOffset(t.next);
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [yearParam, personParam, kindParam, qParam]);

  useLayoutEffect(() => {
    if (!loading && data && yearBarRef.current) {
      lensify(yearBarRef.current, 'yr:timeline', '.yearbtn', false);
    }
  }, [loading, data]);

  useEffect(() => {
    const sentinel = sentinelRef.current;
    if (!sentinel || !data || nextOffset === null) return;
    const qs = new URLSearchParams({ year: data.year, person: personParam, kind: kindParam, q: qParam });
    const obs = new IntersectionObserver(
      async ([entry]) => {
        if (!entry.isIntersecting || loadingMoreRef.current || nextOffset === null) return;
        loadingMoreRef.current = true;
        try {
          const r = await api(`timeline?${qs}&offset=${nextOffset}&limit=80`);
          setEvents(prev => [...prev, ...(r.events || [])]);
          if (r.music?.event_hints) {
            setEventHints(prev => ({ ...prev, ...r.music.event_hints }));
          }
          setNextOffset(r.next);
        } finally {
          loadingMoreRef.current = false;
        }
      },
      { rootMargin: '600px' },
    );
    obs.observe(sentinel);
    return () => obs.disconnect();
  }, [data, nextOffset, personParam, kindParam, qParam]);

  if (loading || !data) return <div className="muted text-sm p-6">載入中…</div>;

  const baseQ = new URLSearchParams({ year: data.year, person: personParam, kind: kindParam, q: qParam });
  const link = (over: Record<string, string>) => {
    const n = new URLSearchParams(baseQ);
    Object.entries(over).forEach(([k, v]) => n.set(k, v));
    return '#/timeline?' + n.toString();
  };

  const musicMonths: Record<string, number | null> = Object.fromEntries(
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (data.music?.months || []).map((x: any) => [x.month, x.plays]),
  );

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const tripsLeft: any[] = md && !personParam && !qParam
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    ? (md.trips || []).filter((x: any) => x.start.slice(0, 4) === data.year).slice()
    : [];

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const renderTripCard = (x: any, key: string) => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const flights: string[] = ((gy && gy.trips) || [])
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      .filter((g: any) => g.start <= x.end && g.end >= x.start)
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      .flatMap((g: any) => g.flights || []);
    return (
      <div key={key} className="mt-2 panel2 p-3 text-sm" style={{ borderLeft: `3px solid ${x.country === '台灣' ? '#34d399' : '#fbbf24'}` }}>
        <div className="text-white">
          {x.country === '台灣' ? '◎' : '✈'} {x.start}{x.end !== x.start ? ' ～ ' + x.end : ''}　{x.country}旅行{' '}
          <span className="muted">{x.days} 天・離家最遠 {fmt(x.km)} 公里</span>
        </div>
        <div className="muted text-xs mt-1">{x.towns}</div>
        {flights.map((f, i) => <div key={i} className="text-xs muted">✈ {f}</div>)}
      </div>
    );
  };

  let lastMonth = '';
  let lastDay = '';
  let tripCursor = 0;

  return (
    <>
      <div className="flex items-baseline justify-between mb-3">
        <h1 className="text-lg font-semibold text-white">時間軸</h1>
        <span className="text-xs muted">
          {data.year} 年，已顯示 <span>{fmt(nextOffset ?? data.total)}</span> / {fmt(data.total)} 個事件
        </span>
      </div>

      <div ref={yearBarRef} className="panel p-2 overflow-x-auto scroll-thin whitespace-nowrap">
        {Object.entries(data.years || {}).map(([y, n]) => (
          <a
            key={y}
            href={link({ year: y })}
            className={`yearbtn inline-block px-3 py-1 rounded-lg text-sm ${y === data.year ? 'active' : 'muted hover:text-white'}`}
          >
            {y}<span className="text-[10px] ml-1 opacity-70">{String(n)}</span>
          </a>
        ))}
      </div>

      {md && (
        !md.days_with_data ? (
          <div className="panel p-3 mt-3 text-xs muted">這一年沒有定位紀錄（Google 地圖時間軸從 2013 年 9 月開始）。</div>
        ) : (
          <details className="panel p-4 mt-3" open>
            <summary className="text-sm font-semibold text-white cursor-pointer">
              這一年去了哪裡 <span className="muted font-normal text-xs">（Google 地圖時間軸，{md.days_with_data} 天有定位紀錄）</span>{' '}
              <a href={`#/map?year=${data.year}`} className="text-xs text-sky-300 font-normal ml-1">在地圖上看 →</a>
            </summary>
            <div className="grid md:grid-cols-3 gap-4 mt-3 text-sm">
              <div>
                <div className="text-xs muted mb-1">住處</div>
                {(md.homes || []).length ? (
                  // eslint-disable-next-line @typescript-eslint/no-explicit-any
                  md.homes.map((h: any, i: number) => (
                    <div key={i}>{h.name} <span className="muted">{h.days} 天</span></div>
                  ))
                ) : (
                  <div className="muted">—</div>
                )}
                <div className="text-xs muted mt-3 mb-1">交通（公里）</div>
                <div className="flex flex-wrap gap-1">
                  {Object.entries(md.modes || {}).slice(0, 6).map(([k, v]) => (
                    <span key={k} className="chip">{k} {fmt(Number(v))}</span>
                  ))}
                </div>
              </div>
              <div>
                <div className="text-xs muted mb-1">待最久的地方（不含住處）</div>
                {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                {(md.top || []).slice(0, 8).map((x: any, i: number) => (
                  <div key={i}>
                    {x.name}{x.kind && <> <span className="chip">{x.kind}</span></>} <span className="muted">{fmt(x.hours)} 小時</span>
                  </div>
                ))}
              </div>
              <div>
                <div className="text-xs muted mb-1">旅行（離家 50 公里以上，{(md.trips || []).length} 趟）</div>
                {(md.trips || []).length ? (
                  // eslint-disable-next-line @typescript-eslint/no-explicit-any
                  md.trips.map((x: any, i: number) => (
                    <div key={i}>
                      {x.country === '台灣' ? '◎' : '✈'} {x.start.slice(5)}{x.days > 1 ? `・${x.days} 天` : ''}{' '}
                      <span className="muted">
                        {(x.country === '台灣' ? '' : x.country + '：') + x.towns.split('、').slice(0, 3).join('、')}
                      </span>
                    </div>
                  ))
                ) : (
                  <div className="muted">沒有</div>
                )}
              </div>
            </div>
          </details>
        )
      )}

      <TimelineMusicPanel m={data.music} />
      {!(personParam || qParam) && <GYearPanel gy={gy} year={data.year} />}

      <form
        className="flex flex-wrap gap-2 mt-3 text-sm"
        onSubmit={ev => {
          ev.preventDefault();
          window.location.hash = link({ person: fPerson.trim(), q: fQ.trim(), kind: fKind });
        }}
      >
        <input
          value={fPerson}
          onChange={e => setFPerson(e.target.value)}
          placeholder="人物（本名）"
          className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 w-36"
        />
        <input
          value={fQ}
          onChange={e => setFQ(e.target.value)}
          placeholder="關鍵字／情緒"
          className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 w-40"
        />
        <select
          value={fKind}
          onChange={e => setFKind(e.target.value)}
          className="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5"
        >
          <option value="">全部</option>
          <option value="dm">私訊</option>
          <option value="group">群組</option>
          <option value="posts">公開貼文</option>
        </select>
        <button type="submit" className="px-3 py-1.5 rounded-lg bg-sky-500 text-slate-900 font-medium">篩選</button>
      </form>

      <div id="tl-list" className="mt-2">
        {events.length ? (
          <>
            {events.map((e, idx) => {
              const m = e.date.slice(0, 7);
              const showMonth = m !== lastMonth;
              lastMonth = m;
              // eslint-disable-next-line @typescript-eslint/no-explicit-any
              const dueTrips: any[] = [];
              while (tripCursor < tripsLeft.length && tripsLeft[tripCursor].start <= e.date) {
                dueTrips.push(tripsLeft[tripCursor++]);
              }
              const showDay = e.date !== lastDay;
              lastDay = e.date;
              const dayInfo = showDay && md?.days?.[e.date];
              const musicHint = eventHints[e.id];
              const musicHref = musicHint ? '#/music?' + new URLSearchParams({ from: musicHint.start, to: musicHint.end }) : '';

              return (
                <React.Fragment key={`${e.id}-${idx}`}>
                  {showMonth && (
                    <div className="sticky top-[4.75rem] z-10 pt-4 pb-1">
                      <span className="glass inline-flex items-center gap-1 px-3.5 py-1 text-sm font-semibold text-white">
                        {m.replace('-', ' 年 ')} 月 <span className="muted font-normal">（{data.months?.[m] || ''}）</span>
                        {musicMonths[m] != null && (
                          <span className="chip tl-music-month">🎵 {fmt(musicMonths[m])} 次</span>
                        )}
                      </span>
                    </div>
                  )}
                  {dueTrips.map((tr, ti) => renderTripCard(tr, `tr-${idx}-${ti}`))}
                  <div className="mt-2">
                    <EventCard event={e} />
                    {dayInfo && (
                      <div className="text-xs muted mt-1 pl-1">
                        📍 那天在：{(dayInfo.places || []).join('・')}
                        {dayInfo.km >= 20 ? `｜離家最遠 ${fmt(dayInfo.km)} 公里` : ''}
                      </div>
                    )}
                    {musicHint && (
                      <div className="text-xs muted mt-1 pl-1">
                        <a
                          className="text-sky-300 tl-music-hint"
                          href={musicHref}
                          title={`${musicHint.start}～${musicHint.end}`}
                        >
                          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                          🎵 那幾天最常聽：{(musicHint.artists || []).map((x: any) => x.artist).join('、')}（{fmt(musicHint.plays)} 次）
                        </a>
                      </div>
                    )}
                  </div>
                </React.Fragment>
              );
            })}
            {nextOffset === null && tripsLeft.slice(tripCursor).map((tr, i) => renderTripCard(tr, `tr-tail-${i}`))}
          </>
        ) : (
          <div className="panel p-6 muted text-center">這一年沒有符合的事件（可能還在萃取中）。</div>
        )}
      </div>

      <div ref={sentinelRef} className="text-center text-xs muted py-6">
        {nextOffset !== null ? '載入中…' : data.total ? '— 這一年到這裡 —' : ''}
      </div>
    </>
  );
}
