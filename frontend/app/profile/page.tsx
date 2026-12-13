import { BuildAccess, TokenTerms } from '@/components/BillingTerms';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

export default function ProfilePage() {
  return (
    <main className="min-h-screen p-6">
      <div className="mx-auto max-w-3xl space-y-4">
        <h1 className="mb-6 text-3xl font-bold">Профиль</h1>
        <Card>
          <CardHeader>
            <CardTitle>Токены и тарифы</CardTitle>
            <CardDescription>
              На тарифах Premium и Diamond токены генерации и редактирования начисляются отдельно каждый месяц.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <TokenTerms />
            <p className="text-sm text-muted-foreground">
              Для покупки дополнительных токенов нужна активная подписка. Сам заказ не пополняет баланс.
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Предпросмотр и скачивание</CardTitle>
          </CardHeader>
          <CardContent>
            <BuildAccess />
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
