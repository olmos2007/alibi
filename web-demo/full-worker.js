import init,{RelateDb} from "./relate/relate.js";
let fixture;
function execute(db,query,params={}){
  const r=JSON.parse(db.execute(query,JSON.stringify(params)));
  if(r.error)throw new Error(JSON.stringify(r.error));
  return r.rows;
}
function collect(value,events,out){
  if(typeof value==="string"){if(events.has(value))out.add(value);}
  else if(value!==null&&typeof value==="object"){for(const v of Object.values(value))collect(v,events,out);}
}
function signature(rows,events){
  return rows.map(r=>{const set=new Set();collect(r,events,set);return JSON.stringify([...set].sort());}).sort();
}
function r10(rows){
  return rows.map(r=>[r.a,r.b,r.shared_events,[...(r.entities||[])].sort(),[...(r.documents||[])].sort(),r.near,r.independent,r.score]).sort((a,b)=>JSON.stringify(a).localeCompare(JSON.stringify(b)));
}
try{
  await init();
  const response=await fetch("./full-fixture.json");
  if(!response.ok)throw new Error("Fixture unavailable");
  fixture=await response.json();
  if(fixture.format!=="contranexis-wasm-graph/1")throw new Error("Unsupported fixture");
  self.postMessage({ready:true});
}catch(e){self.postMessage({error:String(e)});}
self.onmessage=()=>{
  let db;
  try{
    db=new RelateDb();
    let t=performance.now();
    for(const s of fixture.setup)execute(db,s.query,s.params);
    const build_ms=performance.now()-t;
    const events=new Set(fixture.event_ids);
    const imported=execute(db,"MATCH (e:Event) RETURN e.id AS id ORDER BY id").map(r=>r.id);
    if(JSON.stringify(imported)!==JSON.stringify([...events].sort()))throw new Error("Imported event identities differ");
    const results=[];
    for(const r of fixture.rules){
      t=performance.now();
      const rows=execute(db,r.query,r.params);
      const actual=signature(rows,events);
      results.push({rule:r.id,check:r.check,rows:rows.length,expected:r.count,ms:performance.now()-t,
                    agreement:rows.length===r.count&&JSON.stringify(actual)===JSON.stringify(r.event_refs)});
    }
    t=performance.now();
    for(const query of fixture.r10.queries)execute(db,query);
    const actual=r10(execute(db,fixture.r10.read));
    const r10_ok=JSON.stringify(actual)===JSON.stringify(r10(fixture.r10.expected));
    self.postMessage({passed:results.every(r=>r.agreement)&&r10_ok,source:"bundled synthetic case",
      build_ms,rules:results,r10:{agreement:r10_ok,links:actual.length,ms:performance.now()-t},
      rules_sha256:fixture.rules_sha256});
  }catch(e){self.postMessage({error:String(e)});}
  finally{if(db)db.free();}
};
