/**
 * LINK-1 - what a pasted text holds, for the two boxes of TwoInputShell.
 *
 * Pure functions over one text: no state, no network, no copy. When the tab
 * switches by itself is not decided here: that rule stays in
 * urlPasteDetect.ts (one bare address, nothing around it).
 */

/** An address ends at a blank, a mark of text direction, a double quote or an angle bracket. */
const BREAK = /[\s\u200B-\u200F\u202A-\u202E\u2060-\u2069\uFEFF"<>\u201C\u201D\u00AB\u00BB]+/;

/** The mark between two addresses that stand without a blank. */
const BETWEEN = /[,;|\u060C\u061B]+(?=https?:\/\/)/i;

/** A mark that closes a sentence or a quote, Latin or Arabic: never the end of an address. */
const CLOSER = /[.,;:!?'\u2018\u2019\u060C\u061B\u061F\u06D4]$/;

const OPENING: Readonly<Record<string, string>> = { ')': '(', ']': '[', '}': '{' };

/** A host with a dot whose last label is letters, then a port, a path or a query, if any. */
const NO_SCHEME = /^(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d{1,5})?(?:[/?#]\S*)?$/i;

const WWW = /(?:^|\s)www\.[a-z0-9-]+\.[a-z]/i;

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

/** Every http(s) address of a text, in its order. */
function addressesIn(raw: string): string[] {
  const found: string[] = [];
  for (const word of raw.split(BREAK)) {
    const at = word.search(/https?:\/\//i);
    if (at < 0) continue;
    for (const part of word.slice(at).split(BETWEEN)) {
      const address = withoutClosers(part);
      if (isAddress(address)) found.push(address);
    }
  }
  return found;
}

/** The one http(s) address of a text, whatever stands around it; null for none, and for two. */
export function linkFromPaste(raw: string): string | null {
  const [first, ...rest] = addressesIn(raw);
  return first !== undefined && rest.every((other) => other === first) ? first : null;
}

/** An address that stands alone without its scheme, completed with https; else null. */
export function withScheme(raw: string): string | null {
  const text = withoutClosers(raw.trim());
  return NO_SCHEME.test(text) ? `https://${text}` : null;
}

/** True when a text holds an http(s) address, or one that starts with www. */
export function holdsAddress(raw: string): boolean {
  return addressesIn(raw).length > 0 || WWW.test(raw);
}
