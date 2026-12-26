import Link from "next/link";
import { ArrowLeft } from "lucide-react";

export default function NotFound() {
  return <div className="route-state">
    <span className="route-code">404</span>
    <h1>未找到该工作区</h1>
    <Link href="/" className="button-primary"><ArrowLeft />返回案件工作台</Link>
  </div>;
}
