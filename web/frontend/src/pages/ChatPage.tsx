import React, { useEffect, useRef, useState } from 'react';
import { useApp } from '../context/AppContext';

function FormattedChatText({ text }: { text: string }) {
  const lines = String(text ?? '').split('\n');
  return (
    <>
      {lines.map((line, li) => {
        const parts = line.split(/\*\*(.+?)\*\*/g);
        return (
          <React.Fragment key={li}>
            {li > 0 && <br />}
            {parts.map((part, pi) => (pi % 2 === 1 ? <b key={pi}>{part}</b> : <React.Fragment key={pi}>{part}</React.Fragment>))}
          </React.Fragment>
        );
      })}
    </>
  );
}

export function ChatPage() {
  const { owner, chatMsgs, chatPending, chatLost, sendMirrorChat, resetMirrorChat } = useApp();
  const [input, setInput] = useState('');
  const boxRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const badgeChar = [...(owner || '我')][0];

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    if (boxRef.current) boxRef.current.scrollTop = boxRef.current.scrollHeight;
  }, [chatMsgs, chatPending, chatLost]);

  const handleSend = () => {
    const val = input.trim();
    if (!val || chatPending) return;
    setInput('');
    sendMirrorChat(val);
  };

  return (
    <>
      <div className="flex items-center gap-3 mb-3">
        <h1 className="text-lg font-semibold text-white">跟鏡像對話</h1>
        <button
          type="button"
          onClick={resetMirrorChat}
          className="ml-auto text-xs muted border border-slate-700 rounded-lg px-2 py-1 hover:text-white"
        >
          開新對話
        </button>
      </div>
      <div className="panel flex flex-col" style={{ height: 'calc(100vh - 200px)', minHeight: '360px' }}>
        <div ref={boxRef} id="mc-box" className="flex-1 overflow-y-auto scroll-thin p-4 space-y-3">
          {!chatMsgs.length && (
            <div className="muted text-sm text-center py-6">
              跟自己的鏡像聊天。<br />對話只存在這個瀏覽器裡。
            </div>
          )}
          {chatMsgs.map((m, i) => {
            if (m.role === 'user') {
              return (
                <div key={i} className="flex justify-end">
                  <div className="max-w-[85%] rounded-2xl rounded-tr-sm px-4 py-2 text-sm" style={{ background: 'rgba(56,189,248,.18)' }}>
                    <FormattedChatText text={m.content} />
                  </div>
                </div>
              );
            }
            const src = (m.mem || '').split('\n').filter(l => l.startsWith('- ')).map(l => l.slice(2));
            return (
              <div key={i} className="flex items-start gap-2">
                <span className="w-7 h-7 shrink-0 rounded-full bg-gradient-to-tr from-indigo-500 to-sky-400 flex items-center justify-center text-xs font-bold text-white">{badgeChar}</span>
                <div className="max-w-[85%] space-y-1">
                  <div className="panel2 rounded-2xl rounded-tl-sm px-4 py-2 text-sm leading-relaxed">
                    <FormattedChatText text={m.content} />
                  </div>
                  {src.length > 0 && (
                    <details className="text-xs muted">
                      <summary>🧠 這次參考的事件與查詢</summary>
                      <div className="panel2 mt-1 p-2 max-h-60 overflow-y-auto scroll-thin">
                        {src.map((s, si) => <div key={si} className="py-0.5">{s}</div>)}
                      </div>
                    </details>
                  )}
                </div>
              </div>
            );
          })}
          {chatLost && (
            <div className="text-xs text-amber-300 text-center">
              上次送出的「{chatLost.slice(0, 30)}」在回覆前頁面被關掉了，沒有收到回覆，可以再送一次。
            </div>
          )}
          {chatPending && (
            <div className="flex items-center gap-2 muted text-sm">
              <span className="w-7 h-7 rounded-full bg-slate-700 flex items-center justify-center text-xs">{badgeChar}</span>
              查資料、想怎麼回中…（約 20–60 秒，可以先去看別頁）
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
                handleSend();
              }
            }}
            placeholder="打字跟自己聊…（Enter 送出，Shift+Enter 換行）"
            className="flex-1 resize-none rounded-xl px-3 py-2 text-sm bg-slate-900 border border-slate-700 focus:outline-none focus:border-sky-500"
          />
          <button
            type="button"
            disabled={!!chatPending}
            onClick={handleSend}
            className="px-4 py-2 rounded-xl bg-sky-500 text-slate-900 text-sm font-semibold disabled:opacity-40"
          >
            送出
          </button>
        </div>
      </div>
    </>
  );
}
