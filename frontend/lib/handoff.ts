/**
 * 和 LexFlow 手机端之间的加密。协议和手机端 android/core/handoff 的 SealedChannel.kt 完全一致，
 * 要改就两边一起改，再用 contracts/handoff-vector.json 核对。
 *
 * 电脑的公钥印在二维码里，手机的公钥由服务器转来。两边各自算出同样的密钥和四位核对码，
 * 中转的服务器只经手密文；深度复核时才由这一页解开，交给工作台自己的检测服务。这个文件不依赖 React，测试直接用 Node 跑。
 */

export type Sealed = { nonce: string; ciphertext: string };
export type Direction = "phone-to-desktop" | "desktop-to-phone";

export type Channel = {
  /** 两边屏幕上的四位数字，一样才说明中间没有人插手。 */
  checkCode: string;
  seal: (direction: Direction, text: string) => Promise<Sealed>;
  /** 内容被改过，或者不是这次移交的，就会抛错。 */
  open: (direction: Direction, sealed: Sealed) => Promise<string>;
  /** 手机另外传来的原文件：前 12 个字节是随机数，后面是密文。 */
  openFile: (material: string, sealed: ArrayBuffer) => Promise<ArrayBuffer>;
};

const CURVE = { name: "ECDH", namedCurve: "P-256" };

/** 一次性密钥对。私钥不可导出，页面脚本也读不出来。 */
export function newKeys(): Promise<CryptoKeyPair> {
  return crypto.subtle.generateKey(CURVE, false, ["deriveBits"]);
}

export async function encodePublicKey(keys: CryptoKeyPair) {
  return encode(await crypto.subtle.exportKey("raw", keys.publicKey));
}

export async function openChannel(session: string, keys: CryptoKeyPair, phoneKey: string): Promise<Channel> {
  const phone = await crypto.subtle.importKey("raw", decode(phoneKey), CURVE, false, []);
  const secret = await crypto.subtle.deriveBits({ name: "ECDH", public: phone }, keys.privateKey, 256);
  const seed = await crypto.subtle.importKey("raw", secret, "HKDF", false, ["deriveKey", "deriveBits"]);
  // 会话号和两把公钥都参与推算：换掉任何一个，密钥和核对码都会变。
  const salt = utf8(`${session}|${phoneKey}|${await encodePublicKey(keys)}`);
  const purpose = (name: string) => ({ name: "HKDF", hash: "SHA-256", salt, info: utf8(`lexflow-handoff/${name}`) });
  const keyFor = (name: string) =>
    crypto.subtle.deriveKey(purpose(name), seed, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
  const cipherKeys = {
    "phone-to-desktop": await keyFor("phone-to-desktop"),
    "desktop-to-phone": await keyFor("desktop-to-phone"),
  };
  const fileKey = await keyFor("file");
  // 会话号和方向也纳入校验，密文换个地方就打不开。
  const cipher = (direction: Direction, iv: Uint8Array) => ({ name: "AES-GCM", iv, additionalData: utf8(`${session}/${direction}`) });
  const check = await crypto.subtle.deriveBits(purpose("check"), seed, 32);

  return {
    checkCode: String(new DataView(check).getUint32(0) % 10_000).padStart(4, "0"),
    async seal(direction, text) {
      const nonce = crypto.getRandomValues(new Uint8Array(12));
      const ciphertext = await crypto.subtle.encrypt(cipher(direction, nonce), cipherKeys[direction], utf8(text));
      return { nonce: encode(nonce), ciphertext: encode(ciphertext) };
    },
    async open(direction, sealed) {
      const text = await crypto.subtle.decrypt(cipher(direction, decode(sealed.nonce)), cipherKeys[direction], decode(sealed.ciphertext));
      return new TextDecoder().decode(text);
    },
    openFile(material, sealed) {
      const iv = new Uint8Array(sealed, 0, 12);
      return crypto.subtle.decrypt({ name: "AES-GCM", iv, additionalData: utf8(`${session}/file/${material}`) }, fileKey, new Uint8Array(sealed, 12));
    },
  };
}

/** 文件的 SHA-256，写法和手机上一样：小写十六进制。 */
export async function fingerprint(content: ArrayBuffer) {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", content)), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** 二维码里的内容。手机按 & 和 = 拆开，不做网址解码，所以这里也不编码。 */
export function pairingText(server: string, session: string, desktopKey: string, expiresAt: string) {
  return `lexflow://handoff?v=1&s=${server}&i=${session}&k=${desktopKey}&e=${Math.floor(Date.parse(expiresAt) / 1000)}`;
}

const NEARBY = /^(?:localhost|127\.0\.0\.1|10\.0\.2\.2|(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3})$/;

/** 手机肯连的地址，规则和手机端 ServerAddress.kt 一样：公网必须 https，同一个局域网里可以 http。不行就返回空。 */
export function phoneAddress(text: string) {
  try {
    const url = new URL(/^https?:\/\//i.test(text.trim()) ? text.trim() : `http://${text.trim()}`);
    const secure = url.protocol === "https:" || NEARBY.test(url.hostname);
    const plain = !url.username && !url.password && !url.search && !url.hash && !url.pathname.includes("&");
    return secure && plain ? url.href.replace(/\/+$/, "") : null;
  } catch {
    return null;
  }
}

function utf8(text: string) {
  return new TextEncoder().encode(text);
}

function encode(raw: ArrayBuffer | Uint8Array) {
  const binary = Array.from(new Uint8Array(raw), (byte) => String.fromCharCode(byte)).join("");
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function decode(text: string) {
  return Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (char) => char.charCodeAt(0));
}
