import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { api, Capabilities, clearCache, EventItem } from '../lib/api';
import { DEFAULT_PERIODS } from '../lib/constants';
import { personLink } from '../lib/format';
import { EventCard } from '../components/EventCard';

export interface ModalState {
  title: string;
  content: React.ReactNode;
  wide?: boolean;
}

export interface ToastItem {
  id: string;
  kind: 'job' | 'run' | 'done' | 'error';
  title: string;
  subtitle?: string;
  done?: number;
  total?: number;
  pct?: number;
  error?: string;
}

export interface MirrorMessage {
  role: 'user' | 'assistant';
  content: string;
  mem?: string;
  error?: boolean;
}

const CHAT_KEY = 'pdi_mirror_chat_v1';

function loadInitialChat(): { msgs: MirrorMessage[]; pending: string | null; lost: string | null } {
  try {
    const s = JSON.parse(localStorage.getItem(CHAT_KEY) || 'null');
    if (s && Array.isArray(s.msgs)) {
      return { msgs: s.msgs, pending: null, lost: s.pending || null };
    }
  } catch { /* empty */ }
  return { msgs: [], pending: null, lost: null };
}

interface AppContextValue {
  owner: string;
  periods: string[];
  authEnabled: boolean;
  modules: Record<string, boolean>;
  doLogout: () => Promise<void>;
  modal: ModalState | null;
  openModal: (title: string, content: React.ReactNode, wide?: boolean) => void;
  closeModal: () => void;
  drawerPerson: string | null;
  openDrawer: (name: string) => void;
  closeDrawer: () => void;
  toasts: ToastItem[];
  dismissToast: (id: string) => void;
  watchJob: (afterName?: string, oldNames?: string[]) => void;
  setCitedBrief: (cited: Record<string, EventItem>, brief?: Record<string, [string, string]>) => void;
  getCitedBrief: () => { cited: Record<string, EventItem>; brief: Record<string, [string, string]> };
  openEventModal: (id: string) => Promise<void>;
  refreshTick: number;
  triggerRefresh: (keepScroll?: boolean) => void;
  keepScrollRef: React.MutableRefObject<number | null>;
  navClickRef: React.MutableRefObject<boolean>;
  chatMsgs: MirrorMessage[];
  chatPending: string | null;
  chatLost: string | null;
  sendMirrorChat: (text: string) => Promise<void>;
  resetMirrorChat: () => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [cap, setCap] = useState<Capabilities>({
    owner_name: '本人',
    periods: DEFAULT_PERIODS,
    auth_enabled: false,
    modules: {},
  });
  const [modal, setModal] = useState<ModalState | null>(null);
  const [drawerPerson, setDrawerPerson] = useState<string | null>(null);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [refreshTick, setRefreshTick] = useState(0);

  const keepScrollRef = useRef<number | null>(null);
  const navClickRef = useRef<boolean>(false);
  const citedRef = useRef<Record<string, EventItem>>({});
  const briefRef = useRef<Record<string, [string, string]>>({});

  // Job polling refs
  const jobTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const jobSeenRef = useRef<Record<string, string> | null>(null);
  const pendingRefreshRef = useRef<{ after: string; old: string[] } | null>(null);
  const jobDoneRef = useRef<{ id: string; title: string; state: string; error?: string; t: number }[]>([]);
  const jobDismissedRef = useRef<Set<string>>(new Set());

  // Mirror chat state
  const initChat = useRef(loadInitialChat());
  const [chatMsgs, setChatMsgs] = useState<MirrorMessage[]>(initChat.current.msgs);
  const [chatPending, setChatPending] = useState<string | null>(initChat.current.pending);
  const [chatLost, setChatLost] = useState<string | null>(initChat.current.lost);
  const chatMsgsRef = useRef(chatMsgs);
  const chatPendingRef = useRef(chatPending);
  chatMsgsRef.current = chatMsgs;
  chatPendingRef.current = chatPending;

  useEffect(() => {
    let cancelled = false;
    fetch('/api/v2/capabilities', { cache: 'no-store' })
      .then(async r => {
        if (r.status === 401) {
          window.location.href = '/login';
          return;
        }
        if (!r.ok) return;
        const d = (await r.json()) as Partial<Capabilities>;
        if (cancelled) return;
        setCap({
          owner_name: d.owner_name || '本人',
          periods: Array.isArray(d.periods) && d.periods.length ? d.periods : DEFAULT_PERIODS,
          auth_enabled: !!d.auth_enabled,
          modules: d.modules || {},
        });
      })
      .catch(() => { /* fallback to defaults */ });
    return () => { cancelled = true; };
  }, []);

  const doLogout = useCallback(async () => {
    await fetch('/api/auth/logout', { method: 'POST' });
    window.location.href = '/login';
  }, []);

  const saveChat = (msgs: MirrorMessage[], pending: string | null) => {
    try {
      localStorage.setItem(CHAT_KEY, JSON.stringify({ msgs, pending }));
    } catch { /* empty */ }
  };

  const openModal = useCallback((title: string, content: React.ReactNode, wide?: boolean) => {
    setModal({ title, content, wide });
    document.body.style.overflow = 'hidden';
  }, []);

  const closeDrawer = useCallback(() => {
    setDrawerPerson(null);
  }, []);

  const closeModal = useCallback(() => {
    setDrawerPerson(prev => {
      if (prev) return null;
      setModal(null);
      document.body.style.overflow = '';
      return null;
    });
  }, []);

  const openDrawer = useCallback((name: string) => {
    setDrawerPerson(name);
  }, []);

  const triggerRefresh = useCallback((keepScroll?: boolean) => {
    if (keepScroll) keepScrollRef.current = window.scrollY;
    setRefreshTick(t => t + 1);
  }, []);

  const setCitedBrief = useCallback((cited: Record<string, EventItem>, brief?: Record<string, [string, string]>) => {
    citedRef.current = cited || {};
    briefRef.current = brief || {};
  }, []);

  const getCitedBrief = useCallback(() => ({
    cited: citedRef.current,
    brief: briefRef.current,
  }), []);

  const openEventModal = useCallback(async (id: string) => {
    let e = citedRef.current[id];
    if (!e && briefRef.current[id]) {
      const r = await api<{ event?: EventItem }>('event?id=' + id);
      if (r.event) {
        e = r.event;
        citedRef.current[id] = e;
      }
    }
    openModal(
      '證據事件',
      e ? <EventCard event={e} open /> : (
        <div className="muted">找不到事件 {id}（可能是群組或已重做的包）。</div>
      ),
    );
  }, [openModal]);

  const pollJobsRef = useRef<() => Promise<void>>(async () => {});

  const pollJobs = useCallback(async () => {
    if (jobTimerRef.current) clearTimeout(jobTimerRef.current);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    let d: any;
    try {
      const r = await fetch('/api/v2/jobs', { cache: 'no-store' });
      if (r.status === 401) return;
      d = await r.json();
    } catch {
      jobTimerRef.current = setTimeout(() => pollJobsRef.current(), 20000);
      return;
    }
    const now = Date.now();
    const seen: Record<string, string> = {};
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (d.site_jobs || []).forEach((j: any) => { seen['j:' + j.id] = j.state; });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (d.runs || []).forEach((r: any) => { seen['r:' + r.id] = r.alive ? 'running' : 'done'; });

    if (jobSeenRef.current) {
      Object.entries(seen).forEach(([k, st]) => {
        if (jobSeenRef.current![k] === 'running' && st !== 'running') {
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          const j = k.startsWith('j:')
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            ? d.site_jobs.find((x: any) => 'j:' + x.id === k)
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            : d.runs.find((x: any) => 'r:' + x.id === k);
          if (j) jobDoneRef.current.push({ id: k, title: j.title, state: st, error: j.error, t: now });
        }
      });
    }
    jobSeenRef.current = seen;

    const running: ToastItem[] = [
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      ...(d.site_jobs || []).filter((j: any) => j.state === 'running').map((j: any) => {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const s = (j.stages || []).filter((x: any) => x.state === 'running').pop();
        return {
          id: 'j:' + j.id,
          kind: 'job' as const,
          title: j.title,
          subtitle: s ? s.name : '排入處理',
        };
      }),
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      ...(d.runs || []).filter((r: any) => r.alive).map((r: any) => {
        const p = r.progress || {};
        const pct = p.total ? Math.round((p.done / p.total) * 100) : 0;
        return {
          id: 'r:' + r.id,
          kind: 'run' as const,
          title: r.title,
          done: p.done || 0,
          total: p.total || 0,
          pct,
        };
      }),
    ];

    while (jobDoneRef.current.length && now - jobDoneRef.current[0].t > 8000 && jobDoneRef.current[0].state !== 'error') {
      jobDoneRef.current.shift();
    }
    const finished: ToastItem[] = jobDoneRef.current
      .filter(x => x.state === 'error' || now - x.t <= 8000)
      .map(x => ({
        id: x.id + ':done',
        kind: x.state === 'error' ? 'error' as const : 'done' as const,
        title: x.title,
        error: x.error,
      }));

    const nextToasts = [...running, ...finished].filter(t => !jobDismissedRef.current.has(t.id));
    setToasts(nextToasts);

    if (pendingRefreshRef.current && d.identity_job?.state !== 'running') {
      const { after, old } = pendingRefreshRef.current;
      pendingRefreshRef.current = null;
      clearCache();
      const m = window.location.hash.match(/^#\/person\/(.+)$/);
      if (m && old.includes(decodeURIComponent(m[1])) && decodeURIComponent(m[1]) !== after) {
        window.history.replaceState(null, '', personLink(after));
      }
      triggerRefresh(true);
    }

    const busy = running.length > 0 || !!pendingRefreshRef.current || jobDoneRef.current.some(x => now - x.t <= 8000);
    if (document.hidden && !busy) {
      jobTimerRef.current = null;
      return;
    }
    jobTimerRef.current = setTimeout(() => pollJobsRef.current(), busy ? 4000 : 20000);
  }, [triggerRefresh]);

  pollJobsRef.current = pollJobs;

  const watchJob = useCallback((afterName?: string, oldNames: string[] = []) => {
    if (afterName) pendingRefreshRef.current = { after: afterName, old: oldNames };
    pollJobsRef.current();
  }, []);

  const dismissToast = useCallback((id: string) => {
    jobDismissedRef.current.add(id);
    setToasts(prev => prev.filter(t => t.id !== id));
  }, []);

  useEffect(() => {
    pollJobsRef.current();
    const onVis = () => {
      if (!document.hidden && !jobTimerRef.current) pollJobsRef.current();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') closeModal();
    };
    document.addEventListener('visibilitychange', onVis);
    document.addEventListener('keydown', onKey);
    return () => {
      if (jobTimerRef.current) clearTimeout(jobTimerRef.current);
      document.removeEventListener('visibilitychange', onVis);
      document.removeEventListener('keydown', onKey);
    };
  }, [closeModal]);

  const sendMirrorChat = useCallback(async (rawText: string) => {
    const text = rawText.trim();
    if (!text || chatPendingRef.current) return;
    setChatLost(null);
    const nextMsgs: MirrorMessage[] = [...chatMsgsRef.current, { role: 'user', content: text }];
    setChatMsgs(nextMsgs);
    setChatPending(text);
    saveChat(nextMsgs, text);
    try {
      const r = await fetch('/api/chat_clone', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ messages: nextMsgs.map(m => ({ role: m.role, content: m.content })) }),
      });
      if (r.status === 401) {
        window.location.href = '/login';
        return;
      }
      const j = await r.json();
      const reply: MirrorMessage = j.ok && j.reply
        ? { role: 'assistant', content: j.reply, mem: j.memory_context || '' }
        : { role: 'assistant', content: '（出錯了：' + (j.error || r.status) + '，可以再試一次）', error: true };
      const finalMsgs = [...nextMsgs, reply];
      setChatMsgs(finalMsgs);
      setChatPending(null);
      saveChat(finalMsgs, null);
    } catch (e) {
      const errMsg = e instanceof Error ? e.message : String(e);
      const finalMsgs: MirrorMessage[] = [
        ...nextMsgs,
        { role: 'assistant', content: '（連線失敗：' + errMsg + '，可以再試一次）', error: true },
      ];
      setChatMsgs(finalMsgs);
      setChatPending(null);
      saveChat(finalMsgs, null);
    }
  }, []);

  const resetMirrorChat = useCallback(() => {
    if (chatPendingRef.current) return;
    setChatMsgs([]);
    setChatLost(null);
    saveChat([], null);
  }, []);

  return (
    <AppContext.Provider
      value={{
        owner: cap.owner_name,
        periods: cap.periods,
        authEnabled: cap.auth_enabled,
        modules: cap.modules,
        doLogout,
        modal,
        openModal,
        closeModal,
        drawerPerson,
        openDrawer,
        closeDrawer,
        toasts,
        dismissToast,
        watchJob,
        setCitedBrief,
        getCitedBrief,
        openEventModal,
        refreshTick,
        triggerRefresh,
        keepScrollRef,
        navClickRef,
        chatMsgs,
        chatPending,
        chatLost,
        sendMirrorChat,
        resetMirrorChat,
      }}
    >
      {children}
    </AppContext.Provider>
  );
}

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useApp must be used inside AppProvider');
  return ctx;
}
