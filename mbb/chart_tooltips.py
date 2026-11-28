"""Visible SVG chart details for browsers that omit native SVG title popups."""


def render():
    return '''<style>
.chart-tooltip{position:fixed;z-index:1000;max-width:min(350px,calc(100vw - 16px));padding:12px 15px;border:1px solid #425369;border-radius:7px;background:#172536;color:white;box-shadow:0 5px 18px #17253633;font:13px/1.5 system-ui,-apple-system,sans-serif;pointer-events:none;overflow-wrap:anywhere}
.chart-tooltip strong{display:block;color:white;font-size:14px;margin-bottom:3px}
svg [data-chart-tip]{cursor:help}
svg [data-chart-tip]:focus-visible{outline:none;stroke:#172536;stroke-width:2}
</style>
<div id="chart-tooltip" class="chart-tooltip" role="tooltip" hidden></div>
<script>
(()=>{
 const tip=document.getElementById('chart-tooltip');
 let active=null,pinned=false;
 function detach(){
  if(!active)return;
  const ids=(active.getAttribute('aria-describedby')||'').split(/\\s+/).filter(id=>id&&id!==tip.id);
  if(ids.length)active.setAttribute('aria-describedby',ids.join(' '));
  else active.removeAttribute('aria-describedby');
 }
 function hide(){detach();active=null;pinned=false;tip.hidden=true;tip.replaceChildren();}
 function position(node,event){
  const rect=node.getBoundingClientRect();
  const px=event&&Number.isFinite(event.clientX)?event.clientX:rect.left+rect.width/2;
  const py=event&&Number.isFinite(event.clientY)?event.clientY:rect.top+rect.height/2;
  const box=tip.getBoundingClientRect();
  let left=px+14,top=py+14;
  if(left+box.width>window.innerWidth-8)left=px-box.width-14;
  if(top+box.height>window.innerHeight-8)top=py-box.height-14;
  tip.style.left=Math.max(8,Math.min(left,window.innerWidth-box.width-8))+'px';
  tip.style.top=Math.max(8,Math.min(top,window.innerHeight-box.height-8))+'px';
 }
 function show(node,event,pin=false){
  if(pinned&&!pin)return;
  detach();active=node;pinned=pin;tip.replaceChildren();
  const label=node.getAttribute('data-chart-tip');
  const separator=label.indexOf(': ');
  const heading=document.createElement('strong');
  heading.textContent=separator<0?label:label.slice(0,separator);
  tip.append(heading);
  if(separator>=0)label.slice(separator+2).split(/;\\s*/).forEach(text=>{
   const line=document.createElement('div');line.textContent=text;tip.append(line);
  });
  const ids=new Set((node.getAttribute('aria-describedby')||'').split(/\\s+/).filter(Boolean));
  ids.add(tip.id);node.setAttribute('aria-describedby',Array.from(ids).join(' '));
  tip.hidden=false;position(node,event);
 }
 function followScroll(){
  if(!active)return;
  const box=active.getBoundingClientRect();
  const plot=active.closest('.shooting-plot,.scroll');
  const bounds=plot?plot.getBoundingClientRect():{left:0,top:0,right:innerWidth,bottom:innerHeight};
  if(!box.width||!box.height||box.right<Math.max(0,bounds.left)||box.left>Math.min(innerWidth,bounds.right)||box.bottom<Math.max(0,bounds.top)||box.top>Math.min(innerHeight,bounds.bottom))hide();
  else position(active);
 }
 document.querySelectorAll('svg circle,svg rect,svg path,svg line').forEach(node=>{
  const title=Array.from(node.children).find(child=>child.tagName.toLowerCase()==='title');
  if(!title||!title.textContent.trim())return;
  const label=title.textContent.trim();
  node.setAttribute('data-chart-tip',label);
  if(!node.hasAttribute('aria-label'))node.setAttribute('aria-label',label);
  if(!node.hasAttribute('tabindex'))node.setAttribute('tabindex','-1');
  // Use the visible popup instead of a delayed, browser-dependent native title.
  title.remove();
  node.addEventListener('pointerenter',event=>{if(event.pointerType!=='touch')show(node,event)});
  node.addEventListener('pointermove',event=>{if(active===node&&!pinned)position(node,event)});
  node.addEventListener('pointerleave',()=>{if(active===node&&!pinned&&document.activeElement!==node)hide()});
  node.addEventListener('focus',()=>show(node));
  node.addEventListener('blur',()=>{if(active===node&&!pinned)hide()});
  node.addEventListener('click',event=>{
   if(active===node&&pinned)hide();else show(node,event,true);
  });
 });
 document.addEventListener('click',event=>{if(!event.target.closest('svg [data-chart-tip]'))hide()});
 document.addEventListener('keydown',event=>{if(event.key==='Escape')hide()});
 document.addEventListener('scroll',followScroll,true);
 window.addEventListener('resize',hide);
})();
</script>'''
