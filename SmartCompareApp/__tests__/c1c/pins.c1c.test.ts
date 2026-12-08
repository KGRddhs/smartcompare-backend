/* eslint-disable @typescript-eslint/no-require-imports */
/**
 * INC-C1c pins -- where the image breadcrumb's address reading stops. Only an
 * address that starts with http or https is read; its authority ends at the
 * first '/', '?' or '#'; an authority that holds a backslash gives the fixed
 * word 'unknown'. Each pin passes at main and fails if the named part of
 * IMAGE_AUTHORITY_RE or of the backslash test in services/sentry is weakened,
 * which would put a piece of the query, the fragment or the path in the
 * breadcrumb.
 *
 * Harness: as c1c.test (a recorder for @sentry/react-native, services/sentry
 * loaded fresh per call with jest.isolateModules). The backslash is built from
 * its char code, so this source holds none. Synthetic addresses only.
 */

const mockAddBreadcrumb = jest.fn();

jest.mock('@sentry/react-native', () => {
  const noop = () => undefined;
  const scope = {
    setTag: noop,
    setTags: noop,
    setContext: noop,
    setExtra: noop,
    setUser: noop,
    clear: noop,
  };
  const surface: Record<string, unknown> = {
    setTag: noop,
    setTags: noop,
    setContext: noop,
    setExtra: noop,
    setUser: noop,
    captureMessage: noop,
    captureException: noop,
    captureEvent: noop,
    addBreadcrumb: (...args: unknown[]) => mockAddBreadcrumb(...args),
    addIntegration: noop,
    init: noop,
    getCurrentScope: () => scope,
    withScope: (cb: (s: unknown) => void) => cb(scope),
    startSpan: (_opts: unknown, cb: (span: unknown) => unknown) => cb({ end: noop }),
    startInactiveSpan: () => ({ end: noop }),
    startSpanManual: (_opts: unknown, cb: (span: unknown) => unknown) => cb({ end: noop }),
    getClient: () => null,
    lastEventId: () => null,
  };
  return { __esModule: true, ...surface, default: surface };
});

const BS = String.fromCharCode(92);

/** One breadcrumb attempt for `url` on a fresh services/sentry module. */
function crumbFor(url: string): { calls: number; host: unknown; wire: string } {
  mockAddBreadcrumb.mockClear();
  jest.isolateModules(() => {
    const sentry = require('../../src/services/sentry') as {
      addImageLoadBreadcrumb: (u: string) => void;
    };
    sentry.addImageLoadBreadcrumb(url);
  });
  const calls = mockAddBreadcrumb.mock.calls;
  return {
    calls: calls.length,
    host: calls[0]?.[0]?.data?.host,
    wire: JSON.stringify(calls),
  };
}

const leaksOf = (wire: string, parts: string[]) => parts.filter((p) => wire.includes(p));

describe('INC-C1c pins (pass at main)', () => {
  it('P-X11 only an address that starts with http or https is read', () => {
    // Kills: the '^' anchor dropped from IMAGE_AUTHORITY_RE (the query's address would be read).
    const r = crumbFor('foo://evil.example/?next=https://img81.example.com/p.jpg');
    expect({ calls: r.calls, host: r.host, leaks: leaksOf(r.wire, ['img81', 'evil']) }).toEqual({
      calls: 1,
      host: 'unknown',
      leaks: [],
    });
  });

  it('P-X12 the authority ends at "?": no query text is sent', () => {
    // Kills: '?' dropped from [^/?#] in IMAGE_AUTHORITY_RE (the text after the query's '@' would be sent).
    const r = crumbFor('https://img82.example.com?u=x@leak82');
    expect({ calls: r.calls, host: r.host, leaks: leaksOf(r.wire, ['leak82', 'u=x']) }).toEqual({
      calls: 1,
      host: 'img82.example.com',
      leaks: [],
    });
  });

  it('P-X13 the authority ends at "#": no fragment text is sent', () => {
    // Kills: '#' dropped from [^/?#] in IMAGE_AUTHORITY_RE (the text after the fragment's '@' would be sent).
    const r = crumbFor('https://img83.example.com#f@leak83');
    expect({ calls: r.calls, host: r.host, leaks: leaksOf(r.wire, ['leak83', 'f@']) }).toEqual({
      calls: 1,
      host: 'img83.example.com',
      leaks: [],
    });
  });

  it('P-X7 a backslash right after the two slashes: the fixed word, neither name', () => {
    // Kills: the backslash test weakened from '!== -1' to '> 0' (a backslash at index 0 would pass).
    const r = crumbFor('https://' + BS + 'evil.example' + BS + '@img43.example.com/p.jpg');
    expect({ calls: r.calls, host: r.host, leaks: leaksOf(r.wire, ['img43', 'evil']) }).toEqual({
      calls: 1,
      host: 'unknown',
      leaks: [],
    });
  });
});
