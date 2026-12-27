"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { api, apiErrorMessage } from "@/lib/api";
import type { ContentMatter } from "@/lib/content-matters";

export function ContentMatterContext(){
  const params=useSearchParams(),path=usePathname(),id=params.get("matter");
  const [matter,setMatter]=useState<ContentMatter|null>(null),[error,setError]=useState("");
  const tool=["/aigc","/audio","/ocr","/vision","/legal-docs","/copyright/video-verification"].includes(path);
  useEffect(()=>{setMatter(null);setError("");if(!tool||!id)return;
    if(!/^[1-9]\d{0,8}$/.test(id)){setError("任务编号无效");return;}
    const abort=new AbortController();api<ContentMatter>(`/content-matters/${id}`,{signal:abort.signal}).then(setMatter).catch(e=>{if(!abort.signal.aborted)setError(apiErrorMessage(e,"核验任务未能读取。"));});return()=>abort.abort();
  },[id,tool]);
  if(!tool||!id)return null;
  return <aside className="content-context" aria-label="当前核验任务"><strong>{error||matter?.title||"加载任务…"}</strong><Link className="btn sm" href={matter?`/content-matters/${matter.case_id}`:"/content-matters"}><ArrowLeft/>返回核验任务</Link></aside>;
}
