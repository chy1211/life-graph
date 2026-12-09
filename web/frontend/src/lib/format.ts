import { REL_COLOR } from './constants';

export const fmt = (n: number | null | undefined): string => (n ?? 0).toLocaleString();

export const relColor = (r: string | null | undefined): string => REL_COLOR[r || ''] || '#475569';

export const personLink = (n: string): string => `#/person/${encodeURIComponent(n)}`;

export const ago = (s: number): string =>
  s < 60 ? `${s} 秒前`
  : s < 3600 ? `${Math.round(s / 60)} 分鐘前`
  : s < 86400 ? `${Math.round(s / 3600)} 小時前`
  : `${Math.round(s / 86400)} 天前`;

export function copyText(t: string, onDone?: () => void): void {
  if (navigator.clipboard) {
    navigator.clipboard.writeText(t).then(
      () => onDone?.(),
      () => { window.prompt('複製這個連結：', t); },
    );
  } else {
    window.prompt('複製這個連結：', t);
  }
}
