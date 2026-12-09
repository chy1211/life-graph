import React, { useEffect, useMemo, useState } from 'react';
import { post } from '../lib/api';
import { MR_ORDER } from '../lib/constants';
import { useApp } from '../context/AppContext';

export function ModelsPage() {
  const { triggerRefresh } = useApp();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [d, setD] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [vals, setVals] = useState<Record<string, string[]>>({});
  const [extraOpts, setExtraOpts] = useState<Record<string, { value: string; label: string }[]>>({});
  const [outState, setOutState] = useState<Record<string, { text: string; tone: string }>>({});
  const [saveMsg, setSaveMsg] = useState<Record<string, React.ReactNode>>({});

  const load = async () => {
    setLoading(true);
    const data = await fetch('/api/v2/models', { cache: 'no-store' }).then(r => r.json());
    setD(data);
    const initVals: Record<string, string[]> = {};
    const initExtra: Record<string, { value: string; label: string }[]> = {};
    const known = new Set<string>(data.models || []);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (data.stages || []).forEach((s: any) => {
      const arr = [0, 1, 2, 3].map(i => s.current?.[i] || '');
      initVals[s.key] = arr;
      arr.forEach((v, i) => {
        if (v && !known.has(v)) {
          const k = `${s.key}:${i}`;
          initExtra[k] = [{ value: v, label: `${v}（手動設定）` }];
        }
      });
    });
    setVals(initVals);
    setExtraOpts(initExtra);
    setOutState({});
    setSaveMsg({});
    setLoading(false);
  };

  useEffect(() => {
    load();
  }, []);

  const modelGroups = useMemo(() => {
    if (!d) return [] as [string, string[]][];
    const groups: Record<string, string[]> = {};
    (d.models || []).forEach((m: string) => {
      const g = m.includes('/') ? m.split('/')[0] : 'default';
      (groups[g] ||= []).push(m);
    });
    const rank = (g: string) => {
      const i = MR_ORDER.indexOf(g);
      return i < 0 ? 99 : i;
    };
    return Object.keys(groups)
      .sort((a, b) => rank(a) - rank(b) || a.localeCompare(b))
      .map(g => [g, groups[g]] as [string, string[]]);
  }, [d]);

  if (loading || !d) return <div className="muted text-sm p-6">載入中…</div>;

  const noteOf = (m: string) => (d.notes || {})[(m || '').split('/')[0]] || '';

  const handleSelectChange = (stageKey: string, idx: number, value: string) => {
    setVals(prev => {
      const arr = [...(prev[stageKey] || ['', '', '', ''])];
      arr[idx] = value;
      return { ...prev, [stageKey]: arr };
    });
    setOutState(prev => ({
      ...prev,
      [`${stageKey}:${idx}`]: { text: noteOf(value), tone: 'muted' },
    }));
  };

  const handleManual = (stageKey: string, idx: number) => {
    const cur = vals[stageKey]?.[idx] || '';
    const v = (window.prompt('輸入 provider/model ID（例如 openai/gpt-4o-mini 或 ollama/llama3.1）：', cur) || '').trim();
    if (!v) return;
    const k = `${stageKey}:${idx}`;
    setExtraOpts(prev => {
      const list = prev[k] || [];
      if (list.some(o => o.value === v)) return prev;
      return { ...prev, [k]: [{ value: v, label: `${v}（手動輸入）` }, ...list] };
    });
    handleSelectChange(stageKey, idx, v);
  };

  const handleTest = async (stageKey: string, idx: number) => {
    const model = (vals[stageKey]?.[idx] || '').trim();
    if (!model) return;
    const k = `${stageKey}:${idx}`;
    setOutState(prev => ({ ...prev, [k]: { text: '測試中…', tone: 'muted' } }));
    const r = await post('model_test', { model });
    setOutState(prev => ({
      ...prev,
      [k]: {
        text: r.ok ? `✓ ${r.seconds} 秒：${r.text}` : `✗ ${r.seconds ?? ''} 秒：${r.error || '失敗'}`,
        tone: r.ok ? 'text-emerald-300' : 'text-rose-300',
      },
    }));
  };

  const handleSave = async (stageKey: string) => {
    setSaveMsg(prev => ({ ...prev, [stageKey]: '儲存中…' }));
    const models = (vals[stageKey] || []).map(x => x.trim()).filter(Boolean);
    const r = await post('model_save', { stage: stageKey, models });
    setSaveMsg(prev => ({
      ...prev,
      [stageKey]: r.ok ? (
        <span className="text-emerald-300">已儲存：{(r.current || []).join(' → ')}</span>
      ) : (
        <span className="text-rose-300">{r.error || '儲存失敗'}</span>
      ),
    }));
  };

  const handleReset = async (stageKey: string) => {
    const r = await post('model_reset', { stage: stageKey });
    if (r.ok) {
      load();
      triggerRefresh(true);
    }
  };

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const groups = [...new Set((d.stages || []).map((s: any) => s.group))] as string[];

  return (
    <>
      <div className="flex items-baseline justify-between flex-wrap gap-2 mb-3">
        <h1 className="text-lg font-semibold text-white">模型設定</h1>
        <span className="text-xs muted">每個流程照順序試，第一順位失敗才換備援</span>
      </div>

      <div className="panel p-3 text-sm mb-3 flex flex-wrap items-center gap-3">
        <span>
          🔌{' '}
          {d.error ? (
            <span className="text-rose-300">讀取模型清單失敗</span>
          ) : (
            <>
              剛剛（{d.fetched_at}）從 config.yaml 供應商讀取到{' '}
              <b className="text-white">{(d.models || []).length}</b> 個模型
            </>
          )}
        </span>
        <button type="button" onClick={load} className="px-3 py-1 rounded-lg bg-slate-700 text-xs">重新讀取</button>
      </div>

      {d.error && <div className="panel p-3 text-rose-300 text-sm mb-3">{d.error}</div>}

      <div className="panel p-3 text-xs muted mb-3 leading-6">
        {Object.entries(d.notes || {}).map(([k, v]) => (
          <span key={k} className="mr-2">
            <b className="text-slate-300">{k}/</b> {String(v)}
          </span>
        ))}
        <br />
        設定會寫入 data/processed/model_routes_v2.json，並同時套用於 Web 分身對話與 CLI 萃取管線。
      </div>

      {groups.map(g => (
        <div key={g} className="mt-4">
          <div className="text-sm font-semibold text-white mb-2">{g}</div>
          <div className="space-y-2">
            {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
            {(d.stages || []).filter((s: any) => s.group === g).map((s: any) => (
              <div key={s.key} className="panel2 p-3" id={`mr-${s.key}`}>
                <div className="flex flex-wrap items-baseline gap-2">
                  <div className="text-white text-sm font-semibold">{s.step}</div>
                  {s.custom ? (
                    <span className="chip" style={{ background: '#0c4a6e55', color: '#7dd3fc' }}>自訂</span>
                  ) : (
                    <span className="chip" style={{ background: '#1e293b', color: '#94a3b8' }}>預設</span>
                  )}
                  <div className="text-xs muted">{s.help}</div>
                </div>
                <div className="mt-2 space-y-1">
                  {[0, 1, 2, 3].map(i => {
                    const k = `${s.key}:${i}`;
                    const curVal = vals[s.key]?.[i] || '';
                    const out = outState[k] || { text: noteOf(curVal), tone: 'muted' };
                    return (
                      <div key={i} className="flex flex-wrap items-center gap-2 text-sm">
                        <span className="text-xs muted w-16">{i ? `備援 ${i}` : '第一順位'}</span>
                        <select
                          value={curVal}
                          onChange={e => handleSelectChange(s.key, i, e.target.value)}
                          className="mr-in bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 w-80"
                        >
                          {(extraOpts[k] || []).map(o => (
                            <option key={o.value} value={o.value}>{o.label}</option>
                          ))}
                          <option value="">（空白）</option>
                          {modelGroups.map(([mg, ms]) => (
                            <optgroup
                              key={mg}
                              label={`${mg}（${ms.length}）${d.notes?.[mg] ? '— ' + d.notes[mg] : ''}`}
                            >
                              {ms.map(m => <option key={m} value={m}>{m}</option>)}
                            </optgroup>
                          ))}
                        </select>
                        <button type="button" onClick={() => handleManual(s.key, i)} className="text-xs muted" title="輸入清單上沒有的模型 ID">
                          ✎ 手動輸入
                        </button>
                        <button type="button" onClick={() => handleTest(s.key, i)} className="text-xs text-sky-300">
                          測試
                        </button>
                        <span className={`text-xs ${out.tone}`}>{out.text}</span>
                      </div>
                    );
                  })}
                </div>
                <div className="flex items-center gap-2 mt-2">
                  <button type="button" onClick={() => handleSave(s.key)} className="px-3 py-1 rounded-lg bg-sky-500 text-slate-900 text-sm font-medium">
                    儲存
                  </button>
                  {s.custom && (
                    <button type="button" onClick={() => handleReset(s.key)} className="px-3 py-1 rounded-lg bg-slate-700 text-sm">
                      恢復預設
                    </button>
                  )}
                  <span className="text-xs">{saveMsg[s.key]}</span>
                </div>
                <div className="text-[11px] muted mt-1">預設：{(s.default || []).join(' → ')}</div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </>
  );
}
