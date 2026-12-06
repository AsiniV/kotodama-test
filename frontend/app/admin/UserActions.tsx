import { FormEvent, useState } from 'react';
import { Modal } from '@/components/GameActions';
import { Button } from '@/components/ui/button';
import { AdminClient, AdminPlan, AdminUser, TokenType } from '@/lib/api';
import { Feedback } from './Feedback';

const selectStyle = 'rounded-md border bg-background px-3 py-2 font-normal';
const tokenLabels = { generation: 'генерация', edit: 'редактирование' };

export function UserActions({ admin, user, plans, close, onDisabled }: {
  admin: AdminClient; user: AdminUser; plans: AdminPlan[]; close: () => void; onDisabled: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [receipt, setReceipt] = useState('');
  const activePlans = plans.filter(plan => plan.is_active);

  async function submit(action: () => Promise<string>) {
    setBusy(true);
    setError(null);
    setReceipt('');
    try { setReceipt(await action()); }
    catch (reason) { setError(reason); }
    finally { setBusy(false); }
  }

  function adjust(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void submit(async () => {
      const result = await admin.adjustCredits(user.id, form.get('token') as TokenType, Number(form.get('delta')));
      const delta = result.delta > 0 ? '+' + result.delta : result.delta;
      return `Баланс изменён (${tokenLabels[result.token_type]}, ${delta}). Запись №${result.ledger_id}.`;
    });
  }

  function changePlan(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = new FormData(event.currentTarget).get('plan') as AdminPlan['code'];
    void submit(async () => {
      const result = await admin.changePlan(user.id, code);
      return `Назначен тариф ${result.plan_code}. Операция №${result.purchase_id}.`;
    });
  }

  function disableUser() {
    if (window.confirm(`Заблокировать аккаунт ${user.email}? Доступ к студии будет закрыт сразу.`)) {
      void submit(async () => {
        await admin.disableUser(user.id);
        onDisabled();
        return '';
      });
    }
  }

  return <Modal title={user.username} close={() => { if (!busy) close(); }}>
    <p className="break-all text-sm text-muted-foreground">{user.email} · ID {user.id}</p>
    <fieldset disabled={busy} className="mt-4 grid gap-5">
      <form className="grid gap-3 border-t pt-4" onSubmit={adjust}>
        <h3 className="font-semibold">Корректировка кредитов</h3>
        <label className="field">Тип токенов<select name="token" className={selectStyle}>
          <option value="generation">Генерация</option><option value="edit">Редактирование</option>
        </select></label>
        <label className="field">Изменение баланса (+/−)
          <input type="number" name="delta" step="1" min="-2147483648" max="2147483647" required />
        </label>
        <Button>Применить к балансу</Button>
      </form>
      <form className="grid gap-3 border-t pt-4" onSubmit={changePlan}>
        <label className="field">Тариф на новый месяц
          <select name="plan" className={selectStyle} defaultValue="" required>
            <option value="" disabled>Выберите тариф</option>
            {activePlans.map(plan => <option key={plan.code}>{plan.code}</option>)}
          </select>
        </label>
        <Button variant="secondary" disabled={!activePlans.length}>Сменить тариф</Button>
      </form>
      <Button variant="destructive" disabled={!user.is_active} onClick={disableUser}>Заблокировать аккаунт</Button>
    </fieldset>
    {busy && <p role="status" className="mt-3">Сохранение…</p>}
    {receipt && <p role="status" className="mt-3">{receipt}</p>}
    {Boolean(error) && <Feedback error={error} />}
  </Modal>;
}
