"use strict";
const $ = id => document.getElementById(id);
const stage = $("stage"), paper = $("paper"), art = $("art"), prior = $("prior");
const slider = $("timeline"), aside = document.querySelector("aside");
const icons = {
  mirror:"M12 2v20M9 5 2 19h7ZM15 5l7 14h-7Z",
  tone:"M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 3v18M15 6v12m3-10v8",
  notes:"M14 5l5 5M4 20l5-1L21 7a2 2 0 0 0 0-3l-1-1a2 2 0 0 0-3 0L5 15zM13 20h8",
  split: "M12 2v20M8 5H4a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h4M16 5h4a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1h-4",
  panel: "M4 4h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM15 4v16",
  expand:"M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6",
  help:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M9.6 9a2.5 2.5 0 1 1 3.9 2.2c-1 .6-1.5.8-1.5 2M12 16.6v.1",
  close:"M5 5l14 14M5 19 19 5",
  hand:"M6.7 12.4V6a1.6 1.6 0 0 1 3.2 0v5M10 6V3.9a1.65 1.65 0 0 1 3.3 0V11M13.3 5.6a1.65 1.65 0 0 1 3.3 0v6M16.6 7.8a1.6 1.6 0 0 1 3.2 0V15c0 4.4-2.7 7-7 7-3.5 0-5.3-1.7-7.1-5L3 12.3c-1-2 1-3.4 2.4-1.7l1.3 1.8",
  zoom:"M17.4 10.3a7.1 7.1 0 1 1-14.2 0 7.1 7.1 0 1 1 14.2 0M15.5 15.5 21 21M7.5 10.3h5.6M10.3 7.5v5.6",
  drop:"M14.5 6.5 18.2 3a2 2 0 0 1 2.8 2.8l-3.6 3.6M12.5 5l6.5 6.5M13.5 6.5 4.2 16a3 3 0 0 0-.7 2.2l-.7 3 3-.7a3 3 0 0 0 2.2-.7l9.5-9.3",
  grid:"M4 4h16v16H4zM4 12h16M12 4v16M4 8h8m0 8h8",
  fit:"M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M7 8h10v8H7z",
  minus:"M5 12h14", plus:"M5 12h14M12 5v14",
  prev:"M6 5v14M18 5l-9 7 9 7z", next:"M18 5v14M6 5l9 7-9 7z",
  play:"M6 4 20 12 6 20z", pause:"M6 4h4v16H6zM14 4h4v16h-4z",
  live:"M12 12h.01M8.6 8.6a5 5 0 0 0 0 6.8m6.8-6.8a5 5 0 0 1 0 6.8M5.7 5.7a9 9 0 0 0 0 12.6m12.6-12.6a9 9 0 0 1 0 12.6",
  eye:"M2 12Q6 5 12 5t10 7q-4 7-10 7T2 12zM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  hidden:"M4 4l16 16M3 12q1-2 3.5-4M9 5.8Q16 3 22 12q-1 2-3 3.5M3 12q5 9 13 6",
  lock:"M6 10h12v11H6zM8 10V7a4 4 0 0 1 8 0v3",
  reset:"M3 5v6h6M4 10a8 8 0 1 1 .5 6",
  group:"M3 6a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v10H3z",
  adjust:"M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18v18M16 5v14M19 8v8",
  clip:"M6 5v8h12m-5-5 5 5-5 5",
};
function icon(name) {
  const i = document.createElement("i");
  i.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + icons[name] + '"/></svg>';
  return i;
}
document.querySelectorAll("i[data-icon]").forEach(i => i.replaceWith(icon(i.dataset.icon)));
const number = n => n.toLocaleString("en-US");
const press = (el,value) => el.setAttribute("aria-pressed", String(value));
const element = (name, cls, text) => {
  const el = document.createElement(name); el.className = cls;
  if (text != null) el.textContent = text;
  return el;
};
let live, scene, pinned = "", solo = "", focused = "", tabs = "layers";
let playing = false, speed = 1, playTimer, toastTimer, pollError = false;
let comparing = false, divider = .5, turn = 0, frameBusy = false, requested = false;
let tool = "pan", scale = 1, ox = 0, oy = 0, autoFit = true, drag;
let picture, olderPicture, thumbs, thumbKey, lastColor;
let displayed, displayedPrior;
let against = "", mirrored = false, tone = 0, peeking = false;
const toggles = new Set();
const labels = {normal:"正常", multiply:"正片叠底", screen:"滤色", overlay:"叠加", darken:"变暗",
  lighten:"变亮", soft_light:"柔光", add:"添加", difference:"差值", erase:"擦除"};

function toast(message) {
  const t = $("toast");
  clearTimeout(toastTimer);
  t.textContent = message; t.hidden = false;
  toastTimer = setTimeout(() => t.hidden = true, 2500);
}
async function get(url, binary = false) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(String(r.status));
  return binary ? r.blob() : r.json();
}
function query(state, rev, visible = true) {
  const q = new URLSearchParams({seq:state.seq});
  if (rev) q.set("rev", rev);
  if (visible && toggles.size) q.set("toggle", [...toggles].join(","));
  if (visible && solo) q.set("layer", solo);
  return q;
}
function previous(s) {
  if (against && s.history.some(h => h.id === against)) {
    if (against !== (s.revision || s.version) || (!s.revision && s.status === "preview")) return against;
  }
  if (!s.revision && s.status === "preview") return s.version;
  const row = s.history.find(r => r.id === (s.revision || s.version));
  return s.history.some(t => t.id === row?.parent) ? row.parent : "";
}
function status() {
  if (!live) return;
  const key = pollError || live.notice ? "error" : pinned ? "past" : live.status;
  $("live").dataset.state = key;
  $("live").textContent = {committed:"实时", preview:"暂存中", rollback:"已回退", past:"历史", error:pollError ? "正在重连" : "等待重载"}[key];
  $("live").title = live.notice || live.label;
  $("follow").disabled = !pinned;
}
function updateTimeline(s) {
  const i = s.history.findIndex(r => r.id === (s.revision || s.version));
  const max = s.history.length-1;
  slider.max = max; slider.value = i;
  slider.style.setProperty("--pct", (max ? 100*i/max : 0) + "%");
  slider.title = s.history[i]?.label || "";
  $("fraction").textContent = number(i+1)+" / "+number(max+1);
  $("prev").disabled = i <= 0; $("next").disabled = i >= max;
  $("play").disabled = !max; slider.disabled = !max;
}
function selectTab(name) {
  tabs = name;
  for (const key of ["layers","history"]) {
    $(key).hidden = name !== key;
    press($(key+"Tab"), name === key);
  }
  if (name === "history") $("history").querySelector(".current")?.scrollIntoView({block:"nearest"});
  else scheduleThumbs();
}
function updateInspector() {
  if (!scene) return;
  const current = scene.layers.find(n => n.id === focused);
  const hint = solo ? "仅此图层" : toggles.size ? "本地显示" : "只读";
  $("info").textContent = tabs === "history" ? "只读 · 近期 256 次修订及当前版本和父版"
    : hint + (current ? "  /  " + (labels[current.mode] || current.mode) + "  ·  " + Math.round(current.opacity*100) + "%" + (current.mask ? "  ·  蒙版" : "") : "");
  $("reset").disabled = !solo && !toggles.size;
}
function rows(s) {
  if (!s.layers.some(n => n.id === focused)) focused = s.active;
  const parents = new Map(), fragment = document.createDocumentFragment();
  s.layers.forEach((l, index) => {
    let on = l.visible !== toggles.has(l.id);
    const parent = parents.get(l.parent);
    const depth = parent ? parent.depth+1 : 0;
    parents.set(l.id,{depth,on:on && (parent?.on ?? true)});
    const row = element("div","row" + (l.id===focused ? " current" : "") + (parents.get(l.id).on ? "" : " off"));
    row.dataset.id = l.id;
    const button = element("button","eye");
    button.append(icon(on ? "eye" : "hidden"));
    button.title = (on ? "临时隐藏 " : "临时显示 ") + l.name;
    button.setAttribute("aria-label",button.title);
    press(button,on);
    button.onclick = event => {
      event.stopPropagation();
      if (solo) solo = "";
      if (toggles.has(l.id)) toggles.delete(l.id); else toggles.add(l.id);
      refresh();
    };
    button.ondblclick = e => e.stopPropagation();
    const mini = element("div","mini" + (l.group || l.adjustment ? " group" : ""));
    mini.style.marginLeft = Math.min(depth,3)*10 + "px";
    if (l.adjustment) mini.append(icon("adjust"));
    else if (l.group) mini.append(icon("group"));
    else if (index < 96) {
      const cell = element("div","cell");
      cell.style.backgroundPosition = "center -" + (index*33) + "px";
      mini.append(cell);
    }
    const details = element("div","details");
    const name = element("strong","",l.name);
    name.title = l.name;
    const summary = l.adjustment ? "调整层 · " + l.adjustment.join(" ") :
      l.group ? "图层组" : number(l.count)+" 个操作";
    details.append(name,element("small","",summary));
    row.append(button,mini,details);
    if (l.clip) row.append(icon("clip"));
    if (l.locked) row.append(icon("lock"));
    row.onclick = () => {
      focused = l.id;
      for (const other of $("layers").children) other.classList.toggle("current",other===row);
      updateInspector();
    };
    row.ondblclick = () => {
      if (l.adjustment) return toast("调整层作用于下方画面，点击眼睛对比效果");
      solo = solo === l.id ? "" : l.id;
      toast(solo ? "仅查看 " + l.name : "已恢复合成画面");
      refresh();
    };
    fragment.append(row);
  });
  $("layers").replaceChildren(fragment);
  historyRows(s);
  $("layersCount").textContent = s.layers.length;
  $("total").textContent = number(s.operations) + " 个操作";
  updateInspector();
}
function historyRows(s) {
  const list = document.createDocumentFragment();
  for (let n = s.history.length-1; n >= 0; n--) {
    const h = s.history[n];
    const selected = (s.revision || s.version) === h.id;
    const row = element("div","row" + (selected ? " current" : ""));
    const details = element("div","details");
    details.append(element("strong","",h.label),element("small","",new Date(h.time).toLocaleTimeString("zh-CN",{hour12:false}) + (h.id === s.version ? "  ·  当前版本" : "")));
    row.append(element("span","step",String(n+1).padStart(2,"0")),details);
    const pin = element("button","reference");
    pin.append(icon("split"));
    pin.title = against===h.id ? "取消指定左稿" : "将此稿放在左侧对比";
    pin.setAttribute("aria-label",pin.title+" · "+h.label);
    press(pin,against===h.id);
    pin.disabled = selected && h.id===s.version && against!==h.id && s.status!=="preview";
    pin.onclick = e => {
      e.stopPropagation();
      stop();
      against = against===h.id ? "" : h.id;
      if (against && against === (pinned || s.version)) pinned = "";
      comparing = !!against;
      if (comparing) solo="";
      if (innerWidth<=800 && !aside.hidden) $("side").click();
      refresh();
    };
    row.append(pin);
    row.onclick = () => seek(n);
    list.append(row);
  }
  $("history").replaceChildren(list);
  $("historyCount").textContent = s.history.length;
}
function applyThumbs() {
  if (!thumbs || !scene) return;
  $("layers").querySelectorAll(".cell").forEach(cell => {
    cell.style.backgroundImage = "url(" + thumbs + ")";
    cell.style.backgroundSize = "auto " + (Math.min(96,scene.layers.length)*33) + "px";
  });
}
let thumbTimer;
function scheduleThumbs() {
  clearTimeout(thumbTimer);
  if (!scene || aside.hidden || tabs !== "layers" || playing || scene.status==="preview") return;
  const s = scene;
  const key = String(query(s,s.revision,false));
  if (key === thumbKey) return applyThumbs();
  thumbTimer = setTimeout(async () => {
    try {
      const blob = await get("thumbs.png?"+key,true);
      if (scene !== s) return;
      if (thumbs) URL.revokeObjectURL(thumbs);
      thumbs = URL.createObjectURL(blob); thumbKey = key; applyThumbs();
    } catch { /* a newer frame may already have superseded these thumbnails */ }
  },200);
}

// A pinned revision keeps its pixels. Refresh the timeline and use a recent
// sequence number for inspection even if the last frame arrived during a seek.
function updatePinnedHistory() {
  if (!pinned || pinned !== scene?.revision || live.seq <= scene.seq) return false;
  const changedHead = scene.version !== live.version;
  const parent = previous(scene);
  scene.seq = live.seq;
  scene.version = live.version;
  scene.history = live.history;
  if (changedHead) { updateTimeline(scene); historyRows(scene); }
  return parent !== previous(scene);
}
async function poll() {
  while (true) {
    try {
      const next = await get("state?since=" + (live?.seq || 0));
      const changed = live?.seq !== next.seq;
      live = next;
      pollError = false;
      status();
      if (changed) {
        if (next.notice) toast(next.notice);
        if (pinned && !next.history.some(h => h.id === pinned)) pinned = "";
        if (!pinned || (!frameBusy && updatePinnedHistory())) await refresh();
      }
    } catch {
      pollError = true;
      status();
      if (!live) $("loading").textContent = "等候绘画进程…";
      await new Promise(r => setTimeout(r,1200));
    }
  }
}
async function refresh() {
  if (!live) return;
  turn++; requested = true;
  if (frameBusy) return;
  frameBusy = true;
  while (requested) {
    requested = false;
    const stamp = turn, next = live;
    try {
      const s = pinned ? await get("state?" + query(next,pinned,false)) : next;
      if (stamp !== turn) continue;
      const ids = new Set(s.layers.map(l => l.id));
      for (const id of toggles) if (!ids.has(id)) toggles.delete(id);
      if (!ids.has(solo)) solo = "";
      if (against && (!s.history.some(h=>h.id===against) ||
          (against===(s.revision||s.version) && (s.revision || s.status!=="preview")))) {
        against=""; comparing=false;
      }
      const prev = previous(s);
      if (!prev || solo) { comparing = false; against=""; }
      const currentSource = query(s,pinned);
      const priorSource = comparing ? query(s,prev,false) : null;
      // Changing the comparison reference should fetch only the unseen side.
      const same = picture && String(currentSource) === String(displayed);
      const samePrior = priorSource && olderPicture && String(priorSource) === String(displayedPrior);
      const [blob,priorBlob] = await Promise.all([
        same ? null : get("frame.png?" + currentSource,true),
        priorSource && !samePrior ? get("frame.png?" + priorSource,true) : null
      ]);
      if (stamp !== turn) continue;
      const src = blob ? URL.createObjectURL(blob) : picture;
      const old = priorBlob ? URL.createObjectURL(priorBlob) : (samePrior ? olderPicture : null);
      const decode = url => {const frame = new Image(); frame.src=url; return frame.decode();};
      let decoded = false;
      try {
        await Promise.all([blob ? decode(src) : null,priorBlob ? decode(old) : null]);
        decoded = true;
      } finally {
        if (!decoded || stamp !== turn) {
          if (blob) URL.revokeObjectURL(src);
          if (priorBlob) URL.revokeObjectURL(old);
        }
      }
      if (turn !== stamp) continue;
      const resized = !scene || scene.width !== s.width || scene.height !== s.height;
      scene = s;
      displayed = currentSource;
      displayedPrior = priorSource;
      if (resized) autoFit = true;
      if (picture !== src) {
        art.src = src; $("overview").src = src;
        if (picture) URL.revokeObjectURL(picture);
        picture = src;
      }
      if (olderPicture !== old) {
        if (olderPicture) URL.revokeObjectURL(olderPicture);
        olderPicture = old;
        if (old) prior.src = old;
        else prior.removeAttribute("src");
      }
      prior.hidden = $("divider").hidden = !old;
      if (!old) peeking = false;
      $("beforeLabel").textContent = against ? s.history.find(h=>h.id===prev).label : "上一版";
      $("afterLabel").textContent = pinned ? (s.history.find(h=>h.id===pinned)?.label || "所选稿") : "当前";
      paper.hidden = false;
      $("loading").hidden = true;
      $("title").textContent = s.title;
      document.title = s.title + " · Impasto";
      $("dims").textContent = s.width + " × " + s.height + " px";
      $("compare").disabled = !prev || !!solo;
      press($("compare"), !!old);
      $("readout").hidden = true;
      updateTimeline(s); rows(s); scheduleThumbs(); status(); layout();
      stage.dataset.frame = s.seq;
      stage.dataset.revision = s.revision || s.version;
      stage.dataset.status = s.status;
      if (updatePinnedHistory()) requested = true;
    } catch (error) {
      if (error.message === "409") {
        try {
          live = await get("state");
          if (!live.history.some(h => h.id === pinned)) pinned = "";
          requested = true;
        } catch {
          pollError = true;
          status();
        }
      } else {
        stop();
        toast("预览加载失败，等待下次更新");
      }
    }
  }
  frameBusy = false;
}
function stop() {
  clearTimeout(playTimer);
  playing = false; $("play").replaceChildren(icon("play"));
}
function seek(i, autoplay = false) {
  if (!live) return;
  const n = Math.max(0,Math.min(i,live.history.length-1));
  if (!autoplay) stop();
  pinned = live.history[n].id;
  if (pinned === live.version && !autoplay) pinned = "";
  return refresh();
}
function play() {
  if (playing) { stop(); scheduleThumbs(); return; }
  if (!scene || scene.history.length < 2) return;
  playing = true;
  $("play").replaceChildren(icon("pause"));
  let i = Number(slider.value);
  if (i >= scene.history.length-1) i = -1;
  async function tick() {
    if (!playing) return;
    if (frameBusy) { playTimer = setTimeout(tick,100); return; }
    i++;
    if (i >= live.history.length) { stop(); scheduleThumbs(); return; }
    await seek(i,true);
    if (!playing) return;
    if (i === live.history.length-1) {
      stop();
      if (pinned === live.version) pinned = "";
      status(); scheduleThumbs();
    } else playTimer = setTimeout(tick,550/speed);
  }
  tick();
}
function fit() { autoFit = true; layout(); }
function layout() {
  if (!scene) return;
  const w=stage.clientWidth,h=stage.clientHeight;
  if (autoFit) {
    const pad = w < 600 ? 28 : 72;
    scale = Math.max(.001,Math.min((w-pad)/scene.width,(h-pad)/scene.height));
    ox = (w-scene.width*scale)/2;
    oy = (h-scene.height*scale)/2;
  }
  const dw=scene.width*scale,dh=scene.height*scale;
  ox = Math.min(w-Math.min(32,dw/2),Math.max(-dw+Math.min(32,dw/2),ox));
  oy = Math.min(h-Math.min(32,dh/2),Math.max(-dh+Math.min(32,dh/2),oy));
  paper.style.width = dw+"px"; paper.style.height = dh+"px";
  paper.style.transform = "translate("+ox+"px,"+oy+"px)";
  $("zoom").textContent = Number((scale*100).toFixed(scale<.1 ? 1 : 0)) + "%";
  art.style.imageRendering = prior.style.imageRendering = scale > 4 ? "pixelated" : "auto";
  $("divider").style.left = divider*100+"%";
  const cut = peeking ? 0 : Math.max(0, Math.min(100, 100*(1-(w*divider-ox)/dw)));
  prior.style.clipPath = mirrored ? "inset(0 0 0 "+cut+"%)" : "inset(0 "+cut+"% 0 0)";
  $("divider").hidden = !displayedPrior || peeking;
  const map = $("map"), view = $("viewport");
  const ratio = Math.min(map.clientWidth/scene.width,map.clientHeight/scene.height);
  const x = (map.clientWidth-scene.width*ratio)/2, y=(map.clientHeight-scene.height*ratio)/2;
  const a = Math.max(0,-ox/scale), b = Math.max(0,-oy/scale);
  const r = Math.min(scene.width,(w-ox)/scale), d = Math.min(scene.height,(h-oy)/scale);
  view.hidden = autoFit || (!a && !b && r===scene.width && d===scene.height);
  Object.assign(view.style,{left:(x+a*ratio)+"px",top:(y+b*ratio)+"px",
    width:((r-a)*ratio)+"px",height:((d-b)*ratio)+"px"});
}
function zoom(z, x=stage.clientWidth/2, y=stage.clientHeight/2) {
  if (!scene) return;
  z = Math.min(64,Math.max(.002,z));
  ox = x-(x-ox)*z/scale; oy = y-(y-oy)*z/scale;
  scale = z; autoFit = false; layout();
}
function setTool(name) {
  stage.dataset.tool = tool = name;
  for (const b of document.querySelectorAll("button[data-tool]")) press(b,b.dataset.tool===name);
}
function local(e) {
  const rect = stage.getBoundingClientRect();
  return [e.clientX-rect.left,e.clientY-rect.top];
}
async function pick(x,y,left) {
  const target = scene;
  const q = new URLSearchParams(left ? displayedPrior : displayed);
  if (q.has("rev") && live.history.some(h => h.id === q.get("rev"))) {
    q.set("seq",live.seq);
  }
  q.set("x",x); q.set("y",y);
  try {
    const {rgba} = await get("sample?"+q);
    if (target !== scene) return;
    if (rgba[3] === 255) rgba.pop();
    lastColor = "#" + rgba.map(c => c.toString(16).padStart(2,"0")).join("").toUpperCase();
    $("readout").hidden = false; $("swatch").style.backgroundColor = lastColor;
    $("hex").textContent = lastColor;
    toast("("+x+", "+y+")   "+lastColor);
  } catch { toast("画面已更新，请重新取色"); }
}
function pointer(e) {
  const [x,y] = local(e);
  const px = Math.floor((x-ox)/scale), py = Math.floor((y-oy)/scale);
  if (!scene || px < 0 || py < 0 || px >= scene.width || py >= scene.height) return null;
  return [mirrored ? scene.width-1-px : px,py];
}
stage.onpointerdown = e => {
  if (!scene) return;
  const [x,y] = local(e);
  if (e.target.closest("#divider")) drag = {type:"split"};
  else if (tool === "zoom" && !e.button) { zoom(scale*(e.altKey ? .67 : 1.5),x,y); return; }
  else if (tool === "pick" && !e.button) {
    const p = pointer(e);
    if (p) pick(...p, !!displayedPrior && (peeking || x < divider * stage.clientWidth));
    return;
  } else drag = {type:"pan",x:x-ox,y:y-oy};
  stage.setPointerCapture(e.pointerId); stage.classList.add("drag");
};
stage.onpointermove = e => {
  if (!scene) return;
  const [x,y] = local(e);
  if (drag) {
    if (drag.type==="split") divider = Math.min(.97,Math.max(.03,x/stage.clientWidth));
    else { autoFit = false; ox=x-drag.x; oy=y-drag.y; }
    layout();
  }
  const p = pointer(e);
  $("position").textContent = p ? "X "+p[0]+"  Y "+p[1] : "—";
};
stage.onlostpointercapture = () => {drag=null; stage.classList.remove("drag");};
stage.onpointerleave = () => $("position").textContent = "—";
stage.addEventListener("wheel",e => {
  e.preventDefault(); zoom(scale*Math.exp(Math.max(-.6,Math.min(.6,-e.deltaY*.002))),...local(e));
},{passive:false});
stage.ondblclick = e => { if (tool === "pan" && !e.target.closest("#divider")) fit(); };
$("map").onclick = e => {
  if (!scene) return;
  const box = $("map").getBoundingClientRect();
  const ratio = Math.min(box.width/scene.width,box.height/scene.height);
  const x = (e.clientX-box.left-box.width/2)/ratio+scene.width/2;
  const y = (e.clientY-box.top-box.height/2)/ratio+scene.height/2;
  if (autoFit) scale = Math.max(1,scale*1.5);
  ox = stage.clientWidth/2-x*scale; oy=stage.clientHeight/2-y*scale;
  autoFit=false; layout();
};

for (const b of document.querySelectorAll("button[data-tool]")) b.onclick = () => setTool(b.dataset.tool);
$("fit").onclick = $("zoom").onclick = fit;
$("actual").onclick = () => zoom(1);
$("plus").onclick = () => zoom(scale*1.25);
$("minus").onclick = () => zoom(scale/1.25);
$("speed").onclick = () => {
  speed = speed === 4 ? .5 : speed*2;
  $("speed").textContent = speed+"×";
};
$("play").onclick = play;
$("prev").onclick = () => seek(+slider.value-1);
$("next").onclick = () => seek(+slider.value+1);
$("follow").onclick = () => {stop(); pinned=""; refresh();};
slider.oninput = () => seek(+slider.value);
$("compare").onclick = () => {comparing=!comparing; against=""; refresh();};
$("mirror").onclick = () => {
  mirrored = !mirrored;
  if (scene && !autoFit) ox = stage.clientWidth - ox - scene.width*scale;
  for (const el of [art,prior,$("overview")]) el.style.transform=mirrored?"scaleX(-1)":"";
  press($("mirror"),mirrored);
  layout();
};
$("tone").onclick = () => {
  tone = (tone+1)%3;
  for (const el of [art,prior,$("overview")]) el.style.filter=["","url(#grayView)","url(#valueView)"][tone];
  $("tone").dataset.level=tone;
  press($("tone"),tone!==0);
  toast(["原色","灰度","五档明暗"][tone]);
};
$("reset").onclick = () => {solo=""; toggles.clear(); refresh();};
$("checker").onclick = () => press($("checker"),!paper.classList.toggle("matte"));
$("layersTab").onclick = () => {selectTab("layers"); updateInspector();};
$("historyTab").onclick = () => {selectTab("history"); updateInspector();};
$("help").onclick = () => $("shortcuts").showModal();
const guideDialog = $("guideDialog"), guideText = $("guideText"), guideEnabled = $("guideEnabled");
const guideTopic = $("guideTopic"), guideName = $("guideName"), guideSlug = $("guideSlug");
const guideNotes = new Map(); // "" is the general guide, "+" is the pending custom note.
let guideBusy = false, guideLimit;
function rememberGuide(key, note) {
  guideNotes.set(key, {...note, slug:key, saved:note});
}
function guideChanged(note) {
  return !note.saved || ["text", "enabled", "title"].some(k => note[k] !== note.saved[k]);
}
function guideLabel(key, note) {
  const label = (note.title || "新建笔记") + (key ? " · " + note.slug : "");
  return (guideChanged(note) ? "* " : "") + label + (note.enabled ? "" : "（已关）");
}
function updateGuide(message) {
  const key = guideTopic.value, note = guideNotes.get(key);
  const busy = guideBusy || !note, count = Array.from(guideText.value).length;
  for (const field of [guideTopic, guideText, guideEnabled, guideName, guideSlug, $("guideDefault"), $("guideDelete")]) {
    field.disabled = busy;
  }
  $("guideClose").disabled = guideBusy;
  $("guideNew").disabled = busy || guideNotes.has("+");
  $("guideCount").textContent = note ? count + " / " + guideLimit : "";
  $("guideCopy").disabled = busy || !guideText.value.trim();
  let issue = "";
  if (note) {
    guideTopic.selectedOptions[0].textContent = guideLabel(key, note);
    if (!note.default && !note.title.trim()) issue = "请填写名称";
    else if (key === "+" && !/^[a-z][a-z0-9-]{0,31}$/.test(note.slug)) issue = "短名用小写字母开头，可含数字和连字符";
    else if (key === "+" && guideNotes.has(note.slug)) issue = "短名已被使用";
    else if (!note.text.trim()) issue = "请填写提示词";
    else if (count > guideLimit) issue = "字数超出上限";
    else if (note.text.includes("\0") || note.title.includes("\0")) issue = "含无效字符";
  }
  $("guideSave").disabled = busy || !!issue;
  $("guideMessage").textContent = message || issue || (note && guideChanged(note) ? "尚未保存" : "");
}
function showGuide(key, message) {
  const builtins = element("optgroup"), custom = element("optgroup");
  builtins.label = "风格与技法";
  custom.label = "自定义";
  guideTopic.replaceChildren();
  for (const [k, row] of guideNotes) {
    const group = !k ? guideTopic : row.default ? builtins : custom;
    group.append(new Option(guideLabel(k, row), k));
  }
  guideTopic.append(builtins);
  if (custom.childElementCount) guideTopic.append(custom);
  guideTopic.value = key;
  const note = guideNotes.get(key);
  guideText.value = note.text;
  guideEnabled.checked = note.enabled;
  guideName.value = note.title;
  guideSlug.value = note.slug;
  guideSlug.readOnly = key !== "+";
  $("guideDetails").hidden = $("guideDelete").hidden = !!note.default;
  $("guideDelete").textContent = key === "+" ? "放弃新建" : "删除";
  $("guideDefault").hidden = key === "+";
  $("guideDefault").textContent = note.default ? "恢复默认" : "还原已保存内容";
  $("guideSave").textContent = key ? "保存此条" : "保存设置";
  $("guideSharing").textContent = key ? "允许 Agent 按短名读取此条" : "随本机绘画参考提供给 Agent";
  $("guideHint").textContent = key ?
    "仅在指定短名时读取，不随通用提示词提供。关闭后仍可复制。带 * 的草稿只保留在本页。" :
    "开启后，本机所有工程的 CLI、MCP 和 Python 参考可读取此段。风格与技法可单独选择、复制或关闭。";
  updateGuide(message);
}
function editGuide() {
  const note = guideNotes.get(guideTopic.value);
  Object.assign(note, {text:guideText.value, enabled:guideEnabled.checked, title:guideName.value, slug:guideSlug.value});
  updateGuide();
}
guideText.oninput = guideEnabled.onchange = guideName.oninput = guideSlug.oninput = editGuide;
guideTopic.onchange = () => showGuide(guideTopic.value);
$("guideButton").onclick = async () => {
  guideDialog.showModal();
  if ([...guideNotes.values()].some(guideChanged)) return;
  const key = guideTopic.value;
  guideNotes.clear();
  guideTopic.replaceChildren();
  guideText.value = "";
  guideBusy = true;
  updateGuide("读取中…");
  try {
    const {limit, topics, ...general} = await get("guide");
    guideLimit = limit;
    rememberGuide("", {...general, title:"通用提示词"});
    for (const [slug, note] of Object.entries(topics)) rememberGuide(slug, note);
    guideBusy = false;
    showGuide(guideNotes.has(key) ? key : "");
  } catch {
    guideBusy = false;
    updateGuide("读取失败，请检查本机设置");
  }
};
guideDialog.oncancel = e => { if (guideBusy) e.preventDefault(); };
$("guideClose").onclick = () => guideDialog.close();
$("guideNew").onclick = () => {
  let i = 1;
  while (guideNotes.has("custom-" + i)) i++;
  guideNotes.set("+", {title:"", slug:"custom-" + i, text:"", enabled:false});
  showGuide("+");
  guideName.focus();
};
$("guideDefault").onclick = () => {
  const note = guideNotes.get(guideTopic.value);
  if (note.default) note.text = note.default;
  else Object.assign(note, note.saved);
  showGuide(guideTopic.value);
};
$("guideCopy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(guideText.value);
    $("guideMessage").textContent = "已复制";
  } catch {
    guideText.select();
    $("guideMessage").textContent = "已选中，请手动复制";
  }
};
async function saveGuide(remove = false) {
  const key = guideTopic.value, note = guideNotes.get(key);
  const value = {text:note.text, enabled:note.enabled};
  if (!note.default) value.title = note.title.trim();
  const data = key ? {topic:note.slug, note:remove ? null : value} : value;
  guideBusy = true;
  updateGuide("保存中…");
  try {
    const response = await fetch("guide", {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify(data)});
    if (!response.ok) throw Error();
    guideBusy = false;
    if (remove || key === "+") guideNotes.delete(key);
    if (!remove) rememberGuide(note.slug, {title:note.title, default:note.default, ...value});
    showGuide(remove ? "" : note.slug, remove ? "已删除" : "已保存到本机");
  } catch {
    guideBusy = false;
    updateGuide("保存失败，请重试");
  }
}
$("guideSave").onclick = () => saveGuide();
$("guideDelete").onclick = () => {
  const key = guideTopic.value;
  if (key === "+") {
    guideNotes.delete(key);
    showGuide("");
  } else if (confirm("从本机删除「" + guideNotes.get(key).saved.title + "」？")) saveGuide(true);
};
$("closeHelp").onclick = () => $("shortcuts").close();
$("side").onclick = () => {
  aside.hidden = !aside.hidden; $("side").setAttribute("aria-expanded",String(!aside.hidden));
  layout(); scheduleThumbs();
};
const compactUI = matchMedia("(max-width: 800px)");
function resizePanel() {
  if (aside.hidden !== compactUI.matches) $("side").click();
}
compactUI.addEventListener("change",resizePanel);
resizePanel();
$("fullscreen").onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch { toast("浏览器未允许全屏"); }
};
$("readout").onclick = async () => {
  try { await navigator.clipboard.writeText(lastColor); toast("已复制 "+lastColor); }
  catch { toast(lastColor); }
};
const shortcuts = {"0":"fit","1":"actual","+":"plus","=":"plus","-":"minus","f":"fullscreen",
  "c":"compare","g":"checker","l":"follow"," ":"play","arrowleft":"prev","arrowright":"next",
  "m":"mirror","v":"tone",
  "?":"help","tab":"side"};
document.addEventListener("keydown",e=>{
  if (e.ctrlKey || e.altKey || e.metaKey || $("shortcuts").open || guideDialog.open) return;
  const key=e.key.toLowerCase();
  if (key==="b" && displayedPrior && !peeking) {
    peeking=true; layout(); return;
  }
  if (key==="escape") {
    if (comparing) $("compare").click();
    else if (solo) $("reset").click();
    else if (innerWidth <= 800 && !aside.hidden) $("side").click();
    else setTool("pan");
    return;
  }
  if (key==="tab" && (e.shiftKey || document.activeElement !== document.body)) return;
  if (key==="h" || key==="i" || key==="z") setTool({h:"pan",i:"pick",z:"zoom"}[key]);
  else if (shortcuts[key]) { e.preventDefault(); $(shortcuts[key]).click(); }
});
function endPeek() {
  if (peeking) { peeking=false; layout(); }
}
window.addEventListener("blur",endPeek);
window.addEventListener("keyup", e=>{if(e.key.toLowerCase()==="b") endPeek();});
new ResizeObserver(layout).observe(stage);
poll();
