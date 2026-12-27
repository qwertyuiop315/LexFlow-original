// 网页端的移交加密，要和手机端算出一样的结果。用 Node 自带的测试运行，不用装别的：pnpm test
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { Phone } from "../e2e/phone.ts";
import { encodePublicKey, fingerprint, newKeys, openChannel, pairingText, phoneAddress } from "../lib/handoff.ts";

const vector = JSON.parse(readFileSync(new URL("../../contracts/handoff-vector.json", import.meta.url), "utf8"));

const bytes = (text) => Buffer.from(text, "base64url");
/** 只留这一段内容的 ArrayBuffer：Buffer 背后常常是一大块共用的内存。 */
const alone = (buffer) => new Uint8Array(buffer).buffer;

/** 对照数据里电脑那一侧的钥匙。公钥是 0x04 加上两个 32 字节的坐标。 */
async function vectorKeys() {
  const point = Buffer.from(vector.desktop_public, "base64url");
  const jwk = {
    kty: "EC", crv: "P-256", d: vector.desktop_private_jwk_d,
    x: point.subarray(1, 33).toString("base64url"), y: point.subarray(33).toString("base64url"),
  };
  const curve = { name: "ECDH", namedCurve: "P-256" };
  return {
    privateKey: await crypto.subtle.importKey("jwk", jwk, curve, false, ["deriveBits"]),
    publicKey: await crypto.subtle.importKey("raw", point, curve, true, []),
  };
}

test("和手机端的对照数据一致", async () => {
  const keys = await vectorKeys();
  assert.equal(await encodePublicKey(keys), vector.desktop_public);
  const channel = await openChannel(vector.session, keys, vector.phone_public);
  assert.equal(channel.checkCode, vector.check_code);
  assert.equal(await channel.open("phone-to-desktop", vector), vector.plaintext);
  const sealed = Buffer.concat([bytes(vector.file_nonce), bytes(vector.file_ciphertext)]);
  const content = await channel.openFile(vector.file_material, alone(sealed));
  assert.equal(Buffer.from(content).toString("base64url"), vector.file_content);
});

test("扮演手机的脚本也和对照数据一致", () => {
  const phone = new Phone(vector.session, vector.desktop_public, vector.phone_private_hex);
  assert.equal(phone.publicKey, vector.phone_public);
  assert.equal(phone.checkCode, vector.check_code);
  assert.deepEqual(phone.seal(vector.plaintext, vector.nonce), { nonce: vector.nonce, ciphertext: vector.ciphertext });
  const file = phone.sealFile(vector.file_material, bytes(vector.file_content), bytes(vector.file_nonce));
  assert.equal(file.subarray(12).toString("base64url"), vector.file_ciphertext);
});

/** 一次新的移交，两边都已经知道对方的公钥。 */
async function pair(session = "s-web-test-000001") {
  const keys = await newKeys();
  const phone = new Phone(session, await encodePublicKey(keys));
  return { keys, phone, channel: await openChannel(session, keys, phone.publicKey) };
}

test("材料交过来，意见送回去，核对码一样", async () => {
  const { phone, channel } = await pair();
  assert.equal(channel.checkCode, phone.checkCode);
  const long = "这条视频不是我拍的。".repeat(60_000); // 一兆多，拼字符串时不能撑爆
  assert.equal(await channel.open("phone-to-desktop", phone.seal(long)), long);
  assert.equal(phone.open(await channel.seal("desktop-to-phone", "【自然人_001】这份稿子可以发。")), "【自然人_001】这份稿子可以发。");
});

test("私钥导不出来", async () => {
  const { privateKey } = await newKeys();
  await assert.rejects(crypto.subtle.exportKey("jwk", privateKey));
});

test("改过的、换了方向的、别的会话的密文都打不开", async () => {
  const { keys, phone, channel } = await pair();
  const sealed = phone.seal("这不是我拍的");
  const changed = (sealed.ciphertext[0] === "A" ? "B" : "A") + sealed.ciphertext.slice(1);
  await assert.rejects(channel.open("phone-to-desktop", { ...sealed, ciphertext: changed }));
  await assert.rejects(channel.open("desktop-to-phone", sealed));
  const elsewhere = await openChannel("s-web-test-000002", keys, phone.publicKey);
  await assert.rejects(elsewhere.open("phone-to-desktop", sealed));
});

test("原文件原样取回来；换了材料、改过一个字节都打不开", async () => {
  const { phone, channel } = await pair();
  const video = crypto.getRandomValues(new Uint8Array(60_000));
  const sealed = phone.sealFile("m-1", video);
  const opened = await channel.openFile("m-1", alone(sealed));
  assert.deepEqual(new Uint8Array(opened), video);
  await assert.rejects(channel.openFile("m-2", alone(sealed)));
  sealed[500] ^= 1;
  await assert.rejects(channel.openFile("m-1", alone(sealed)));
});

test("文件指纹是小写十六进制的 SHA-256", async () => {
  assert.equal(await fingerprint(alone(Buffer.from("abc"))), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
});

test("手机的公钥被人换掉，核对码就对不上", async () => {
  const impostor = new Phone(vector.session, vector.desktop_public, "11".repeat(32));
  const channel = await openChannel(vector.session, await vectorKeys(), impostor.publicKey);
  assert.notEqual(channel.checkCode, vector.check_code);
  await assert.rejects(channel.open("phone-to-desktop", vector));
});

test("不在曲线上的公钥不收", async () => {
  const fake = Buffer.concat([Buffer.from([4]), Buffer.alloc(64, 7)]).toString("base64url");
  await assert.rejects(openChannel("s-web-test-000001", await newKeys(), fake));
});

test("二维码里的内容，手机能照原样拆开", async () => {
  const key = await encodePublicKey(await newKeys());
  const text = pairingText("http://192.168.1.5:8000", "s-web-test-000001", key, "2026-12-27T12:05:00Z");
  assert.deepEqual(Phone.read(text), {
    v: "1", s: "http://192.168.1.5:8000", i: "s-web-test-000001", k: key, e: "1798373100",
  });
});

test("只给手机肯连的地址", () => {
  const accepted = {
    "http://192.168.1.5:8000/": "http://192.168.1.5:8000",
    " 192.168.1.5:8000 ": "http://192.168.1.5:8000",
    "http://10.0.2.2:8100": "http://10.0.2.2:8100",
    "http://172.31.0.9": "http://172.31.0.9",
    "https://help.example.org/api": "https://help.example.org/api",
  };
  for (const [typed, address] of Object.entries(accepted)) assert.equal(phoneAddress(typed), address, typed);
  const refused = [
    "", "http://help.example.org", "help.example.org", "http://172.32.0.1", "http://192.168.1.5.example.org",
    "https://me:secret@help.example.org", "https://help.example.org/?a=1", "https://help.example.org/#top",
    "https://help.example.org/a&b", "ftp://192.168.1.5",
  ];
  for (const typed of refused) assert.equal(phoneAddress(typed), null, typed);
});
