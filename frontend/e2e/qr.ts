import { expect, type Page } from "@playwright/test";
import jsQR from "jsqr";

/** 像手机那样，从屏幕上认出配对的二维码。 */
export async function scan(page: Page): Promise<string> {
  const picture = await page.locator(".hf-qr").screenshot();
  // 每个点只传一个字：黑白就够认了，把六十多万个数字传回来要好几秒。
  const dots = await page.evaluate(async (png) => {
    const image = new Image();
    image.src = `data:image/png;base64,${png}`;
    await image.decode();
    const pen = Object.assign(document.createElement("canvas"), { width: 400, height: 400 }).getContext("2d")!;
    pen.drawImage(image, 0, 0, 400, 400);
    return Array.from(new Uint32Array(pen.getImageData(0, 0, 400, 400).data.buffer), (pixel) => (pixel & 255) > 127 ? "1" : "0").join("");
  }, picture.toString("base64"));
  const pixels = Uint32Array.from(dots, (dot) => dot === "1" ? 0xffffffff : 0xff000000);
  const code = jsQR(new Uint8ClampedArray(pixels.buffer), 400, 400);
  expect(code, "屏幕上的二维码要认得出来").not.toBeNull();
  return code!.data;
}
