import React, { useEffect, useMemo, useState } from 'react';
import { api, PersonSummary } from '../lib/api';
import { PLATFORM } from '../lib/constants';
import { fmt, personLink, relColor } from '../lib/format';
import { useApp } from '../context/AppContext';
import { Avatar, PerChip, RelChip } from '../components/Avatar';
import { Spark } from '../components/Charts';
import { MergeSelectorModal } from '../components/PersonModals';

const STORAGE_KEY = 'pdi.peopleFilters';

function readStoredFilters(): string {
  try { return localStorage.getItem(STORAGE_KEY) || ''; } catch { return ''; }
}

export function PeoplePage({ params }: { params: URLSearchParams }) {
  const { openModal, periods } = useApp();
  const [persons, setPersons] = useState<PersonSummary[]>([]);
  const [loading, setLoading] = useState(true);

  const initialParams = useMemo(() => {
    if ([...params.keys()].length) return params;
    const saved = readStoredFilters();
    return saved ? new URLSearchParams(saved) : params;
  }, [params]);

  const [q, setQ] = useState(initialParams.get('q') || '');
  const [rel, setRel] = useState(initialParams.get('rel') || '');
  const [per, setPer] = useState(initialParams.get('per') || '');
  const [plat, setPlat] = useState(initialParams.get('plat') || '');
  const [sort, setSort] = useState(initialParams.get('sort') || 'total');
  const [showUnknown, setShowUnknown] = useState(initialParams.get('unk') === '1');

  useEffect(() => {
    setQ(initialParams.get('q') || '');
    setRel(initialParams.get('rel') || '');
    setPer(initialParams.get('per') || '');
    setPlat(initialParams.get('plat') || '');
    setSort(initialParams.get('sort') || 'total');
    setShowUnknown(initialParams.get('unk') === '1');
  }, [initialParams]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api<{ persons: PersonSummary[] }>('persons').then(d => {
      if (cancelled) return;
      setPersons(d.persons || []);
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, []);

  const qs = useMemo(() => {
    const entries = Object.entries({
      q,
      rel,
      per,
      plat,
      sort: sort === 'total' ? '' : sort,
      unk: showUnknown ? '1' : '',
    }).filter(([, v]) => v);
    return new URLSearchParams(entries).toString();
  }, [q, rel, per, plat, sort, showUnknown]);

  useEffect(() => {
    window.history.replaceState(null, '', '#/people' + (qs ? '?' + qs : ''));
    try { localStorage.setItem(STORAGE_KEY, qs); } catch { /* empty */ }
  }, [qs]);

  const allYears = useMemo(
    () => [...new Set(persons.flatMap(p => Object.keys(p.yearly || {})))].sort(),
    [persons],
  );
  const rels = useMemo(
    () => [...new Set(persons.map(p => p.relation || '未標記'))],
    [persons],
  );
  const pendingCount = useMemo(
    () => persons.filter(p => p.suggested && !p.relation).length,
    [persons],
  );

  const list = useMemo(() => {
    const filtered = persons.filter(p =>
      (showUnknown || !p.unknown)
      && (!q || (p.name + ' ' + p.aliases.join(' ')).toLowerCase().includes(q.toLowerCase()))
      && (!rel || (rel === '__pending' ? (p.suggested && !p.relation) : (p.relation || '未標記') === rel))
      && (!per || p.periods.includes(per))
      && (!plat || p.platforms.includes(plat)),
    );
    const sorters: Record<string, (a: PersonSummary, b: PersonSummary) => number> = {
      total: (a, b) => b.total - a.total,
      recent: (a, b) => b.last.localeCompare(a.last),
      early: (a, b) => a.first.localeCompare(b.first),
      events: (a, b) => b.events - a.events,
    };
    return [...filtered].sort(sorters[sort] || sorters.total);
  }, [persons, showUnknown, q, rel, per, plat, sort]);

  const resetFilters = () => {
    try { localStorage.removeItem(STORAGE_KEY); } catch { /* empty */ }
    setQ('');
    setRel('');
    setPer('');
    setPlat('');
    setSort('total');
    setShowUnknown(false);
    window.history.replaceState(null, '', '#/people');
  };

  if (loading) return <div className="muted text-sm p-6">載入中…</div>;

  return (
    <div className="md:flex gap-5">
      <aside className="md:w-56 shrink-0 mb-4 md:mb-0">
        <div className="panel p-4 md:sticky md:top-20">
          <input
            value={q}
            onChange={e => setQ(e.target.value)}
            placeholder="搜尋名字或別名"
            className="w-full mb-3 bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-sm"
          />

          <label className="block text-xs muted mb-1" htmlFor="f-rel">關係</label>
          <select
            id="f-rel"
            value={rel}
            onChange={e => setRel(e.target.value)}
            className="w-full mb-3 bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-sm"
          >
            <option value="">全部</option>
            <option value="__pending">待確認（AI 有建議，{pendingCount} 人）</option>
            {rels.map(r => <option key={r} value={r}>{r}</option>)}
          </select>

          <label className="block text-xs muted mb-1" htmlFor="f-per">時期</label>
          <select
            id="f-per"
            value={per}
            onChange={e => setPer(e.target.value)}
            className="w-full mb-3 bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-sm"
          >
            <option value="">全部</option>
            {periods.map(p => <option key={p} value={p}>{p}</option>)}
          </select>

          <label className="block text-xs muted mb-1" htmlFor="f-plat">平台</label>
          <select
            id="f-plat"
            value={plat}
            onChange={e => setPlat(e.target.value)}
            className="w-full mb-3 bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-sm"
          >
            <option value="">全部</option>
            <option value="facebook">Facebook</option>
            <option value="instagram">Instagram</option>
            <option value="discord">Discord</option>
            <option value="line">LINE</option>
          </select>

          <label className="block text-xs muted mb-1" htmlFor="f-sort">排序</label>
          <select
            id="f-sort"
            value={sort}
            onChange={e => setSort(e.target.value)}
            className="w-full mb-3 bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-sm"
          >
            <option value="total">訊息量</option>
            <option value="recent">最近聯絡</option>
            <option value="early">最早認識</option>
            <option value="events">事件數</option>
          </select>

          <label className="flex items-center gap-2 text-xs muted">
            <input
              type="checkbox"
              checked={showUnknown}
              onChange={e => setShowUnknown(e.target.checked)}
            />{' '}
            顯示已停用帳號
          </label>

          {qs && (
            <button
              type="button"
              onClick={resetFilters}
              className="mt-3 w-full text-xs muted hover:text-white py-1.5 rounded-lg border border-slate-700"
            >
              清除篩選
            </button>
          )}
        </div>
      </aside>

      <section className="flex-1 min-w-0">
        <div className="flex items-center justify-between mb-2 px-1">
          <h1 className="text-lg font-semibold text-white">人物</h1>
          <span className="flex items-center gap-3">
            <span className="text-xs muted">{list.length} 人</span>
            <button
              type="button"
              onClick={() => openModal('合併人物', <MergeSelectorModal />, true)}
              className="px-3 py-1 rounded-lg border border-amber-500/50 text-amber-300 text-xs"
            >
              ⇄ 合併選取器
            </button>
          </span>
        </div>

        <div id="people-list" className="panel p-2 divide-y divide-slate-800/70">
          {list.length ? list.map(p => (
            <a key={p.name} href={personLink(p.name)} className="row flex items-center gap-3 px-3 py-2.5 rounded-lg">
              <Avatar name={p.name} relation={p.relation} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-medium text-white break-all">{p.name}</span>
                  <RelChip relation={p.relation} />
                  {!p.relation && p.suggested && (
                    <span
                      className="chip"
                      style={{ border: `1px dashed ${relColor(p.suggested)}`, color: relColor(p.suggested) }}
                      title="AI 建議，尚未確認"
                    >
                      建議：{p.suggested}
                    </span>
                  )}
                  {p.periods.map(x => <PerChip key={x} period={x} />)}
                </div>
                <div className="text-xs muted truncate">
                  {p.aliases.length ? '別名 ' + p.aliases.slice(0, 3).join('、') + '｜' : ''}
                  {p.platforms.map(x => PLATFORM[x] || x).join('・')}｜{p.first} ～ {p.last}
                </div>
              </div>
              <div className="hidden sm:block">
                <Spark yearly={p.yearly} years={allYears} />
              </div>
              <div className="text-right w-20 shrink-0">
                <div className="text-sm text-white">{fmt(p.total)}</div>
                <div className="text-[11px] muted">{p.events ? p.events + ' 事件' : '\u3000'}</div>
              </div>
            </a>
          )) : (
            <div className="muted p-6 text-center">沒有符合的人</div>
          )}
        </div>
      </section>
    </div>
  );
}
