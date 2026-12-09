import React, { useEffect, useState } from 'react';
import { post } from '../lib/api';

export function StatusPage() {
  const [loading, setLoading] = useState(true);
  const [text, setText] = useState('');
  const [stMsg, setStMsg] = useState<React.ReactNode>('');
  const [recentText, setRecentText] = useState('');
  const [recentUntil, setRecentUntil] = useState('');
  const [rcMsg, setRcMsg] = useState<React.ReactNode>('');
  const [drafting, setDrafting] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetch('/api/v2/self_status', { cache: 'no-store' })
      .then(r => {
        if (r.status === 401) {
          location.href = '/login';
          return null;
        }
        return r.json();
      })
      .then(d => {
        if (cancelled || !d) return;
        setText(d.text || '');
        setStMsg(d.updated ? '上次儲存：' + d.updated : '還沒有內容');
        setRecentText(d.recent?.text || '');
        setRecentUntil(d.recent?.until || '');
        setRcMsg(
          d.recent?.saved
            ? `上次儲存：${d.recent.saved}${d.recent.until ? `（資料到 ${d.recent.until}）` : ''}`
            : '還沒有儲存過',
        );
        setLoading(false);
      });
    return () => { cancelled = true; };
  }, []);

  const handleStatusSave = async () => {
    setStMsg('儲存中…');
    try {
      const j = await post('self_status', { text });
      if (!j.ok) {
        setStMsg(<span className="text-rose-300">{j.error || '儲存失敗'}</span>);
        return;
      }
      setStMsg(
        j.unchanged ? '沒有改動' : (
          <>
            <span className="text-emerald-300">已儲存</span>（{j.updated}）
          </>
        ),
      );
    } catch (e) {
      setStMsg(<span className="text-rose-300">儲存失敗：{e instanceof Error ? e.message : String(e)}</span>);
    }
  };

  const handleRecentDraft = async () => {
    if (recentText.trim() && !window.confirm('草稿會蓋掉框裡現在的文字（還沒儲存前不會生效）。繼續？')) return;
    setDrafting(true);
    setRcMsg('AI 整理中…（約半分鐘）');
    try {
      const j = await post('self_recent_draft', {});
      if (!j.ok) {
        setRcMsg(<span className="text-rose-300">{j.error || '失敗'}</span>);
        return;
      }
      setRecentText(j.draft || '');
      setRecentUntil(j.until || '');
      setRcMsg(
        <span className="text-amber-300">
          草稿（{j.from}～{j.until} 的訊息），還沒生效：看過、改好再按儲存
        </span>,
      );
    } catch (e) {
      setRcMsg(<span className="text-rose-300">失敗：{e instanceof Error ? e.message : String(e)}</span>);
    } finally {
      setDrafting(false);
    }
  };

  const handleRecentSave = async () => {
    const j = await post('self_recent', { text: recentText, until: recentUntil });
    if (!j.ok) {
      setRcMsg(<span className="text-rose-300">{j.error || '儲存失敗'}</span>);
      return;
    }
    setRcMsg(
      <>
        <span className="text-emerald-300">已儲存</span>（{j.saved}{j.until ? `，資料到 ${j.until}` : ''}）
      </>,
    );
  };

  if (loading) return <div className="muted text-sm p-6">載入中…</div>;

  return (
    <>
      <h1 className="text-lg font-semibold text-white mb-1">我的現況</h1>
      <p className="muted text-sm mb-4">分身每次聊天都會看到這裡，當成事實。寫朋友知道、分身卻會講錯的事，一行一件。</p>
      <div className="panel p-4">
        <textarea
          rows={14}
          spellCheck={false}
          value={text}
          onChange={e => setText(e.target.value)}
          className="w-full rounded-lg px-3 py-2 text-sm leading-relaxed bg-slate-900 border border-slate-700 focus:outline-none focus:border-sky-500"
        />
        <div className="flex flex-wrap gap-3 items-center mt-3">
          <button type="button" onClick={handleStatusSave} className="px-3 py-1.5 rounded-lg bg-sky-500 text-slate-900 text-sm font-semibold">
            儲存
          </button>
          <span className="text-xs muted">{stMsg}</span>
        </div>
        <p className="text-xs muted mt-3">存了就生效；舊版本會保留在伺服器上。</p>
      </div>

      <h2 className="text-base font-semibold text-white mt-6 mb-1">最近近況</h2>
      <p className="muted text-sm mb-3">
        朋友問「最近在幹嘛」時用。AI 會讀你最近三週<b>自己傳的訊息</b>整理草稿，改好再儲存。
      </p>
      <div className="panel p-4">
        <textarea
          rows={10}
          spellCheck={false}
          value={recentText}
          onChange={e => setRecentText(e.target.value)}
          placeholder="還沒有近況。可以自己寫，或讓 AI 整理草稿。"
          className="w-full rounded-lg px-3 py-2 text-sm leading-relaxed bg-slate-900 border border-slate-700 focus:outline-none focus:border-sky-500"
        />
        <div className="flex flex-wrap gap-3 items-center mt-3">
          <button
            type="button"
            disabled={drafting}
            onClick={handleRecentDraft}
            className="px-3 py-1.5 rounded-lg border border-slate-700 text-sm hover:text-white disabled:opacity-40"
          >
            讓 AI 整理草稿
          </button>
          <button type="button" onClick={handleRecentSave} className="px-3 py-1.5 rounded-lg bg-sky-500 text-slate-900 text-sm font-semibold">
            儲存
          </button>
          <span className="text-xs muted">{rcMsg}</span>
        </div>
      </div>
    </>
  );
}
