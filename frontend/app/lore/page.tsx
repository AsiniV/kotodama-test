import { LoreLibrary } from './LoreLibrary';

export default function LorePage() {
  return <main className="mx-auto max-w-2xl p-6">
    <div className="page-heading">
      <div>
        <h1>Lore Library</h1>
        <p>Create a universe here, then select it in the Game Creation Wizard.</p>
      </div>
    </div>
    <div className="rounded-xl border bg-card p-5 shadow-sm sm:p-8">
      <LoreLibrary />
    </div>
  </main>;
}
