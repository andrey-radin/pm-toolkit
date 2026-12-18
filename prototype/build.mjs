import { build } from 'esbuild';
import { cp, mkdir } from 'node:fs/promises';

await mkdir('dist', { recursive: true });
await build({
  entryPoints: ['src/main.tsx'], bundle: true, minify: true,
  format: 'iife', target: ['es2020'], outfile: 'dist/bundle.js',
  assetNames: '[name]', loader: { '.woff2': 'file' },
});
await cp('index.html', 'dist/index.html');
