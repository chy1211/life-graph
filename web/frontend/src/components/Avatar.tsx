import React from 'react';
import { relColor } from '../lib/format';

export function Avatar({ name, relation, size = 36 }: { name: string; relation?: string; size?: number }) {
  const color = relColor(relation);
  const firstChar = [...(name || '?')][0];
  return (
    <span
      className="shrink-0 rounded-full flex items-center justify-center font-semibold"
      style={{
        width: `${size}px`,
        height: `${size}px`,
        background: `${color}26`,
        color,
        fontSize: `${size * 0.42}px`,
      }}
    >
      {firstChar}
    </span>
  );
}

export function RelChip({ relation }: { relation?: string }) {
  if (!relation) return null;
  const color = relColor(relation);
  return (
    <span className="chip" style={{ background: `${color}22`, color }}>
      {relation}
    </span>
  );
}

export function PerChip({ period }: { period: string }) {
  return <span className="chip chip-glass">{period}</span>;
}

export function StateChip({ state }: { state: string }) {
  if (state === 'running') {
    return <span className="chip" style={{ background: 'rgba(255,214,10,.16)', color: '#ffd60a' }}>進行中</span>;
  }
  if (state === 'done') {
    return <span className="chip" style={{ background: 'rgba(48,209,88,.16)', color: '#30d158' }}>完成</span>;
  }
  if (state === 'error') {
    return <span className="chip" style={{ background: 'rgba(255,69,58,.16)', color: '#ff6961' }}>失敗</span>;
  }
  return <span className="chip chip-glass">{state}</span>;
}

export function StatIcon({ kind, size = 18 }: { kind: 'users' | 'chat' | 'spark' | 'clock'; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      {kind === 'users' && (
        <>
          <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
          <circle cx="9" cy="7" r="4" />
          <path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" />
        </>
      )}
      {kind === 'chat' && (
        <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
      )}
      {kind === 'spark' && (
        <>
          <path d="M12 3l1.9 5.8L20 10l-6.1 1.2L12 17l-1.9-5.8L4 10l6.1-1.2z" />
          <path d="M19 17l.8 2.2L22 20l-2.2.8L19 23l-.8-2.2L16 20l2.2-.8z" />
        </>
      )}
      {kind === 'clock' && (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        </>
      )}
    </svg>
  );
}
