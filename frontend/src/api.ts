import type { GoalMatch } from './types';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function getJSON<T>(url: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, { signal, headers: { Accept: 'application/json' } });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail !== undefined) {
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      /* ignore */
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

export async function postJSON<T>(url: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (data?.detail !== undefined) {
        detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      /* ignore */
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

export async function putJSON<T>(url: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (data?.detail !== undefined) {
        detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      /* ignore */
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

export interface DiscoveryParams {
  prompt?: string;
  goalId?: string;
  exclude?: string[];
  includeLatent?: boolean;
  maxCandidates?: number;
}

export function streamUrl(params: DiscoveryParams): string {
  const q = new URLSearchParams();
  if (params.goalId) q.set('goal_id', params.goalId);
  else if (params.prompt) q.set('prompt', params.prompt);
  for (const ex of params.exclude ?? []) q.append('exclude', ex);
  if (params.includeLatent === false) q.set('include_latent', 'false');
  if (params.maxCandidates && params.maxCandidates !== 10) q.set('max_candidates', String(params.maxCandidates));
  return `/api/discover/stream?${q.toString()}`;
}

export function certificateUrl(runId: string, format: 'json' | 'markdown' | 'html', download = false): string {
  const q = new URLSearchParams({ format });
  if (download) q.set('download', 'true');
  return `/api/runs/${encodeURIComponent(runId)}/certificate?${q.toString()}`;
}

export interface StreamHandlers {
  onOpen?: (payload: any) => void;
  onStage?: (stage: any) => void;
  onLog?: (log: any) => void;
  onResult?: (payload: any) => void;
  onUnsupported?: (payload: { match: GoalMatch }) => void;
  onError?: (message: string) => void;
  onClose?: () => void;
}

/**
 * Opens the real server-sent-events discovery stream. Returns a disposer that
 * closes the underlying EventSource (which also cancels the server-side run).
 */
export function openDiscoveryStream(
  params: DiscoveryParams,
  handlers: StreamHandlers,
): () => void {
  let finished = false;
  const es = new EventSource(streamUrl(params));
  const parse = (ev: MessageEvent): any => {
    try {
      return JSON.parse(ev.data);
    } catch {
      return null;
    }
  };
  const finish = () => {
    finished = true;
    es.close();
    handlers.onClose?.();
  };

  es.addEventListener('open', (ev) => {
    const data = parse(ev as MessageEvent);
    if (data) handlers.onOpen?.(data);
  });
  es.addEventListener('stage', (ev) => {
    const data = parse(ev as MessageEvent);
    if (data?.stage) handlers.onStage?.(data.stage);
  });
  es.addEventListener('log', (ev) => {
    const data = parse(ev as MessageEvent);
    if (data?.log) handlers.onLog?.(data.log);
  });
  es.addEventListener('result', (ev) => {
    const data = parse(ev as MessageEvent);
    if (data?.run) {
      handlers.onResult?.(data);
    }
    finish();
  });
  es.addEventListener('unsupported', (ev) => {
    const data = parse(ev as MessageEvent);
    if (data?.match) handlers.onUnsupported?.({ match: data.match });
  });
  es.addEventListener('done', () => {
    finish();
  });
  es.addEventListener('error', (ev) => {
    const data = parse(ev as MessageEvent);
    if (data?.type === 'error' && data.error) {
      handlers.onError?.(String(data.error));
      finish();
      return;
    }
    if (finished) return;
    // Native EventSource connection error: the browser will retry automatically
    // unless the connection is closed.
    if (es.readyState === EventSource.CLOSED) {
      handlers.onError?.('The discovery stream closed unexpectedly. Is the MORI server running?');
      finish();
    }
  });

  return () => {
    if (!finished) {
      finished = true;
      es.close();
      handlers.onClose?.();
    }
  };
}
