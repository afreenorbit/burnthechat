import * as esbuild from 'esbuild-wasm';
import { resolve } from 'node:path';

await esbuild.initialize({});
await esbuild.build({
  entryPoints: [resolve('src/main.tsx')],
  bundle: true,
  minify: true,
  format: 'esm',
  platform: 'browser',
  target: 'es2022',
  jsx: 'automatic',
  outfile: resolve('../web/openui.js'),
  define: { 'process.env.NODE_ENV': '"production"' },
});
console.log('Built web/openui.js');
