// The files of the page, read as text: names, colours, width, syntax check.
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const PANEL = 'custom_components/dead_parrot/frontend/panel';
const modules = readdirSync(PANEL).filter((name) => name.endsWith('.js'));
const source = (name) => readFileSync(join(PANEL, name), 'utf8');

const draft = readFileSync('docs/adr/0014-page-draft.html', 'utf8');
const pageStyle = draft.slice(draft.indexOf('/* PAGE STYLE.'), draft.indexOf('/* END PAGE STYLE */'));

describe('tabs.js', () => {
  it('is the only place for the names and addresses of the tabs', () => {
    const words = ['Heute', 'Haus', 'Einrichten', 'Today', 'House', 'Setup'];
    const addresses = ['/today', '/house', '/setup', 'calendar-today', 'home-floor-1', 'mdi:cog'];
    for (const name of modules.filter((m) => m !== 'tabs.js')) {
      // The modules `setup-devices.js`, `setup-seers.js` and `setup-steps.js` are named after the tab, not its address.
      const text = source(name).replaceAll('./setup-devices.js', '').replaceAll('./setup-seers.js', '').replaceAll('./setup-steps.js', '');
      for (const word of words) expect(text, `${word} in ${name}`).not.toMatch(new RegExp(`\\b${word}\\b`));
      for (const address of addresses) expect(text, `${address} in ${name}`).not.toContain(address);
    }
  });

  it('has all three rows', async () => {
    // The modules it imports need a DOM only when they draw.
    const { TABS } = await import('../custom_components/dead_parrot/frontend/panel/tabs.js');
    expect(TABS.map((t) => [t.key, t.path, t.icon, t.name.de, t.name.en])).toEqual([
      ['overview', '/dead_parrot/today', 'mdi:calendar-today', 'Heute', 'Today'],
      ['house', '/dead_parrot/house', 'mdi:home-floor-1', 'Haus', 'House'],
      ['settings', '/dead_parrot/setup', 'mdi:cog', 'Einrichten', 'Setup'],
    ]);
  });
});

describe('look', () => {
  it('has no fixed colour but those of the style block of the draft', () => {
    const colour = /#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\([^)]*\)/g;
    const allowed = new Set(pageStyle.match(colour).map((c) => c.toLowerCase()));
    for (const name of modules) {
      for (const found of source(name).match(colour) ?? []) {
        expect(allowed.has(found.toLowerCase()), `${found} in ${name}`).toBe(true);
      }
    }
  });

  it('puts head and content on one edge, from --page-width', () => {
    const style = source('dead-parrot-panel.js');
    expect(style).toContain(':host{--page-width:1240px;');
    expect(style).toContain('header,main{width:100%;max-width:var(--page-width);margin-inline:auto}');
    // No other width or margin for either: the edge cannot drift apart.
    const css = style.slice(style.indexOf('export const STYLE = `'), style.indexOf('`;'));
    // Each rule as [selector, body]; the selector is the last line before `{`.
    const rules = css.split('}').map((rule) => {
      const [selector = '', body = ''] = rule.split('{').slice(-2);
      return [selector.split('\n').pop().trim(), body];
    });
    const horizontal = (selector) =>
      rules
        .filter(([s]) => s.split(',').some((part) => part.trim() === selector))
        .map(([, body]) => body)
        .join(';');
    for (const selector of ['header', 'main']) {
      const body = horizontal(selector);
      expect(body.match(/max-width/g)).toHaveLength(1);
      expect(body).not.toMatch(/(?:^|;)margin(?:-left|-right)?:/);
      // The same padding at the sides on a wide screen.
      expect(body).toMatch(/padding:\S+ 16px(?: \S+)?(?:;|$)/);
    }
  });
});

describe('npm run check', () => {
  const run = (dir) => spawnSync(process.execPath, ['scripts/check.mjs', dir], { encoding: 'utf8' });

  it('passes for the files as they are', () => {
    expect(run('custom_components/dead_parrot/frontend').status).toBe(0);
  });

  it('fails for a syntax error in any file below frontend/', () => {
    const dir = mkdtempSync(join(tmpdir(), 'dp-check-'));
    try {
      // As in the repo: without `"type": "module"` Node 22 lets a broken
      // module pass `--check`.
      writeFileSync(join(dir, 'package.json'), '{"type": "module"}\n');
      writeFileSync(join(dir, 'good.js'), 'export const a = 1;\n');
      expect(run(dir).status).toBe(0);
      const deeper = join(dir, 'panel');
      mkdirSync(deeper);
      writeFileSync(join(deeper, 'bad.js'), 'export const = ;\n');
      const result = run(dir);
      expect(result.status, result.stdout + result.stderr).toBe(1);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
});
