// `npm run check`: the syntax of every .js file below frontend/, the card and
// the page. Exits with 1 when one does not parse. A directory can be given
// instead, for the test of this script.
import { spawnSync } from 'node:child_process';
import { readdirSync } from 'node:fs';
import { join, resolve } from 'node:path';

const root = resolve(process.argv[2] ?? 'custom_components/dead_parrot/frontend');

function scripts(dir) {
  return readdirSync(dir, { withFileTypes: true })
    .sort((a, b) => a.name.localeCompare(b.name))
    .flatMap((entry) => {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) return scripts(path);
      return entry.isFile() && entry.name.endsWith('.js') ? [path] : [];
    });
}

const files = scripts(root);
let failed = files.length === 0;
if (failed) console.error(`No .js file below ${root}`);
for (const file of files) {
  const result = spawnSync(process.execPath, ['--check', file], { stdio: 'inherit' });
  if (result.status !== 0) failed = true;
}
process.exit(failed ? 1 : 0);
