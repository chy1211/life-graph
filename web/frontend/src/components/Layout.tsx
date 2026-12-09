import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { AccountItem, api, PersonSummary } from '../lib/api';
import { MORE_NAV, NAV, PLATFORM } from '../lib/constants';
import { fmt } from '../lib/format';
import { lensify } from '../lib/lens';
import { useApp } from '../context/AppContext';
import { Avatar, RelChip } from './Avatar';
import { AccountTable } from './PersonModals';

export interface ChatMsgRow {
  time: string;
  text: string;
  type: string;
  self: boolean;
  platform: string;
}

export function PersonChatFeed({ name }: { name: string }) {
  const [messages, setMessages] = useState<ChatMsgRow[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [oldest, setOldest] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const endRef = useRef<HTMLDivElement | null>(null);

  const load = async (before?: string | null) => {
    const r = await api<{ messages: ChatMsgRow[]; has_more: boolean; oldest: string | null }>(
      `messages?person=${encodeURIComponent(name)}&limit=100${before ? '&before=' + encodeURIComponent(before) : ''}`,
      true,
    );
    setHasMore(!!r.has_more);
    setOldest(r.oldest || null);
    setMessages(prev => (before ? [...(r.messages || []), ...prev] : r.messages || []));
    setLoaded(true);
    if (!before) {
      setTimeout(() => endRef.current?.scrollIntoView({ block: 'end' }), 0);
    }
  };

  useEffect(() => {
    setMessages([]);
    setLoaded(false);
    load(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name]);

  let lastDay = '';

  return (
    <>
      {hasMore && (
        <button
          type="button"
          onClick={() => load(oldest)}
          className="w-full text-sm text-sky-300 py-2"
        >
          載入更早的訊息
        </button>
      )}
      <div className="space-y-1 text-sm">
        {loaded && !messages.length && (
          <div className="muted text-sm p-4 text-center">這個人沒有私訊紀錄（可能只在群組裡出現）。</div>
        )}
        {messages.map((m, i) => {
          const day = m.time.slice(0, 10);
          const showDay = day !== lastDay;
          lastDay = day;
          return (
            <React.Fragment key={`${m.time}-${i}`}>
              {showDay && <div className="text-center text-[11px] muted py-2">{day}</div>}
              <div className={`flex ${m.self ? 'justify-end' : ''}`}>
                <div
                  className={`max-w-[80%] px-3 py-1.5 rounded-2xl ${m.self ? 'bg-sky-600/80 text-white' : 'bg-slate-800'}`}
                  title={`${m.time}｜${PLATFORM[m.platform] || m.platform}`}
                >
                  {m.text ? m.text : <span className="muted">[{m.type}]</span>}
                </div>
              </div>
            </React.Fragment>
          );
        })}
        <div ref={endRef} />
      </div>
    </>
  );
}

function DrawerOverlay() {
  const { drawerPerson, closeDrawer } = useApp();
  const [person, setPerson] = useState<PersonSummary | null>(null);
  const [tab, setTab] = useState<'chat' | 'acc'>('chat');
  const [accounts, setAccounts] = useState<AccountItem[] | null>(null);

  useEffect(() => {
    if (!drawerPerson) return;
    setTab('chat');
    setAccounts(null);
    api<{ persons: PersonSummary[] }>('persons').then(d => {
      const found = (d.persons || []).find(x => x.name === drawerPerson);
      setPerson(
        found || {
          name: drawerPerson,
          relation: '',
          aliases: [],
          periods: [],
          platforms: [],
          first: '',
          last: '',
          total: 0,
          events: 0,
          yearly: {},
        },
      );
    });
  }, [drawerPerson]);

  useEffect(() => {
    if (!drawerPerson || tab !== 'acc' || accounts !== null) return;
    api<{ accounts: AccountItem[] }>('person_accounts?name=' + encodeURIComponent(drawerPerson)).then(d => {
      setAccounts(d.accounts || []);
    });
  }, [drawerPerson, tab, accounts]);

  if (!drawerPerson) return null;

  return (
    <div id="drawer" className="fixed inset-0 z-[60] flex items-center justify-center p-3 md:p-6" style={{ background: 'rgba(2,6,23,.8)' }}>
      <div className="panel w-full max-w-2xl h-[85vh] flex flex-col">
        <div className="p-4 border-b flex items-start gap-3" style={{ borderColor: 'var(--line)' }}>
          <div className="flex-1 min-w-0">
            {person && (
              <div className="flex items-center gap-3">
                <Avatar name={person.name} relation={person.relation} size={40} />
                <div className="min-w-0">
                  <div className="font-semibold text-white flex items-center gap-2">
                    {person.name} <RelChip relation={person.relation} />
                  </div>
                  <div className="text-xs muted truncate">
                    {person.aliases.length ? '別名 ' + person.aliases.join('、') + '｜' : ''}
                    {(person.platforms || []).map(x => PLATFORM[x] || x).join('・')}｜{fmt(person.total)} 則｜{person.first || ''} ～ {person.last || ''}
                  </div>
                </div>
              </div>
            )}
          </div>
          <button type="button" onClick={closeDrawer} className="muted hover:text-white text-lg" aria-label="關閉">✕</button>
        </div>
        <div className="px-4 flex gap-1 border-b" style={{ borderColor: 'var(--line)' }}>
          {([['chat', '聊天紀錄'], ['acc', '帳號']] as const).map(([k, label]) => (
            <button
              key={k}
              type="button"
              onClick={() => setTab(k)}
              className={`dtab px-3 py-1.5 text-sm ${tab === k ? 'text-white border-b-2 border-sky-400' : 'muted'}`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="flex-1 overflow-y-auto scroll-thin p-4">
          {tab === 'chat' ? (
            <PersonChatFeed name={drawerPerson} />
          ) : accounts ? (
            <AccountTable accounts={accounts} />
          ) : (
            <div className="muted text-sm">載入中…</div>
          )}
        </div>
      </div>
    </div>
  );
}

export function Layout({
  activeNav,
  children,
}: {
  activeNav: string;
  children: React.ReactNode;
}) {
  const { modal, closeModal, toasts, dismissToast, navClickRef, authEnabled, modules, doLogout } = useApp();
  const [moreOpen, setMoreOpen] = useState(false);
  const topNavRef = useRef<HTMLElement | null>(null);
  const bottomNavRef = useRef<HTMLElement | null>(null);

  useLayoutEffect(() => {
    const markNav = () => { navClickRef.current = true; };
    lensify(topNavRef.current, 'top', '.navlink', true, markNav);
    lensify(bottomNavRef.current, 'bottom', 'a', true, markNav);
  }, [activeNav, navClickRef]);

  useEffect(() => {
    const close = () => setMoreOpen(false);
    document.addEventListener('click', close);
    return () => document.removeEventListener('click', close);
  }, []);

  return (
    <>
      <div className="wall" aria-hidden="true">
        <i /><i /><i /><i />
      </div>
      <svg width="0" height="0" style={{ position: 'absolute' }} aria-hidden="true">
        <filter id="lg-refract" x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
          <feTurbulence type="fractalNoise" baseFrequency="0.009 0.014" numOctaves={2} seed={11} result="n" />
          <feGaussianBlur in="n" stdDeviation="2.5" result="nb" />
          <feDisplacementMap in="SourceGraphic" in2="nb" scale={42} xChannelSelector="R" yChannelSelector="G" />
        </filter>
        <filter id="lg-lens" x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
          <feTurbulence type="fractalNoise" baseFrequency="0.02 0.05" numOctaves={1} seed={3} result="n" />
          <feGaussianBlur in="n" stdDeviation="1.5" result="nb" />
          <feDisplacementMap in="SourceGraphic" in2="nb" scale={10} xChannelSelector="R" yChannelSelector="G" />
        </filter>
      </svg>

      <header className="sticky top-0 z-40 pt-3">
        <div className="max-w-6xl mx-auto px-4 h-14 flex items-center gap-3">
          <a href="#/overview" className="glass flex items-center gap-2 shrink-0 pl-1.5 pr-1.5 sm:pr-4 py-1.5">
            <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true">
              <defs>
                <linearGradient id="lg-logo" x1="0" y1="0" x2="1" y2="1">
                  <stop offset="0" stopColor="#9be7ff" />
                  <stop offset="1" stopColor="#e0b3ff" />
                </linearGradient>
              </defs>
              <circle cx="16" cy="16" r="15" fill="rgba(255,255,255,.12)" />
              <path d="M9 21 L14 11 L19 17 L23 9" fill="none" stroke="url(#lg-logo)" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" opacity=".85" />
              <circle cx="9" cy="21" r="2.2" fill="#9be7ff" />
              <circle cx="14" cy="11" r="2.2" fill="#b6dcff" />
              <circle cx="19" cy="17" r="2.2" fill="#cfc6ff" />
              <circle cx="23" cy="9" r="2.2" fill="#e0b3ff" />
            </svg>
            <span className="font-semibold text-white hidden sm:inline tracking-wide">人生圖譜</span>
          </a>

          <div className="hidden md:flex flex-1 justify-center">
            <nav ref={topNavRef} className="glass navpill flex items-center gap-1" id="topnav" style={{ touchAction: 'none' }}>
              {NAV.map(([k, t]) => (
                <a key={k} href={`#/${k}`} className={`navlink ${k === activeNav ? 'active' : ''}`}>
                  {t}
                </a>
              ))}
            </nav>
          </div>

          <div className="relative ml-auto md:ml-0">
            <button
              id="more-btn"
              type="button"
              className="glass iconbtn"
              aria-label="更多"
              onClick={e => {
                e.stopPropagation();
                setMoreOpen(o => !o);
              }}
            >
              <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
                <circle cx="5" cy="12" r="2" />
                <circle cx="12" cy="12" r="2" />
                <circle cx="19" cy="12" r="2" />
              </svg>
            </button>
            {moreOpen && (
              <div id="more-menu" className="absolute right-0 mt-2 w-48 panel p-1.5 text-sm">
                {MORE_NAV.filter(([k, , mod]) => !(k === 'friends' && mod && !modules[mod])).map(([k, t, mod]) => (
                  <a
                    key={k}
                    className={`block navlink ${mod && modules[mod] === false ? 'opacity-50' : ''}`}
                    href={`#/${k}`}
                    onClick={() => setMoreOpen(false)}
                  >
                    {t}
                  </a>
                ))}
                {authEnabled && (
                  <button
                    id="logout-btn"
                    type="button"
                    className="w-full text-left navlink text-rose-300"
                    onClick={() => {
                      setMoreOpen(false);
                      doLogout();
                    }}
                  >
                    登出
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      </header>

      <nav
        ref={bottomNavRef}
        id="bottomnav"
        className="glass md:hidden fixed bottom-4 inset-x-3 z-40 grid grid-cols-7 gap-0.5 p-1.5 text-[11px]"
        style={{ borderRadius: '28px' }}
      >
        {NAV.map(([k, t, ic]) => (
          <a key={k} href={`#/${k}`} className={`flex flex-col items-center gap-0.5 py-2 ${k === activeNav ? 'active' : 'muted'}`}>
            <span className="text-base leading-none">{ic}</span>
            {t}
          </a>
        ))}
      </nav>

      <div id="toasts" className="fixed z-50 right-3 md:right-6 top-[4.75rem] w-[min(360px,calc(100vw-24px))] space-y-2 pointer-events-none">
        {toasts.map(t => (
          <div key={t.id} className="glass toast pointer-events-auto px-4 py-3 text-sm" style={{ borderRadius: '18px' }}>
            <button
              type="button"
              className="float-right muted hover:text-white ml-2 leading-none"
              aria-label="關閉"
              onClick={e => {
                e.preventDefault();
                e.stopPropagation();
                dismissToast(t.id);
              }}
            >
              ✕
            </button>
            {t.kind === 'job' && (
              <a href="#/progress" className="block">
                <div className="flex items-center gap-2 text-white font-medium">
                  <span className="pulse" style={{ background: '#ffd60a' }} />
                  <span className="truncate">{t.title}</span>
                </div>
                <div className="text-xs muted mt-1">{t.subtitle}…</div>
              </a>
            )}
            {t.kind === 'run' && (
              <a href="#/progress" className="block">
                <div className="flex items-center gap-2 text-white font-medium">
                  <span className="pulse" style={{ background: '#64d2ff' }} />
                  <span className="truncate">{t.title}</span>
                  <span className="ml-auto text-xs muted tabular-nums">{fmt(t.done)}/{fmt(t.total)}</span>
                </div>
                <div className="mt-2 h-1.5 rounded-full overflow-hidden" style={{ background: 'rgba(255,255,255,.1)' }}>
                  <div className="h-full rounded-full" style={{ width: `${t.pct}%`, background: 'linear-gradient(90deg,#64d2ff,#0a84ff)' }} />
                </div>
              </a>
            )}
            {t.kind === 'error' && (
              <>
                <div className="text-rose-300 font-medium">✕ {t.title}</div>
                {t.error && <div className="text-xs muted mt-1">{t.error}</div>}
              </>
            )}
            {t.kind === 'done' && (
              <div className="flex items-center gap-2">
                <span style={{ color: '#30d158' }}>✓</span>
                <span className="text-white truncate">{t.title}</span>
                <span className="ml-auto text-xs muted">完成</span>
              </div>
            )}
          </div>
        ))}
      </div>

      <main id="app" className="max-w-6xl mx-auto px-4 pt-5">
        {children}
      </main>

      {modal && (
        <div id="modal" className="fixed inset-0 z-50 flex items-start md:items-center justify-center p-3 md:p-6" style={{ background: 'rgba(2,6,23,.75)' }}>
          <div id="modal-panel" className={`panel w-full ${modal.wide ? 'max-w-6xl' : 'max-w-3xl'} max-h-[92vh] overflow-y-auto scroll-thin p-5`}>
            <div className="flex items-center mb-3">
              <h2 id="modal-title" className="font-semibold text-white">{modal.title}</h2>
              <button type="button" onClick={closeModal} className="ml-auto muted hover:text-white text-lg" aria-label="關閉">✕</button>
            </div>
            <div id="modal-body">{modal.content}</div>
          </div>
        </div>
      )}

      <DrawerOverlay />
    </>
  );
}
