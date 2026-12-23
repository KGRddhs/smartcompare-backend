/**
 * LINK-1 - a pasted link arrives whole (features.ENABLE_LINK_PASTE_WHOLE).
 *
 * Off (the default) the shell is what it was: the first describe holds that,
 * beside the untouched rows of TwoInputShell.test.tsx. On: a name box lets a
 * long paste in, so a link of any length up to 2048 reaches the Link boxes
 * whole; any other text is cut to 80 characters here, where the phone's own
 * limit did it before; a Link box keeps the one address of a text; a text
 * that holds an address is no valid name. When the tab switches by itself is
 * unchanged (urlPasteDetect.ts: one bare address, nothing around it).
 *
 * Invented names and hosts only.
 */

import React from 'react';
import { act, fireEvent, render } from '@testing-library/react-native';

jest.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (k: string) => k,
    i18n: { language: 'en', changeLanguage: jest.fn() },
  }),
  initReactI18next: { type: '3rdParty', init: jest.fn() },
}));

jest.mock('react-native', () => {
  const actual = jest.requireActual('../../../__mocks__/react-native');
  return { ...actual, Keyboard: { dismiss: jest.fn() } };
});

import TwoInputShell, { __resetTwoInputCacheForTests } from '../TwoInputShell';
import { features } from '../../config/features';
import en from '../../i18n/en.json';
import ar from '../../i18n/ar.json';

const FLAG = 'ENABLE_LINK_PASTE_WHOLE';
const KEPT = 'home.compare.link_kept_caption';
const WHERE = 'home.compare.link_box_caption';
const SHIPPED = Object.getOwnPropertyDescriptor(features, FLAG);

const LINK = 'https://shop.example.test/p/velgora-night-cream';
const LONG_LINK = LINK + '?ref=' + 'a1b2'.repeat(30);
const OTHER = 'https://other.example.test/p/solune-day-cream';
const NAME = 'Velgora Night Cream';
const LONG_NAME =
  'Velgora Night Cream with a very long shop title that goes far over the limit of a name for no good reason';

type Which = 'a' | 'b';
type Mode = 'text' | 'url';

function setFlag(on: boolean) {
  Object.defineProperty(features, FLAG, { configurable: true, enumerable: true, get: () => on });
}

function shell(mode: Mode) {
  const cb = { onSubmit: jest.fn(), onPasteSplit: jest.fn(), onModeAutoswitch: jest.fn() };
  const ui = (m: Mode) => <TwoInputShell mode={m} {...cb} />;
  const r = render(ui(mode));
  const input = (w: Which) => r.getByTestId(`two-input-shell-${w}-input`);
  return {
    cb,
    to: (m: Mode) => r.rerender(ui(m)),
    type: (w: Which, text: string) => fireEvent.changeText(input(w), text),
    blur: (w: Which) => fireEvent(input(w), 'blur'),
    value: (w: Which) => input(w).props.value,
    limit: (w: Which) => input(w).props.maxLength,
    valid: (w: Which) =>
      r.getByTestId(`two-input-shell-${w}-circle`).props.accessibilityLabel !== undefined,
    caption: (w: Which) => {
      const node = r.queryByTestId(`two-input-shell-caption-link-${w}`);
      return node ? node.props.children : null;
    },
    switched: () => r.queryByTestId('two-input-shell-caption-mode-switch') !== null,
    enter: (w: Which) => fireEvent(input(w), 'submitEditing'),
  };
}

beforeEach(() => {
  __resetTwoInputCacheForTests();
});

afterEach(() => {
  jest.useRealTimers();
  if (SHIPPED) Object.defineProperty(features, FLAG, SHIPPED);
  else delete (features as Record<string, unknown>)[FLAG];
});

describe('LINK-1 off: the shell as it was', () => {
  it('the flag exists and ships off', () => {
    expect(SHIPPED).toBeDefined();
    expect((features as Record<string, unknown>)[FLAG]).toBe(false);
  });

  it('the limits of the boxes: 80 for a name, 2048 for a link', () => {
    setFlag(false);
    const s = shell('text');
    expect([s.limit('a'), s.limit('b')]).toEqual([80, 80]);
    s.to('url');
    expect([s.limit('a'), s.limit('b')]).toEqual([2048, 2048]);
  });

  it.each<[string, Mode, string, string, string]>([
    ['a link among words in a Link box', 'url', 'Look at this ' + LINK, 'Look at this ' + LINK, ''],
    ['a link with a comma in a Link box', 'url', LINK + ',50ml', LINK, '50ml'],
    ['a link without its scheme in a Link box', 'url', 'www.shop.example.test/p/1', 'www.shop.example.test/p/1', ''],
    ['a link among words in a name box', 'text', NAME + ' ' + LINK, NAME + ' ' + LINK, ''],
    ['two names in a name box', 'text', NAME + ' vs Solune Day Cream', NAME, 'Solune Day Cream'],
    ['a text over the limit', 'text', LONG_NAME, LONG_NAME, ''],
  ])('%s: both boxes hold what they held, no new caption', (_name, mode, paste, a, b) => {
    setFlag(false);
    const s = shell(mode);
    s.type('a', paste);
    s.blur('a');
    expect([s.value('a'), s.value('b')]).toEqual([a, b]);
    expect([s.caption('a'), s.caption('b')]).toEqual([null, null]);
  });
});

describe('LINK-1 on: a name box', () => {
  beforeEach(() => setFlag(true));

  it('lets a paste of up to 2048 characters in', () => {
    const s = shell('text');
    expect([s.limit('a'), s.limit('b')]).toEqual([2048, 2048]);
  });

  it('a long bare link moves to Link whole, and the name box is as before', () => {
    const s = shell('text');
    s.type('b', NAME);
    s.type('b', LONG_LINK);
    expect(LONG_LINK.length).toBeGreaterThan(160);
    expect(s.cb.onModeAutoswitch).toHaveBeenCalledWith('text', 'url');
    expect(s.value('b')).toBe(NAME);
    expect(s.switched()).toBe(true);
    s.to('url');
    expect(s.value('a')).toBe(LONG_LINK);
    expect(s.valid('a')).toBe(true);
  });

  it('a mark that closes the sentence does not move with the link', () => {
    const s = shell('text');
    s.type('a', LINK + '.');
    s.to('url');
    expect(s.value('a')).toBe(LINK);
  });

  it('a long name is cut to its first 80 characters and is valid', () => {
    const s = shell('text');
    s.type('a', LONG_NAME);
    s.blur('a');
    expect(s.value('a')).toBe(LONG_NAME.slice(0, 80));
    expect(s.valid('a')).toBe(true);
    expect(s.caption('a')).toBeNull();
  });

  it('a cut never leaves half of a character', () => {
    const s = shell('text');
    s.type('a', 'x'.repeat(79) + '\u{1F339}' + 'y');
    expect(s.value('a')).toBe('x'.repeat(79));
  });

  it('a full box takes no typed character, wherever it is typed; it can be shortened', () => {
    const full = LONG_NAME.slice(0, 80);
    const s = shell('text');
    s.type('a', full);
    s.type('a', full + 'z');
    expect(s.value('a')).toBe(full);
    s.type('a', 'z' + full);
    expect(s.value('a')).toBe(full);
    s.type('a', full.slice(0, 79));
    expect(s.value('a')).toBe(full.slice(0, 79));
  });

  it('a paste among words is cut to the room there is; the words round it stay', () => {
    const s = shell('text');
    s.type('a', 'a'.repeat(20) + 'b'.repeat(20));
    s.type('a', 'a'.repeat(20) + 'c'.repeat(60) + 'b'.repeat(20));
    expect(s.value('a')).toBe('a'.repeat(20) + 'c'.repeat(40) + 'b'.repeat(20));
  });

  it('two long names arrive whole, one in each box', () => {
    const left = 'Velgora Night Cream for a dry skin in a fifty millilitres jar';
    const right = 'Solune Day Cream for a normal skin in a hundred millilitres jar';
    const s = shell('text');
    s.type('a', left + ' vs ' + right);
    expect((left + ' vs ' + right).length).toBeGreaterThan(100);
    expect([s.value('a'), s.value('b')]).toEqual([left, right]);
    expect(s.cb.onPasteSplit).toHaveBeenCalledWith('a');
  });

  it('of two names, one over the limit is cut to 80', () => {
    const s = shell('text');
    s.type('a', NAME + ' vs ' + LONG_NAME);
    expect([s.value('a'), s.value('b')]).toEqual([NAME, LONG_NAME.slice(0, 80)]);
  });

  it('a comma after the first 80 characters splits nothing', () => {
    const s = shell('text');
    s.type('a', LONG_NAME + ', 50 ml');
    expect([s.value('a'), s.value('b')]).toEqual([LONG_NAME.slice(0, 80), '']);
    expect(s.cb.onPasteSplit).not.toHaveBeenCalled();
  });

  it.each<[string, string]>([
    ['a link among words', NAME + ' ' + LINK],
    ['a link after more than 80 characters', LONG_NAME + ' ' + LINK],
    ['two links', LINK + ' vs ' + OTHER],
    ['a link without its scheme', 'www.shop.example.test/p/velgora,50ml'],
  ])('%s: the text stays, is no valid name, and a caption says where a link goes', (_name, paste) => {
    const s = shell('text');
    s.type('b', paste);
    expect([s.value('a'), s.value('b')]).toEqual(['', paste]);
    expect(s.cb.onModeAutoswitch).not.toHaveBeenCalled();
    expect(s.cb.onPasteSplit).not.toHaveBeenCalled();
    expect([s.caption('a'), s.caption('b')]).toEqual([null, WHERE]);
    s.blur('b');
    expect(s.valid('b')).toBe(false);
  });

  it('a bare link while Link holds one already: no switch, kept whole, the caption', () => {
    const s = shell('url');
    s.type('a', OTHER);
    s.to('text');
    s.type('a', LONG_LINK);
    expect(s.cb.onModeAutoswitch).not.toHaveBeenCalled();
    expect(s.value('a')).toBe(LONG_LINK);
    expect(s.caption('a')).toBe(WHERE);
    s.blur('a');
    expect(s.valid('a')).toBe(false);
  });

  it('the caption comes back when the box is left, and goes after its time', () => {
    jest.useFakeTimers();
    const s = shell('text');
    s.type('a', NAME + ' ' + LINK);
    act(() => { jest.advanceTimersByTime(2600); });
    expect(s.caption('a')).toBeNull();
    s.blur('a');
    expect(s.caption('a')).toBe(WHERE);
    act(() => { jest.advanceTimersByTime(2600); });
    expect(s.caption('a')).toBeNull();
  });

  it('a text that loses its link is a name again', () => {
    const s = shell('text');
    s.type('a', LONG_NAME + ' ' + LINK);
    s.type('a', LONG_NAME + ' https:/');
    s.blur('a');
    expect(s.value('a')).toBe(LONG_NAME.slice(0, 80));
    expect(s.valid('a')).toBe(true);
  });

  it('a link taken out from between words: the first 80 characters stay', () => {
    const s = shell('text');
    s.type('a', 'a'.repeat(50) + ' ' + LINK + ' ' + 'b'.repeat(50));
    s.type('a', 'a'.repeat(50) + ' ' + 'b'.repeat(50));
    expect(s.value('a')).toBe('a'.repeat(50) + ' ' + 'b'.repeat(29));
  });
});

describe('LINK-1 on: a Link box', () => {
  beforeEach(() => setFlag(true));

  it.each<[string, string]>([
    ['words before it', 'Look at this ' + LINK],
    ['words after it', LINK + ' via the app'],
    ['words with a comma', 'Velgora, 50 ml: ' + LINK + ' (new)'],
    ['a full stop after it', LINK + '.'],
  ])('keeps the one link of a paste: %s', (_name, paste) => {
    const s = shell('url');
    s.type('b', paste);
    expect([s.value('a'), s.value('b')]).toEqual(['', LINK]);
    expect([s.caption('a'), s.caption('b')]).toEqual([null, KEPT]);
    s.blur('b');
    expect(s.valid('b')).toBe(true);
  });

  it.each<[string, string, string]>([
    ['a bare link', LINK, LINK],
    ['a long bare link', LONG_LINK, LONG_LINK],
    ['blanks around it', ' ' + LINK + ' ', LINK],
    ['a comma inside it', LINK + ',50ml', LINK + ',50ml'],
    ['no scheme', 'www.shop.example.test/p/1,2', 'https://www.shop.example.test/p/1,2'],
  ])('%s: the whole link, no caption', (_name, paste, want) => {
    const s = shell('url');
    s.type('a', paste);
    s.blur('a');
    expect([s.value('a'), s.value('b')]).toEqual([want, '']);
    expect(s.valid('a')).toBe(true);
    expect(s.caption('a')).toBeNull();
    expect(s.cb.onPasteSplit).not.toHaveBeenCalled();
  });

  it('typed without its scheme, it is completed when the box is left', () => {
    const s = shell('url');
    s.type('a', 'shop.exa');
    s.type('a', 'shop.example.test');
    expect(s.value('a')).toBe('shop.example.test');
    s.blur('a');
    expect(s.value('a')).toBe('https://shop.example.test');
    expect(s.valid('a')).toBe(true);
  });

  it('a paste over a longer link is put right when the box is left', () => {
    const s = shell('url');
    s.type('a', LONG_LINK);
    s.type('a', LINK + ' via the app');
    s.blur('a');
    expect(s.value('a')).toBe(LINK);
    expect(s.valid('a')).toBe(true);
    expect(s.caption('a')).toBe(KEPT);
  });

  it('two links with a comma between them fill both boxes, as before', () => {
    const s = shell('url');
    s.type('a', LINK + ', ' + OTHER);
    expect([s.value('a'), s.value('b')]).toEqual([LINK, OTHER]);
    expect(s.cb.onPasteSplit).toHaveBeenCalledWith('a');
  });

  it('two links with a comma, while the other box holds one: the text stays and is not valid', () => {
    const third = 'https://third.example.test/p/1';
    const s = shell('url');
    s.type('b', OTHER);
    s.type('a', LINK + ',' + third);
    s.blur('a');
    expect([s.value('a'), s.value('b')]).toEqual([LINK + ',' + third, OTHER]);
    expect(s.valid('a')).toBe(false);
  });

  it.each<[string, string]>([
    ['two links with a blank between them', LINK + ' ' + OTHER],
    ['no link at all', 'not a url'],
    ['another scheme', 'ftp://shop.example.test/f'],
  ])('%s: the text stays and is not valid', (_name, paste) => {
    const s = shell('url');
    s.type('a', paste);
    s.blur('a');
    expect(s.value('a')).toBe(paste);
    expect(s.valid('a')).toBe(false);
    expect(s.caption('a')).toBeNull();
  });

  it('Compare hands over the links alone', () => {
    const s = shell('url');
    s.type('a', 'Look at this ' + LINK);
    s.blur('a');
    s.type('b', 'and ' + OTHER + ' too');
    s.blur('b');
    s.enter('b');
    expect(s.cb.onSubmit).toHaveBeenCalledWith(LINK, OTHER);
  });
});

describe('LINK-1: the two new captions', () => {
  it.each([KEPT, WHERE])('%s stands in both languages', (key) => {
    const texts = [en, ar].map((file) => (file as Record<string, string>)[key]);
    expect(typeof texts[0]).toBe('string');
    expect(texts[0]).toMatch(/^[A-Z][^.]*$/);
    expect(typeof texts[1]).toBe('string');
    expect(texts[1]).toMatch(/[\u0621-\u064A]/);
    expect(texts[1]).not.toMatch(/[A-Za-z]/);
  });
});
