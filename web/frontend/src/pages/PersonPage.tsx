import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api, clearCache, EventItem, post } from '../lib/api';
import { PLATFORM, REL_CHOICES } from '../lib/constants';
import { fmt, personLink } from '../lib/format';
import { LENS_AT, lensify } from '../lib/lens';
import { useApp } from '../context/AppContext';
import { Avatar, PerChip, RelChip } from '../components/Avatar';
import { BarChart } from '../components/Charts';
import { EventCard, RefIds, RefText } from '../components/EventCard';
import { PersonChatFeed } from '../components/Layout';
import { MergeSelectorModal, RenameModal, SplitModal } from '../components/PersonModals';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function NotesSection({ notes }: { notes: any }) {
  if (!notes || !((notes.gaps || []).length || (notes.traces || []).length)) return null;
  return (
    <div className="panel p-4 space-y-3">
      {(notes.gaps || []).length > 0 && (
        <div>
          <div className="text-sm font-semibold text-white mb-2">紀錄缺口</div>
          <div className="space-y-2">
            {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
            {notes.gaps.map((g: any, i: number) => (
              <div key={i} className="text-sm leading-relaxed">
                <span className="font-mono text-amber-300 text-xs">{g.from} ～ {g.to}</span>
                <div className="mt-1">{g.note}</div>
              </div>
            ))}
          </div>
        </div>
      )}
      {(notes.traces || []).length > 0 && (
        <details>
          <summary className="text-sm font-semibold text-white">
            其他互動紀錄（{notes.traces.length}）
            <span className="muted font-normal ml-2">追蹤、摯友、限動互動；不是對話</span>
          </summary>
          <div className="mt-3 space-y-1">
            {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
            {notes.traces.map((t: any, i: number) => (
              <div key={i} className="flex gap-3 text-sm">
                <span className="font-mono text-sky-300 text-xs shrink-0 pt-0.5">{t.date}</span>
                <span>{t.text}</span>
              </div>
            ))}
          </div>
        </details>
      )}
    </div>
  );
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function TogetherSection({ personName, together, onReload }: { personName: string; together: any; onReload: () => void }) {
  const t = together || { days: [], trips: [] };
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const byYear: Record<string, any[]> = {};
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  (t.days || []).forEach((d: any) => {
    const y = d.date.slice(0, 4);
    (byYear[y] ||= []).push(d);
  });

  const handleHide = async (key: string) => {
    const r = await post('together_hide', { name: personName, key });
    if (r && r.ok) {
      clearCache();
      onReload();
    }
  };

  return (
    <>
      <div className="panel p-4 text-sm muted">依私訊裡的會合訊息和地圖時間軸推測，不一定全程同行。</div>
      {(t.trips || []).length > 0 && (
        <div className="panel p-4">
          <div className="text-sm font-semibold text-white mb-2">一起旅行（{t.trips.length}）</div>
          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
          {t.trips.map((x: any, i: number) => (
            <div key={i} className="panel2 p-3 mt-2 text-sm" style={{ borderLeft: `3px solid ${x.country === '台灣' ? '#34d399' : '#fbbf24'}` }}>
              <div className="flex text-white">
                {x.country === '台灣' ? '◎' : '✈'}&nbsp;{x.start}{x.end !== x.start ? ' ～ ' + x.end : ''}　{x.country}・{x.days} 天
                <button
                  type="button"
                  onClick={() => handleHide(x.start)}
                  className="ml-auto shrink-0 text-xs muted hover:text-rose-300"
                  title="不是一起，隱藏這筆"
                >
                  ✕ 不是
                </button>
              </div>
              <div className="muted text-xs mt-1">{x.towns}</div>
              <div className="muted text-xs mt-1">
                旅途中私訊有 {x.cues} 則會合訊息{x.title ? `｜${x.title}` : ''}
              </div>
            </div>
          ))}
        </div>
      )}
      {Object.keys(byYear).sort().reverse().map(y => (
        <div key={y} className="panel p-4">
          <div className="text-sm font-semibold text-white mb-2">{y}（{byYear[y].length} 天）</div>
          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
          {byYear[y].map((d: any) => (
            <div key={d.date} className="flex gap-3 py-1.5 text-sm border-t" style={{ borderColor: 'var(--line)' }}>
              <span className="font-mono text-xs text-sky-300 w-24 shrink-0 pt-0.5">{d.date.slice(5)}</span>
              <div className="min-w-0">
                <div>{(d.places || []).join('・')}</div>
                {d.title && <div className="text-xs muted mt-0.5">{d.title}</div>}
              </div>
              <button
                type="button"
                onClick={() => handleHide(d.date)}
                className="ml-auto shrink-0 text-xs muted hover:text-rose-300"
                title="不是一起，隱藏這筆"
              >
                ✕ 不是
              </button>
            </div>
          ))}
        </div>
      ))}
      {!(t.days || []).length && !(t.trips || []).length && (
        <div className="panel p-4 muted text-sm">沒有找到。</div>
      )}
    </>
  );
}

export function PersonPage({ name }: { name: string }) {
  const { owner, periods, openModal, setCitedBrief, triggerRefresh } = useApp();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [p, setP] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState('story');
  const [editOpen, setEditOpen] = useState(false);
  const [edRel, setEdRel] = useState('未指定');
  const [edPer, setEdPer] = useState<string[]>([]);
  const [edMsg, setEdMsg] = useState('');
  const [sugMsg, setSugMsg] = useState('');
  const [chatMounted, setChatMounted] = useState(false);
  const ptabsRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setTab('story');
    setEditOpen(false);
    setChatMounted(false);
    delete LENS_AT.ptab;
    api('person?name=' + encodeURIComponent(name)).then(data => {
      if (cancelled) return;
      setP(data);
      if (data && !data.error) {
        setCitedBrief(data.cited || {}, {});
        setEdRel(data.relation || '未指定');
        setEdPer(data.periods || []);
      }
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [name, setCitedBrief]);

  useLayoutEffect(() => {
    if (!loading && p && !p.error) {
      lensify(ptabsRef.current, 'ptab', '.ptab', false);
    }
  }, [loading, p, tab]);

  if (loading) return <div className="muted text-sm p-6">載入中…</div>;
  if (!p) return null;
  if (p.error) {
    return (
      <div className="panel p-6">
        找不到「{name}」。
        {(p.candidates || []).map((c: string) => (
          <a key={c} className="text-sky-300 ml-2" href={personLink(c)}>{c}</a>
        ))}
      </div>
    );
  }

  const togetherN = p.together ? p.together.days.length + p.together.trips.length : 0;
  const tabs: [string, string][] = [
    ['story', '關係演變'],
    ['events', `事件 (${p.events})`],
    ...(p.cross?.length ? [['cross', `跨對話 (${p.cross.length})`] as [string, string]] : []),
    ...(togetherN ? [['places', `一起去過 (${togetherN})`] as [string, string]] : []),
    ['mentions', `被提到 (${p.mentions})`],
    ['chat', '聊天紀錄'],
  ];

  const byYear: Record<string, EventItem[]> = {};
  (p.event_list || []).forEach((e: EventItem) => {
    const y = e.date.slice(0, 4);
    (byYear[y] ||= []).push(e);
  });

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const packsByYear: Record<string, any[]> = {};
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  (p.packs || []).forEach((x: any) => {
    const y = x.start.slice(0, 4);
    (packsByYear[y] ||= []).push(x);
  });

  const handleAcceptSuggested = async () => {
    const r = await post('annotate', {
      name: p.name,
      relation: p.l2.suggested_relation.label,
      periods: p.periods,
      confirmed: true,
    });
    if (r.status === 200) {
      clearCache();
      triggerRefresh(true);
    } else {
      setSugMsg('儲存失敗：' + (r.error || r.status));
    }
  };

  const handleSaveEdit = async () => {
    const r = await post('annotate', { name: p.name, relation: edRel, periods: edPer });
    if (r.status === 200) {
      clearCache();
      triggerRefresh(true);
    } else {
      setEdMsg('儲存失敗：' + (r.error || r.status));
    }
  };

  const s = p.l2;
  const sug = s?.suggested_relation || {};
  const sameSug = sug.label && sug.label === p.relation;

  return (
    <>
      <a href="#/people" className="text-sm muted hover:text-white">← 人物</a>
      <section className="panel p-5 mt-3">
        <div className="flex items-start gap-4">
          <Avatar name={p.name} relation={p.relation} size={56} />
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-2xl font-semibold text-white">{p.name}</h1>
              <RelChip relation={p.relation} />
              {(p.periods || []).map((x: string) => <PerChip key={x} period={x} />)}
              <span className="w-full sm:w-auto sm:ml-1 flex flex-wrap gap-1 text-xs whitespace-nowrap">
                <button type="button" onClick={() => setEditOpen(o => !o)} className="px-2 py-0.5 rounded-md border border-slate-700 muted hover:text-white">✎ 關係／時期</button>
                <button type="button" onClick={() => openModal('合併人物', <MergeSelectorModal preTarget={p.name} />, true)} className="px-2 py-0.5 rounded-md border border-slate-700 muted hover:text-white">⇄ 合併</button>
                <button type="button" onClick={() => openModal(`從「${p.name}」拆出另一個人`, <SplitModal personName={p.name} />)} className="px-2 py-0.5 rounded-md border border-slate-700 muted hover:text-white">✂ 拆分</button>
                <button type="button" onClick={() => openModal(`幫「${p.name}」改名`, <RenameModal personName={p.name} />)} className="px-2 py-0.5 rounded-md border border-slate-700 muted hover:text-white">改名</button>
              </span>
            </div>
            {(p.all_aliases || []).length > 0 && (
              <div className="text-sm muted mt-1">也叫：{p.all_aliases.join('、')}</div>
            )}
            <div className="text-sm muted mt-1">
              {(p.platforms || []).map((x: string) => PLATFORM[x] || x).join('・')}｜{p.first} ～ {p.last}
            </div>
            {editOpen && (
              <div className="mt-3 flex flex-wrap gap-3 items-center text-sm">
                <select
                  value={edRel}
                  onChange={e => setEdRel(e.target.value)}
                  className="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1"
                >
                  {['未指定', ...REL_CHOICES].map(r => <option key={r} value={r}>{r}</option>)}
                </select>
                <span className="flex gap-2">
                  {periods.map(r => (
                    <label key={r} className="flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={edPer.includes(r)}
                        onChange={e =>
                          setEdPer(prev => (e.target.checked ? [...prev, r] : prev.filter(x => x !== r)))
                        }
                      />
                      {r}
                    </label>
                  ))}
                </span>
                <button type="button" onClick={handleSaveEdit} className="px-3 py-1 rounded-lg bg-sky-500 text-slate-900 font-medium">儲存</button>
                {edMsg && <span className="text-xs muted">{edMsg}</span>}
              </div>
            )}
          </div>
        </div>

        <div className="grid grid-cols-3 gap-3 mt-5 text-center">
          <div className="panel2 p-3">
            <div className="text-xl font-semibold text-white">{fmt(p.total)}</div>
            <div className="text-xs muted">則訊息</div>
          </div>
          <div className="panel2 p-3">
            <div className="text-xl font-semibold text-white">{p.self_pct}%</div>
            <div className="text-xs muted">由{owner}發出</div>
          </div>
          <div className="panel2 p-3">
            <div className="text-xl font-semibold text-white">{p.events}</div>
            <div className="text-xs muted">個事件{p.mentions ? `｜被提到 ${p.mentions} 次` : ''}</div>
          </div>
        </div>

        <div className="mt-5"><BarChart yearly={p.yearly} /></div>

        {(p.circles || []).length > 0 && (
          <div className="mt-5">
            <div className="text-xs muted mb-2">所屬社交圈（社群偵測，點開看關係圖）</div>
            <div className="flex flex-wrap gap-2">
              {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
              {p.circles.map((c: any) => (
                <a
                  key={`${c.period}-${c.id}`}
                  href={`#/graph?${new URLSearchParams({ period: c.period, c: c.id, focus: p.name })}`}
                  className="panel2 px-3 py-2 text-xs hover:text-white"
                  style={{ borderLeft: `3px solid ${c.color}` }}
                >
                  <span className="text-white">{c.period}</span>
                  <span className="muted ml-2">
                    {c.size} 人：{c.top.slice(0, 4).join('、')}{c.size > 5 ? '…' : ''}
                  </span>
                </a>
              ))}
            </div>
          </div>
        )}
      </section>

      <div ref={ptabsRef} id="ptabs" className="glass navpill flex gap-1 mt-5 overflow-x-auto whitespace-nowrap">
        {tabs.map(([k, label]) => (
          <button
            key={k}
            type="button"
            onClick={() => {
              setTab(k);
              if (k === 'chat') setChatMounted(true);
            }}
            className={`ptab shrink-0 px-4 py-1.5 rounded-full text-sm ${tab === k ? 'active' : ''}`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'story' && (
        <section className="mt-4 space-y-4">
          <NotesSection notes={p.notes} />
          {s ? (
            <>
              {sug.label && (
                <div className="panel p-4">
                  <div className="flex items-center gap-2 flex-wrap text-sm">
                    <span className="muted">AI 建議的關係</span>
                    <RelChip relation={sug.label} />
                    <span className="text-xs muted">信心{sug.confidence || '—'}</span>
                    <span className="ml-auto">
                      {sameSug ? (
                        <span className="text-emerald-300 text-xs">✓ 和你的標註一致</span>
                      ) : (
                        <button type="button" onClick={handleAcceptSuggested} className="px-3 py-1 rounded-lg bg-sky-500 text-slate-900 text-xs font-medium">
                          採用「{sug.label}」
                        </button>
                      )}
                    </span>
                  </div>
                  <div className="text-sm mt-2 leading-relaxed"><RefText text={sug.reasons || ''} /></div>
                  {!sameSug && (
                    <div className="text-xs muted mt-2">
                      {p.relation ? `你目前標的是「${p.relation}」。` : '你還沒標註這個人。'}
                      AI 只看得到事件摘要，摯友、曖昧、暗戀這類感覺常判斷不出來，以你的判斷為準；要改成別的，用上方「✎ 關係／時期」。
                    </div>
                  )}
                  {sugMsg && <span className="text-xs muted">{sugMsg}</span>}
                </div>
              )}
              <div className="panel p-4">
                <div className="text-sm font-semibold text-white mb-2">整體經過</div>
                <div className="text-sm leading-relaxed"><RefText text={s.arc} /></div>
              </div>
              {(s.phases || []).length > 0 && (
                <div className="panel p-4">
                  <div className="text-sm font-semibold text-white mb-3">階段</div>
                  {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                  {s.phases.map((ph: any, i: number) => (
                    <div key={i} className="relative pl-5 pb-4 border-l" style={{ borderColor: '#334155' }}>
                      <span className="absolute -left-1.5 top-1 w-3 h-3 rounded-full" style={{ background: '#38bdf8' }} />
                      <div className="text-xs font-mono text-sky-300">{ph.from} ～ {ph.to}</div>
                      <div className="font-medium text-white mt-0.5">{ph.label}</div>
                      <div className="text-sm mt-1 leading-relaxed"><RefText text={ph.description} /></div>
                    </div>
                  ))}
                </div>
              )}
              {(s.turning_points || []).length > 0 && (
                <div>
                  <div className="text-sm font-semibold text-white mb-2">轉折點</div>
                  <div className="space-y-2">
                    {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                    {s.turning_points.map((t: any, i: number) => (
                      <div key={i} className="panel2 p-3 text-sm">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-amber-300 text-xs">{t.date}</span>
                          <RefIds ids={t.event_ids} />
                        </div>
                        <div className="mt-1 leading-relaxed"><RefText text={t.what} /></div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              <div className="grid md:grid-cols-2 gap-3">
                <div className="panel p-4">
                  <div className="text-sm font-semibold text-white mb-2">{owner}在這段關係裡</div>
                  <div className="text-sm leading-relaxed"><RefText text={s.self_in_relationship} /></div>
                </div>
                <div className="panel p-4">
                  <div className="text-sm font-semibold text-white mb-2">最後狀態</div>
                  <div className="text-sm leading-relaxed"><RefText text={s.current_state} /></div>
                </div>
              </div>
              {Object.keys(p.l2_years || {}).length > 0 && (
                <div>
                  <div className="text-sm font-semibold text-white mb-2">每年摘要</div>
                  <div className="space-y-2">
                    {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                    {Object.entries(p.l2_years).map(([y, r]: [string, any]) => (
                      <details key={y} className="panel2 px-4 py-3">
                        <summary>
                          <span className="font-semibold text-white">{y}</span>{' '}
                          <span className="text-sm muted ml-2">{r.relationship_state || ''}</span>
                        </summary>
                        <div className="mt-3 space-y-2 text-sm leading-relaxed">
                          <div><RefText text={r.summary} /></div>
                          {r.self_with_them && <div><span className="text-sky-300">{owner}：</span><RefText text={r.self_with_them} /></div>}
                          {r.their_side && <div><span className="text-emerald-300">對方：</span><RefText text={r.their_side} /></div>}
                          {(r.key_events || []).length > 0 && (
                            <div className="space-y-1">
                              {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                              {r.key_events.map((k: any, i: number) => (
                                <div key={i} className="muted"><RefIds ids={[k.event_id]} /> {k.why}</div>
                              ))}
                            </div>
                          )}
                        </div>
                      </details>
                    ))}
                  </div>
                </div>
              )}
              <div className="text-xs muted">藍色日期是證據，點開可看事件。</div>
            </>
          ) : (
            <div className="panel p-4 text-sm muted">
              {p.events >= 4 ? '還沒有關係整理。' : '事件少於 4 個，不寫關係整理。'}下面是各段對話的摘要。
            </div>
          )}

          <details className="panel p-4" open={!p.l2}>
            <summary className="text-sm font-semibold text-white">Level 1 每包對話的摘要</summary>
            <div className="mt-3 space-y-4">
              {Object.keys(packsByYear).length ? Object.keys(packsByYear).sort().map(y => (
                <div key={y}>
                  <div className="text-sm font-semibold text-white mb-2">{y}</div>
                  <div className="space-y-2">
                    {packsByYear[y].map((x, i) => (
                      <div key={i} className="panel2 p-3 text-sm">
                        <div className="text-xs font-mono text-sky-300 mb-1">{x.start} ～ {x.end}</div>
                        {x.summary}
                      </div>
                    ))}
                  </div>
                </div>
              )) : (
                <div className="muted text-sm">這個人沒有私訊對話。</div>
              )}
            </div>
          </details>
        </section>
      )}

      {tab === 'cross' && (
        <section className="mt-4 space-y-3">
          <div className="text-xs muted">同一件事，對不同人的說法差異。</div>
          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
          {(p.cross || []).map((h: any, i: number) => (
            <div key={i} className="panel2 p-4 text-sm space-y-2">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-mono text-sky-300 text-xs">
                  {h.date_start}{h.date_end && h.date_end !== h.date_start ? ' ～ ' + h.date_end.slice(5) : ''}
                </span>
                <span className="font-medium text-white">{h.title}</span>
                <span className="ml-auto"><RefIds ids={h.event_ids} /></span>
              </div>
              <div className="leading-relaxed"><RefText text={h.full_story} /></div>
              <div className="space-y-1">
                {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                {(h.tellings || []).map((t: any, j: number) => (
                  <div key={j} className="border-l-2 pl-3" style={{ borderColor: '#334155' }}>
                    <span className="text-emerald-300">
                      對{' '}
                      {t.to && !String(t.to).startsWith('群組') ? (
                        <a className="hover:underline" href={personLink(t.to)}>{t.to}</a>
                      ) : (
                        t.to
                      )}
                      ：
                    </span>
                    <RefText text={t.what_he_said} />
                    {t.stance && <div className="text-xs muted">態度：{t.stance}</div>}
                    {t.disclosure && <div className="text-xs muted">透露程度：{t.disclosure}</div>}
                  </div>
                ))}
              </div>
              {h.differences && <div><span className="text-amber-300">差異：</span><RefText text={h.differences} /></div>}
            </div>
          ))}
        </section>
      )}

      {tab === 'events' && (
        <section className="mt-4 space-y-5">
          {Object.keys(byYear).length ? Object.keys(byYear).sort().map(y => (
            <div key={y}>
              <div className="text-sm font-semibold text-white mb-2">
                {y} <span className="muted font-normal">（{byYear[y].length}）</span>
              </div>
              <div className="space-y-2">
                {byYear[y].map(e => <EventCard key={e.id} event={e} hidePerson />)}
              </div>
            </div>
          )) : (
            <div className="muted text-sm">這個人的對話還在萃取中。</div>
          )}
        </section>
      )}

      {tab === 'mentions' && (
        <section className="mt-4 space-y-2">
          <div className="text-xs muted mb-2">只算完整名字，短暱稱不算。</div>
          {(p.mention_list || []).length ? (
            (p.mention_list as EventItem[]).map(e => <EventCard key={e.id} event={e} />)
          ) : (
            <div className="muted text-sm">目前沒有。</div>
          )}
        </section>
      )}

      {tab === 'places' && (
        <section className="mt-4 space-y-3">
          <TogetherSection personName={p.name} together={p.together} onReload={() => triggerRefresh(true)} />
        </section>
      )}

      {chatMounted && (
        <section className={`mt-4 ${tab === 'chat' ? '' : 'hidden'}`}>
          <div className="panel p-3">
            <PersonChatFeed name={p.name} />
          </div>
        </section>
      )}
    </>
  );
}
