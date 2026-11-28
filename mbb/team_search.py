"""Reusable team search and comparison highlights for scorecard charts."""
from html import escape


def controls(team,team_id,kind='shooting'):
    efficiency=kind=='efficiency'
    chart='#efficiency-context' if efficiency else '#shooting-distribution'
    source='#scatter-all' if efficiency else '#shooting-cohort-national'
    hint=("Selections carry across All games, Wins, and Losses. Teams with no usable games in a view are omitted."
          if efficiency else "Selected teams remain visible in the Conference view.")
    return f'''<div id="{kind}-team-picker" class="chart-team-picker" data-target-id="{team_id}" data-kind="{kind}" data-chart="{chart}" data-source="{source}">
<div class="shooting-search-box"><label for="{kind}-team-search">Highlight teams alongside {escape(team)}</label>
<input id="{kind}-team-search" data-team-search type="search" autocomplete="off" placeholder="Search team names" aria-controls="{kind}-team-results" aria-expanded="false" aria-describedby="{kind}-team-hint">
<div id="{kind}-team-results" class="chart-team-results" role="group" aria-label="Matching teams" hidden></div></div>
<p class="muted" id="{kind}-team-hint">Added teams stay in sync across both charts. {escape(team)} stays highlighted in red. {hint}</p>
<div id="{kind}-team-selected" class="chart-team-selected" aria-label="Highlighted teams"><span class="shooting-team-chip"><i style="background:#b71936"></i>{escape(team)}</span></div>
<button id="{kind}-team-clear" class="chart-team-clear" type="button" hidden>Clear added teams</button>
<p id="{kind}-team-status" class="muted" role="status" aria-live="polite"></p></div>'''


def styles():
    return '''<style>
.chart-team-picker{margin:18px 0}
.shooting-search-box{position:relative;max-width:520px}
.shooting-search-box label{display:block;font-weight:650;margin-bottom:6px}
[data-team-search]{width:100%}
.chart-team-results{position:absolute;top:100%;left:0;right:0;z-index:25;max-height:300px;overflow-y:auto;background:white;border:1px solid #b9c2cd;border-radius:6px;box-shadow:0 5px 18px #17253622}
.chart-team-results button{display:block;width:100%;text-align:left;font:inherit;padding:9px 12px;border:0;background:white;color:#1d2937;cursor:pointer}
.chart-team-results button:hover,.chart-team-results button:focus{background:#eaf2fb;outline:2px solid #376caa;outline-offset:-2px}
.chart-team-results small{display:block}
.chart-team-results p{margin:10px 12px}
.chart-team-selected{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}
.shooting-team-chip{display:inline-flex;align-items:center;gap:7px;padding:5px 10px;background:#f3f5f7;border:1px solid #d4dce5;border-radius:18px;font-size:13px}
.shooting-team-chip i{width:10px;height:10px;border-radius:50%;flex-shrink:0}
.shooting-team-chip button{font:inherit;border:0;background:none;color:#334155;cursor:pointer;padding:0 3px;font-size:18px;line-height:1}
.chart-team-clear{font:inherit;color:#b71936;background:white;border:1px solid #d4dce5;border-radius:5px;padding:5px 10px;cursor:pointer}
.shooting-comparison-label,[data-reference-label]{font-weight:700;paint-order:stroke;stroke:white;stroke-width:3px;stroke-linejoin:round;pointer-events:none}
</style>'''


def script():
    return r'''<script>
(()=>{
 const pickers=Array.from(document.querySelectorAll('.chart-team-picker'));
 const palette=['#1565ad','#008078','#7849a1','#c26016','#a93773','#426d21'];
 const selected=new Map(),views=[];let nextColor=0;
 const normalize=value=>value.normalize('NFKD').replace(/[̀-ͯ]/g,'').toLowerCase().replace(/[^a-z0-9]/g,'');
 // Search the union so a team can be added from either chart's controls.
 const available=new Map();
 pickers.forEach(picker=>document.querySelectorAll(picker.dataset.source+' circle[data-team-id]').forEach(node=>{
  const id=node.dataset.teamId,existing=available.get(id);
  const search=normalize(node.dataset.searchNames+' '+id);
  available.set(id,{id,name:node.dataset.teamName,conference:node.dataset.conference,
   search:existing?existing.search+' '+search:search});
 }));
 const allTeams=Array.from(available.values()).sort((a,b)=>a.name.localeCompare(b.name));
 function refresh(message){views.forEach(view=>view(message))}
 pickers.forEach(picker=>{
 const chart=document.querySelector(picker.dataset.chart),kind=picker.dataset.kind;
 const target=picker.dataset.targetId,input=picker.querySelector('[data-team-search]');
 const results=picker.querySelector('.chart-team-results'),chips=picker.querySelector('.chart-team-selected');
 const clear=picker.querySelector('.chart-team-clear'),status=picker.querySelector('[role=status]');
 const teams=allTeams.filter(team=>team.id!==target);
 function closeResults(){results.hidden=true;input.setAttribute('aria-expanded','false')}
 function renderResults(){
  results.replaceChildren();const query=normalize(input.value);
  if(!query){closeResults();return}
  const matches=teams.filter(team=>!selected.has(team.id)&&team.search.includes(query)).slice(0,10);
  if(!matches.length){const p=document.createElement('p');p.textContent='No additional matching teams with chart data.';results.append(p)}
  matches.forEach(team=>{
   const button=document.createElement('button');button.type='button';button.dataset.teamId=team.id;
   const name=document.createElement('strong');name.textContent=team.name;
   const conference=document.createElement('small');conference.textContent=team.conference;
   button.append(name,conference);button.addEventListener('click',()=>add(team));
   button.addEventListener('keydown',event=>{
    const buttons=Array.from(results.querySelectorAll('button')),index=buttons.indexOf(button);
    if(event.key==='ArrowDown'){event.preventDefault();buttons[(index+1)%buttons.length].focus()}
    if(event.key==='ArrowUp'){event.preventDefault();if(index===0)input.focus();else buttons[index-1].focus()}
    if(event.key==='Escape'){event.preventDefault();input.focus();closeResults()}
   });results.append(button);
  });
  results.hidden=false;input.setAttribute('aria-expanded','true');
 }
 function updateCharts(){
  chart.querySelectorAll('svg').forEach(svg=>{
   svg.querySelectorAll('.shooting-comparison-label').forEach(label=>label.remove());
   const circles=Array.from(svg.querySelectorAll('circle[data-team-id]'));
   circles.forEach(node=>{
    const chosen=selected.get(node.dataset.teamId),reference=node.dataset.teamId===target;
    node.style.display=node.dataset.baseVisible!=='false'||chosen?'':'none';
    node.setAttribute('fill',chosen?chosen.color:node.dataset.baseFill);
    node.setAttribute('r',chosen?Math.max(6,Number(node.dataset.baseRadius)):node.dataset.baseRadius);
    node.setAttribute('opacity',chosen||reference?'1':(selected.size?'.25':node.dataset.baseOpacity));
    node.setAttribute('tabindex',chosen||reference?'0':'-1');
    node.dataset.highlighted=chosen?'true':'false';
    if(chosen){node.setAttribute('stroke',chosen.color);node.setAttribute('stroke-width','2')}
    else{node.removeAttribute('stroke');node.removeAttribute('stroke-width')}
   });
   // Reserve the reference label and keep added labels from covering it.
   const occupied=[];
   function labelBox(x,y,width,anchor){return {x:x-(anchor==='end'?width:0),y:y-12,width,height:16}}
   const referenceLabel=svg.querySelector('[data-reference-label]');
   if(referenceLabel)occupied.push(labelBox(Number(referenceLabel.getAttribute('x')),Number(referenceLabel.getAttribute('y')),referenceLabel.textContent.length*7.2+6,referenceLabel.getAttribute('text-anchor')));
   selected.forEach(team=>{
    const node=circles.find(n=>n.dataset.teamId===team.id);if(!node)return;
    svg.append(node);
    const label=document.createElementNS('http://www.w3.org/2000/svg','text');
    const x=Number(node.getAttribute('cx')),y=Number(node.getAttribute('cy')),width=team.name.length*7.2+6;
    const candidates=[];
    [-10,20,-28,38,-46,56].forEach(dy=>{
     (x>720?['end','start']:['start','end']).forEach(anchor=>{
      const lx=anchor==='end'?Math.max(75+width,x-10):Math.min(840-width,x+10);
      const ly=Math.max(18,Math.min(svg.viewBox.baseVal.height-55,y+dy));
      candidates.push({x:lx,y:ly,anchor,box:labelBox(lx,ly,width,anchor)});
     });
    });
    const place=candidates.find(c=>!occupied.some(b=>c.box.x<b.x+b.width+4&&c.box.x+c.box.width+4>b.x&&c.box.y<b.y+b.height+4&&c.box.y+c.box.height+4>b.y))||candidates[0];
    occupied.push(place.box);
    label.setAttribute('x',place.x);label.setAttribute('y',place.y);
    label.setAttribute('text-anchor',place.anchor);label.setAttribute('fill',team.color);
    label.setAttribute('class','shooting-comparison-label');label.dataset.labelTeamId=team.id;
    label.textContent=team.name;svg.append(label);
   });
   const reference=circles.find(node=>node.dataset.teamId===target);if(reference)svg.append(reference);
   const panel=svg.closest('[data-shooting-panel]');
   if(!panel)return;
   const count=circles.filter(node=>node.style.display!=='none').length;
   const extra=circles.filter(node=>node.dataset.baseVisible==='false'&&selected.has(node.dataset.teamId)).length;
   panel.querySelector('[data-shooting-count]').textContent=count+' teams plotted · '+(panel.dataset.view==='national'?'All eligible teams':'Conference'+(extra?' + '+extra+' selected comparison'+(extra===1?'':'s'):''));
  });
 }
 function updateStatus(message=''){
  const panel=chart.querySelector('.scatter-panel:not([hidden])')||chart.querySelector('#shooting-cohort-national');
  const absent=panel?Array.from(selected.values()).filter(team=>!panel.querySelector('circle[data-team-id="'+team.id+'"]')):[];
  status.textContent=message||selected.size+' comparison team'+(selected.size===1?'':'s')+' selected.';
  if(absent.length)status.textContent+=' Not plotted in this view ('+(kind==='shooting'?'no shooting data':'no usable games')+'): '+absent.map(team=>team.name).join(', ')+'.';
 }
 function renderSelection(){
  chips.querySelectorAll('[data-selected-team]').forEach(chip=>chip.remove());
  selected.forEach(team=>{
   const chip=document.createElement('span');chip.className='shooting-team-chip';chip.dataset.selectedTeam=team.id;
   const dot=document.createElement('i');dot.style.background=team.color;
   const name=document.createElement('span');name.textContent=team.name;
   const remove=document.createElement('button');remove.type='button';remove.textContent='×';remove.setAttribute('aria-label','Remove '+team.name);
   remove.addEventListener('click',()=>{selected.delete(team.id);refresh(team.name+' removed.');input.focus()});
   chip.append(dot,name,remove);chips.append(chip);
  });
  clear.hidden=!selected.size;
 }
 function add(team){
  if(selected.has(team.id))return;
  selected.set(team.id,{...team,color:palette[nextColor++%palette.length]});
  input.value='';closeResults();
  refresh(team.name+' highlighted. '+selected.size+' comparison team'+(selected.size===1?'':'s')+' selected.');
  input.focus();
 }
 input.addEventListener('input',renderResults);
 input.addEventListener('focus',()=>{if(input.value)renderResults()});
 input.addEventListener('keydown',event=>{
  if(event.key==='Escape'){closeResults();return}
  const first=results.querySelector('button');
  if(!results.hidden&&first&&event.key==='ArrowDown'){event.preventDefault();first.focus()}
  if(!results.hidden&&first&&event.key==='Enter'){event.preventDefault();first.click()}
 });
 views.push(message=>{renderSelection();updateCharts();updateStatus(message);if(!results.hidden)renderResults()});
 clear.addEventListener('click',()=>{selected.clear();nextColor=0;input.value='';closeResults();refresh('Added teams cleared. The reference team remains highlighted.');input.focus()});
 chart.querySelectorAll('.chart-toggles button').forEach(button=>button.addEventListener('click',()=>updateStatus()));
 document.addEventListener('click',event=>{if(!picker.querySelector('.shooting-search-box').contains(event.target))closeResults()});
 });
})();
</script>'''
