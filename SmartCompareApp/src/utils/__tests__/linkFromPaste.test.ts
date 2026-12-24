/**
 * LINK-1 - what a pasted text holds. Pure functions, invented hosts only.
 *
 * linkFromPaste(raw): the one http(s) address of a text, without the marks
 * that close it; null for none, and for two different ones.
 * twoLinksFromPaste(raw): the two of a text that holds exactly two.
 * withScheme(raw): an address typed without its scheme, completed; else null.
 * holdsAddress(raw): does the text hold an address at all?
 * apart(prev, next): a blank between a link and one pasted right beside it.
 */

import {
  apart,
  holdsAddress,
  linkFromPaste,
  twoLinksFromPaste,
  withScheme,
} from '../linkFromPaste';

const LINK = 'https://shop.example.test/p/velgora-night-cream';
const OTHER = 'https://b.example.test/1';
const NAME = 'Velgora Night Cream';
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
    ['an Arabic letter mark around it goes', '\u061C' + LINK + '\u061C', LINK],
    ['an address inside its path stays', 'https://go.example.test/to/' + OTHER, 'https://go.example.test/to/' + OTHER],
    ['an address behind a colon in its path stays', 'https://go.example.test/to:' + OTHER, 'https://go.example.test/to:' + OTHER],
    ['an address behind a question mark stays', 'https://go.example.test/?' + OTHER, 'https://go.example.test/?' + OTHER],
    ['an address behind an ampersand stays', 'https://go.example.test/?a=1&' + OTHER, 'https://go.example.test/?a=1&' + OTHER],
    ['an address behind a hash stays', 'https://go.example.test/#' + OTHER, 'https://go.example.test/#' + OTHER],
    ['an address in brackets inside it stays', 'https://go.example.test/url(' + OTHER + ')', 'https://go.example.test/url(' + OTHER + ')'],
    ['a word with a colon before it goes', 'Link:' + LINK, LINK],
    ['isolates around it go', ISOLATE + LINK + POP + ' \u0639\u0637\u0631', LINK],
    ['the same address twice is one', LINK + ' ' + LINK, LINK],
    ['the same address twice without a blank is one', LINK + LINK, LINK],
    ['a scheme typed before it goes', 'https://' + LINK, LINK],
    ['two schemes typed before it go', 'http://https://' + LINK, LINK],
    ['a mark-down link whose words are the link', '[' + LINK + '](' + LINK + ')', LINK],
    ['the marks of bold, struck and fixed text go', '*' + LINK + '* ~' + LINK + '~ `' + LINK + '`', LINK],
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
    ['two addresses with nothing between', LINK + OTHER],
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

describe('twoLinksFromPaste', () => {
  it.each<[string, string, [string, string]]>([
    ['a blank between', LINK + ' ' + OTHER, [LINK, OTHER]],
    ['nothing between', LINK + OTHER, [LINK, OTHER]],
    ['a comma between', LINK + ',' + OTHER, [LINK, OTHER]],
    ['a stroke between', LINK + '|' + OTHER, [LINK, OTHER]],
    ['words round them', 'Velgora ' + LINK + ' or Solune ' + OTHER + '?', [LINK, OTHER]],
    ['a comma inside the first', LINK + '/1,50ml, ' + OTHER, [LINK + '/1,50ml', OTHER]],
    ['one of them twice', LINK + ' ' + OTHER + ' ' + LINK, [LINK, OTHER]],
  ])('%s', (_name, raw, want) => {
    expect(twoLinksFromPaste(raw)).toEqual(want);
  });

  it.each<[string, string]>([
    ['a name', 'Velgora Night Cream'],
    ['one link', LINK + ', 50 ml'],
    ['the same link twice', LINK + ' ' + LINK],
    ['three links', LINK + ' ' + OTHER + ' https://c.example.test/1'],
  ])('none: %s', (_name, raw) => {
    expect(twoLinksFromPaste(raw)).toBeNull();
  });
});

describe('withScheme', () => {
  it.each([
    ['www.shop.example.test/p/1', 'https://www.shop.example.test/p/1'],
    ['shop.example.test/p/1', 'https://shop.example.test/p/1'],
    [' www.shop.example.test ', 'https://www.shop.example.test'],
    ['(www.shop.example.test/p/1)', 'https://www.shop.example.test/p/1'],
    ['Velgora www.shop.example.test/p/1 new', 'https://www.shop.example.test/p/1'],
    [LTR + 'shop.example.test/p/1' + LTR, 'https://shop.example.test/p/1'],
    ['Link:www.shop.example.test/p/1', 'https://www.shop.example.test/p/1'],
    ['\u2022www.shop.example.test/p/1.', 'https://www.shop.example.test/p/1'],
    ['\u0627\u0644\u0631\u0627\u0628\u0637:www.shop.example.test/p/1', 'https://www.shop.example.test/p/1'],
    ['shop.example.test/to/www.b.example.test/1', 'https://shop.example.test/to/www.b.example.test/1'],
    ['[shop.example.test/p/1]', 'https://shop.example.test/p/1'],
    ['{shop.example.test/p/1}', 'https://shop.example.test/p/1'],
    ['*shop.example.test/p/1*', 'https://shop.example.test/p/1'],
    ['~shop.example.test/p/1~', 'https://shop.example.test/p/1'],
    ['`shop.example.test/p/1`', 'https://shop.example.test/p/1'],
    ["'shop.example.test/p/1'", 'https://shop.example.test/p/1'],
    ['\u2018shop.example.test/p/1\u2019', 'https://shop.example.test/p/1'],
    ['_shop.example.test/p/1', 'https://shop.example.test/p/1'],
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
    'Mr.Velgora',
    'shop.example.test',
    'shop.example.test via the app',
    'Velgora shop.example.test/p/1',
    'www.a.example.test/1 www.b.example.test/2',
    '\u0645\u062A\u062C\u0631.example.test/p/1',
    'ftp://shop.example.test/f',
    LINK,
    'https://www.shop.example.test/p/1',
    LINK + ' https://www.b.example.test/1',
    'https://www.shop.example.test/p/1' + OTHER,
    LINK + ' or www.b.example.test/1',
    'name@shop.example.test',
    '1.5',
    '.test/p',
    'shop..test/p',
  ])('unchanged: "%s"', (raw) => {
    expect(withScheme(raw)).toBeNull();
  });
});

describe('apart', () => {
  it.each<[string, string, string, string]>([
    ['a link behind a link', LINK + '/', LINK + '/' + OTHER, LINK + '/ ' + OTHER],
    ['a link behind an open query', LINK + '?a=', LINK + '?a=' + OTHER, LINK + '?a= ' + OTHER],
    ['a link without its scheme behind a link', LINK, LINK + 'www.b.example.test/1', LINK + ' www.b.example.test/1'],
    ['a link in front of a link', LINK, OTHER + '/' + LINK, OTHER + '/ ' + LINK],
    ['words behind a link', LINK, LINK + ' via the app', LINK + ' via the app'],
    ['the rest of a link behind it', LINK, LINK + '?size=50&c=1', LINK + '?size=50&c=1'],
    ['a link between words', 'See it', 'See ' + OTHER + '/it', 'See ' + OTHER + '/it'],
    ['another text', NAME, OTHER, OTHER],
    ['a link into an empty box', '', LINK, LINK],
    ['a link without its scheme behind a typed one', 'http://', 'http://www.b.example.test/1', 'http://www.b.example.test/1'],
    ['a whole link behind a typed scheme', 'HTTPS://', 'HTTPS://' + LINK, 'HTTPS://' + LINK],
    ['a link that ends in the old word', 'it', 'See ' + LINK + '/it', 'See ' + LINK + '/it'],
  ])('%s', (_name, prev, next, want) => {
    expect(apart(prev, next)).toBe(want);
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
    '(www.shop.example.test/p/1)',
    LTR + 'www.shop.example.test/p/1',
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
