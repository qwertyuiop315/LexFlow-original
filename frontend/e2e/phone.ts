import { createCipheriv, createDecipheriv, createECDH, hkdfSync, randomBytes } from "node:crypto";

type Sealed = { nonce: string; ciphertext: string };

/**
 * 测试里扮演手机：照 android/core/handoff 的协议用 Node 自带的密码库另写一份，
 * 不引用网页端的实现，这样网页端写错了才测得出来。
 */
export class Phone {
  readonly publicKey: string;
  readonly checkCode: string;
  private readonly session: string;
  private readonly derive: (purpose: string, length: number) => Buffer;

  constructor(session: string, desktopKey: string, privateKeyHex?: string) {
    const keys = createECDH("prime256v1");
    if (privateKeyHex) keys.setPrivateKey(privateKeyHex, "hex");
    else keys.generateKeys();
    this.session = session;
    this.publicKey = keys.getPublicKey("base64url");
    const secret = keys.computeSecret(desktopKey, "base64url");
    const salt = `${session}|${this.publicKey}|${desktopKey}`;
    this.derive = (purpose, length) => Buffer.from(hkdfSync("sha256", secret, salt, `lexflow-handoff/${purpose}`, length));
    this.checkCode = String(this.derive("check", 4).readUInt32BE() % 10_000).padStart(4, "0");
  }

  /** 拆开扫到的二维码。 */
  static read(text: string): Record<string, string> {
    return Object.fromEntries(text.slice(text.indexOf("?") + 1).split("&").map((part) => {
      const at = part.indexOf("=");
      return [part.slice(0, at), part.slice(at + 1)];
    }));
  }

  /** 加密要交给电脑的内容。 */
  seal(text: string, nonce = randomBytes(12).toString("base64url")): Sealed {
    const cipher = createCipheriv("aes-256-gcm", this.derive("phone-to-desktop", 32), Buffer.from(nonce, "base64url"));
    cipher.setAAD(Buffer.from(`${this.session}/phone-to-desktop`));
    return { nonce, ciphertext: Buffer.concat([cipher.update(text, "utf8"), cipher.final(), cipher.getAuthTag()]).toString("base64url") };
  }

  /** 加密一份要一起交过去的原文件：随机数接在密文前面。 */
  sealFile(material: string, content: Uint8Array, nonce: Buffer = randomBytes(12)): Buffer {
    const cipher = createCipheriv("aes-256-gcm", this.derive("file", 32), nonce);
    cipher.setAAD(Buffer.from(`${this.session}/file/${material}`));
    return Buffer.concat([nonce, cipher.update(content), cipher.final(), cipher.getAuthTag()]);
  }

  /** 解开电脑送回的意见。 */
  open({ nonce, ciphertext }: Sealed): string {
    const raw = Buffer.from(ciphertext, "base64url");
    const decipher = createDecipheriv("aes-256-gcm", this.derive("desktop-to-phone", 32), Buffer.from(nonce, "base64url"));
    decipher.setAAD(Buffer.from(`${this.session}/desktop-to-phone`));
    decipher.setAuthTag(raw.subarray(-16));
    return Buffer.concat([decipher.update(raw.subarray(0, -16)), decipher.final()]).toString("utf8");
  }
}
