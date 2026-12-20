"use strict";

const data = JSON.parse(document.getElementById("data").textContent);
const $ = id => document.getElementById(id);
const tools = ["pm", "ar", "kl"];
const names = {pm: "PhotoMind", ar: "Arachne", kl: "Klad"};
const colors = {pm: "#246b61", ar: "#a95431", kl: "#5964a0"};
const criteria = {composition: "构图", color: "色彩", detail: "细节", stroke: "笔触", expression: "表现力"};
const spots = {谷仓: [.221,.513], 主峰: [.616,.312], 栅栏: [.681,.649], 草地: [.538,.88]};
const stages = ["铺色", "深入", "细化", "成稿"];
const trials = data.trials;
const rounds = [...new Set(trials.map(t => t.round))];
const byEngine = (key, rows=trials) => rows.filter(t => t.engine===key);
const final = t => t.stages.at(-1);
const total = items => items.reduce((sum,v) => sum+v,0);
const f = (n,k=1) => n == null || !Number.isFinite(n) ? "—" :
  n.toLocaleString("en-US",{minimumFractionDigits:k,maximumFractionDigits:k});
const dollar = n => "$"+f(n,3);
function midpoint(arr) {
  const values = arr.filter(Number.isFinite).sort((a,b) => a-b);
  const half = Math.floor(values.length/2);
  if (!values.length) return null;
  return (values[half]+values[values.length-1-half])/2;
}
const middle = (e,fn,rows) => midpoint(byEngine(e,rows).map(fn));
const median = (e,fn,n=1,rows) => f(middle(e,fn,rows),n);
const band = (e,fn,n=1,rows) => {
  const values=byEngine(e,rows).map(fn);
  return f(Math.min(...values),n)+"–"+f(Math.max(...values),n);
};
const esc = s => String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const badge = e => `<span><i class="badge" style="--hue:${colors[e]}"></i>${names[e]}</span>`;
const idName = t => `${badge(t.engine)} · ${t.round}`;
const current = e => trials.find(t=>t.round===round && t.engine===e);
const fold = rows => rows.join("");
function table(headers, rows, title, wrap=[]) {
  return `<div class="scroller" tabindex="0" role="region" aria-label="${esc(title)}"><table aria-label="${esc(title)}"><thead><tr>${fold(headers.map(s=>`<th scope="col">${s}</th>`))}</tr></thead><tbody>${
    fold(rows.map(row=>`<tr><th scope="row">${row[0]}</th>${fold(row.slice(1).map((v,i)=>`<td${wrap.includes(i+1)?' class="wrapcell"':''}>${v ?? "—"}</td>`))}</tr>`))
  }</tbody></table></div>`;
}

let round=rounds[0], stage=4, order=tools, blind=false, spot="谷仓";
const ballots=new Map();
let center=spots[spot], zoom=4, drag=null, pending=0, votes={};
function buttons(host, labels, selected, fn){
  host.replaceChildren();
  labels.forEach((label,i)=>{
    const button=document.createElement("button");
    button.type="button";
    button.textContent=label;
    button.setAttribute("aria-pressed",String(i===selected));
    button.addEventListener("click",()=>{
      [...host.children].forEach(other=>other.setAttribute("aria-pressed",String(other===button)));
      fn(i);
    });
    host.append(button);
  });
}
function labelFor(i){
  if(i===0)return "参考照片";
  return blind ? "作品 "+"ABC"[i-1] : names[order[i-1]];
}
function keyFor(index){return index===0?"reference":current(order[index-1]).id+"-"+stage}
function openPicture(i,shownStage=stage){
  $("viewTitle").textContent=labelFor(i)+(i?" · "+stages[shownStage-1]:"");
  const key = i?current(order[i-1]).id+"-"+shownStage:"reference";
  const src=data.media[key];
  $("viewImage").src=src;
  $("download").href=src;
  $("download").download=(i? (blind?labelFor(i):key)+".png":"teton.jpg");
  $("download").textContent=i?"下载 PNG":"下载 JPG";
  $("lightbox").showModal();
}
$("close").onclick=()=>$("lightbox").close();
$("lightbox").addEventListener("click",e=>{
  if(e.target===$("lightbox") && (e.offsetX<0||e.offsetY<0||e.offsetX>e.target.clientWidth||e.offsetY>e.target.clientHeight))e.target.close();
});
$("lightbox").addEventListener("close",()=>$("viewImage").removeAttribute("src"));

function viewport(){
  const half=.5/zoom;
  const [x,y]=center.map(v=>Math.max(half,Math.min(1-half,v)));
  return [x-half,y-half];
}
function applyCrop(){
  pending=0;
  const [x,y]=viewport();
  document.querySelectorAll(".tile img").forEach(img=>{
    img.style.width=zoom*100+"%";
    img.style.left=-x*zoom*100+"%";
    img.style.top=-y*zoom*100+"%";
  });
  document.querySelectorAll(".frame span").forEach(rect=>{
    rect.style.cssText=`width:${100/zoom}%;height:${100/zoom}%;left:${x*100}%;top:${y*100}%`;
  });
  $("zoomLabel").value=zoom+"×";
  $("region").textContent=`${spot||"自选位置"} · ${stages[stage-1]}取景 ${Math.round(1200/zoom)} × ${Math.round(800/zoom)} px`;
}
function customCrop(x,y){
  if(spot){
    spot=null;
    [...$("spots").children].forEach(b=>b.setAttribute("aria-pressed","false"));
  }
  center=[x,y];
  if(!pending)pending=requestAnimationFrame(applyCrop);
}
function gallery(){
  $("play").hidden=blind||!data.movies[round];
  $("grid").replaceChildren();
  $("details").replaceChildren();
  for(let i=0;i<=3;i++){
    const label=labelFor(i);
    const figure=document.createElement("figure");
    figure.innerHTML=`<figcaption>${label}<small>${i?stages[stage-1]:"1920 × 1280"}</small></figcaption><button type="button" class="frame" aria-label="放大${label}"><img alt="${label}全图" draggable="false"><span></span></button>`;
    const button=figure.querySelector("button");
    const img=button.querySelector("img");
    img.src=data.media[keyFor(i)];
    img.decoding="async";
    button.onclick=()=>openPicture(i);
    button.onpointermove=e=>{
      if(e.pointerType==="touch")return;
      const rect=button.getBoundingClientRect();
      $("grid").classList.add("inspect");
      customCrop((e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height);
    };
    button.onpointerleave=()=>$("grid").classList.remove("inspect");
    $("grid").append(figure);
    const tile=document.createElement("figure");
    tile.innerHTML=`<figcaption>${label}</figcaption><div class="tile" tabindex="0" role="group" aria-label="${label}细节，拖动或按方向键取景"><img alt="${label}局部" draggable="false"></div>`;
    const box=tile.querySelector(".tile");
    box.querySelector("img").src=img.src;
    box.onpointerdown=e=>{
      if(e.button!==0)return;
      box.setPointerCapture(e.pointerId);
      drag=[e.pointerId,e.clientX,e.clientY,...viewport()];
    };
    box.onpointermove=e=>{
      if(drag?.[0]!==e.pointerId)return;
      const [_,x,y,left,top]=drag;
      customCrop(left+(.5+(x-e.clientX)/box.clientWidth)/zoom,top+(.5+(y-e.clientY)/box.clientHeight)/zoom);
    };
    box.onlostpointercapture=()=>{drag=null};
    box.onkeydown=e=>{
      const shift={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
      if(!shift)return;
      e.preventDefault();
      const [x,y]=viewport();
      customCrop(x+(.5+.12*shift[0])/zoom,y+(.5+.12*shift[1])/zoom);
    };
    $("details").append(tile);
  }
  applyCrop();
}
$("zoom").oninput=e=>{zoom=Number(e.target.value);applyCrop()};
buttons($("spots"),Object.keys(spots),0,i=>{spot=Object.keys(spots)[i];center=spots[spot];applyCrop()});
buttons($("stages"),stages,stage-1,i=>{stage=i+1;gallery()});
function mirror(){
  for(const host of [$("rounds"),...document.querySelectorAll(".mirror")]){
    buttons(host,rounds.map(n=>"第"+n+"轮"),rounds.indexOf(round),i=>{
      round=rounds[i];
      mirror();
      host.children[i].focus({preventScroll:true});
      if(blind) ballot();
      gallery();
      renderRound();
    });
  }
}
function ballot(){
  // Keep positions stable through zooms and revisions, independently shuffle each round.
  if(!ballots.has(round)){
    const shuffled=[...tools];
    for(let i=shuffled.length-1;i>0;i--){
      const j=Math.floor(Math.random()*(i+1));
      [shuffled[i],shuffled[j]]=[shuffled[j],shuffled[i]];
    }
    ballots.set(round,shuffled);
  }
  order=ballots.get(round);
  $("votes").replaceChildren();
  for(const [key,dim] of Object.entries(criteria)){
    const line=document.createElement("div");
    line.innerHTML=`<p>${dim}</p><div class="switch" role="group" aria-label="${dim}"></div>`;
    const idx=round+"-"+key;
    buttons(line.lastChild,["A","B","C","不选"],votes[idx]??3,i=>{votes[idx]=i});
    $("votes").append(line);
  }
}
function toggleBlind(){
  blind=!blind;
  document.querySelector(".mast nav").hidden=blind;
  document.querySelector(".mast .toplink").hidden=blind;
  $("personal").hidden=!blind;
  $("findings").hidden=blind;
  $("personalResult").hidden=blind;
  $("blind").textContent=blind?"揭晓工具":"匿名看图";
  $("blind").setAttribute("aria-pressed",String(blind));
  if(blind){
    votes={};
    ballots.clear();
    ballot();
  }else{
    const rows=rounds.filter(n=>ballots.has(n)).map(n=>{
      const ids=ballots.get(n);
      const key=ids.map((e,i)=>"ABC"[i]+" · "+names[e]).join("，");
      const marks=Object.entries(criteria).flatMap(([k,name])=>{
        const e=ids[votes[n+"-"+k]];
        return e ? [name+"选了 "+names[e]] : [];
      });
      return `第 ${n} 轮　${key}。`+(marks.length?marks.join("，")+"。":"");
    });
    $("personalResult").textContent=rows.join("\n");
    order=tools;
  }
  gallery();
}
$("blind").onclick=toggleBlind;
$("play").onclick=()=>{
  const movie=data.movies[round];
  if(blind||!movie)return;
  $("filmLink").href=movie;
  $("filmLink").download="teton-r"+round+"-compare.mp4";
  $("reelTitle").textContent="第 "+round+" 轮 · 同屏回看";
  $("reel").src=movie;
  $("cinema").showModal();
  $("reel").play().catch(()=>{ /* Native controls remain available. */ });
};
$("exitFilm").onclick=()=>$("cinema").close();
$("cinema").onclose=()=>{
  $("reel").pause();
  $("reel").removeAttribute("src");
  $("reel").load();
  $("filmLink").removeAttribute("href");
};
$("reveal").onclick=()=>{toggleBlind();$("personalResult").scrollIntoView({block:"center"})};
$("wipe").oninput=e=>{$("beforeAfter").style.setProperty("--split",e.target.value+"%")};
buttons($("differenceMode"),["滑动对比","只看改动"],0,i=>{
  $("beforeAfter").classList.toggle("changes",i===1);
  $("wipe").hidden=$("wipeLabel").hidden=i===1;
  $("differenceKey").textContent=i?"白点代表改动，黑色区域未达到阈值。":"左侧第三稿，右侧成稿。";
});

function renderBudget(){
  const amount=Number($("limit").value);
  $("limitLabel").textContent="$"+f(amount,2);
  const host=$("perDollar");
  const rows=tools.map(e=>current(e).stages.filter(s=>s.usd!=null&&s.usd<=amount).at(-1));
  const token=round+"-"+rows.map(r=>r?.stage??0).join("");
  if(host.dataset.visible===token)return;
  host.dataset.visible=token;
  host.replaceChildren();
  [null,...tools].forEach((e,i)=>{
    const box=document.createElement("figure");
    const s=rows[i-1];
    const t=e?current(e):null;
    const title=e?names[e]:"参考照片";
    const amountLabel=e?(s?dollar(s.usd):"未出稿"):"1920 × 1280";
    const status=e?(s?"第 "+s.stage+" 稿 · "+f(s.time,0)+" 秒":"首稿需要 "+dollar(t.stages[0].usd)):"Z3lvs · CC0";
    box.innerHTML="<figcaption>"+title+"<small>"+amountLabel+"</small></figcaption>";
    if(!e||s){
      const btn=document.createElement("button");
      btn.className="frame";
      btn.setAttribute("aria-label","查看"+title+"预算对照");
      const image=document.createElement("img");
      image.loading="lazy";
      image.alt=title;
      image.src=data.media[e?t.id+"-"+s.stage:"reference"];
      btn.append(image);
      btn.onclick=()=>openPicture(i,s?.stage);
      box.append(btn);
    }else{
      box.insertAdjacentHTML("beforeend",'<div class="frame waiting">尚无完整阶段</div>');
    }
    const p=document.createElement("p");p.textContent=status;
    box.append(p);
    host.append(box);
  });
}
$("limit").max=Math.ceil(Math.max(...trials.map(t=>t.usd))*10)/10;
$("limit").oninput=renderBudget;
function renderRound(){
  renderBudget();
  $("comments").innerHTML=fold(tools.map(e=>{
    const t=current(e),j=t.judgment;
    const central=[...j.ratings].sort((a,b)=>Math.abs(a.score-j.score)-Math.abs(b.score-j.score))[0];
    return `<article><div class="fig">${badge(e)}<b>${f(j.score,2)} / 10</b></div><p>${esc(central.evidence)}</p><p>${esc(central.caveat)}</p><p class="fine">最接近当轮均分的评阅 · ${central.panel.slice(-1)} 号</p></article>`;
  }));
  $("beforeAfter").innerHTML=fold(tools.map(e=>{
    const t=current(e),s=final(t),previous=t.stages[2];
    const signed=(v,n)=> (v>0?"+":"")+f(v,n);
    return `<article><div class="fig">${badge(e)}<b>变化 ${f(s.changes.changed,2)}%</b></div>
      <div class="wipe" style="--position:var(--split,48%)">
        <img src="${data.media[t.id+"-4"]}" loading="lazy" alt="${names[e]} 成稿">
        <img src="${data.media[t.id+"-3"]}" loading="lazy" alt="${names[e]} 第三稿">
      </div>
      <img class="mask" loading="lazy" src="${data.media[t.id+"-mask"]}" alt="${names[e]} 末次改动画面的分布">
      <p class="fine">本次修正估算 ${dollar(s.usd-previous.usd)} · ${f(s.time-previous.time)} 秒<br>
       SSIM ${signed(s.ssim-previous.ssim,3)}　ΔE76 ${signed(s.deltaE-previous.deltaE,2)}</p></article>`;
  }));
}
function renderScores(){
  $("ratings").innerHTML=table(["工具",...Object.values(criteria),"均分","均分范围"],tools.map(e=>[
    badge(e),...Object.keys(criteria).map(k=>median(e,t=>t.judgment[k],1)),
    median(e,t=>t.judgment.score,2),band(e,t=>t.judgment.score,2)
  ]),"各维度三轮中位数");
  $("similar").innerHTML=table(["工具","SSIM ↑","ΔE76 ↓","纹理比","过线"],tools.map(e=>[
    badge(e),median(e,t=>final(t).ssim,3),median(e,t=>final(t).deltaE,2),
    median(e,t=>final(t).texture,2)+"×",byEngine(e).filter(t=>final(t).close).length+"/"+rounds.length
  ]),"技术距离");
  const judge=data.judges;
  const pairs=tools.flatMap((e,i)=>tools.slice(i+1).map(other=>{
    const gaps=rounds.flatMap(n=>{
      const ratings=key=>trials.find(t=>t.round===n&&t.engine===key).judgment.ratings;
      const right=ratings(other);
      return ratings(e).map(left=>left.score-right.find(r=>r.panel===left.panel).score);
    });
    return [badge(e),badge(other),gaps.filter(x=>x>0).length,gaps.filter(x=>x===0).length,
      gaps.filter(x=>x<0).length,f(midpoint(gaps),1),f(Math.min(...gaps),1)+" 至 "+f(Math.max(...gaps),1)];
  }));
  $("pairwise").innerHTML=table(["左侧","右侧","左侧较高","平分","右侧较高","左减右 · 中位数","分差范围"],pairs,"逐轮配对的机器评阅结果");
  $("judgeNote").textContent=`每轮请同一型号的模型在独立上下文中评阅三次，A、B、C 位置轮换。五项等权，先平均同一幅的三次评分，再逐列取各轮中位数。范围是三幅成稿均分的最小至最大值。评阅 ${judge.calls} 次，共 ${f(judge.time)} 秒，估算 ${dollar(judge.usd)}，未计入创作。机器口味可能接近创作模型，尚无独立人类评审。`;
  $("judgeTable").innerHTML=table(["工具 · 轮次","评阅 / 槽位",...Object.values(criteria),"均分","画面依据","局限"],
    trials.flatMap(t=>t.judgment.ratings.map(r=>[idName(t),r.panel.slice(-1)+" / "+r.slot,...Object.keys(criteria).map(k=>r[k]),f(r.score,1),esc(r.evidence),esc(r.caveat)])),
    "匿名逐条评分",[8,9]);
}
function bars(id,fields,unit,decimals){
  const labels=fields.map(([label,color])=>`<span><i style="--hue:${color}"></i>${label}</span>`);
  const metrics=tools.map(e=>{
    const raw=byEngine(e).map(t=>({t,parts:fields.map(([,,fn])=>fn(t))}));
    raw.forEach(r=>r.sum=total(r.parts));
    raw.sort((a,b)=>a.sum-b.sum);
    return {e,...raw[Math.floor(raw.length/2)]};
  });
  const max=Math.max(...metrics.map(m=>m.sum));
  $(id).innerHTML=`<div class="ruler">${fold(metrics.map(({e,t,parts,sum})=>{
    const label=parts.map((x,i)=>fields[i][0]+" "+f(x,decimals)).join(" · ");
    return `<div><div class="fig"><span>${badge(e)} <small>第${t.round}轮</small></span><b>${f(sum,decimals)} ${unit}</b></div>
    <div class="track" role="img" aria-label="${label}" title="${label}">${fold(parts.map((x,i)=>`<i style="--hue:${fields[i][1]};width:${100*x/max}%"></i>`))}</div>
    <small>${label}</small></div>`;
  }))}</div><div class="key">${fold(labels)}<span>选取总量居中的那一次</span></div>`;
}
function renderPerformance(){
  bars("latency",[["模型请求","#276456",t=>t.model],["绘画执行","#bf7645",t=>t.engineTime]],"秒",1);
  bars("costChart",[["输入","#436181",t=>(t.usage.input_tokens-t.usage.cached_input_tokens)*8e-6],
    ["缓存","#a7893f",t=>t.usage.cached_input_tokens*.4e-6],["输出","#277260",t=>t.usage.output_tokens*40e-6]],"USD",3);
  $("runTable").innerHTML=table(["工具 · 轮次","活跃 s","首尾 s","模型 s","执行 s","CPU s ≥","RSS MiB","GPU %","显存 MiB","共享 MiB","CPU / GPU 采样"],
    trials.map(t=>[idName(t),...[t.time,t.wall,t.model,t.engineTime,t.cpu,t.rss,t.gpu,t.vram,t.shared].map(x=>f(x)),f(t.nSamples,0)+" / "+f(t.nGpu,0)]),"各次耗时与进程资源");
  const misses=trials.filter(t=>t.gpu==null).length;
  $("gpuNote").textContent=`CPU 和内存按绘画进程树约 20 ms 采样，不计云端或模型客户端。CPU 是累积核秒下界，极短子进程可能漏采。RSS 为同时驻留集之和的峰值，共享页可能重复计算。GPU 约 200 ms 采样一次，取匹配进程中最高引擎占用。${misses} 次未取得可归属的 GPU 引擎读数。破折号表示未测得，不能理解为零消耗。`;
  $("tokenTable").innerHTML=table(["工具 · 轮次","输入","缓存读 / 写","输出","其中推理","估算 USD","请求","提交 / 查阅","错误 / 重试","回看 / 去重","原生 CLI / 失败","客户端警告"],
    trials.map(t=>{
      const u=t.usage;
      return [idName(t),f(u.input_tokens,0),f(u.cached_input_tokens,0)+" / "+f(u.cache_write_input_tokens,0),f(u.output_tokens,0),
        f(u.reasoning_output_tokens,0),dollar(t.usd),t.requests,t.submissions+" / "+t.lookups,t.errors+" / "+t.retries,
        t.feedback+" / "+t.uniqueFeedback,t.engine==="pm"?"进程内":t.cli+" / "+t.cliErrors,t.warnings];
    }),"每幅的 Token、费用与工具记录");
  $("friction").innerHTML=table(["工具","速查字符","累计代码 B","额外查阅","重试","回看","首稿输入 Token","第四稿输入 Token"],
    tools.map(e=>[badge(e),f(data.prompts[e].trim().length,0),median(e,t=>final(t).source,0),
      median(e,t=>t.lookups,0),median(e,t=>t.retries,0),median(e,t=>t.uniqueFeedback,0),
      ...[1,4].map(n=>median(e,t=>total(t.calls.filter(c=>c.stage===n).map(c=>c.usage.input_tokens)),0))]),
    "各软件用法说明、脚本与模型上下文");
  $("timeTable").innerHTML=table(["工具 · 轮次","初始化 s","绘制 s","保存与读取 s","渲染 s","其中快照 s","失败 s","原生 CLI s","画面数","已用代码 B"],
    trials.map(t=>[idName(t),...[t.setup,t.draw,t.inspect,t.render,t.capture,t.failedTime,t.engine==="pm"?null:t.cliSeconds].map(v=>f(v,3)),t.frames,f(final(t).source,0)]),"绘画过程耗时拆解");
  $("stageTable").innerHTML=table(["工具 · 轮次","阶段","累计 s","累计 USD","SSIM","ΔE76","纹理比","变化 %","图层","原生记录","文件 MiB"],
    trials.flatMap(t=>t.stages.map(s=>[idName(t),s.stage,f(s.time),dollar(s.usd),f(s.ssim,3),f(s.deltaE,2),f(s.texture,2),f(s.changes?.changed,2),s.layers,f(s.operations,0),f(s.bytes/1048576,2)])),
    "各阶段的累积时间、费用与画面变化");
  $("extraTime").textContent="绘制包括模型写的脚本计算、调用原生工具和绘画，不含中途快照。原生 CLI 时间嵌套在其它列内，包含进程启动与 I/O。绘画执行总时长还包含解释器、服务管理和关停等开销。无法分离三种引擎内部纯笔刷核时间。";
}

function renderMatch(){
  const reached=trials.filter(t=>t.firstClose!=null);
  const pairs=rounds.flatMap(n=>tools.flatMap((e,i)=>tools.slice(i+1).map(b=>
    [e,b].map(tool=>trials.find(t=>t.round===n&&t.engine===tool))))).filter(([a,b])=>Math.abs(a.judgment.score-b.judgment.score)<=.5);
  const pass=reached.length?table(["工具 · 轮次","首次通过","累计 USD"],reached.map(t=>[idName(t),t.firstClose,dollar(t.stages[t.firstClose-1].usd)]),"首次达到预定阈值"):"";
  const close=pairs.length?table(["轮次","第一幅","分数 / USD","第二幅","分数 / USD"],pairs.map(([a,b])=>
    [a.round,badge(a.engine),f(a.judgment.score,2)+" / "+dollar(a.usd),badge(b.engine),f(b.judgment.score,2)+" / "+dollar(b.usd)]),"同轮接近评分的所有配对"):"<p>没有符合条件的组合。</p>";
  $("threshold").innerHTML=`<p>技术门槛在开画前定为低频 SSIM ≥ 0.65 且 ΔE76 ≤ 20。${reached.length} / ${trials.length} 次在任一阶段同时达到。${reached.length<trials.length?"未达到时，不能推算达标价格。":""}</p>${pass}
    <p>补充比较同轮均分相差至多 0.50 的所有组合。容差在看过首轮后选定，仅作探索。列出的是两张成稿各自的总开销，不能由此推断达到同样艺术质量的最低成本。</p>${close}`;
  const rows=data.controls;
  $("controlTable").innerHTML=!rows.length?"<p>等待独立控制组。</p>":table(["工具","执行 s","范围 s","绘制 s","RSS MiB","成功"],
    tools.map(e=>[badge(e),median(e,r=>r.time,3,rows),band(e,r=>r.time,2,rows),median(e,r=>r.draw,3,rows),median(e,r=>r.rss,1,rows),
      byEngine(e,rows).filter(r=>!r.status).length+"/"+byEngine(e,rows).length]),"固定几何控制组")+
    `<details><summary>逐次测量</summary>${table(["轮次","执行 s","绘制 s","CPU s ≥","RSS MiB","GPU %","显存 MiB","状态"],
    rows.map(r=>[r.id,f(r.time,3),f(r.draw,3),f(r.cpu,3),f(r.rss),f(r.gpu),f(r.vram),r.status]),"全部控制组样本")}</details>`;
}
function projects(){
  $("projectTable").innerHTML=table(["工具 · 轮次","图层","原生记录","版本","矢量节点","文件 MiB","重开 s","重开差异 px","末次修正 %"],trials.map(t=>{
    const s=final(t),r=t.reopen.at(-1);
    return [idName(t),s.layers,f(s.operations,0),s.revisions,s.vectors,f(s.bytes/1048576,2),f(r?.seconds,2),f(r?.changed,0),f(s.changes.changed,2)];
  }),"原生文件与修改")+
  '<p class="fine">原生记录分别为 PhotoMind 图层动作数、Arachne 批量命令条目和 Klad 图层笔触数。版本仅统计 PhotoMind 的原生历史字段，矢量节点只从 Klad 层树读取。空白项代表本次没有对应统计。体积按交付的原生文件算，排除可再生成的缓存。重开时间包含全图导出。</p>';
  const checks=trials.flatMap(t=>(t.visibility||[]).map(v=>[idName(t),esc(v.name??"未完成"),f(v.hidden?.changed,0),f(v.reopen?.changed,0),f(v.restored?.changed,0),f(v.hide?.seconds,2),f(v.restore?.seconds,2)]));
  if(checks.length) $("projectTable").insertAdjacentHTML("beforeend",
    '<details><summary>补充实验 · 隐藏一层、保存、重开，再恢复显示</summary><p>对每幅成稿的独立副本，选择原生列表中最后一个可见图层。先验证显隐确实改变了像素，再检验隐藏状态能否保留，恢复后能否回到原画。比较按 RGBA 四通道逐像素进行。该项在第一轮后追加，费用和时长都与创作分开。</p>'+
    table(["工具 · 轮次","选择图层","隐藏变化 px","重开差异 px","恢复差异 px","隐藏 s","恢复 s"],checks,"图层可逆性",[1])+
    '<p class="fine">PhotoMind 调用 Canvas.configure，Klad 调用 klad set。Arachne 的 image 子命令没有显隐开关，测试通过本机工作台使用与图层眼睛按钮相同的 updateLayer 事务，携带修订号。耗时包含冷启动、载入、存盘和验证导出。这里验证的是整层可逆性，单笔重写、跨软件兼容与所有混合模式均未由此验证。</p></details>');
}
function intro(){
  $("breadth").textContent=`1200 × 800 · ${rounds.length} 轮 · ${trials.length} 幅成稿`;
  $("headline").textContent="三款工具每幅画的模型费用中位数相差不到 2 美分。PhotoMind 的绘画执行用时最短，Klad 的工程最小，Arachne 的前景留下了密集的草叶笔触。";
  $("summary").innerHTML=fold(tools.map(e=>`<div><span>${names[e]}</span><b>${median(e,t=>t.judgment.score,2)} <small style="display:inline">/ 10</small></b>
    <small>估算 $${median(e,t=>t.usd,3)} · 活跃 ${median(e,t=>t.time,0)} 秒</small></div>`));
}
function downloads(){
  const prefix="https://github.com/WanX609/PhotoMind/releases/download/study-teton-2026/teton-";
  const link=(n,label)=>`<a href="${prefix}${n}">${label} ↓</a>`;
  $("bundles").innerHTML=fold(rounds.map(n=>`<div><strong>第 ${n} 轮</strong>${link("r"+n+"-projects.zip","原生工程与 PNG")}${link("r"+n+"-records.zip","原始记录与盲评")}</div>`))+
    `<div><strong>录像与对照</strong>${link("process.zip","阶段实录 MP4")}${link("replay.zip","细分重放 MP4")}${link("controls.zip","固定笔划测试")}${link("layers.zip","图层显隐实测")}</div>
    <div><strong>分析资料</strong>${link("stages.csv","阶段数据 CSV")}${link("results.json","汇总 JSON")}<a href="https://github.com/WanX609/PhotoMind/releases/tag/study-teton-2026">全部资料与文件校验 ↗</a></div>`;
  $("dataset").innerHTML=link("report.html","单文件离线报告")+
    '<a href="https://github.com/WanX609/PhotoMind/tree/main/research/three-studios">复现实验 ↗</a><a href="https://github.com/WanX609/PhotoMind/releases/tag/v0.17.0">下载 PhotoMind ↗</a>';
  $("filmNotes").textContent="阶段实录和同屏视频来自创作当时的原生快照，压缩了等待时间。原始时间戳见随包 JSON。另有每幅 24 秒的细分重放，PhotoMind 直接导出历史，另两款在实测后用相同脚本分批重放并校验四稿。所有视频均为无声演示，不代表实际速度。";
}
$("prompts").innerHTML=fold(["prompt",...tools].map(k=>`<h3>${names[k]||"共同任务"}</h3><pre>${esc(data.prompts[k])}</pre>`));
mirror();
if(new URLSearchParams(location.search).get("blind")==="1")toggleBlind();
else gallery();
intro();
renderScores();
renderPerformance();
renderMatch();
renderRound();
projects();
downloads();
