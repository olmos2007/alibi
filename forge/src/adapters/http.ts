// Reads JSON from a product API with a time budget and a few polite retries.
// Every failure ends as a named reason; none of them can turn into an empty or old result.

import type { Loaded, LoadFailure, LoadFailureKind } from '../core/types';

export interface HttpResponse {
  ok: boolean;
  status: number;
  headers: { get(name: string): string | null };
  json(): Promise<unknown>;
}

export interface HttpPolicy {
  attempts: number;
  attemptTimeoutMs: number;
  /** For all attempts together; the Forge function itself is stopped after 25 seconds. */
  totalTimeoutMs: number;
  /** The longest pause the user is made to wait for; a longer Retry-After is reported instead. */
  maxPauseMs: number;
  /** Platform errors that must reach Forge, such as the one that makes it show the consent prompt. */
  mustPropagate(error: unknown): boolean;
  sleep(ms: number): Promise<void>;
  now(): number;
}

export const DEFAULT_POLICY: HttpPolicy = {
  attempts: 3,
  attemptTimeoutMs: 7_000,
  totalTimeoutMs: 18_000,
  maxPauseMs: 4_000,
  mustPropagate: () => false,
  sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  now: () => Date.now(),
};

export const failed = (kind: LoadFailureKind, retryAfterSeconds: number | null = null): { ok: false; failure: LoadFailure } => ({
  ok: false,
  failure: { kind, retryAfterSeconds },
});

type Attempt = Loaded<unknown> & { retry?: boolean; pauseMs?: number };

export async function fetchJson(send: () => Promise<HttpResponse>, policy: HttpPolicy): Promise<Loaded<unknown>> {
  const deadline = policy.now() + policy.totalTimeoutMs;
  let last: Attempt = failed('TIMEOUT');
  for (let attempt = 1; attempt <= policy.attempts; attempt += 1) {
    const time = Math.min(policy.attemptTimeoutMs, deadline - policy.now());
    if (time <= 0) break;
    last = await attemptOnce(send, time, policy);
    if (last.ok || !last.retry || attempt === policy.attempts) break;
    const pause = last.pauseMs ?? 300 * 2 ** (attempt - 1);
    if (pause > policy.maxPauseMs || policy.now() + pause >= deadline) break;
    await policy.sleep(pause);
  }
  return last.ok ? { ok: true, value: last.value } : { ok: false, failure: last.failure };
}

async function attemptOnce(send: () => Promise<HttpResponse>, timeMs: number, policy: HttpPolicy): Promise<Attempt> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const expired = new Promise<Attempt>((resolve) => {
    timer = setTimeout(() => resolve({ ...failed('TIMEOUT'), retry: true }), timeMs);
  });
  try {
    return await Promise.race([readResponse(send, policy), expired]);
  } catch (error) {
    if (policy.mustPropagate(error)) throw error;
    const status = (error as { status?: unknown } | null)?.status;
    return typeof status === 'number' ? classify(status, null, policy) : { ...failed('PRODUCT_ERROR'), retry: true };
  } finally {
    clearTimeout(timer);
  }
}

async function readResponse(send: () => Promise<HttpResponse>, policy: HttpPolicy): Promise<Attempt> {
  const response = await send();
  if (!response.ok) return classify(response.status, response.headers.get('Retry-After'), policy);
  try {
    return { ok: true, value: await response.json() };
  } catch {
    return failed('BAD_RESPONSE');
  }
}

function classify(status: number, retryAfter: string | null, policy: HttpPolicy): Attempt {
  if (status === 401 || status === 403 || status === 404) return failed('NO_ACCESS');
  if (status === 429) {
    const seconds = secondsToWait(retryAfter, policy.now());
    return { ...failed('RATE_LIMITED', seconds), retry: true, pauseMs: (seconds ?? 1) * 1000 };
  }
  return { ...failed('PRODUCT_ERROR'), retry: status >= 500 };
}

/** Retry-After is either a number of seconds or an HTTP date. */
function secondsToWait(header: string | null, nowMs: number): number | null {
  if (!header) return null;
  if (/^\d+$/.test(header.trim())) return Number(header);
  const at = Date.parse(header);
  return Number.isNaN(at) ? null : Math.max(0, Math.ceil((at - nowMs) / 1000));
}
