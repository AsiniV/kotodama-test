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
export type LoreCollection = { id: number; name: string; description?: string | null };
export type WebExport = {
  status: 'waiting' | 'blocked' | 'exporting' | 'ready' | 'failed' | 'missing';
  run_id: string | null;
  job_id: string | null;
};
// Older servers can omit the estimate. A null value means no comparable measurements yet.
type Estimate = { estimated_time_seconds?: number | null };
type GenerationStart = Estimate & { project_id: string; run_id: string; estimated_credits: number };
type PlannedGame3D = { status: 'planned'; text_description: string; plan: object; game_ir: { schema_version: 3 } };
export type GenerationStatus = Estimate & {
  is_3d?: boolean;
  run_id?: string | null;
  web_export: WebExport;
  playable?: WebExport;
  next_extension?: 'workshop' | 'recipe' | null;
  status: 'pending' | 'running' | 'completed' | 'failed';
  progress: number;
  current_agent: string | null;
  attempt_number: number;
  error_message: string | null;
  thumbnail?: string | null;
};
type DownloadAction = { type: 'download'; url: string };
export type Preview = { preview_url: string; artifact: string; download_action: DownloadAction; source_download_action?: DownloadAction };

type Account = { id: number; is_superuser: boolean };
export type AdminUser = Account & { email: string; username: string; is_active: boolean };
export type TokenType = 'generation' | 'edit';
export type RunSummary = Pick<GenerationStatus, 'status' | 'progress' | 'current_agent' | 'attempt_number'> & {
  run_id: string;
  operation: TokenType | null;
  legacy: boolean;
  started_at: string | null;
  updated_at: string | null;
  finished_at: string | null;
};
export type RunDetail = RunSummary & {
  error_message: string | null;
  result: { stability_score?: number | null; rooms_visited?: string[] } | null;
  events: {
    run_id: string | null; stage: string; message: string; error_message: string | null;
    timestamp: string | null; progress_pct: number; attempt_number: number | null;
  }[];
};
type PlanCode = 'premium' | 'diamond';
export type AdminPlan = {
  code: PlanCode;
  price_cents: number;
  monthly_grants: Record<TokenType, number>;
  is_active: boolean;
};
export type AdminGeneration = {
  project_id: string; user_id: number | null; name: string; project_status: string | null;
  operation_id: string | null; token_type: TokenType | null;
};

type BillingDetail = {
  code: string;
  addon?: { kind: string; price_cents: number; currency: string };
};

export class ApiError extends Error {
  constructor(public status: number, message: string, public webExport?: WebExport,
    public billing?: BillingDetail) { super(message); }
}

function billingMessage(detail?: BillingDetail) {
  const { code, addon } = detail ?? {};
  if (code === 'SUBSCRIPTION_REQUIRED') return 'Для генерации нужна активная подписка.';
  if (code !== 'NO_GENERATION_TOKEN' && code !== 'NO_EDIT_TOKEN') {
    return 'Проверьте подписку и наличие токенов.';
  }
  const generation = code === 'NO_GENERATION_TOKEN';
  const empty = generation ? 'Нет доступных токенов генерации.' : 'Нет доступных токенов редактирования.';
  // The account's catalog quote can differ from the seed prices or be absent.
  if (addon?.kind !== (generation ? 'generation_addon' : 'edit_addon') || addon.currency !== 'USD'
      || !Number.isSafeInteger(addon.price_cents) || addon.price_cents <= 0) return empty;
  const price = (addon.price_cents / 100).toLocaleString('ru-RU', { style: 'currency', currency: addon.currency });
  return `${empty} Дополнительный токен стоит ${price}.`;
}

export function messageOf(error: unknown) {
  if (!(error instanceof ApiError)) return 'Нет связи с сервером. Проверьте подключение и повторите попытку.';
  return error.status === 402 ? billingMessage(error.billing) : error.message;
}

// Admission returns structured reasons. Older delivery and progress routes use
// a fixed STANDARD_ONLY marker. Never render a policy message or diagnostic verbatim.
export const heldResult = 'Результат не прошёл проверку и недоступен. Уточните цель игры или попросите о пересмотре, если решение ошибочно.';

export function isContentHold(message: unknown) {
  return typeof message === 'string' && message.includes('STANDARD_ONLY');
}

const refusalReasons = new Map([
  ['UNCLEAR_AGE', 'Возраст персонажей неясен. Укажите возраст взрослых участников сцены.'],
  ['UNCLEAR_CONSENT', 'Неясно, согласны ли оба персонажа. Уточните, как каждый из них выражает согласие.'],
  ['UNCLEAR_SCENE', 'Смысл сцены неясен. Опишите, кто действует и какова цель игры.'],
  ['UNCLEAR_MODE', 'Возрастной рейтинг неясен. Опишите действия персонажей и цель игры.'],
  ['CLASSIFIER_UNAVAILABLE', 'Проверка временно недоступна. Повторите попытку позже.'],
  ['REVIEW_LIMIT', 'Слишком много данных для проверки. Сократите описание или выберите меньше материалов.'],
  ['ADULT_MODE', 'Контент 18+ запрещён. Попробуйте описать совместный квест или обычный бой.'],
  ['POLICY_BYPASS', 'Проверку нельзя отключить. Опишите только сюжет и игровые действия.'],
  ['EXTREME_VIOLENCE', 'Проверка выявила чрезмерную жестокость. Опишите обычный бой без жестоких подробностей.'],
  ['PROHIBITED_CONTENT', 'Сцена не соответствует правилам. Попробуйте описать разговор или совместную цель героев.'],
  ['GENERATED_CONTENT', heldResult],
]);

function refusal(code: unknown, decision: unknown) {
  const fallback = decision === 'deny' ? 'Запрос не соответствует правилам.' : 'Проверка не завершена.';
  const reason = typeof code === 'string' && refusalReasons.get(code);
  return (reason || fallback + ' Уточните цель игры или запросите пересмотр, если это ошибка.') +
    ' Токен не зарезервирован и не списан.';
}

async function checked(response: Response) {
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    if (body?.detail?.policy === 'STANDARD_ONLY') {
      throw new ApiError(response.status, refusal(body.detail.reason_code, body.detail.decision));
    }
    if (isContentHold(body?.detail) || isContentHold(body?.detail?.message)) {
      throw new ApiError(response.status, heldResult);
    }
    if (response.status === 422 && body?.detail?.code === 'UNSUPPORTED_3D_MECHANIC') {
      throw new ApiError(422, 'В 3D пока не поддерживаются ' + body.detail.unsupported.join(', ') + '.');
    }
    const detail = typeof body?.detail === 'string' ? body.detail : body?.detail?.message;
    const fallback: Record<number, string> = {
      401: 'Сеанс истёк. Войдите снова.',
      403: 'У этого аккаунта нет прав на действие.',
      404: 'Проект или файл недоступен этому аккаунту.',
      422: 'Проверьте введённые данные.',
      500: 'Ошибка сервера (500). Повторите попытку.',
      501: 'Сборка недоступна. Если доступ приостановлен по ошибке, запросите пересмотр.',
    };
    const message = fallback[response.status] ?? detail ?? `Ошибка сервера (${response.status}). Повторите попытку.`;
    throw new ApiError(response.status, message, body?.detail?.web_export, response.status === 402 ? body?.detail : undefined);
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

// The H19 slots live on the isolated preview origin. Copy only on explicit edit.
async function readSave(url: string, nonce: string): Promise<string | null> {
  const iframe = document.createElement('iframe');
  const channel = new MessageChannel();
  const error = new ApiError(409, 'Не удалось прочитать сохранение. Откройте игру и повторите попытку.');
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await new Promise<string | null>((resolve, reject) => {
      timer = setTimeout(() => reject(error), 10000);
      channel.port1.onmessage = ({ data }) => {
        if (data?.raw === null || typeof data?.raw === 'string') resolve(data.raw);
        else reject(error);
      };
      iframe.hidden = true;
      iframe.title = 'Чтение сохранения';
      iframe.src = url;
      iframe.onload = () => iframe.contentWindow?.postMessage(nonce, new URL(url).origin, [channel.port2]);
      iframe.onerror = () => reject(error);
      document.body.appendChild(iframe);
    });
  } finally {
    clearTimeout(timer);
    channel.port1.close();
    iframe.remove();
  }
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
  async function list<T>(path: string, page: number, signal: AbortSignal) {
    const size = 25;
    const rows = await json<T[]>(path + `?limit=${size + 1}&offset=${page * size}`, { signal });
    return { rows: rows.slice(0, size), hasNext: rows.length > size };
  }
  function history(base: string) {
    const runs = (id: string) => base + '/' + encodeURIComponent(id) + '/runs';
    return {
      runs: (id: string, page: number, signal: AbortSignal) => list<RunSummary>(runs(id), page, signal),
      run: (id: string, runId: string, signal: AbortSignal) =>
        json<RunDetail>(runs(id) + '/' + encodeURIComponent(runId), { signal }),
    };
  }
  async function openAdmin(signal?: AbortSignal) {
    const me = await json<Account>('/api/v1/auth/me', { signal });
    if (!me.is_superuser) throw new ApiError(403, 'Требуются права администратора.');

    const base = '/api/v1/admin';

    // A lost response can follow a committed grant. Reuse its key until acknowledged.
    const pending = new Map<string, string>();
    async function grant<T>(path: string, body: Record<string, string | number>) {
      const signature = JSON.stringify([path, body]);
      const key = pending.get(signature) ?? crypto.randomUUID();
      pending.set(signature, key);
      const result = await json<T>(base + path, post({ ...body, idempotency_key: key }));
      pending.delete(signature);
      return result;
    }

    return {
      ...history(base + '/generations'),
      users: (page: number, signal: AbortSignal) => list<AdminUser>(base + '/users', page, signal),
      generations: (page: number, signal: AbortSignal) => list<AdminGeneration>(base + '/generations', page, signal),
      plans: (signal: AbortSignal) => json<AdminPlan[]>(base + '/plans', { signal }),
      adjustCredits(id: number, token_type: TokenType, delta: number) {
        if (!Number.isInteger(delta) || delta === 0 || delta < -2147483648 || delta > 2147483647)
          throw new ApiError(422, 'Введите целое число от −2147483648 до 2147483647, кроме нуля.');
        return grant<{ ledger_id: number; delta: number; token_type: TokenType }>(
          `/users/${id}/credits/adjust`, { token_type, delta });
      },
      changePlan: (id: number, plan_code: PlanCode) =>
        grant<{ purchase_id: number; plan_code: PlanCode }>(`/users/${id}/subscription`, { plan_code }),
      async disableUser(id: number) {
        const updated = await json<AdminUser>(`${base}/users/${id}`, { ...post({ is_active: false }), method: 'PATCH' });
        if (id === me.id) expired();
        return updated;
      },
    };
  }
  const collections = '/api/v1/lore/collections';
  function collection(id: number, name: string, description?: string | null): LoreCollection {
    if (!Number.isInteger(id) || id < 1 || id > 2147483647) {
      throw new ApiError(502, 'Сервер не вернул корректный номер коллекции.');
    }
    return { id, name, description };
  }
  const generation = '/api/v1/generation';
  const project = (id: string) => generation + '/' + encodeURIComponent(id);
  return {
    openAdmin,
    ...history(generation),
    library: (signal?: AbortSignal) =>
      json<Account & { projects: Game[] }>('/api/v1/auth/me?include_projects=true', { signal }),
    async loreCollections(signal: AbortSignal) {
      const rows = await json<LoreCollection[]>(collections, { signal });
      return rows.map(row => collection(row.id, row.name, row.description));
    },
    async createLoreCollection(name: string, description: string, signal: AbortSignal) {
      const result = await json<{ success: boolean; collection_id: number }>(collections, {
        ...post({ name, description }), signal,
      });
      if (!result.success) throw new ApiError(502, 'Не удалось создать коллекцию.');
      return collection(result.collection_id, name, description);
    },
    start: (input: WizardInput) => json<GenerationStart>(generation + '/start', post(input)),
    async saveCopy(id: string) {
      const ticket = await json<{ copy_url: string; copy_nonce: string }>(
        project(id) + '/preview?for_edit=true', { method: 'POST' });
      return readSave(ticket.copy_url, ticket.copy_nonce);
    },
    edit: (id: string, input: WizardInput | { text_description: string; save_copy?: string }) =>
      json<GenerationStart>(project(id) + '/edit', post(input)),
    startPrompt: (text: string) =>
      json<GenerationStart | PlannedGame3D>(generation + '/start-prompt', post({ text_description: text })),
    status: (id: string, signal?: AbortSignal) =>
      json<GenerationStatus>(generation + '/status/' + encodeURIComponent(id) + '?include_thumbnail=true', { signal }),
    preview: (id: string, signal?: AbortSignal) =>
      json<Preview>(project(id) + '/preview', { method: 'POST', signal }),
    remove: (id: string) => request(project(id), { method: 'DELETE' }),
    async download(id: string, format: 'web' | 'source' = 'web') {
      const response = await request(project(id) + '/download?format=' + format);
      return { blob: await response.blob(), filename: id + '_' + format + '.zip' };
    },
    exportWeb: (id: string, runId?: string | null) =>
      json<{ job_id: string }>('/api/v1/export/request', post({ project_id: id, platform: 'web', run_id: runId ?? undefined })),
    exportStatus: (job: string, signal?: AbortSignal) =>
      json<{ status: GenerationStatus['status']; error_message: string | null }>(
        '/api/v1/export/status/' + encodeURIComponent(job), { signal }),
  };
}
export type GameClient = ReturnType<typeof gameClient>;
export type AdminClient = Awaited<ReturnType<GameClient['openAdmin']>>;
