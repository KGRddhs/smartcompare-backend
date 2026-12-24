/* eslint-disable @typescript-eslint/no-require-imports */
/**
 * CAM-2 VISION-GATE client RED - rows C1..C14 (CAM2_UNIT_SPEC section 5 for
 * the contract of section 2.3; GATE_CAM2 CG-5: the token rides every context
 * request built by requestContext.ts, one builder).
 *
 * X-Client-Capabilities gains 'vision_anthropic' only when the NATIVE version
 * (expo-application nativeApplicationVersion, read per call) parses and is at
 * or above 1.0.1, the first binary whose native camera and photo prompts name
 * Anthropic (CAM-1). CLIENT_CAPABILITIES itself stays ['price_size',
 * 'price_asof'] (INC-C1a and INC-C1).
 *
 * Drives the REAL buildContextHeaders, the REAL axios request interceptor and
 * the REAL identifyFromImages with a mocked global fetch (the
 * cameraHeaders.s81_08 harness: the U13c 401 retry, the REAL aiConsent over
 * an in-memory AsyncStorage). expo-application is a plain
 * jest.mock(name, factory) with a getter over a mutable native version (the
 * a9 idiom; never virtual: the package is installed). New exports are read
 * off the required module and asserted, so every RED row fails at base on an
 * assertion. PIN rows run with every builder working (device id, saved user
 * plus consent record, compare id, bearer, a native version present) and vary
 * only the native version (B1), with recorders. Synthetic values only.
 */

const nodeCrypto = require('crypto');
const fs = require('fs');
const path = require('path');

const sha = (s: string): string => nodeCrypto.createHash('sha256').update(s, 'utf8').digest('hex');
const NEW = sha('cam2-device-synthetic');
const V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const USER_A = 'user-cam2-synthetic';
const CONSENT_SLOT = '@qaren_ai_consent_' + USER_A;
const URIS = ['file:///synthetic-cam2-a.jpg', 'file:///synthetic-cam2-b.jpg'];
const PRICE_CAPS = ['price_size', 'price_asof'];
const CAP_PRICE = PRICE_CAPS.join(',');
const CAP_VISION = ['vision', 'anthropic'].join('_');
const CAPS_WITH_VISION = CAP_PRICE + ',' + CAP_VISION;
const BEARER_OLD = ['bearer', 'old', 'cam2'].join('-');
const BEARER_NEW = ['bearer', 'new', 'cam2'].join('-');
const SOURCE = path.resolve(__dirname, '../../src/services/requestContext.ts');

// The native version this binary reports (expo-application), read through a
// getter so every read happens per call and is counted; `throws` fails it.
const mockNative: { version: unknown; throws: boolean; reads: number } = {
  version: '1.0.0',
  throws: false,
  reads: 0,
};
jest.mock('expo-application', () => ({
  applicationId: 'com.qaren.test',
  nativeBuildVersion: '1',
  get nativeApplicationVersion() {
    mockNative.reads += 1;
    if (mockNative.throws) throw new Error('synthetic native read failure');
    return mockNative.version;
  },
}));

jest.mock('../../src/services/certificatePinning', () => ({ setupCertificatePinning: jest.fn() }));

const mockAuthState: { bearer: string | null } = { bearer: BEARER_OLD };
const mockAuth = {
  getToken: jest.fn(async () => mockAuthState.bearer),
  getSavedUser: jest.fn(async () => ({ id: USER_A })),
  refreshSession: jest.fn(async () => {
    mockAuthState.bearer = BEARER_NEW;
    return { success: true };
  }),
  clearSession: jest.fn(async () => undefined),
};
jest.mock('../../src/services/authService', () => ({
  getToken: (...a: any[]) => (mockAuth.getToken as any)(...a),
  getSavedUser: (...a: any[]) => (mockAuth.getSavedUser as any)(...a),
  refreshSession: (...a: any[]) => (mockAuth.refreshSession as any)(...a),
  clearSession: (...a: any[]) => (mockAuth.clearSession as any)(...a),
}));

jest.mock('axios', () => {
  const instance: any = jest.fn();
  Object.assign(instance, {
    get: jest.fn(),
    put: jest.fn(),
    post: jest.fn(),
    delete: jest.fn(),
    request: jest.fn(),
    interceptors: { request: { use: jest.fn() }, response: { use: jest.fn() } },
  });
  return { create: jest.fn(() => instance), __instance: instance };
});

jest.mock('expo-image-manipulator', () => ({
  manipulateAsync: jest.fn(async (uri: string) => ({ uri: uri + '.jpg' })),
  SaveFormat: { JPEG: 'jpeg' },
}));

jest.mock('../../src/services/sentry', () => ({
  addSseFallbackBreadcrumb: jest.fn(),
  initSentry: jest.fn(),
  scrubString: (s: string) => s,
  scrubBeforeSend: (e: any) => e,
}));

const mockDF = {
  getDeviceFingerprint: jest.fn(),
  legacyDeviceFingerprintHash: jest.fn(),
  legacyFingerprintHeaderActive: jest.fn(() => false),
  getDeviceIdentity: jest.fn(),
  LEGACY_FINGERPRINT_HEADER_UNTIL_MS: 0,
  _resetCacheForTests: jest.fn(),
};
jest.mock('../../src/services/deviceFingerprint', () => mockDF);

const mockUuid: { next: () => string } = { next: () => nodeCrypto.randomUUID() };
jest.mock('expo-crypto', () => ({
  randomUUID: () => mockUuid.next(),
  digestStringAsync: jest.fn(async () => 'f'.repeat(64)),
  CryptoDigestAlgorithm: { SHA256: 'SHA256' },
}));

const mockAsync: any = {
  store: {} as Record<string, string>,
  getItem: jest.fn(async (k: string) => (k in mockAsync.store ? mockAsync.store[k] : null)),
  setItem: jest.fn(async (k: string, v: string) => {
    mockAsync.store[k] = v;
  }),
  removeItem: jest.fn(async (k: string) => {
    delete mockAsync.store[k];
  }),
  multiRemove: jest.fn(async () => undefined),
  clear: jest.fn(async () => undefined),
};
jest.mock('@react-native-async-storage/async-storage', () => ({ __esModule: true, default: mockAsync }));

// The REAL consent module (the global setup mock is mapped back).
jest.mock('../../src/services/aiConsent', () => jest.requireActual('../../src/services/aiConsent'));

const api = require('../../src/services/api');
const rc = require('../../src/services/requestContext');
const consent = require('../../src/services/aiConsent');
const axiosMock = require('axios');

function mkResponse(status: number, body: string) {
  let used = false;
  const read = (): Promise<string> => {
    if (used) return Promise.reject(new TypeError('Already read'));
    used = true;
    return Promise.resolve(body);
  };
  return {
    ok: status >= 200 && status < 300,
    status,
    text: () => read(),
    json: () => read().then((t) => JSON.parse(t)),
  };
}

const OK_BODY = JSON.stringify({ action: 'comparison', success: true, result: { overview: { winner: 'A' } } });
const RETRY_401_BODY = JSON.stringify({ success: false, code: 'AUTH_REQUIRED', error: 'x', request_id: 'r' });

let fetchMock: jest.Mock;
let originalFetch: any;

function queue(...rs: [number, string][]): void {
  rs.forEach(([s, b]) => fetchMock.mockResolvedValueOnce(mkResponse(s, b)));
}

function lowerHeaders(h: any): Record<string, string> {
  const out: Record<string, string> = {};
  for (const k of Object.keys(h || {})) {
    if (h[k] !== undefined && h[k] !== null) out[k.toLowerCase()] = String(h[k]);
  }
  return out;
}

function omitBearer(h: Record<string, string>): Record<string, string> {
  const out = { ...h };
  delete out.authorization;
  return out;
}

async function settle(p: Promise<any>): Promise<{ ok: boolean; value?: any; error?: any }> {
  try {
    return { ok: true, value: await p };
  } catch (error) {
    return { ok: false, error };
  }
}

/** The value fn returns, or the string 'threw' when it throws. */
function attempt(fn: () => unknown): unknown {
  try {
    return fn();
  } catch {
    return 'threw';
  }
}

/** One console argument as text (an Error by name and message). */
function show(x: unknown): string {
  if (typeof x === 'string') return x;
  if (x instanceof Error) return x.name + ': ' + x.message;
  try {
    const s: string | undefined = JSON.stringify(x);
    return typeof s === 'string' ? s : String(x);
  } catch {
    return String(x);
  }
}

function freshId(): string {
  return nodeCrypto.randomUUID().toLowerCase();
}

/** The context headers of one build at the given native version, every builder working. */
async function build(version: unknown, compareRequestId: string = freshId()): Promise<Record<string, string>> {
  mockNative.version = version;
  return rc.buildContextHeaders({ compareRequestId });
}

/** The four context headers one build carries when every builder works. */
function fourHeaders(id: string, caps: string): Record<string, string> {
  return {
    'X-Device-Fingerprint': NEW,
    'X-AI-Consent-Version': String(consent.AI_CONSENT_VERSION),
    'X-Compare-Request-Id': id,
    'X-Client-Capabilities': caps,
  };
}

function readSource(): string {
  return fs.readFileSync(SOURCE, 'utf8').replace(/\r\n/g, '\n');
}

/** The REAL request interceptor api.ts registered on its axios instance. */
function requestInterceptor(): (config: any) => Promise<any> {
  return axiosMock.__instance.interceptors.request.use.mock.calls[0][0];
}

/** The X-Client-Capabilities value of the n-th camera upload (0-based), or undefined. */
function uploadCaps(n: number): string | undefined {
  const call = fetchMock.mock.calls[n];
  return lowerHeaders(call && call[1] && call[1].headers)['x-client-capabilities'];
}

beforeEach(() => {
  originalFetch = (global as any).fetch;
  fetchMock = jest.fn();
  (global as any).fetch = fetchMock;
  api.__resetRefreshMutex?.();
  mockAuthState.bearer = BEARER_OLD;
  mockAuth.getToken.mockClear();
  mockAuth.refreshSession.mockClear();
  mockAuth.getSavedUser.mockReset();
  mockAuth.getSavedUser.mockResolvedValue({ id: USER_A });
  mockDF.getDeviceFingerprint.mockReset();
  mockDF.getDeviceFingerprint.mockResolvedValue(NEW);
  mockDF.getDeviceIdentity.mockReset();
  mockDF.getDeviceIdentity.mockResolvedValue({ hash: NEW, source: 'securestore' });
  mockDF.legacyDeviceFingerprintHash.mockReset();
  mockDF.legacyDeviceFingerprintHash.mockResolvedValue(sha('cam2-legacy-synthetic'));
  mockUuid.next = () => nodeCrypto.randomUUID();
  mockAsync.store = {
    [CONSENT_SLOT]: JSON.stringify({ version: consent.AI_CONSENT_VERSION, at: '2026-11-21T08:00:00.000Z' }),
  };
  consent.forgetRequestConsent?.();
  mockNative.version = '1.0.0';
  mockNative.throws = false;
  mockNative.reads = 0;
});

afterEach(() => {
  (global as any).fetch = originalFetch;
  mockNative.throws = false;
});

describe('CAM-2 C - the vision capability token (client half, spec 2.3)', () => {
  it('C1 the four exports: VISION_CAPABILITY, VISION_MIN_NATIVE_VERSION 1.0.1, nativeVisionCapable, clientCapabilities', () => {
    expect({
      VISION_CAPABILITY: rc.VISION_CAPABILITY,
      VISION_MIN_NATIVE_VERSION: rc.VISION_MIN_NATIVE_VERSION,
      nativeVisionCapable: typeof rc.nativeVisionCapable,
      clientCapabilities: typeof rc.clientCapabilities,
    }).toEqual({
      VISION_CAPABILITY: CAP_VISION,
      VISION_MIN_NATIVE_VERSION: '1.0.1',
      nativeVisionCapable: 'function',
      clientCapabilities: 'function',
    });
  });

  it('C2 native 1.0.1: X-Client-Capabilities is price_size,price_asof,vision_anthropic on a built and on an intercepted request', async () => {
    const h = await build('1.0.1');
    const marked = await requestInterceptor()({
      url: '/api/v1/usage/status',
      method: 'get',
      headers: {},
      ...rc.withRequestContext(),
    });
    expect({
      built: h['X-Client-Capabilities'],
      intercepted: lowerHeaders(marked && marked.headers)['x-client-capabilities'],
      capable: typeof rc.nativeVisionCapable === 'function' ? rc.nativeVisionCapable() : 'absent',
      list: typeof rc.clientCapabilities === 'function' ? rc.clientCapabilities() : 'absent',
    }).toEqual({
      built: CAPS_WITH_VISION,
      intercepted: CAPS_WITH_VISION,
      capable: true,
      list: [...PRICE_CAPS, CAP_VISION],
    });
  });

  it('C3 every parseable native version at or above 1.0.1 carries the token', async () => {
    const versions = ['1.0.2', '1.0.10', '1.1', '2.0.0', 'v1.0.1', ' 1.0.1 ', '1.0.1.0'];
    const got: Record<string, string> = {};
    const want: Record<string, string> = {};
    for (const v of versions) {
      got[JSON.stringify(v)] = (await build(v))['X-Client-Capabilities'];
      want[JSON.stringify(v)] = CAPS_WITH_VISION;
    }
    expect(got).toEqual(want);
  });

  it('C4 (PIN, full config) every native version below 1.0.1: the price tokens only, the four headers exactly', async () => {
    const versions = ['1.0.0', '0.9.9', '1.0', '1', '0.10.5'];
    const got: Record<string, unknown> = {};
    const want: Record<string, unknown> = {};
    for (const v of versions) {
      const id = freshId();
      got[v] = await build(v, id);
      want[v] = fourHeaders(id, CAP_PRICE);
    }
    expect(got).toStrictEqual(want);
  });

  it('C5 (PIN, full config) an absent or unparseable native version: the price tokens only, the four headers exactly', async () => {
    const cases: [string, unknown][] = [
      ['null', null],
      ['undefined', undefined],
      ['empty', ''],
      ['pre-release', '1.0.1-beta'],
      ['build metadata', '1.0.1+5'],
      ['letters', 'abc'],
      ['empty segment', '1..1'],
      ['five segments', '1.0.1.0.0'],
      ['a number', 2],
    ];
    const got: Record<string, unknown> = {};
    const want: Record<string, unknown> = {};
    for (const [label, v] of cases) {
      const id = freshId();
      got[label] = await build(v, id);
      want[label] = fourHeaders(id, CAP_PRICE);
    }
    expect(got).toStrictEqual(want);
  });

  it('C6 one module, read per call: 1.0.0 none, then 1.0.1 the token, then 1.0.0 none', async () => {
    const seq: string[] = [];
    const readPerCall: boolean[] = [];
    for (const v of ['1.0.0', '1.0.1', '1.0.0']) {
      const before = mockNative.reads;
      seq.push((await build(v))['X-Client-Capabilities']);
      readPerCall.push(mockNative.reads > before);
    }
    expect({ seq, readPerCall, oneModule: require('../../src/services/requestContext') === rc }).toEqual({
      seq: [CAP_PRICE, CAPS_WITH_VISION, CAP_PRICE],
      readPerCall: [true, true, true],
      oneModule: true,
    });
  });

  it('C7 (PIN, full config) a throwing native read: the builder resolves with the price tokens and the camera upload and its retry still go out', async () => {
    mockNative.throws = true;
    const id = freshId();
    const built = await settle(rc.buildContextHeaders({ compareRequestId: id }));
    const direct = {
      capable: typeof rc.nativeVisionCapable === 'function' ? attempt(() => rc.nativeVisionCapable()) : 'absent',
      list: typeof rc.clientCapabilities === 'function' ? attempt(() => rc.clientCapabilities()) : 'absent',
    };
    queue([401, RETRY_401_BODY], [200, OK_BODY]);
    const cam = await settle(api.identifyFromImages(URIS, 'bahrain'));
    expect({
      resolved: built.ok,
      headers: built.value,
      camera: cam.ok,
      uploads: fetchMock.mock.calls.length,
      caps: [uploadCaps(0), uploadCaps(1)],
      direct,
    }).toEqual({
      resolved: true,
      headers: fourHeaders(id, CAP_PRICE),
      camera: true,
      uploads: 2,
      caps: [CAP_PRICE, CAP_PRICE],
      direct: {
        capable: typeof rc.nativeVisionCapable === 'function' ? false : 'absent',
        list: typeof rc.clientCapabilities === 'function' ? PRICE_CAPS : 'absent',
      },
    });
  });

  it('C8 (PIN, full config) CLIENT_CAPABILITIES stays exactly [price_size, price_asof] after two 1.0.1 builds', async () => {
    await build('1.0.1');
    await build('1.0.1');
    if (typeof rc.clientCapabilities === 'function') {
      rc.clientCapabilities();
      rc.clientCapabilities();
    }
    expect(rc.CLIENT_CAPABILITIES).toEqual(PRICE_CAPS);
  });

  it('C9 camera at native 1.0.1: attempt 1 and the U13c retry both carry the token', async () => {
    mockNative.version = '1.0.1';
    queue([401, RETRY_401_BODY], [200, OK_BODY]);
    const out = await settle(api.identifyFromImages(URIS, 'bahrain'));
    expect({ ok: out.ok, uploads: fetchMock.mock.calls.length, first: uploadCaps(0), retry: uploadCaps(1) }).toEqual({
      ok: true,
      uploads: 2,
      first: CAPS_WITH_VISION,
      retry: CAPS_WITH_VISION,
    });
    const h1 = lowerHeaders(fetchMock.mock.calls[0][1].headers);
    const h2 = lowerHeaders(fetchMock.mock.calls[1][1].headers);
    expect(h1['x-compare-request-id'] ?? '').toMatch(V4);
    expect(h1).toEqual({
      authorization: 'Bearer ' + BEARER_OLD,
      'x-device-fingerprint': NEW,
      'x-ai-consent-version': String(consent.AI_CONSENT_VERSION),
      'x-compare-request-id': h1['x-compare-request-id'],
      'x-client-capabilities': CAPS_WITH_VISION,
    });
    expect(h2.authorization).toBe('Bearer ' + BEARER_NEW);
    expect(omitBearer(h2)).toEqual(omitBearer(h1));
  });

  it('C10 (PIN, full config) camera at native 1.0.0: attempt 1 and the U13c retry both carry the price tokens only', async () => {
    mockNative.version = '1.0.0';
    queue([401, RETRY_401_BODY], [200, OK_BODY]);
    const out = await settle(api.identifyFromImages(URIS, 'bahrain'));
    expect({ ok: out.ok, uploads: fetchMock.mock.calls.length, first: uploadCaps(0), retry: uploadCaps(1) }).toEqual({
      ok: true,
      uploads: 2,
      first: CAP_PRICE,
      retry: CAP_PRICE,
    });
    const h1 = lowerHeaders(fetchMock.mock.calls[0][1].headers);
    const h2 = lowerHeaders(fetchMock.mock.calls[1][1].headers);
    expect(h1['x-compare-request-id'] ?? '').toMatch(V4);
    expect(h1).toEqual({
      authorization: 'Bearer ' + BEARER_OLD,
      'x-device-fingerprint': NEW,
      'x-ai-consent-version': String(consent.AI_CONSENT_VERSION),
      'x-compare-request-id': h1['x-compare-request-id'],
      'x-client-capabilities': CAP_PRICE,
    });
    expect(h2.authorization).toBe('Bearer ' + BEARER_NEW);
    expect(omitBearer(h2)).toEqual(omitBearer(h1));
    expect(mockAuth.refreshSession).toHaveBeenCalledTimes(1);
  });

  it('C11 the source imports expo-application and compareVersions from ../utils/versionCompare', () => {
    const src = readSource();
    expect({
      expoApplication: /^import\s[^;]*?\bfrom\s+['"]expo-application['"]/m.test(src),
      versionCompare: /^import\s*\{[^}]*\bcompareVersions\b[^}]*\}\s*from\s*['"]\.\.\/utils\/versionCompare['"]/m.test(src),
    }).toEqual({ expoApplication: true, versionCompare: true });
  });

  it('C12 (PIN) the source names no OTA-carried version reader, not the fail-open helper and no second way to the token', () => {
    const src = readSource();
    const banned = ['expo-constants', 'expoConfig', 'manifest', 'expo-updates', 'isBelowMinVersion',
      'nativeBuildVersion', 'Platform', '__DEV__'];
    expect(banned.filter((name) => src.includes(name))).toEqual([]);
  });

  it('C13 (PIN, full config) no console call carries the token or the native version, in release and in dev', async () => {
    const sentinel = [7, 31, 59].join('.');
    const methods = ['log', 'info', 'warn', 'error', 'debug'] as const;
    const spies: jest.SpyInstance[] = methods.map((m) => jest.spyOn(console, m).mockImplementation(() => undefined));
    const g = globalThis as any;
    const devBefore = g.__DEV__;
    let uploads = 0;
    try {
      for (const dev of [false, true]) {
        g.__DEV__ = dev;
        await build(sentinel);
        if (typeof rc.nativeVisionCapable === 'function') rc.nativeVisionCapable();
        if (typeof rc.clientCapabilities === 'function') rc.clientCapabilities();
        api.__resetRefreshMutex?.();
        mockAuthState.bearer = BEARER_OLD;
        fetchMock.mockReset();
        queue([401, RETRY_401_BODY], [200, OK_BODY]);
        await settle(api.identifyFromImages(URIS, 'bahrain'));
        uploads += fetchMock.mock.calls.length;
      }
    } finally {
      g.__DEV__ = devBefore;
    }
    const lines: string[] = [];
    for (const spy of spies) {
      for (const args of spy.mock.calls) lines.push((args as unknown[]).map(show).join(' '));
      spy.mockRestore();
    }
    const leaks = lines.filter((line) => line.toLowerCase().includes(CAP_VISION) || line.includes(sentinel));
    expect({ leaks, uploads }).toEqual({ leaks: [], uploads: 4 });
  });

  it('C14 (PIN half, full config) native 1.0.0: the four context headers exactly', async () => {
    const id = freshId();
    const h = await build('1.0.0', id);
    expect(h).toStrictEqual(fourHeaders(id, CAP_PRICE));
  });

  it('C14 (RED half) native 1.0.1: only X-Client-Capabilities differs from the 1.0.0 build of the same request', async () => {
    const id = freshId();
    const h0 = await build('1.0.0', id);
    const h1 = await build('1.0.1', id);
    const differing = Array.from(new Set([...Object.keys(h0), ...Object.keys(h1)]))
      .filter((k) => h0[k] !== h1[k])
      .sort();
    expect({ differing, caps: h1['X-Client-Capabilities'] }).toEqual({
      differing: ['X-Client-Capabilities'],
      caps: CAPS_WITH_VISION,
    });
    expect(h1).toStrictEqual({ ...fourHeaders(id, CAP_PRICE), 'X-Client-Capabilities': CAPS_WITH_VISION });
  });
});
