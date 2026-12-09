import React, { useEffect, useState } from 'react';
import { api, PersonSummary, post } from '../lib/api';
import { copyText, personLink } from '../lib/format';
import { useApp } from '../context/AppContext';

function fullFriendUrl(url: string): string {
  if (!url) return '';
  return url.startsWith('/') ? `${window.location.origin}${url}` : url;
}

function MultiLine({ text }: { text: string }) {
  const lines = String(text ?? '').split('\n');
  return (
    <>
      {lines.map((l, i) => (
        <React.Fragment key={i}>{i > 0 && <br />}{l}</React.Fragment>
      ))}
    </>
  );
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function FriendLogModal({ person, token }: { person: string; token: string }) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [turns, setTurns] = useState<any[] | null>(null);
  const [editingLine, setEditingLine] = useState<number | null>(null);
  const [editText, setEditText] = useState('');
  const [editErr, setEditErr] = useState('');

  useEffect(() => {
    fetch('/api/v2/friend_log?person=' + encodeURIComponent(person), { cache: 'no-store' })
      .then(r => {
        if (r.status === 401) { location.href = '/login'; return null; }
        return r.json();
      })
      .then(d => { if (d) setTurns(d.turns || []); });
  }, [person]);

  if (!turns) return <div className="muted text-sm">載入中…</div>;
  if (!turns.length) return <div className="muted text-sm">還沒有對話。</div>;

  const saveFix = async (line: number) => {
    const text = editText.trim();
    if (!text) return;
    setEditErr('');
    const j = await post('friend_correct', { line, text });
    if (!j.ok) {
      setEditErr(j.error || '失敗');
      return;
    }
    setTurns(prev =>
      (prev || []).map(t => (t.line === line ? { ...t, correct: text, correct_id: j.id } : t)),
    );
    setEditingLine(null);
  };

  const deleteFix = async (id: string) => {
    if (!window.confirm('刪掉這筆糾正？分身之後就不會再參考它。')) return;
    const j = await post('friend_correct_delete', { id });
    if (!j.ok) {
      window.alert(j.error || '失敗');
      return;
    }
    setTurns(prev =>
      (prev || []).map(t => (t.correct_id === id ? { ...t, correct: '', correct_id: '' } : t)),
    );
  };

  return (
    <>
      {turns.map(t => (
        <div key={t.line} className="space-y-1 py-3 border-t" style={{ borderColor: 'var(--line)' }}>
          <div className="text-xs muted">
            {t.time}{t.token !== token ? '（另一個連結）' : ''}
          </div>
          <div className="flex justify-end">
            <div className="max-w-[85%] rounded-2xl px-3 py-1.5 text-sm" style={{ background: 'rgba(56,189,248,.18)' }}>
              <MultiLine text={t.message} />
            </div>
          </div>
          <div className="panel2 max-w-[85%] rounded-2xl px-3 py-1.5 text-sm">
            <MultiLine text={t.reply} />
          </div>
          <div>
            {editingLine === t.line ? (
              <div className="max-w-[85%]">
                <textarea
                  rows={2}
                  autoFocus
                  value={editText}
                  onChange={e => setEditText(e.target.value)}
                  className="w-full rounded-lg px-3 py-1.5 text-sm bg-slate-900 border border-slate-700 focus:outline-none focus:border-sky-500"
                  placeholder="寫下你本人平常會怎麼回…"
                />
                <div className="flex gap-2 items-center mt-1">
                  <button type="button" onClick={() => saveFix(t.line)} className="px-3 py-1 rounded-lg bg-sky-500 text-slate-900 text-xs font-semibold">存</button>
                  <button type="button" onClick={() => setEditingLine(null)} className="text-xs muted hover:text-white">取消</button>
                  {editErr && <span className="text-xs text-rose-300">{editErr}</span>}
                </div>
              </div>
            ) : t.correct ? (
              <div className="max-w-[85%] rounded-2xl px-3 py-1.5 text-sm border border-emerald-700">
                <div className="text-xs text-emerald-300 mb-0.5">你會回：</div>
                <MultiLine text={t.correct} />
                <div className="text-right">
                  <button
                    type="button"
                    onClick={() => { setEditingLine(t.line); setEditText(t.correct || ''); setEditErr(''); }}
                    className="text-xs muted hover:text-white"
                  >
                    改
                  </button>
                  <button
                    type="button"
                    onClick={() => deleteFix(t.correct_id)}
                    className="text-xs text-rose-300 hover:text-white ml-2"
                  >
                    刪掉
                  </button>
                </div>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => { setEditingLine(t.line); setEditText(''); setEditErr(''); }}
                className="text-xs px-2 py-1 rounded-lg border border-slate-700 muted hover:text-white"
              >
                不像我？寫下你會怎麼回
              </button>
            )}
          </div>
          {(t.sources || []).length > 0 && (
            <details className="text-xs muted">
              <summary>參考的事件（{t.sources.length}）</summary>
              {t.sources.map((s: string, si: number) => <div key={si}>{s}</div>)}
            </details>
          )}
        </div>
      ))}
    </>
  );
}

function QuizReviewModal({ person }: { person: string }) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [items, setItems] = useState<any[] | null>(null);

  useEffect(() => {
    fetch('/api/v2/friend_quiz_review?person=' + encodeURIComponent(person), { cache: 'no-store' })
      .then(r => {
        if (r.status === 401) { location.href = '/login'; return null; }
        return r.json();
      })
      .then(d => { if (d) setItems(d.items || []); });
  }, [person]);

  if (!items) return <div className="muted text-sm">載入中…</div>;
  if (!items.length) return <div className="muted text-sm">沒有題目。</div>;

  return (
    <>
      {items.map((it, k) => (
        <div key={k} className="py-3 border-t space-y-1" style={{ borderColor: 'var(--line)' }}>
          <div className="text-xs muted">
            第 {k + 1} 題｜{it.date}｜
            {it.answered ? (
              it.correct ? <span className="text-rose-300">被猜中</span> : <span className="text-emerald-300">騙過他了</span>
            ) : (
              '還沒答'
            )}
          </div>
          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
          {(it.context || []).map((c: any, ci: number) => (
            <div key={ci} className="text-xs muted">
              {c.role === 'user' ? person : '你'}：<MultiLine text={c.content} />
            </div>
          ))}
          <div className="text-sm">{person}：<MultiLine text={it.message} /></div>
          <div className="grid sm:grid-cols-2 gap-2 mt-1">
            <div className="panel2 p-2 text-sm">
              <div className="text-xs text-emerald-300 mb-0.5">你本人</div>
              <MultiLine text={it.real} />
            </div>
            <div className="panel2 p-2 text-sm">
              <div className="text-xs text-sky-300 mb-0.5">分身</div>
              <MultiLine text={it.ai} />
            </div>
          </div>
          {(it.like || it.comment) && (
            <div className="text-xs muted">
              {it.like ? `分身像不像你：${it.like} / 5` : ''}
              {it.like && it.comment ? '｜' : ''}
              {it.comment ? '評語：' + it.comment : ''}
            </div>
          )}
        </div>
      ))}
    </>
  );
}

export function FriendsPage() {
  const { openModal, modules } = useApp();
  const [persons, setPersons] = useState<PersonSummary[]>([]);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [personInput, setPersonInput] = useState('');
  const [noteInput, setNoteInput] = useState('');
  const [newLink, setNewLink] = useState<{ person: string; url: string } | null>(null);
  const [createErr, setCreateErr] = useState('');
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const loadFriends = async () => {
    const r = await fetch('/api/v2/friends', { cache: 'no-store' });
    if (r.status === 401) {
      location.href = '/login';
      return null;
    }
    return r.json();
  };

  useEffect(() => {
    if (modules.friends === false) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    Promise.all([api<{ persons: PersonSummary[] }>('persons'), loadFriends()]).then(([p, d]) => {
      if (cancelled) return;
      setPersons(p.persons || []);
      setData(d);
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [modules.friends]);

  const hasBuilding = data && Object.values(data.quiz || {}).some((q: unknown) => (q as { building?: boolean })?.building);
  useEffect(() => {
    if (!hasBuilding) return;
    const timer = setInterval(async () => {
      const d = await loadFriends();
      if (d) setData(d);
    }, 8000);
    return () => clearInterval(timer);
  }, [hasBuilding]);

  const handleCopy = (url: string, key: string) => {
    copyText(fullFriendUrl(url), () => {
      setCopiedId(key);
      setTimeout(() => setCopiedId(prev => (prev === key ? null : prev)), 1200);
    });
  };

  const handleCreate = async () => {
    const person = personInput.trim();
    const note = noteInput.trim();
    if (!person) return;
    setCreateErr('');
    const j = await post('friend_link', { person, note });
    if (!j.ok) {
      setCreateErr(j.error || '失敗');
      return;
    }
    setNewLink({ person: j.person, url: fullFriendUrl(j.url) });
    const d = await loadFriends();
    if (d) setData(d);
  };

  const handleRevoke = async (person: string, token: string) => {
    if (!window.confirm(`停用給 ${person} 的連結？停用後他就不能再用這個連結聊天。`)) return;
    const j = await post('friend_revoke', { token });
    if (!j.ok) {
      window.alert(j.error || '失敗');
      return;
    }
    const d = await loadFriends();
    if (d) setData(d);
  };

  const handleQuizBuild = async (person: string) => {
    if (!window.confirm(`從你跟 ${person} 的私訊抽 10 段舊對話，讓分身也回一次，給他猜哪句是你本人。重出會清掉之前的分數。開始？`)) return;
    const j = await post('friend_quiz_build', { person });
    if (!j.ok) {
      window.alert(j.error || '失敗');
      return;
    }
    const d = await loadFriends();
    if (d) setData(d);
  };

  if (modules.friends === false) {
    return (
      <div className="panel p-6 text-sm muted">
        朋友聊天與盲測模組尚未啟用。若要開啟，請在 <code className="text-white">config.yaml</code> 設定{' '}
        <code className="text-white">optional.friend_chat.enabled: true</code> 後重新整理頁面。
      </div>
    );
  }
  if (loading || !data) return <div className="muted text-sm p-6">載入中…</div>;
  if (data.error) return <div className="panel p-6 muted text-sm">{data.error}</div>;

  return (
    <>
      <h1 className="text-lg font-semibold text-white mb-1">朋友聊天</h1>
      <p className="muted text-sm mb-4">
        幫朋友開專屬連結跟你的 AI 分身聊天與玩盲測，分身只知道你們之間的對話。分身講錯近況，到{' '}
        <a href="#/status" className="text-sky-300 hover:text-white">我的現況</a> 補一行。
      </p>

      <div className="panel p-4 mb-4">
        <div className="font-semibold text-white mb-2 text-sm">開新連結</div>
        <div className="flex flex-wrap gap-2 items-center">
          <input
            value={personInput}
            onChange={e => setPersonInput(e.target.value)}
            list="fl-names"
            placeholder="朋友名字（從人物清單選）"
            className="rounded-lg px-3 py-1.5 text-sm bg-slate-900 border border-slate-700 focus:outline-none focus:border-sky-500 w-56"
          />
          <datalist id="fl-names">
            {persons.filter(p => !p.unknown).map(p => <option key={p.name} value={p.name} />)}
          </datalist>
          <input
            value={noteInput}
            onChange={e => setNoteInput(e.target.value)}
            placeholder="備註（可不填）"
            className="rounded-lg px-3 py-1.5 text-sm bg-slate-900 border border-slate-700 focus:outline-none focus:border-sky-500 w-48"
          />
          <button type="button" onClick={handleCreate} className="px-3 py-1.5 rounded-lg bg-sky-500 text-slate-900 text-sm font-semibold">
            產生連結
          </button>
        </div>
        <div className="mt-3 text-sm">
          {createErr && <span className="text-rose-300">{createErr}</span>}
          {newLink && (
            <div className="panel2 p-3">
              <div className="text-xs muted mb-1">給 {newLink.person} 的連結（私訊傳給他）：</div>
              <div className="flex gap-2 items-center">
                <code className="text-xs break-all flex-1">{newLink.url}</code>
                <button
                  type="button"
                  onClick={() => handleCopy(newLink.url, 'new')}
                  className="text-xs px-2 py-1 rounded-lg bg-sky-500 text-slate-900 font-semibold"
                >
                  {copiedId === 'new' ? '已複製' : '複製'}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="panel p-4 overflow-x-auto">
        {(data.links || []).length ? (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-xs muted text-left">
                <th className="pb-2 pr-3 font-normal">朋友</th>
                <th className="pb-2 pr-3 font-normal" title="朋友在聊天頁「猜猜看」分辨哪句是你本人；猜中越少＝分身越像">盲測</th>
                <th className="pb-2 pr-3 font-normal">建立</th>
                <th className="pb-2 pr-3 font-normal">對話</th>
                <th className="pb-2 pr-3 font-normal">狀態</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
              {data.links.map((x: any, i: number) => {
                const q = data.quiz?.[x.person];
                return (
                  <tr key={x.token || i} className="row border-t" style={{ borderColor: 'var(--line)' }}>
                    <td className="py-2 pr-3">
                      <a href={personLink(x.person)} className="text-white hover:text-sky-300">{x.person}</a>
                      {x.note && <div className="text-xs muted">{x.note}</div>}
                    </td>
                    <td className="py-2 pr-3 text-xs whitespace-nowrap">
                      {q && q.building ? (
                        <span className="text-amber-300">產生中…（約 1–2 分鐘）</span>
                      ) : !q || !q.items ? (
                        <button type="button" onClick={() => handleQuizBuild(x.person)} className="text-xs px-2 py-1 rounded-lg border border-slate-700 hover:text-white">
                          產生盲測題
                        </button>
                      ) : (
                        <>
                          {!q.answered
                            ? '朋友還沒答'
                            : q.revealed
                              ? `猜中 ${q.correct}/${q.answered}`
                              : `作答中（${q.answered}/${q.items}，目前猜中 ${q.correct}）`}
                          <div className="muted">{q.items} 題</div>
                          <button
                            type="button"
                            onClick={() => openModal(`${x.person} 的盲測題`, <QuizReviewModal person={x.person} />, true)}
                            className="text-xs px-2 py-1 rounded-lg border border-slate-700 hover:text-white mr-1"
                          >
                            看題目
                          </button>
                          <button
                            type="button"
                            onClick={() => handleQuizBuild(x.person)}
                            className="text-xs px-2 py-1 rounded-lg border border-slate-700 hover:text-white"
                          >
                            重出
                          </button>
                        </>
                      )}
                    </td>
                    <td className="py-2 pr-3 text-xs muted whitespace-nowrap">{x.created}</td>
                    <td className="py-2 pr-3 text-xs whitespace-nowrap">
                      {x.messages} 則
                      {x.last_used && <div className="muted">{x.last_used.slice(0, 16)}</div>}
                    </td>
                    <td className="py-2 pr-3 text-xs">
                      {x.revoked ? <span className="text-rose-300">已停用</span> : <span className="text-emerald-300">可用</span>}
                    </td>
                    <td className="py-2 text-right whitespace-nowrap space-x-1">
                      {!x.revoked && (
                        <button
                          type="button"
                          onClick={() => handleCopy(x.url, x.token)}
                          className="text-xs px-2 py-1 rounded-lg border border-slate-700 hover:text-white"
                        >
                          {copiedId === x.token ? '已複製' : '複製連結'}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => openModal(`${x.person} 的對話`, <FriendLogModal person={x.person} token={x.token} />, true)}
                        className="text-xs px-2 py-1 rounded-lg border border-slate-700 hover:text-white"
                      >
                        看對話
                      </button>
                      {!x.revoked && (
                        <button
                          type="button"
                          onClick={() => handleRevoke(x.person, x.token)}
                          className="text-xs px-2 py-1 rounded-lg border border-rose-900 text-rose-300 hover:text-white"
                        >
                          停用
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <div className="muted text-sm">還沒有開過連結。</div>
        )}
      </div>
    </>
  );
}
