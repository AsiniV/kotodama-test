import { readFile } from 'node:fs/promises';
import ts from 'typescript';

// Run the production client on every supported Node version, including Node 20.
const source = await readFile(new URL('../app/lib/api.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
export const { gameClient, login } = await import('data:text/javascript;base64,' + Buffer.from(outputText).toString('base64'));
