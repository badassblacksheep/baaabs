import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

test('the Eye Lab publishes the same image for link previews and the loading poster', () => {
  const site = new URL('../site/', import.meta.url);
  const page = readFileSync(new URL('eyes.html', site), 'utf8');
  const config = JSON.parse(readFileSync(new URL('assets/eye-preview.json', site), 'utf8'));
  const image = new URL(config.image, config.page).href;
  const jpeg = readFileSync(new URL('.' + config.image, site));
  assert.equal(jpeg.readUInt16BE(0), 0xffd8);
  assert.ok(page.includes('property="og:image" content="' + image + '"'));
  assert.ok(page.includes('name="twitter:image" content="' + image + '"'));
  assert.ok(page.includes('name="twitter:card" content="summary_large_image"'));
  assert.ok(page.includes('id="eye-model" poster="' + config.image + '"'));
  assert.ok(page.includes('rel="canonical" href="' + config.page + '"'));
});
