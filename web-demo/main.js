const button=document.querySelector("#run"),status=document.querySelector("#status"),result=document.querySelector("#result");
let worker;
function start(){
  worker=new Worker(new URL("./worker.js",import.meta.url),{type:"module"});
  worker.onmessage=({data})=>{
    if(data.ready){button.disabled=false;status.textContent="Relate WASM ready";return;}
    if(data.error){status.textContent="Failed: "+data.error;button.disabled=false;return;}
    result.textContent=JSON.stringify(data.results,null,2);
    status.textContent=data.passed?"PASS — native/WASM agreement":"FAIL — native/WASM mismatch";
    button.disabled=false;
  };
  worker.onerror=()=>{status.textContent="WASM worker unavailable: build the demo files with python scripts/build_web_demo.py --serve";button.disabled=true;};
}
button.onclick=()=>{button.disabled=true;status.textContent="Running actual Cypher…";result.textContent="";worker.postMessage({amount:document.querySelector("#amount").value});};
start();
