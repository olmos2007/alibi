import init,{RelateDb} from "./relate/relate.js";
let fixture;
function execute(db,query,params){
  const r=JSON.parse(db.execute(query,JSON.stringify(params)));
  if(r.error)throw new Error(typeof r.error==="string"?r.error:JSON.stringify(r.error));
  return r.rows;
}
try{
  await init();
  const response=await fetch("./fixture.json");
  if(!response.ok)throw new Error("Fixture unavailable");
  fixture=await response.json();
  self.postMessage({ready:true});
}catch(e){self.postMessage({error:String(e)});}
self.onmessage=({data})=>{
  try{
    if(!["1000","5000","100000"].includes(data.amount))throw new Error("Invalid amount");
    const results={};
    for(const mode of ["closed","open"]){
      const c=fixture.cases[mode+"-"+data.amount],db=new RelateDb();
      try{
        execute(db,fixture.create,{rows:c.rows});
        const rows=execute(db,fixture.query,fixture.params);
        const evidence=[...new Set(rows.flatMap(r=>r.evidence.map(String)))].sort();
        results[mode]={findings:rows.length,evidence,expected:c.expected_count,agreement:rows.length===c.expected_count&&JSON.stringify(evidence)===JSON.stringify(c.expected_evidence)};
      }finally{db.free();}
    }
    self.postMessage({results,passed:Object.values(results).every(r=>r.agreement)});
  }catch(e){self.postMessage({error:String(e)});}
};
