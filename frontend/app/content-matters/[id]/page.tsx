import { notFound } from "next/navigation";
import { ContentMatterDetail } from "@/components/ContentMatterWorkspace";
export default async function Page({params}:{params:Promise<{id:string}>}){const {id}=await params;if(!/^[1-9]\d{0,8}$/.test(id))notFound();return <ContentMatterDetail id={Number(id)}/>;}
