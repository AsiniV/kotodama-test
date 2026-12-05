export interface WizardInput {
  genre: string;
  perspective: string;
  art_style: string;
  setting: string;
  scale: string;
  controls: Record<string, string>;
  has_saving: boolean;
  monetization: string;
  quest_complexity: 'none' | 'simple' | 'branching' | 'epic';
  dialogue_depth: 'none' | 'linear' | 'branching' | 'full_rpg';
  lore_collection_id?: number;
  text_description: string;
  project_name: string;
}

export type Game = { id: string; name: string; genre: string | null };
export type GenerationStatus = {
  status: 'pending' | 'running' | 'completed' | 'failed';
  progress: number;
  current_agent: string | null;
  attempt_number: number;
  error_message: string | null;
  thumbnail?: string | null;
};
type DownloadAction = { type: 'paywall'; url: string | null } | { type: 'download'; url: string };
export type Preview = { preview_url: string; artifact: string; download_action: DownloadAction };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export function messageOf(error: unknown) {
  return error instanceof ApiError ? error.message : 'Нет связи с сервером. Проверьте подключение и повторите попытку.';
}

async function checked(response: Response) {
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === 'string' ? body.detail : undefined;
    const fallback: Record<number, string> = {
      401: 'Сеанс истёк. Войдите снова.',
      404: 'Проект или файл недоступен этому аккаунту.',
      422: 'Проверьте введённые данные.',
      501: 'Сборка ещё не готова.',
    };
    throw new ApiError(response.status, fallback[response.status] ?? detail ?? `Ошибка сервера (${response.status}). Повторите попытку.`);
  }
  return response;
}

export async function login(email: string, password: string): Promise<string> {
  const response = await fetch('/api/v1/auth/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  if (response.status === 401) throw new ApiError(401, 'Проверьте почту и пароль.');
  return (await (await checked(response)).json()).access_token;
}

export function gameClient(token: string, expired: () => void) {
  async function request(url: string, init?: RequestInit) {
    const response = await fetch(url, {
      ...init, credentials: 'same-origin', cache: 'no-store',
      headers: { Authorization: `Bearer ${token}`, ...init?.headers },
    });
    if (response.status === 401) expired();
    return checked(response);
  }
  async function json<T>(url: string, init?: RequestInit): Promise<T> {
    return (await request(url, init)).json();
  }
  function post(body: unknown) {
    return { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  }
  const generation = '/api/v1/generation';
  const project = (id: string) => generation + '/' + encodeURIComponent(id);
  return {
    library: (signal?: AbortSignal) =>
      json<{ projects: Game[] }>('/api/v1/auth/me?include_projects=true', { signal }),
    start: (input: WizardInput) => json<{ project_id: string }>(generation + '/start', post(input)),
    status: (id: string, signal?: AbortSignal) =>
      json<GenerationStatus>(generation + '/status/' + encodeURIComponent(id) + '?include_thumbnail=true', { signal }),
    preview: (id: string, signal?: AbortSignal) =>
      json<Preview>(project(id) + '/preview', { method: 'POST', signal }),
    remove: (id: string) => request(project(id), { method: 'DELETE' }),
    async download(id: string) {
      const { download_action: action } = await json<{ download_action: DownloadAction }>(
        project(id) + '/preview?download_only=true', { method: 'POST' });
      if (action.type === 'paywall') return action;
      const response = await request(action.url);
      return { type: 'file' as const, blob: await response.blob() };
    },
    exportWeb: (id: string) => json<{ job_id: string }>('/api/v1/export/request', post({ project_id: id, platform: 'web' })),
    exportStatus: (job: string, signal?: AbortSignal) =>
      json<{ status: GenerationStatus['status']; error_message: string | null }>(
        '/api/v1/export/status/' + encodeURIComponent(job), { signal }),
  };
}
export type GameClient = ReturnType<typeof gameClient>;
