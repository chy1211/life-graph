import React from 'react';
import { EventItem } from '../lib/api';
import { personLink } from '../lib/format';
import { useApp } from '../context/AppContext';

export function EventCard({ event: e, open, hidePerson }: { event: EventItem; open?: boolean; hidePerson?: boolean }) {
  const { owner } = useApp();
  const date = e.end && e.end !== e.date ? `${e.date} ～ ${e.end.slice(5)}` : e.date;
  const namedPeople = (e.people || []).filter(p => p.name);

  return (
    <details className="panel2 px-4 py-3" open={open}>
      <summary>
        <div className="flex items-center gap-2 text-xs min-w-0">
          <span className="font-mono text-sky-300 whitespace-nowrap shrink-0">{date}</span>
          {!hidePerson && (
            <span className="min-w-0 truncate">
              {e.person ? (
                <a href={personLink(e.person)} className="text-sky-300 hover:underline">{e.person}</a>
              ) : (
                <span className="muted">{e.kind === 'posts' ? '公開貼文' : '群組｜' + (e.where || '')}</span>
              )}
            </span>
          )}
          <span className="ml-auto flex gap-1 flex-wrap justify-end shrink-0 max-w-[45%]">
            {(e.tags || []).slice(0, 3).map((t, i) => (
              <span key={i} className="chip chip-tag">{t}</span>
            ))}
          </span>
        </div>
        <div className="mt-1 font-medium text-white">{e.title}</div>
        <div className="mt-1 text-sm muted line-clamp-2">{e.summary}</div>
      </summary>
      <div className="mt-3 space-y-2 text-sm leading-relaxed">
        {e.self && <div><span className="text-sky-300">{owner}：</span>{e.self}</div>}
        {e.peer && <div><span className="text-emerald-300">{e.kind === 'dm' ? '對方' : '其他人'}：</span>{e.peer}</div>}
        {e.note && <div><span className="text-amber-300">情感：</span>{e.note}</div>}
        {namedPeople.length > 0 && (
          <div className="flex flex-wrap gap-1 items-center">
            <span className="muted text-xs">提到的人</span>{' '}
            {namedPeople.map((p, i) => (
              <span key={i} className="chip chip-glass" title={p.context || ''}>
                {p.name}{p.type && p.type !== '人' ? '・' + p.type : ''}
              </span>
            ))}
          </div>
        )}
        {(e.roles || []).length > 0 && (
          <div className="muted text-xs">其他：{e.roles.join('、')}</div>
        )}
        {(e.evidence || []).length > 0 && (
          <div className="border-l-2 pl-3 space-y-1" style={{ borderColor: '#334155' }}>
            {e.evidence.map((x, i) => (
              <div key={i} className="muted italic">「{x}」</div>
            ))}
          </div>
        )}
        {e.register && <div className="text-[11px] muted">語域：{e.register}</div>}
      </div>
    </details>
  );
}

const EVID_RE = /([0-9a-f]{16}:\d+)/g;

export function RefText({ text }: { text?: string | null }) {
  const { getCitedBrief, openEventModal } = useApp();
  if (!text) return null;
  const { cited, brief } = getCitedBrief();
  const parts = String(text).split(EVID_RE);

  return (
    <>
      {parts.map((part, idx) => {
        if (idx % 2 === 1) {
          const e = cited[part] || (brief[part] ? { date: brief[part][0], title: brief[part][1] } : null);
          const label = e && e.date ? e.date.slice(2).replace(/-/g, '/') : '事件';
          return (
            <button
              key={idx}
              type="button"
              className="evref chip"
              style={{ background: '#0c4a6e55', color: '#7dd3fc', cursor: 'pointer' }}
              title={e ? e.title : '事件'}
              onClick={ev => {
                ev.preventDefault();
                openEventModal(part);
              }}
            >
              {label}
            </button>
          );
        }
        return <React.Fragment key={idx}>{part}</React.Fragment>;
      })}
    </>
  );
}

export function RefIds({ ids }: { ids?: string[] | null }) {
  if (!ids || !ids.length) return null;
  return (
    <>
      {ids.map((id, i) => (
        <React.Fragment key={`${id}-${i}`}>
          {i > 0 && ' '}
          <RefText text={id} />
        </React.Fragment>
      ))}
    </>
  );
}
