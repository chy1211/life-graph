// eslint-disable-next-line @typescript-eslint/no-explicit-any
export const cache: Record<string, any> = {};

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export async function api<T = any>(path: string, noCache = false): Promise<T> {
  if (!noCache && cache[path]) return cache[path] as T;
  const r = await fetch('/api/v2/' + path, { cache: 'no-store' });
  if (r.status === 401) {
    window.location.href = '/login';
    throw new Error('需要登入');
  }
  const j = await r.json();
  if (!noCache && !path.startsWith('messages')) cache[path] = j;
  return j as T;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export async function post<T = any>(path: string, body: Record<string, unknown>): Promise<T & { status: number }> {
  const r = await fetch('/api/v2/' + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-PDI': 'v2' },
    body: JSON.stringify(body),
  });
  if (r.status === 401) {
    window.location.href = '/login';
    return { status: 401 } as T & { status: number };
  }
  let j: Record<string, unknown> = {};
  try { j = await r.json(); } catch { /* empty */ }
  return { status: r.status, ...j } as T & { status: number };
}

export function clearCache(keepKey?: string): void {
  Object.keys(cache).forEach(k => {
    if (k !== keepKey) delete cache[k];
  });
}

export interface Capabilities {
  owner_name: string;
  periods: string[];
  auth_enabled: boolean;
  modules: Record<string, boolean>;
}

export interface EventItem {
  id: string;
  date: string;
  end?: string;
  person?: string;
  kind?: string;
  where?: string;
  title: string;
  summary: string;
  self?: string;
  peer?: string;
  note?: string;
  tags: string[];
  people: { name: string; type?: string; context?: string }[];
  roles: string[];
  evidence: string[];
  register?: string;
}

export interface PersonSummary {
  name: string;
  relation: string;
  suggested?: string;
  suggested_conf?: string;
  relation_skipped?: boolean;
  relation_confirmed?: boolean;
  unknown?: boolean;
  aliases: string[];
  periods: string[];
  platforms: string[];
  first: string;
  last: string;
  total: number;
  events: number;
  yearly: Record<string, number>;
}

export interface AccountItem {
  key: string;
  label: string;
  platform: string;
  kind: string;
  span: string;
  n: number;
}
