"use client";

import { useEffect, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { Pip } from "@/components/ui/Display";
import { API_BASE } from "@/lib/api";
import { pairingText, phoneAddress } from "@/lib/handoff";
import type { SavedHandoff } from "@/lib/handoff-store";

/** 第一步：显示二维码，等手机来扫。 */
export function PairingCard({ handoff, offline }: { handoff: SavedHandoff; offline: boolean }) {
  const server = new URL(API_BASE, window.location.origin);
  // localhost 指的是手机自己，要换成这台电脑在局域网里的地址。
  const nearby = ["localhost", "127.0.0.1"].includes(server.hostname);
  const suggested = nearby ? handoff.addresses[0] ?? "" : server.href.replace(/\/$/, "");
  const [typed, setTyped] = useState<string | null>(null);
  const address = phoneAddress(typed ?? suggested);
  const left = useSecondsLeft(handoff.expiresAt);

  return <div className="hf-pair">
    <div className="hf-qr" data-empty={!address}>
      {address
        ? <QRCodeSVG value={pairingText(address, handoff.session, handoff.desktopKey, handoff.expiresAt)} title="给手机扫的二维码" level="M" bgColor="#ffffff" fgColor="#0f1014" />
        : <p>填好地址，二维码就出来了</p>}
    </div>
    <div className="hf-pair-copy">
      <h2 id="hf-now">用手机上的 LexFlow 扫这个码</h2>
      <p className="hf-wait">
        <span role="status"><Pip tone={offline ? "miss" : "near"} />{offline ? "连不上服务器，正在重试" : "正在等手机"}</span>
        {!offline && <small>{left ? `还有 ${Math.floor(left / 60)} 分 ${left % 60} 秒，到时自动换新的` : "正在换一张新的"}</small>}
      </p>
      <label className="field">
        <span>手机会连到这个地址</span>
        <input value={typed ?? suggested} onChange={(event) => setTyped(event.target.value)} placeholder="http://192.168.1.5:8000"
          inputMode="url" autoComplete="off" spellCheck={false} aria-invalid={!address} aria-describedby="hf-address-hint" />
        <small id="hf-address-hint">{address
          ? address.startsWith("http:") && "手机和电脑要连同一个 Wi-Fi。"
          : typed === null && !suggested
            ? "服务现在只对这台电脑开放，手机连不上。请让运行工作台的人把它开放给同一个 Wi-Fi（工作台说明里的「让手机连得上」写了做法），或者直接填手机打得开的地址。"
            : "手机不会连这个地址。同一个 Wi-Fi 里写成 http://192.168.1.5:8000 这样，公网要以 https:// 开头。"}</small>
      </label>
    </div>
  </div>;
}

function useSecondsLeft(until: string) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return Math.max(0, Math.round((Date.parse(until) - now) / 1000));
}
