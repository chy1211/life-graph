import React, { useEffect, useMemo, useState } from 'react';
import { AccountItem, api, clearCache, PersonSummary, post } from '../lib/api';
import { PLATFORM } from '../lib/constants';
import { fmt } from '../lib/format';
import { useApp } from '../context/AppContext';
import { Avatar, RelChip } from './Avatar';

export function AccountTable({
  accounts,
  selected,
  onToggle,
}: {
  accounts: AccountItem[];
  selected?: Set<string>;
  onToggle?: (key: string) => void;
}) {
  return (
    <div className="space-y-1 max-h-72 overflow-y-auto scroll-thin">
      {accounts.map(a => (
        <label key={a.key} className={`flex items-center gap-3 panel2 px-3 py-2 text-sm ${onToggle ? 'cursor-pointer' : ''}`}>
          {onToggle && (
            <input
              type="checkbox"
              checked={selected?.has(a.key) || false}
              onChange={() => onToggle(a.key)}
            />
          )}
          <span className="flex-1 min-w-0">
            <span className="block text-white break-all">{a.label}</span>
            <span className="block muted text-xs">{a.platform}・{a.kind}｜{a.span}｜{fmt(a.n)} 則</span>
          </span>
        </label>
      ))}
    </div>
  );
}

export function MergeSelectorModal({ preTarget }: { preTarget?: string }) {
  const { closeModal, openDrawer, watchJob } = useApp();
  const [persons, setPersons] = useState<PersonSummary[]>([]);
  const [source, setSource] = useState<string | null>(null);
  const [target, setTarget] = useState<string | null>(preTarget || null);
  const [q, setQ] = useState<{ source: string; target: string }>({ source: '', target: '' });
  const [cat, setCat] = useState<{ source: string; target: string }>({ source: 'all', target: 'all' });
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [preview, setPreview] = useState<any>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [nameChoice, setNameChoice] = useState('');
  const [customName, setCustomName] = useState('');
  const [errMsg, setErrMsg] = useState('');

  useEffect(() => {
    api<{ persons: PersonSummary[] }>('persons').then(d => setPersons(d.persons || []));
  }, []);

  const top20 = useMemo(
    () => new Set(persons.filter(x => !x.unknown).slice(0, 20).map(x => x.name)),
    [persons],
  );

  useEffect(() => {
    if (!source || !target) {
      setPreview(null);
      return;
    }
    let cancelled = false;
    setPreviewLoading(true);
    setErrMsg('');
    api(`merge_preview?target=${encodeURIComponent(target)}&source=${encodeURIComponent(source)}`).then(v => {
      if (cancelled) return;
      setPreview(v);
      setPreviewLoading(false);
      if (v && !v.error) setNameChoice(v.main);
    });
    return () => { cancelled = true; };
  }, [source, target]);

  const filterList = (k: 'source' | 'target') => {
    const query = q[k].toLowerCase();
    const c = cat[k];
    const other = k === 'source' ? target : source;
    return persons
      .filter(x => {
        if (x.name === other) return false;
        if (c === 'unknown' ? !x.unknown : x.unknown && c !== 'all') return false;
        if (c === 'top' && !top20.has(x.name)) return false;
        if (c === 'labeled' && !x.relation && !x.periods.length) return false;
        return !query || (x.name + ' ' + x.aliases.join(' ')).toLowerCase().includes(query);
      })
      .slice(0, 200);
  };

  const renderBox = (k: 'source' | 'target', color: string, label: string) => {
    const val = k === 'source' ? source : target;
    const x = persons.find(p => p.name === val);
    return (
      <div className="flex-1 panel2 p-3 flex items-center gap-3 min-w-0" style={{ borderColor: `${color}55` }}>
        <div>
          {x ? (
            <Avatar name={x.name} relation={x.relation} size={36} />
          ) : (
            <span className="w-9 h-9 rounded-full border border-dashed border-slate-600 inline-block" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="text-[11px]" style={{ color }}>{label}</div>
          <div className="text-white font-semibold truncate">{x ? x.name : '尚未選取'}</div>
          <div className="text-[11px] muted truncate">
            {x ? `${x.platforms.map(p => PLATFORM[p] || p).join('・')}｜${fmt(x.total)} 則｜${x.first} ～ ${x.last}` : ''}
          </div>
        </div>
        {x && (
          <button
            type="button"
            onClick={() => openDrawer(x.name)}
            className="px-2 py-1 rounded-md border border-slate-700 text-xs text-sky-300 whitespace-nowrap"
          >
            💬 查看
          </button>
        )}
      </div>
    );
  };

  const renderSide = (k: 'source' | 'target', color: string, title: string) => {
    const list = filterList(k);
    const curVal = k === 'source' ? source : target;
    const setVal = k === 'source' ? setSource : setTarget;
    return (
      <div className="flex flex-col min-h-0 p-3">
        <div className="text-sm font-semibold mb-2" style={{ color }}>{title}</div>
        <input
          value={q[k]}
          onChange={e => setQ(prev => ({ ...prev, [k]: e.target.value }))}
          placeholder="搜尋名字或別名"
          className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-sm"
        />
        <div className="flex gap-1 mt-2 text-xs">
          {([['all', '全部'], ['top', '訊息量前 20'], ['labeled', '有標註關係'], ['unknown', '已停用帳號']] as const).map(([c, t]) => (
            <button
              key={c}
              type="button"
              onClick={() => setCat(prev => ({ ...prev, [k]: c }))}
              className={`px-2 py-0.5 rounded-md border border-slate-700 ${cat[k] === c ? 'bg-slate-700' : ''}`}
            >
              {t}
            </button>
          ))}
        </div>
        <div className="mt-2 space-y-1 overflow-y-auto scroll-thin" style={{ maxHeight: '44vh' }}>
          {list.length ? list.map(x => (
            <div
              key={x.name}
              onClick={() => setVal(x.name)}
              className={`row flex items-center gap-2 px-2 py-1.5 rounded-lg cursor-pointer ${curVal === x.name ? 'ring-1 ring-sky-400 bg-sky-500/10' : ''}`}
            >
              <Avatar name={x.name} relation={x.relation} size={28} />
              <div className="min-w-0 flex-1">
                <div className="text-sm text-white truncate">
                  {x.name} <RelChip relation={x.relation} />
                </div>
                <div className="text-[11px] muted truncate">
                  {x.aliases.length ? x.aliases.slice(0, 3).join('、') + '｜' : ''}
                  {x.platforms.map(p => PLATFORM[p] || p).join('・')}｜{x.first} ～ {x.last}
                </div>
              </div>
              <span className="text-[11px] muted whitespace-nowrap">{fmt(x.total)} 則</span>
              <button
                type="button"
                onClick={e => { e.stopPropagation(); openDrawer(x.name); }}
                className="px-1.5 py-0.5 rounded-md border border-slate-700 text-xs"
                title="看聊天紀錄"
              >
                💬
              </button>
            </div>
          )) : (
            <div className="muted text-sm p-3">沒有符合的人</div>
          )}
        </div>
      </div>
    );
  };

  const handleMerge = async () => {
    if (!preview || preview.error) return;
    const finalName = nameChoice === '__custom' ? customName.trim() : nameChoice;
    const r = await post('merge', {
      target: preview.target,
      source: preview.source,
      name: finalName,
      force: preview.conflict,
    });
    if (r.status !== 200) {
      setErrMsg(r.error || '失敗 ' + r.status);
      return;
    }
    closeModal();
    clearCache();
    watchJob(r.name, [preview.target, preview.source]);
  };

  const otherName = preview && !preview.error ? (preview.main === preview.target ? preview.source : preview.target) : '';

  return (
    <>
      <div className="text-sm muted mb-3">選兩個人；不管左右，事件較多的會當主節點。不確定是不是同一個人，先按 💬 看聊天紀錄。</div>
      <div className="flex flex-col md:flex-row items-stretch md:items-center gap-2">
        {renderBox('source', '#f59e0b', '人物 A')}
        <div className="text-center muted text-lg">➔</div>
        {renderBox('target', '#38bdf8', '人物 B')}
      </div>
      <div className="mt-3">
        {previewLoading && <div className="muted text-sm">比對中…</div>}
        {!previewLoading && preview?.error && <div className="text-rose-300 text-sm">{preview.error}</div>}
        {!previewLoading && preview && !preview.error && (
          <div className="panel2 p-3">
            {preview.conflict && (
              <div className="text-sm text-amber-300 mb-2">⚠ 這兩個人之前被確認為「不同的人」。確定是同一人再合併。</div>
            )}
            <div className="flex flex-wrap items-center gap-2 text-sm">
              合併後的名字：
              <label>
                <input
                  type="radio"
                  name="mg-name"
                  checked={nameChoice === preview.main}
                  onChange={() => setNameChoice(preview.main)}
                />{' '}
                {preview.main}
              </label>
              <label className="ml-2">
                <input
                  type="radio"
                  name="mg-name"
                  checked={nameChoice === otherName}
                  onChange={() => setNameChoice(otherName)}
                />{' '}
                {otherName}
              </label>
              <label className="ml-2">
                <input
                  type="radio"
                  name="mg-name"
                  checked={nameChoice === '__custom'}
                  onChange={() => setNameChoice('__custom')}
                />{' '}
                其他：
              </label>
              <input
                value={customName}
                onChange={e => setCustomName(e.target.value)}
                onFocus={() => setNameChoice('__custom')}
                className="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 w-32"
              />
              <span className="ml-auto flex gap-2 items-center">
                {errMsg && <span className="text-sm text-rose-300">{errMsg}</span>}
                <button type="button" onClick={handleMerge} className="px-4 py-1.5 rounded-lg bg-sky-500 text-slate-900 text-sm font-medium">
                  確定合併
                </button>
              </span>
            </div>
            <div className="mt-2 text-xs muted">
              主節點是事件較多的 <span className="text-white">{preview.main}</span>（{fmt(preview.events[preview.main])} 對 {fmt(preview.events[otherName])} 個事件），關係標註以它為主、時期合在一起；之後會自動重跑關係整理。{' '}
              <details className="inline">
                <summary className="inline text-sky-300 cursor-pointer">看兩邊的帳號</summary>
                <div className="grid md:grid-cols-2 gap-3 mt-2">
                  <div>
                    <div className="text-white mb-1">{preview.source}</div>
                    <AccountTable accounts={preview.source_accounts || []} />
                  </div>
                  <div>
                    <div className="text-white mb-1">{preview.target}</div>
                    <AccountTable accounts={preview.target_accounts || []} />
                  </div>
                </div>
              </details>
            </div>
          </div>
        )}
      </div>
      <div className="grid md:grid-cols-2 gap-2 mt-3 panel2 p-0 divide-y md:divide-y-0 md:divide-x divide-slate-800">
        {renderSide('source', '#f59e0b', '① 選第一個人')}
        {renderSide('target', '#38bdf8', '② 選第二個人')}
      </div>
    </>
  );
}

export function SplitModal({ personName }: { personName: string }) {
  const { closeModal, watchJob } = useApp();
  const [accounts, setAccounts] = useState<AccountItem[]>([]);
  const [persons, setPersons] = useState<PersonSummary[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [newName, setNewName] = useState('');
  const [errMsg, setErrMsg] = useState('');

  useEffect(() => {
    Promise.all([
      api<{ accounts: AccountItem[] }>('person_accounts?name=' + encodeURIComponent(personName)),
      api<{ persons: PersonSummary[] }>('persons'),
    ]).then(([a, p]) => {
      setAccounts(a.accounts || []);
      setPersons(p.persons || []);
    });
  }, [personName]);

  const toggle = (key: string) => {
    setSelected(prev => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const handleSplit = async () => {
    const r = await post('split', { person: personName, accounts: Array.from(selected), new_name: newName.trim() });
    if (r.status !== 200) {
      setErrMsg(r.error || '失敗 ' + r.status);
      return;
    }
    closeModal();
    clearCache();
    watchJob(personName, [personName]);
  };

  return (
    <>
      <div className="text-sm muted mb-2">勾選「其實不是{personName}」的帳號或對話，它們會移給下面填的人。</div>
      <AccountTable accounts={accounts} selected={selected} onToggle={toggle} />
      <div className="mt-4 text-sm">
        移給：
        <input
          value={newName}
          onChange={e => setNewName(e.target.value)}
          list="sp-list"
          placeholder="新名字，或選一個已經存在的人"
          className="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 w-64"
        />
        <datalist id="sp-list">
          {persons.filter(x => x.name !== personName).map(x => (
            <option key={x.name} value={x.name} />
          ))}
        </datalist>
      </div>
      <div className="mt-3 text-xs muted">拆開後，這兩人會被記成「不同的人」，以後不會被自動合併。</div>
      <div className="mt-4 flex gap-2 justify-end">
        <span className="text-sm text-rose-300 mr-auto">{errMsg}</span>
        <button type="button" onClick={closeModal} className="px-3 py-1.5 rounded-lg border border-slate-700 text-sm">取消</button>
        <button type="button" onClick={handleSplit} className="px-3 py-1.5 rounded-lg bg-sky-500 text-slate-900 text-sm font-medium">確定拆分</button>
      </div>
    </>
  );
}

export function RenameModal({ personName }: { personName: string }) {
  const { closeModal, watchJob } = useApp();
  const [newName, setNewName] = useState(personName);
  const [errMsg, setErrMsg] = useState('');

  const handleRename = async () => {
    const r = await post('rename', { person: personName, new_name: newName.trim() });
    if (r.status !== 200) {
      setErrMsg(r.error || '失敗 ' + r.status);
      return;
    }
    closeModal();
    clearCache();
    watchJob(r.name, [personName]);
  };

  return (
    <>
      <input
        value={newName}
        onChange={e => setNewName(e.target.value)}
        className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm"
      />
      <div className="mt-2 text-xs muted">原本的名字會留著當別名。如果新名字已經是另一個人，請改用「合併」。</div>
      <div className="mt-4 flex gap-2 justify-end">
        <span className="text-sm text-rose-300 mr-auto">{errMsg}</span>
        <button type="button" onClick={closeModal} className="px-3 py-1.5 rounded-lg border border-slate-700 text-sm">取消</button>
        <button type="button" onClick={handleRename} className="px-3 py-1.5 rounded-lg bg-sky-500 text-slate-900 text-sm font-medium">確定</button>
      </div>
    </>
  );
}
