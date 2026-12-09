import React, { useEffect, useRef, useState } from 'react';

interface Msg {
  role: 'user' | 'assistant';
  content: string;
}

const store = {
  get<T>(k: string): T | null {
    try { return JSON.parse(localStorage.getItem(k) || 'null') as T | null; } catch { return null; }
  },
  set(k: string, v: unknown) {
    try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* empty */ }
  },
};

async function postFriend(path: string, body: Record<string, unknown>) {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return r.json();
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

function QuizBubble({ m, owner }: { m: { role: string; content: string }; owner: string }) {
  const lines = String(m.content || '').split('\n').filter(x => x.trim());
  const self = m.role === 'user';
  return (
    <div className={`flex ${self ? 'justify-end' : 'justify-start'}`}>
      <div className="max-w-[80%]">
        {!self && <div className="text-[11px] muted mb-0.5">{owner}</div>}
        {lines.map((l, i) => (
          <div key={i} className={`rounded-2xl px-3 py-1.5 mb-1 text-sm ${self ? 'bg-sky-600/30 text-sky-50' : 'panel2'}`}>
            {l}
          </div>
        ))}
      </div>
    </div>
  );
}

export function FriendApp() {
  const initToken = useRef((() => {
    const fromHash = (window.location.hash.match(/[#&]t=([A-Za-z0-9_-]+)/) || [])[1];
    const token = fromHash || store.get<string>('pdi_friend_token') || '';
    if (fromHash) store.set('pdi_friend_token', fromHash);
    return { token, fromHash };
  })());

  const token = initToken.current.token;
  const storageKey = 'pdi_friend_chat_' + token.slice(0, 8);

  const initSaved = useRef((() => {
    const saved = store.get<{ msgs?: Msg[]; pending?: string | null }>(storageKey);
    return {
      msgs: Array.isArray(saved?.msgs) ? saved!.msgs : [],
      lost: saved?.pending || null,
    };
  })());

  const [fatalError, setFatalError] = useState<string | null>(token ? null : '請用朋友傳給你的專屬連結打開。');
  const [owner, setOwner] = useState('分身');
  const [who, setWho] = useState('');
  const [msgs, setMsgs] = useState<Msg[]>(initSaved.current.msgs);
  const [lost, setLost] = useState<string | null>(initSaved.current.lost);
  const [busy, setBusy] = useState(false);
  const [input, setInput] = useState('');

  const [hasQuiz, setHasQuiz] = useState(false);
  const [quizOn, setQuizOn] = useState(false);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [qz, setQz] = useState<any>(null);
  const [qi, setQi] = useState(0);
  const [qSel, setQSel] = useState<Record<string, string>>({});
  const [qLike, setQLike] = useState<Record<string, number | null>>({});
  const [qCm, setQCm] = useState<Record<string, string>>({});
  const [qzErr, setQzErr] = useState('');
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [qzResult, setQzResult] = useState<any>(null);

  const boxRef = useRef<HTMLDivElement | null>(null);
  const quizRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const avatarChar = (owner || '分').slice(-1);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    (async () => {
      try {
        const j = await postFriend('/api/friend/me', { t: token });
        if (cancelled) return;
        if (!j.ok) {
          setFatalError(j.error || '連結無效');
          return;
        }
        const ownerName = j.owner || 'AI 分身';
        setOwner(ownerName);
        document.title = `跟${ownerName}聊天（AI 分身）`;
        setWho(`嗨 ${j.name}，這是你的專屬聊天室`);
      } catch {
        if (!cancelled) setWho('連線失敗，請稍後再試');
      }
      if (initToken.current.fromHash) {
        window.history.replaceState(null, '', window.location.pathname);
      }
      try {
        const q = await postFriend('/api/friend/quiz', { t: token });
        if (!cancelled && q.ok && (q.items || []).length) setHasQuiz(true);
      } catch { /* empty */ }
      inputRef.current?.focus();
    })();
    return () => { cancelled = true; };
  }, [token]);

  useEffect(() => {
    if (boxRef.current) boxRef.current.scrollTop = boxRef.current.scrollHeight;
  }, [msgs, busy, lost, quizOn]);

  const send = async () => {
    const text = input.trim();
    if (!text || busy) return;
    setInput('');
    setLost(null);
    const nextMsgs: Msg[] = [...msgs, { role: 'user', content: text }];
    setMsgs(nextMsgs);
    setBusy(true);
    store.set(storageKey, { msgs: nextMsgs, pending: text });
    try {
      const j = await postFriend('/api/friend/chat', { t: token, messages: nextMsgs });
      const finalMsgs: Msg[] = [
        ...nextMsgs,
        { role: 'assistant', content: j.ok ? j.reply : '（' + (j.error || '出錯了') + '）' },
      ];
      setMsgs(finalMsgs);
      store.set(storageKey, { msgs: finalMsgs, pending: null });
    } catch {
      const finalMsgs: Msg[] = [...nextMsgs, { role: 'assistant', content: '（連線失敗，可以再送一次）' }];
      setMsgs(finalMsgs);
      store.set(storageKey, { msgs: finalMsgs, pending: null });
    }
    setBusy(false);
  };

  const resetChat = () => {
    if (busy) return;
    setMsgs([]);
    setLost(null);
    store.set(storageKey, { msgs: [], pending: null });
  };

  const openQuizResult = async () => {
    const r = await postFriend('/api/friend/quiz_result', { t: token });
    setQzResult(r);
    if (r.ok && qz) setQz({ ...qz, revealed: true });
    if (quizRef.current) quizRef.current.scrollTop = 0;
  };

  const toggleQuiz = async () => {
    const next = !quizOn;
    setQuizOn(next);
    if (next) {
      setQzErr('');
      const data = await postFriend('/api/friend/quiz', { t: token });
      setQz(data);
      if (data.revealed) {
        const r = await postFriend('/api/friend/quiz_result', { t: token });
        setQzResult(r);
      } else {
        setQzResult(null);
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const first = (data.items || []).findIndex((it: any) => !data.answers?.[it.id]);
        setQi(first < 0 ? 0 : first);
      }
    }
  };

  const submitQuiz = async () => {
    if (!qz) return;
    const it = qz.items[qi];
    const a = qz.answers?.[it.id] || {};
    const pick = qSel[it.id] ?? a.pick;
    if (!pick) return;
    setQzErr('');
    const like = qLike[it.id] !== undefined ? qLike[it.id] : (a.like ?? null);
    const comment = (qCm[it.id] !== undefined ? qCm[it.id] : (a.comment ?? '')).trim();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    let j: any = {};
    try {
      j = await postFriend('/api/friend/quiz_answer', { t: token, id: it.id, pick, like, comment });
    } catch { /* empty */ }
    if (!j.ok) {
      setQzErr(j.error || '送出失敗，再試一次');
      return;
    }
    const nextAnswers = { ...qz.answers, [it.id]: { pick, like, comment } };
    setQz({ ...qz, answers: nextAnswers });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const nextIdx = qz.items.findIndex((x: any, i: number) => i > qi && !nextAnswers[x.id]);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const anyIdx = qz.items.findIndex((x: any) => !nextAnswers[x.id]);
    setQi(nextIdx >= 0 ? nextIdx : anyIdx >= 0 ? anyIdx : qi);
    if (quizRef.current) quizRef.current.scrollTop = 0;
  };

  if (fatalError) {
    return (
      <main className="max-w-2xl mx-auto px-4 py-4 flex flex-col" style={{ height: '100dvh' }}>
        <div className="panel p-6 mt-10 text-center">{fatalError}</div>
      </main>
    );
  }

  const renderQuizContent = () => {
    if (qzResult) {
      if (!qzResult.ok) {
        return <div className="panel2 p-4 text-sm">還沒答完（{qzResult.answered} / {qzResult.total}）。</div>;
      }
      const pct = Math.round((100 * qzResult.correct) / qzResult.total);
      return (
        <>
          <div className="panel2 p-5">
            <div className="text-3xl font-semibold text-white">{qzResult.correct} / {qzResult.total}</div>
            <div className="text-sm mt-1">
              你認出{owner}本人 {pct}%。二選一隨便猜大約 50%；越接近 50%，代表分身越像他。
            </div>
            {qzResult.avg_like && (
              <div className="text-xs muted mt-1">「另一則像不像{owner}」平均 {qzResult.avg_like} 分</div>
            )}
          </div>
          <div className="font-semibold text-white mt-5 mb-2">每題答案</div>
          <div className="space-y-2">
            {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
            {(qzResult.details || []).map((d: any, i: number) => (
              <details key={i} className="panel2 px-4 py-3">
                <summary className="text-sm">
                  <span className={d.correct ? 'text-emerald-300' : 'text-rose-300'}>{d.correct ? '✓' : '✗'}</span>{' '}
                  第 {i + 1} 題｜{d.date}
                </summary>
                <div className="mt-2 space-y-1">
                  {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                  {(d.context || []).slice(-4).map((c: any, ci: number) => <QuizBubble key={ci} m={c} owner={owner} />)}
                  <QuizBubble m={{ role: 'user', content: d.message }} owner={owner} />
                </div>
                <div className="mt-2 space-y-1">
                  {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                  {(d.options || []).map((o: any) => (
                    <div key={o.key} className={`text-sm panel p-2 ${o.source === 'real' ? 'ring-1 ring-emerald-400' : ''}`}>
                      <span className="font-semibold">{o.key}</span>{' '}
                      <span className="chip" style={{ background: '#1e293b', color: '#cbd5e1' }}>
                        {o.source === 'real' ? `${owner}本人` : 'AI 分身'}
                      </span>{' '}
                      {d.pick === o.key && (
                        <span className="chip" style={{ background: '#0c4a6e', color: '#7dd3fc' }}>你選的</span>
                      )}
                      <div className="mt-1"><MultiLine text={o.text} /></div>
                    </div>
                  ))}
                </div>
                {d.comment && <div className="text-xs muted mt-2">你的評語：{d.comment}</div>}
              </details>
            ))}
          </div>
        </>
      );
    }

    if (!qz || !(qz.items || []).length) return <div className="muted text-sm">載入中…</div>;

    const n = qz.items.length;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const done = qz.items.filter((it: any) => qz.answers?.[it.id]).length;
    const it = qz.items[qi];
    const a = qz.answers?.[it.id] || {};
    const sel = qSel[it.id] ?? a.pick;
    const like = qLike[it.id] !== undefined ? qLike[it.id] : a.like;
    const cm = qCm[it.id] !== undefined ? qCm[it.id] : (a.comment ?? '');

    return (
      <>
        <div className="flex items-baseline justify-between gap-3">
          <div className="text-lg font-semibold text-white">猜猜看：哪一則是{owner}本人？</div>
          <span className="text-xs muted whitespace-nowrap">已答 {done} / {n}</span>
        </div>
        <div className="text-xs muted mt-1 leading-relaxed">
          都是你們以前真的聊過的片段。兩則回覆裡，一則是{owner}當時真的回的，另一則是 AI 分身寫的（它只知道那天以前的事）。全部答完才會公布答案。
        </div>
        <div className="panel2 p-4 mt-3">
          <div className="flex flex-wrap items-center gap-2 text-xs muted">
            第 {qi + 1} 題 <span>{it.date}</span>
            {a.pick && <span className="chip" style={{ background: '#064e3b', color: '#6ee7b7' }}>已作答</span>}
          </div>
          <div className="mt-3 space-y-1">
            {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
            {(it.context || []).map((c: any, ci: number) => <QuizBubble key={ci} m={c} owner={owner} />)}
            <QuizBubble m={{ role: 'user', content: it.message }} owner={owner} />
          </div>
          <div className="mt-3 text-xs muted text-right">⋯ 接下來{owner}回了：</div>
        </div>

        <div className="mt-3 space-y-2">
          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
          {(it.options || []).map((o: any) => (
            <button
              key={o.key}
              type="button"
              onClick={() => setQSel(prev => ({ ...prev, [it.id]: o.key }))}
              className={`w-full text-left panel2 p-3 flex gap-3 ${sel === o.key ? 'ring-2 ring-sky-400' : ''}`}
            >
              <span className={`shrink-0 w-7 h-7 rounded-full flex items-center justify-center font-semibold ${sel === o.key ? 'bg-sky-400 text-slate-900' : 'bg-slate-700 text-slate-200'}`}>
                {o.key}
              </span>
              <span className="text-sm space-y-1">
                {String(o.text || '').split('\n').filter(x => x.trim()).map((l, li) => <div key={li}>{l}</div>)}
              </span>
            </button>
          ))}
        </div>

        <div className="panel2 p-4 mt-3 text-sm">
          <div className="muted text-xs mb-2">（選填）另一則像不像{owner}？ 1＝一看就是 AI、5＝很像他</div>
          <div className="flex gap-2">
            {[1, 2, 3, 4, 5].map(v => (
              <button
                key={v}
                type="button"
                onClick={() => setQLike(prev => ({ ...prev, [it.id]: like === v ? null : v }))}
                className={`w-9 h-9 rounded-lg text-sm ${like === v ? 'bg-sky-400 text-slate-900 font-semibold' : 'bg-slate-700 text-slate-200'}`}
              >
                {v}
              </button>
            ))}
          </div>
          <textarea
            rows={2}
            value={cm}
            onChange={e => setQCm(prev => ({ ...prev, [it.id]: e.target.value }))}
            placeholder="（選填）一句評語，例如哪裡不像他"
            className="mt-3 w-full rounded-lg bg-slate-900 border border-slate-700 p-2 text-sm text-white focus:outline-none focus:border-sky-500"
          />
          {qzErr && <div className="text-rose-300 text-xs mt-2">{qzErr}</div>}
          <div className="flex gap-2 mt-3">
            <button
              type="button"
              disabled={!qi}
              onClick={() => { setQi(Math.max(0, qi - 1)); if (quizRef.current) quizRef.current.scrollTop = 0; }}
              className={`px-3 py-2 rounded-lg bg-slate-700 text-sm ${qi ? '' : 'opacity-40'}`}
            >
              上一題
            </button>
            <button
              type="button"
              disabled={qi >= n - 1}
              onClick={() => { setQi(Math.min(n - 1, qi + 1)); if (quizRef.current) quizRef.current.scrollTop = 0; }}
              className={`px-3 py-2 rounded-lg bg-slate-700 text-sm ${qi < n - 1 ? '' : 'opacity-40'}`}
            >
              跳過
            </button>
            <button
              type="button"
              disabled={!sel}
              onClick={submitQuiz}
              className={`ml-auto px-4 py-2 rounded-lg text-sm font-semibold ${sel ? 'bg-sky-400 text-slate-900' : 'bg-slate-700 text-slate-400'}`}
            >
              送出{done >= n ? '' : '並下一題'}
            </button>
          </div>
        </div>

        {done >= n && (
          <div className="panel2 p-4 mt-3 text-sm flex items-center gap-3">
            <span>{n} 題都答完了。看結果之後答案就不能再改。</span>
            <button type="button" onClick={openQuizResult} className="ml-auto shrink-0 px-4 py-2 rounded-lg bg-emerald-400 text-slate-900 font-semibold">
              看結果
            </button>
          </div>
        )}
      </>
    );
  };

  return (
    <main className="max-w-2xl mx-auto px-4 py-4 flex flex-col" style={{ height: '100dvh' }}>
      <header className="flex items-center gap-3 mb-3">
        <span className="w-9 h-9 rounded-full bg-gradient-to-tr from-indigo-500 to-sky-400 flex items-center justify-center font-bold text-white">{avatarChar}</span>
        <div className="flex-1 min-w-0">
          <div className="font-semibold text-white">{owner}（AI 分身）</div>
          <div className="text-xs muted">{who}</div>
        </div>
        {hasQuiz && (
          <button type="button" onClick={toggleQuiz} className="text-xs border border-sky-700 text-sky-300 rounded-lg px-2 py-1 hover:text-white">
            {quizOn ? '回去聊天' : '猜猜看'}
          </button>
        )}
        {!quizOn && msgs.length > 0 && (
          <button type="button" onClick={resetChat} className="text-xs muted border border-slate-700 rounded-lg px-2 py-1 hover:text-white">
            清空對話
          </button>
        )}
      </header>

      {quizOn ? (
        <div ref={quizRef} className="panel flex-1 min-h-0 overflow-y-auto scroll-thin p-4">
          {renderQuizContent()}
        </div>
      ) : (
        <>
          <div className="text-xs muted panel2 px-3 py-2 mb-3 leading-relaxed">
            這是用{owner}以前的聊天紀錄做出來的 AI 分身，不是本人在回。它只記得你們之間的對話和你也在的群組，記錯或亂講請別當真。
            <b className="text-slate-300">對話內容{owner}看得到。</b>
          </div>
          <div className="panel flex-1 flex flex-col min-h-0">
            <div ref={boxRef} className="flex-1 overflow-y-auto scroll-thin p-4 space-y-3">
              {!msgs.length && <div className="muted text-sm text-center py-6">傳個訊息開始聊吧</div>}
              {msgs.map((m, i) =>
                m.role === 'user' ? (
                  <div key={i} className="flex justify-end">
                    <div className="max-w-[85%] rounded-2xl rounded-tr-sm px-4 py-2 text-sm" style={{ background: 'rgba(56,189,248,.18)' }}>
                      <MultiLine text={m.content} />
                    </div>
                  </div>
                ) : (
                  <div key={i} className="flex items-start gap-2">
                    <span className="w-7 h-7 shrink-0 rounded-full bg-gradient-to-tr from-indigo-500 to-sky-400 flex items-center justify-center text-xs font-bold text-white">{avatarChar}</span>
                    <div className="max-w-[85%] panel2 rounded-2xl rounded-tl-sm px-4 py-2 text-sm leading-relaxed">
                      <MultiLine text={m.content} />
                    </div>
                  </div>
                ),
              )}
              {lost && (
                <div className="text-xs text-amber-300 text-center">
                  上次的「{lost.slice(0, 30)}」在回覆前頁面被關掉了，可以再送一次。
                </div>
              )}
              {busy && (
                <div className="muted text-sm flex items-center gap-2">
                  <span className="w-7 h-7 rounded-full bg-slate-700 flex items-center justify-center text-xs">{avatarChar}</span>
                  打字中…
                </div>
              )}
            </div>
            <div className="border-t p-3 flex gap-2 items-end" style={{ borderColor: 'var(--line)' }}>
              <textarea
                ref={inputRef}
                rows={2}
                value={input}
                onChange={e => setInput(e.target.value)}
                onKeyDown={e => {
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    send();
                  }
                }}
                placeholder={`傳訊息給${owner}的分身…（Enter 送出，Shift+Enter 換行）`}
                className="flex-1 resize-none rounded-xl px-3 py-2 text-sm bg-slate-900 border border-slate-700 focus:outline-none focus:border-sky-500"
              />
              <button
                type="button"
                disabled={busy}
                onClick={send}
                className="px-4 py-2 rounded-xl bg-sky-500 text-slate-900 text-sm font-semibold disabled:opacity-40"
              >
                送出
              </button>
            </div>
          </div>
        </>
      )}
    </main>
  );
}
