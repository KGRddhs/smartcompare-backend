/**
 * LINK-1 - what a pasted text holds. Pure functions, invented hosts only.
 *
 * linkFromPaste(raw): the one http(s) address of a text, without the marks
 * that close it; null for none, and for two different ones.
 * withScheme(raw): an address typed without its scheme, completed; else null.
 * holdsAddress(raw): does the text hold an address at all?
 */

import { holdsAddress, linkFromPaste, withScheme } from '../linkFromPaste';

const LINK = 'https://shop.example.test/p/velgora-night-cream';
const LTR = '\u200E';
const ISOLATE = '\u2066';
const POP = '\u2069';

describe('linkFromPaste', () => {
  const one: [string, string, string][] = [
    ['the address alone', LINK, LINK],
    ['blanks around it', '  ' + LINK + ' \n', LINK],
    ['words before it', 'Look at this ' + LINK, LINK],
    ['words after it', LINK + ' via the app', LINK],
    ['a line before and after it', 'Velgora Night Cream\n' + LINK + '\nShared today', LINK],
    ['its query and its fragment stay', 'x ' + LINK + '?size=50&c=a,b#top y', LINK + '?size=50&c=a,b#top'],
    ['a comma inside it stays', LINK + ',50ml', LINK + ',50ml'],
    ['an address inside its query stays', LINK + '?u=https://b.example.test/1', LINK + '?u=https://b.example.test/1'],
    ['a full stop after it goes', 'See ' + LINK + '.', LINK],
    ['an Arabic comma after it goes', LINK + '\u060C \u0634\u0627\u0647\u062F', LINK],
    ['an Arabic question mark after it goes', LINK + '\u061F', LINK],
    ['three marks after it go', LINK + '?!.', LINK],
    ['brackets around it go', 'Velgora (' + LINK + ')', LINK],
    ['a bracket pair inside it stays', LINK + '_(50ml)', LINK + '_(50ml)'],
    ['quotes around it go', '"' + LINK + '" and \u201C' + LINK + '\u201D', LINK],
    ['a page mark-up around it goes', '<a href="' + LINK + '">Velgora</a>', LINK],
    ['a mark-down link', '[Velgora](' + LINK + ')', LINK],
    ['direction marks around it go', LTR + LINK + LTR, LINK],
    ['isolates around it go', ISOLATE + LINK + POP + ' \u0639\u0637\u0631', LINK],
    ['the same address twice is one', LINK + ' ' + LINK, LINK],
    ['Arabic words in its path stay', 'https://shop.example.test/\u0639\u0637\u0631', 'https://shop.example.test/\u0639\u0637\u0631'],
    ['a scheme in capitals', 'HTTPS://shop.example.test/p/1 now', 'HTTPS://shop.example.test/p/1'],
    ['http counts too', 'x http://shop.example.test/p/1', 'http://shop.example.test/p/1'],
  ];
  it.each(one)('%s', (_name, raw, want) => {
    expect(linkFromPaste(raw)).toBe(want);
  });

  const none: [string, string][] = [
    ['an empty text', ''],
    ['blanks', ' \n '],
    ['a name', 'Velgora Night Cream 50 ml'],
    ['two addresses with a blank between', LINK + ' https://b.example.test/1'],
    ['two addresses with a comma between', LINK + ',https://b.example.test/1'],
    ['two addresses with an Arabic comma between', LINK + '\u060Chttps://b.example.test/1'],
    ['a scheme without a host', 'https://'],
    ['another scheme', 'ftp://shop.example.test/f'],
    ['an address without its scheme', 'www.shop.example.test/p/1'],
  ];
  it.each(none)('none: %s', (_name, raw) => {
    expect(linkFromPaste(raw)).toBeNull();
  });

  it('a long text of closing marks ends at once', () => {
    const started = Date.now();
    expect(linkFromPaste(LINK + '.)'.repeat(990))).toBe(LINK);
    expect(Date.now() - started).toBeLessThan(500);
  });
});

describe('withScheme', () => {
  it.each([
    ['www.shop.example.test/p/1', 'https://www.shop.example.test/p/1'],
    ['shop.example.test/p/1', 'https://shop.example.test/p/1'],
    [' shop.example.test ', 'https://shop.example.test'],
    ['shop.example.test:8443/p', 'https://shop.example.test:8443/p'],
    ['shop.example.test?p=1,2', 'https://shop.example.test?p=1,2'],
    ['shop.example.test/p/1.', 'https://shop.example.test/p/1'],
  ])('%s', (raw, want) => {
    expect(withScheme(raw)).toBe(want);
  });

  it.each([
    '',
    'velgora',
    'not a url',
    'shop.example.test via the app',
    'ftp://shop.example.test/f',
    LINK,
    'name@shop.example.test',
    '1.5',
    '.test/p',
    'shop..test/p',
  ])('unchanged: "%s"', (raw) => {
    expect(withScheme(raw)).toBeNull();
  });
});

describe('holdsAddress', () => {
  it.each([
    LINK,
    'Velgora Night Cream ' + LINK,
    LINK + ' https://b.example.test/1',
    LTR + LINK,
    'www.shop.example.test/p/1',
    'Velgora www.shop.example.test',
  ])('yes: %s', (raw) => {
    expect(holdsAddress(raw)).toBe(true);
  });

  it.each([
    '',
    'Velgora Night Cream 50 ml',
    'Velgora No. 5, Night',
    'https',
    'https://',
    'shop.example.test',
    'www. Velgora',
  ])('no: "%s"', (raw) => {
    expect(holdsAddress(raw)).toBe(false);
  });
});
