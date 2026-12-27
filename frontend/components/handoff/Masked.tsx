import { splitAliases } from "@/lib/handoff-packet";

/** 一段遮住了真名的文字，代号做成浅色小标签。 */
export function Masked({ children }: { children: string }) {
  return <>{splitAliases(children).map((part, at) => at % 2
    ? <span key={at} className="hf-alias" title="真名只在求助人手机上"><i>【</i>{part.slice(1, -1)}<i>】</i></span>
    : part)}</>;
}
