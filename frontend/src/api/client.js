export const BACKEND_URL = (import.meta.env.VITE_BACKEND_URL || import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '');
const API_BASE = `${BACKEND_URL}/api/v1`;

export function isLocalhostInProd() {
  return Boolean(import.meta.env.PROD && BACKEND_URL.includes('localhost'));
}

export class ApiError extends Error {
  constructor({ code = 'INTERNAL', message = 'Request failed', hint = '', requestId = '', status = 0 } = {}) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.hint = hint;
    this.requestId = requestId;
    this.status = status;
  }

  static fromResponse(body, status, headerRequestId = '') {
    if (body && body.error && typeof body.error === 'object') {
      return new ApiError({
        code: body.error.code || 'INTERNAL',
        message: body.error.message || `HTTP error ${status}`,
        hint: body.error.hint || '',
        requestId: body.error.request_id || headerRequestId || '',
        status,
      });
    }
    return new ApiError({
      code: 'HTTP_ERROR',
      message: (body && (body.detail || body.message)) || `HTTP error ${status}`,
      hint: '',
      requestId: headerRequestId || '',
      status,
    });
  }

  static network(err) {
    return new ApiError({
      code: 'NETWORK',
      message: err?.message || 'Network error',
      hint: 'Server may be waking up (free tier, about 60 s)',
      requestId: '',
      status: 0,
    });
  }
}

async function request(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint}`;
  let res;
  try {
    res = await fetch(url, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...options.headers,
      },
    });
  } catch (err) {
    throw ApiError.network(err);
  }

  const reqId = res.headers?.get?.('x-request-id') || '';
  if (!res.ok) {
    let body = null;
    try {
      body = await res.json();
    } catch (_) {}
    throw ApiError.fromResponse(body, res.status, reqId);
  }

  return await res.json();
}

export const apiClient = {
  async healthz(signal) {
    const res = await fetch(`${BACKEND_URL}/healthz`, { signal });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return await res.json();
  },

  async listRepos() {
    return request('/repos');
  },

  async indexRepo(url) {
    return request('/repos', {
      method: 'POST',
      body: JSON.stringify({ url }),
    });
  },

  async getRepo(repoId) {
    return request(`/repos/${repoId}`);
  },

  async getFile(repoId, path, start = 1, end = 0) {
    const params = new URLSearchParams({ path, start: String(start || 1), end: String(end || 0) });
    return request(`/repos/${repoId}/file?${params.toString()}`);
  },

  askStream(repoId, question, conversationId, { onStatus, onToken, onCitation, onDone, onError }) {
    const controller = new AbortController();

    (async () => {
      try {
        const response = await fetch(`${API_BASE}/repos/${repoId}/ask`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ question, conversation_id: conversationId }),
          signal: controller.signal,
        });

        const reqId = response.headers?.get?.('x-request-id') || '';
        if (!response.ok) {
          const body = await response.json().catch(() => null);
          onError?.(ApiError.fromResponse(body, response.status, reqId));
          return;
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split('\n\n');
          buffer = lines.pop() || '';

          for (const block of lines) {
            if (!block.trim()) continue;
            let event = 'message';
            let dataStr = '';
            for (const line of block.split('\n')) {
              if (line.startsWith('event: ')) event = line.slice(7).trim();
              else if (line.startsWith('data: ')) dataStr = line.slice(6).trim();
            }

            if (!dataStr) continue;
            try {
              const parsed = JSON.parse(dataStr);
              if (event === 'status') onStatus?.(parsed);
              else if (event === 'token') onToken?.(parsed.text);
              else if (event === 'citation') onCitation?.(parsed);
              else if (event === 'done') onDone?.(parsed);
              else if (event === 'error') {
                onError?.(new ApiError({
                  code: parsed.code || 'INTERNAL',
                  message: parsed.message || 'Stream error',
                  hint: parsed.hint || '',
                  requestId: parsed.request_id || reqId,
                }));
              }
            } catch (parseErr) {
              console.warn('SSE JSON parse error:', parseErr, dataStr);
            }
          }
        }
      } catch (err) {
        if (err.name !== 'AbortError') {
          onError?.(ApiError.network(err));
        }
      }
    })();

    return () => controller.abort();
  },
};
