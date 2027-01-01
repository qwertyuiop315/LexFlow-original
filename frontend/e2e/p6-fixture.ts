import { randomUUID } from "node:crypto";
import { expect, type APIRequestContext, type APIResponse } from "@playwright/test";

const source=[
  "def dispatch(quantity, unit):",
  "    value = quantity * unit + 173",
  "    premium = value // 29",
  "    subtotal = premium * 19 + value",
  "    return subtotal - quantity * 41",
].join("\n");

async function read(response:APIResponse){
  expect(response.ok(),response.url()+" "+response.status()+" "+(response.ok()?"":await response.text())).toBeTruthy();
  return response.json();
}

export async function setupHistory(request:APIRequestContext){
  if(process.env.LEXFLOW_P6_E2E!=="1")throw new Error("仅在独立演示库中运行 P6");
  const name="出稿复核演练-"+randomUUID().slice(0,12);
  const {id:caseId}:{id:number}=await read(await request.post("/api/cases",{data:{
    title:name,claimant:"甲公司",employer:"乙公司",case_type:"计算机软件著作权纠纷",workflow_mode:"standard",
  }}));
  const root="/api/software-comparisons/cases/"+caseId;
  let url="";
  const cleanup=async()=>{
    if(url)await request.delete(url);
    await request.delete("/api/cases/"+caseId);
  };
  try{
    const issue=await read(await request.post("/api/cases/"+caseId+"/issues",{data:{
      title:"软件交付版本的对应关系",related_fact_ids:[],reason:"核对软件交付材料",issue_type:"软件纠纷",
    }}));
    const issueId:number=issue.id;
    const {id:index_id}=await read(await request.post(root+"/indexes",{data:{name,consent:true}}));
    url=root+"/indexes/"+index_id;
    for(const [side,batch,filename,text] of [
      ["A","最初材料","old.py",source],
      ["B","后续交付","new.py",source.replace("dispatch","invoice").replaceAll("quantity","count")],
    ]){
      await read(await request.post(url+"/stage",{multipart:{
        side,batch,paths:JSON.stringify(["example/"+filename]),
        files:{name:filename,mimeType:"text/plain",buffer:Buffer.from(text)},
      }}));
    }
    // The backend admits one trace at a time across all browser projects.
    const trace=async(path:string,data:unknown)=>{
      let result:Awaited<ReturnType<typeof read>>;
      await expect.poll(async()=>{
        const response=await request.post(path,{data});
        if(response.status()===429)return false;
        result=await read(response);
        return true;
      },{timeout:20000}).toBe(true);
      return result;
    };
    const evo=url+"/evolution";
    const {revision,versions}=await read(await request.get(evo));
    const version=(side:string):string=>versions.find((v:{side:string})=>v.side===side).id;
    const {items}=await read(await request.get(evo+"/files",{params:{revision,version:version("A")}}));
    const {file_id,digest}=items[0];
    const plan={title:name,revision,file_id,digest,start:1,end:5,nodes:[
      {id:version("A")},{id:version("B"),kind:"delivery",parents:[version("A")]},
    ]};
    const {sha}=await trace(evo+"/trace",plan);
    await trace(evo+"/save/"+sha,plan);
    const record=await trace(root+"/histories",{index_id,sha,selected:[{version:version("B"),position:0}],retained:true});
    const artifactId:number=record.id;
    const endpoint=root+"/histories/"+artifactId;
    const {issues}=await read(await request.get(root+"/histories"));
    const issue_key=issues.find((v:{id:number})=>v.id===issueId).key;
    const decide=async(accept:boolean):Promise<number>=>{
      const item=await read(await request.get(endpoint+"/report"));
      if(accept)await read(await request.get(endpoint+"/originals/0"));
      const result=await read(await request.post(endpoint+"/reviews",{data:{
        sha256:item.card.sha256,previous:item.reviews.at(-1)?.id??0,reviewer:"演练核查员",
        note:accept?"仅核对所选交付版本的位置":"需补交原始记录",reason:"expression",
        decision:accept?"confirmed":"rejected",checked:accept?[0]:[],
        ...(accept?{issue_id:issueId,issue_key,direction:"supports"}:{}),
      }}));
      return result.reviews.at(-1).id;
    };
    const approve=()=>decide(true);
    const withdraw=()=>decide(false);
    const reviewId=await approve();
    return {caseId,artifactId,reviewId,issueId,name,withdraw,approve,cleanup};
  }catch(error){
    await cleanup();
    throw error;
  }
}
