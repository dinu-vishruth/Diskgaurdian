import { build as bundle } from 'esbuild';
import { copyFile, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { createRequire } from 'node:module';
import { readFileSync, existsSync } from 'node:fs';
// Read only the project and its installed dependencies on restricted Windows profiles.
function build(options) {
  const resolveLocal = {
    name: 'local',
    setup(b) {
      b.onResolve({
        filter: /.*/
      }, args => {
        const dir = args.importer ? path.dirname(args.importer) : process.cwd();
        if (args.kind === 'entry-point' || args.path.startsWith('.')) {
          const file = path.resolve(dir, args.path);
          for (const suffix of ['', '.tsx', '.ts', '.js', '/index.js']) if (existsSync(file + suffix)) return {
            path: file + suffix,
            namespace: 'source'
          };
        }
        if (test) return {
          path: args.path,
          external: true
        };
        let file = createRequire(path.join(dir, 'entry.js')).resolve(args.path);
        if (args.path === 'lucide-react') file = file.replace(path.sep + 'cjs' + path.sep, path.sep + 'esm' + path.sep);
        return {
          path: file,
          namespace: 'source',
          sideEffects: args.path !== 'lucide-react'
        };
      });
      b.onLoad({
        filter: /.*/,
        namespace: 'source'
      }, x => ({
        contents: readFileSync(x.path),
        loader: path.extname(x.path).slice(1)
      }));
    }
  };
  return bundle({
    ...options,
    jsx: 'automatic',
    plugins: [resolveLocal]
  });
}
const test = process.argv.includes('--test');
await mkdir('dist', {
  recursive: true
});
if (test) {
  await build({
    entryPoints: ['tests/render.tsx'],
    bundle: true,
    packages: 'external',
    platform: 'node',
    format: 'esm',
    outfile: 'dist/test.mjs'
  });
  await import('./dist/test.mjs');
  await (await import('node:fs/promises')).unlink('dist/test.mjs');
} else {
  await build({
    entryPoints: ['src/main.tsx'],
    bundle: true,
    minify: true,
    platform: 'browser',
    target: 'es2022',
    outfile: 'dist/app.js',
    legalComments: 'external'
  });
  await copyFile('index.html', 'dist/index.html');
}
