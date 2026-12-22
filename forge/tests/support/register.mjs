// Lets Node run the TypeScript sources as they are. './money' resolves to './money.ts', as in the Forge bundler.
// The files that import @forge packages by default (.tsx, the entry points and the client) are compiled to CommonJS,
// so that those imports behave as they do in the bundle.
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { fileURLToPath } from 'node:url';

const COMPILED = /(?:\.tsx|\/src\/(?:index|forge\/clients)\.ts)(?:\?.*)?$/;
let typescript;

registerHooks({
  resolve(specifier, context, nextResolve) {
    const own = !context.parentURL?.includes('/node_modules/');
    const bare = own && specifier.startsWith('.') && !/\.(?:[cm]?[jt]sx?|json)(?:\?.*)?$/.test(specifier);
    return nextResolve(bare ? `${specifier}.ts` : specifier, context);
  },
  load(url, context, nextLoad) {
    if (!COMPILED.test(url)) return nextLoad(url, context);
    typescript ??= process.getBuiltinModule('module').createRequire(import.meta.url)('typescript');
    const { outputText } = typescript.transpileModule(readFileSync(fileURLToPath(url.split('?')[0]), 'utf8'), {
      compilerOptions: {
        module: typescript.ModuleKind.CommonJS, target: typescript.ScriptTarget.ES2022,
        jsx: typescript.JsxEmit.React, esModuleInterop: true,
      },
    });
    return { format: 'commonjs', source: outputText, shortCircuit: true };
  },
});
