const status=document.querySelector("#status"),button=document.querySelector("#run"),result=document.querySelector("#result");
let worker,timer;
function start(){
  worker=new Worker(new URL("./full-worker.js",import.meta.url),{type:"module"});
  timer=setTimeout(()=>{worker.terminate();status.textContent="Unavailable: initialization timeout";},30000);
  worker.onmessage=({data})=>{
    clearTimeout(timer);
    if(data.ready){button.disabled=false;status.textContent="Rule bridge ready";return;}
    if(data.error){status.textContent="Failed: "+data.error;button.disabled=false;return;}
    result.textContent=JSON.stringify(data,null,2);
    status.textContent=data.passed?"PASS — rule-query and R10 parity":"FAIL — parity mismatch";
    button.disabled=false;
  };
  worker.onerror=()=>{clearTimeout(timer);status.textContent="WASM worker unavailable: build the demo files with python scripts/build_web_demo.py --serve";button.disabled=true;};
}
button.onclick=()=>{
  button.disabled=true;status.textContent="Running original rules…";result.textContent="";
  timer=setTimeout(()=>{worker.terminate();status.textContent="Failed: analysis timeout; no partial pass";button.disabled=true;},30000);
  worker.postMessage("run");
};
start();
