/**
 * LINK-1 - what a pasted text holds, for the two boxes of TwoInputShell.
 *
 * Pure functions over one text: no state, no network, no copy. When the tab
 * switches by itself is not decided here: that rule stays in
 * urlPasteDetect.ts (one bare address, nothing around it).
 */

/** An address ends at a blank, a mark of text direction, a double quote or an angle bracket. */
const BREAK = /[\s\u061C\u200B-\u200F\u202A-\u202E\u2060-\u2069\uFEFF"<>\u201C\u201D\u00AB\u00BB]+/;

/** A scheme that was typed in front of a pasted address. */
const TWICE = /(?:https?:\/\/)+(?=https?:\/\/)/gi;

/**
 * A scheme starts a new address, also right after other text. Behind one of these
 * marks it belongs to the address before it: a link that leads on to another.
 */
const GLUED = /([^=/:?&#(]|\]\()(?=https?:\/\/)/gi;

/** What a pasted link starts with. */
const START = /^(?:https?:\/\/|www\.)/i;

/** A mark that closes a sentence, a quote or a chat's bold text, or opens a bracket: never the end of an address. */
const CLOSER = /[.,;:!?*~|`([{'\u2018\u2019\u060C\u061B\u061F\u06D4]$/;

const OPENING: Readonly<Record<string, string>> = { ')': '(', ']': '[', '}': '{' };

/** A host with a dot whose last label is letters, then a port, a path or a query, if any. */
const NO_SCHEME = /^(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d{1,5})?(?:[/?#]\S*)?$/i;

/** What makes a text without a scheme an address and not a name with a dot: www., a path or a query. */
const NO_NAME = /^www\.|[/?]/i;

/** A mark in front of an address: marks only, a letter in front may belong to its host. */
const OPENER = /^[([{'`*~_\u2018]+/;

const WWW = /(?:^|[^a-z0-9.-])(www\.[a-z0-9-]+\.[a-z]\S*)/i;

/** The address without the marks that close the sentence or the bracket round it. */
function withoutClosers(address: string): string {
  let end = address.length;
  for (;;) {
    const kept = address.slice(0, end);
    const last = kept.charAt(end - 1);
    const opening = OPENING[last];
    const unpaired =
      opening !== undefined && kept.split(last).length > kept.split(opening).length;
    if (!unpaired && !CLOSER.test(kept)) return kept;
    end -= 1;
  }
}

function isAddress(text: string): boolean {
  try {
    const url = new URL(text);
    return url.protocol === 'http:' || url.protocol === 'https:';
  } catch {
    return false;
  }
}

/** The different http(s) addresses of a text, in its order. */
function addressesIn(raw: string): string[] {
  const found: string[] = [];
  for (const word of raw.replace(TWICE, '').replace(GLUED, '$1 ').split(BREAK)) {
    const at = word.search(/https?:\/\//i);
    if (at < 0) continue;
    const address = withoutClosers(word.slice(at));
    if (isAddress(address) && !found.includes(address)) found.push(address);
  }
  return found;
}

/** The one http(s) address of a text, whatever stands around it; null for none, and for two. */
export function linkFromPaste(raw: string): string | null {
  const found = addressesIn(raw);
  return found.length === 1 ? found[0] : null;
}

/** The two addresses of a text that holds exactly two; else null. */
export function twoLinksFromPaste(raw: string): [string, string] | null {
  const found = addressesIn(raw);
  return found.length === 2 ? [found[0], found[1]] : null;
}

/**
 * For a text without an http(s) address: the address that lacks its scheme, alone
 * or the one www. address among words, completed with https; else null.
 */
export function withScheme(raw: string): string | null {
  if (addressesIn(raw).length > 0) return null;
  const words = raw.split(BREAK).filter((word) => word !== '');
  const [word, other] = words.length > 1 ? words.filter((each) => WWW.test(each)) : words;
  if (word === undefined || other !== undefined) return null;
  for (const text of [word.replace(OPENER, ''), WWW.exec(word)?.[1] ?? '']) {
    const address = withoutClosers(text);
    if (NO_SCHEME.test(address) && NO_NAME.test(address)) return `https://${address}`;
  }
  return null;
}

/**
 * The text of a box after a paste: a blank before a link that was put right behind
 * what stood there, and before a link that had a text put right in front of it.
 */
export function apart(prev: string, next: string): string {
  // an empty box, or a scheme typed for the link that is pasted behind it
  if (/^(?:https?:\/\/)?$/i.test(prev)) return next;
  const behind = next.slice(prev.length);
  if (next.startsWith(prev) && START.test(behind)) return `${prev} ${behind}`;
  const before = next.slice(0, next.length - prev.length);
  return next.endsWith(prev) && START.test(prev) ? `${before} ${prev}` : next;
}

/** True when a text holds an http(s) address, or one that starts with www. */
export function holdsAddress(raw: string): boolean {
  return addressesIn(raw).length > 0 || WWW.test(raw);
}
