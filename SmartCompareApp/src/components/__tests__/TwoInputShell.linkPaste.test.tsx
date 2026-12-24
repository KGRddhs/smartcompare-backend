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
const W_LINK = 'https://www.shop.example.test/p/1';
const W_OTHER = 'https://www.other.example.test/p/2';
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
    // the last letter and the leaving of the box in one run, with no render between
    typeAndBlur: (w: Which, text: string) => {
      const { onChangeText, onBlur } = input(w).props;
      act(() => {
        onChangeText(text);
        onBlur();
      });
    },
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
    close: () => r.unmount(),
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

  it.each<[string, Mode, string, string, string, boolean]>([
    ['a link among words in a Link box', 'url', 'Look at this ' + LINK, 'Look at this ' + LINK, '', false],
    ['a link with a comma in a Link box', 'url', LINK + ',50ml', LINK, '50ml', true],
    ['a link without its scheme in a Link box', 'url', 'www.shop.example.test/p/1', 'www.shop.example.test/p/1', '', false],
    ['two links with a blank between them', 'url', LINK + ' ' + OTHER, LINK + ' ' + OTHER, '', true],
    ['two links with nothing between them', 'url', LINK + OTHER, LINK + OTHER, '', true],
    ['a link among words in a name box', 'text', NAME + ' ' + LINK, NAME + ' ' + LINK, '', true],
    ['a link without its scheme in a name box', 'text', 'www.shop.example.test/p/1', 'www.shop.example.test/p/1', '', true],
    ['two names in a name box', 'text', NAME + ' vs Solune Day Cream', NAME, 'Solune Day Cream', true],
    ['a text over the limit', 'text', LONG_NAME, LONG_NAME, '', false],
  ])('%s: both boxes hold what they held, no new caption', (_name, mode, paste, a, b, valid) => {
    setFlag(false);
    const s = shell(mode);
    s.type('a', paste);
    s.blur('a');
    expect([s.value('a'), s.value('b')]).toEqual([a, b]);
    expect(s.valid('a')).toBe(valid);
    expect([s.caption('a'), s.caption('b')]).toEqual([null, null]);
  });

  it('a second link pasted right behind the first makes one text, valid as before', () => {
    setFlag(false);
    const s = shell('url');
    s.type('a', LINK + '/');
    s.type('a', LINK + '/' + OTHER);
    s.blur('a');
    expect([s.value('a'), s.value('b')]).toEqual([LINK + '/' + OTHER, '']);
    expect(s.valid('a')).toBe(true);
  });

  it.each<[string, string]>([
    ['a full stop after it', LINK + '.'],
    ['a second link after a comma', LINK + ',' + OTHER],
  ])('a bare text that starts as a link moves to Link as it is: %s', (_name, paste) => {
    setFlag(false);
    const s = shell('text');
    s.type('a', paste);
    s.to('url');
    expect([s.value('a'), s.value('b')]).toEqual([paste, '']);
  });

  it('what was typed in the Link boxes is as it was when the tab comes back', () => {
    setFlag(false);
    const s = shell('url');
    for (const box of ['a', 'b'] as const) {
      ['www.shop', 'www.shop.example', 'www.shop.example.test/p/1'].forEach((text) => s.type(box, text));
    }
    s.to('text');
    s.to('url');
    expect([s.value('a'), s.value('b')]).toEqual(['www.shop.example.test/p/1', 'www.shop.example.test/p/1']);
  });
});

describe('LINK-1 on: a name box', () => {
  beforeEach(() => setFlag(true));

  it('has room for 2048 characters', () => {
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
    s.blur('a');
    expect(s.value('a')).toBe(LONG_LINK);
    expect(s.valid('a')).toBe(true);
  });

  it('a mark that closes the sentence does not move with the link', () => {
    const s = shell('text');
    s.type('a', LINK + '.');
    s.to('url');
    expect(s.value('a')).toBe(LINK);
  });

  it('two links with no blank between them fill both Link boxes', () => {
    const s = shell('text');
    s.type('b', LINK + ',' + LONG_LINK);
    expect(s.cb.onModeAutoswitch).toHaveBeenCalledWith('text', 'url');
    expect([s.value('a'), s.value('b')]).toEqual(['', '']);
    s.to('url');
    expect([s.value('a'), s.value('b')]).toEqual([LINK, LONG_LINK]);
    expect([s.valid('a'), s.valid('b')]).toEqual([true, true]);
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

  it('two such characters side by side: the one that stood there stays whole', () => {
    const full = 'x'.repeat(39) + '\u{1F339}' + 'y'.repeat(39);
    const s = shell('text');
    s.type('a', full);
    s.type('a', 'x'.repeat(39) + '\u{1F338}\u{1F339}' + 'y'.repeat(39));
    expect(full.length).toBe(80);
    expect(s.value('a')).toBe(full);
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

  it('a name box holds its whole text, link and words, when its tab comes back', () => {
    const s = shell('text');
    s.type('a', NAME + ' ' + LINK);
    s.to('url');
    s.to('text');
    expect(s.value('a')).toBe(NAME + ' ' + LINK);
    expect(s.valid('a')).toBe(false);
  });

  it.each<Which>(['a', 'b'])('the caption comes back when box %s is left, and goes after its time', (box) => {
    jest.useFakeTimers();
    const s = shell('text');
    const other = box === 'a' ? 'b' : 'a';
    s.type(box, NAME + ' ' + LINK);
    act(() => { jest.advanceTimersByTime(2600); });
    expect(s.caption(box)).toBeNull();
    s.type(box, NAME + ' ' + LINK + 's');
    expect(s.caption(box)).toBeNull();
    s.blur(box);
    expect([s.caption(box), s.caption(other)]).toEqual([WHERE, null]);
    act(() => { jest.advanceTimersByTime(2600); });
    expect(s.caption(box)).toBeNull();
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
    ['a scheme before it', 'https://' + LINK],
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

  it('words before a link without its scheme: the caption, on the paste and when the box is left', () => {
    const text = 'Link: www.shop.example.test/p/1';
    const s = shell('url');
    s.type('a', text);
    expect([s.value('a'), s.caption('a')]).toEqual([W_LINK, KEPT]);
    s.type('b', LONG_LINK);
    s.type('b', text);
    expect(s.value('b')).toBe(text);
    s.blur('b');
    expect([s.value('b'), s.caption('b')]).toEqual([W_LINK, KEPT]);
  });

  it.each(['http://', 'https://'])('a link pasted behind a typed %s is one link', (scheme) => {
    const s = shell('url');
    s.type('a', scheme);
    s.type('a', scheme + 'www.shop.example.test/p/1');
    expect([s.value('a'), s.value('b')]).toEqual([scheme + 'www.shop.example.test/p/1', '']);
    expect(s.caption('a')).toBeNull();
    s.blur('a');
    expect(s.valid('a')).toBe(true);
  });

  it('typed without its scheme, it is completed when the box is left', () => {
    const s = shell('url');
    s.type('a', OTHER);
    s.type('b', 'shop.exa');
    s.type('b', 'shop.example.test');
    s.type('b', 'shop.example.test/p/1');
    expect(s.value('b')).toBe('shop.example.test/p/1');
    s.blur('b');
    expect([s.value('a'), s.value('b')]).toEqual([OTHER, 'https://shop.example.test/p/1']);
    expect(s.valid('b')).toBe(true);
    expect([s.caption('a'), s.caption('b')]).toEqual([null, null]);
  });

  it('a name with a dot in it is no link', () => {
    const s = shell('url');
    s.type('a', 'Mr.Velgora');
    s.blur('a');
    expect(s.value('a')).toBe('Mr.Velgora');
    expect(s.valid('a')).toBe(false);
  });

  it('the last letter counts when the box is left in the same moment', () => {
    const s = shell('url');
    s.type('a', 'www.shop');
    s.type('a', 'www.shop.example');
    s.type('a', 'www.shop.example.test/p/1');
    s.typeAndBlur('a', 'www.shop.example.test/p/12');
    expect(s.value('a')).toBe('https://www.shop.example.test/p/12');
    expect(s.valid('a')).toBe(true);
  });

  const TYPED = ['www.shop', 'www.shop.example', 'www.shop.example.test/p/1'];
  it.each<[string, Which, string[], string]>([
    ['without its scheme', 'a', TYPED, 'https://www.shop.example.test/p/1'],
    ['without its scheme', 'b', TYPED, 'https://www.shop.example.test/p/1'],
    ['with words after it', 'b', [LONG_LINK, LINK + ' via the app'], LINK],
  ])('a link %s in box %s, not left before the tab changed, is right when the tab comes back', (_name, box, steps, want) => {
    const s = shell('url');
    steps.forEach((text) => s.type(box, text));
    s.to('text');
    s.to('url');
    expect([s.value('a'), s.value('b')]).toEqual(box === 'a' ? [want, ''] : ['', want]);
    expect(s.valid(box)).toBe(true);
    s.blur(box);
    expect(s.value(box)).toBe(want);
  });

  it('a paste over a longer link is put right when the box is left', () => {
    const s = shell('url');
    s.type('b', LONG_LINK);
    s.type('b', LINK + ' via the app');
    s.blur('b');
    expect(s.value('b')).toBe(LINK);
    expect(s.valid('b')).toBe(true);
    expect([s.caption('a'), s.caption('b')]).toEqual([null, KEPT]);
  });

  it.each<[string, string, string, string]>([
    ['a comma between them', LINK + ', ' + OTHER, LINK, OTHER],
    ['a blank between them', LINK + ' ' + OTHER, LINK, OTHER],
    ['nothing between them', LINK + OTHER, LINK, OTHER],
    ['a comma inside the first', LINK + '/1,50ml, ' + OTHER, LINK + '/1,50ml', OTHER],
    ['a comma inside its query', LINK + '?size=50,100 vs ' + OTHER, LINK + '?size=50,100', OTHER],
    ['a long second one', LINK + ', ' + LONG_LINK, LINK, LONG_LINK],
    ['a long first one', LONG_LINK + ', ' + OTHER, LONG_LINK, OTHER],
  ])('two links with %s fill both boxes', (_name, paste, a, b) => {
    for (const box of ['a', 'b'] as const) {
      __resetTwoInputCacheForTests();
      const s = shell('url');
      s.type(box, paste);
      expect([s.value('a'), s.value('b')]).toEqual([a, b]);
      expect(s.cb.onPasteSplit).toHaveBeenCalledWith(box);
      s.blur('a');
      s.blur('b');
      expect([s.valid('a'), s.valid('b')]).toEqual([true, true]);
      s.close();
    }
  });

  it.each<[string, string, string, [string, string]]>([
    ['right behind the first', LINK, LINK + OTHER, [LINK, OTHER]],
    ['behind a first that ends in a slash', LINK + '/', LINK + '/' + OTHER, [LINK + '/', OTHER]],
    ['behind a first that ends in an open query', LINK + '?a=', LINK + '?a=' + OTHER, [LINK + '?a=', OTHER]],
    ['right in front of the first', LINK, OTHER + '/' + LINK, [OTHER + '/', LINK]],
  ])('a second link pasted %s: one in each box', (_name, first, both, want) => {
    for (const box of ['a', 'b'] as const) {
      __resetTwoInputCacheForTests();
      const s = shell('url');
      s.type(box, first);
      s.type(box, both);
      expect([s.value('a'), s.value('b')]).toEqual(want);
      s.close();
    }
  });

  it.each<[string, string, string]>([
    ['the first', W_LINK, OTHER],
    ['the second', LINK, W_OTHER],
    ['both', W_LINK, W_OTHER],
  ])('www. in %s of two links changes nothing: in one paste or one beside the other, both arrive', (_name, a, b) => {
    for (const box of ['a', 'b'] as const) {
      for (const steps of [[a + ' ' + b], [a + b], [a, a + b], [b, a + b]]) {
        __resetTwoInputCacheForTests();
        const s = shell('url');
        steps.forEach((text) => s.type(box, text));
        s.blur('a');
        s.blur('b');
        expect([s.value('a'), s.value('b')]).toEqual([a, b]);
        expect([s.valid('a'), s.valid('b')]).toEqual([true, true]);
        s.close();
      }
    }
  });

  it('a link that leads on to another stays one link', () => {
    const through = 'https://go.example.test/links/1/to/' + OTHER;
    const s = shell('url');
    s.type('a', 'Look at this ' + through);
    s.blur('a');
    expect([s.value('a'), s.value('b')]).toEqual([through, '']);
    expect(s.valid('a')).toBe(true);
  });

  it('two links without their scheme are not split at a comma inside the first', () => {
    const text = 'www.shop.example.test/p/1,50ml, www.other.example.test/p/2';
    const s = shell('url');
    s.type('a', text);
    s.blur('a');
    expect([s.value('a'), s.value('b')]).toEqual([text, '']);
    expect(s.valid('a')).toBe(false);
  });

  it('a letter typed into a box that holds two links splits nothing', () => {
    const s = shell('url');
    s.type('a', OTHER);
    s.type('b', LINK + ' ' + LONG_LINK);
    s.type('a', '');
    s.type('b', LINK + ' ' + LONG_LINK + '1');
    expect([s.value('a'), s.value('b')]).toEqual(['', LINK + ' ' + LONG_LINK + '1']);
  });

  it.each<[string, string]>([
    ['a comma', ','],
    ['a blank', ' '],
    ['nothing', ''],
  ])('two links with %s between them, while the other box holds one: the text stays, not valid', (_name, mark) => {
    const third = 'https://third.example.test/p/1';
    const s = shell('url');
    s.type('b', OTHER);
    s.type('a', LINK + mark + third);
    s.blur('a');
    expect([s.value('a'), s.value('b')]).toEqual([LINK + mark + third, OTHER]);
    expect(s.valid('a')).toBe(false);
  });

  it.each([
    'https://third.example.test/p/1',
    'https://www.third.example.test/p/1',
  ])('%s pasted behind the first, while the other box holds one: both stay, not valid', (third) => {
    const s = shell('url');
    s.type('b', OTHER);
    s.type('a', LINK + '/');
    s.type('a', LINK + '/' + third);
    s.blur('a');
    expect([s.value('a'), s.value('b')]).toEqual([LINK + '/ ' + third, OTHER]);
    expect(s.valid('a')).toBe(false);
  });

  it.each<[string, string]>([
    ['three links', LINK + ' ' + OTHER + ' https://third.example.test/p/1'],
    ['three links, a comma inside the first', LINK + '/1,50ml, ' + OTHER + ', https://third.example.test/p/1'],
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

describe('LINK-1 on: a caption stands in its own tab only', () => {
  beforeEach(() => setFlag(true));

  it.each<[string, Mode, Mode, string, string]>([
    ['the rest was removed', 'url', 'text', 'Look at this ' + LINK, KEPT],
    ['where a link goes', 'text', 'url', NAME + ' ' + LINK, WHERE],
  ])('%s', (_name, from, to, paste, caption) => {
    const s = shell(from);
    s.type('a', paste);
    expect(s.caption('a')).toBe(caption);
    s.to(to);
    expect([s.caption('a'), s.caption('b')]).toEqual([null, null]);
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
