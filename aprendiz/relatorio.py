"""Página HTML de revisão: um cartão por vídeo, botões ok/erro e exportação das revisões.

Arquivo único, sem internet: abre com dois cliques no navegador.
"""
import json

ROTULOS = {
    "pergunta": "Pergunta", "afirmacao_polemica": "Afirmação polêmica", "promessa_resultado": "Promessa de resultado",
    "curiosidade_aberta": "Curiosidade aberta", "antes_e_depois": "Antes e depois", "erro_comum": "Erro comum",
    "lista_numerada": "Lista numerada", "historia_pessoal": "História pessoal", "demonstracao_visual": "Demonstração visual",
    "tendencia_ou_meme": "Tendência ou meme", "tutorial": "Tutorial", "lista": "Lista", "historia": "História",
    "opiniao": "Opinião", "reacao": "Reação", "antes_depois": "Antes e depois", "pov_esquete": "POV / esquete",
    "bastidores": "Bastidores", "review": "Review", "desafio_trend": "Desafio / trend", "outro": "Outro",
    "fala_direta": "Fala direta", "voz_off": "Voz em off", "musica": "Música", "som_em_alta": "Som em alta",
    "fala_e_musica": "Fala e música", "sem_audio": "Sem áudio",
}

MODELO = r"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>O aprendiz · Revisão das fichas</title>
<style>
:root{--bg:#f6f5f2;--card:#fff;--ink:#1d1d1b;--mute:#6b6a65;--line:#e4e2dc;--ok:#1f7a4d;--okbg:#e3f3ea;--err:#b3261e;--errbg:#fbe6e4;--acc:#3b4cca}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--card:#1e1e1c;--ink:#f1efe8;--mute:#a19f97;--line:#33322e;--okbg:#17321f;--errbg:#3a1a17;--acc:#8c9bff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
header{padding:28px 24px 8px;max-width:1200px;margin:auto}h1{margin:0;font-size:24px}header p{margin:4px 0 0;color:var(--mute)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;max-width:1200px;margin:16px auto;padding:0 24px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}.kpi b{display:block;font-size:24px;font-variant-numeric:tabular-nums}.kpi span{color:var(--mute);font-size:13px}
.resumo{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px;max-width:1200px;margin:0 auto 8px;padding:0 24px}
.box{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}.box h2{font-size:14px;margin:0 0 10px;color:var(--mute);font-weight:600}
.barra{display:grid;grid-template-columns:150px 1fr 70px;gap:8px;align-items:center;font-size:13px;margin:5px 0}.barra i{display:block;height:10px;border-radius:5px;background:var(--acc)}.barra em{font-style:normal;color:var(--mute);text-align:right;font-variant-numeric:tabular-nums}
.filtros{max-width:1200px;margin:12px auto;padding:0 24px;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.filtros button,.acoes button{border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:999px;padding:6px 14px;cursor:pointer;font:inherit;font-size:13px}
.filtros button.on{background:var(--ink);color:var(--bg)}.filtros .dir{margin-left:auto}
.grade{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:14px;max-width:1200px;margin:0 auto 40px;padding:0 24px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;display:flex;flex-direction:column;gap:10px}
.card.ok{border-color:var(--ok);box-shadow:inset 4px 0 0 var(--ok)}.card.erro{border-color:var(--err);box-shadow:inset 4px 0 0 var(--err)}
.topo{display:flex;justify-content:space-between;gap:8px;align-items:baseline}.topo a{color:var(--acc);font-weight:600;text-decoration:none;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.views{font-size:20px;font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}
.tags{display:flex;gap:6px;flex-wrap:wrap}.tag{font-size:12px;padding:2px 9px;border-radius:999px;background:var(--bg);border:1px solid var(--line)}
.gancho{background:var(--bg);border-radius:10px;padding:10px 12px;font-size:14px}.gancho small{display:block;color:var(--mute);font-size:12px;margin-bottom:2px}
.porque{margin:0;padding-left:18px;font-size:13.5px;color:var(--mute)}
.nums{display:flex;gap:14px;font-size:12.5px;color:var(--mute)}
.acoes{display:flex;gap:8px;align-items:center}.acoes .b-ok.on{background:var(--okbg);border-color:var(--ok);color:var(--ok)}.acoes .b-err.on{background:var(--errbg);border-color:var(--err);color:var(--err)}
textarea{width:100%;min-height:38px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink);font:inherit;font-size:13px;padding:6px 8px;resize:vertical}
.placar{font-weight:600}.meta{color:var(--mute);font-weight:400}
</style></head><body>
<header><h1>O aprendiz · Revisão das fichas</h1><p id="sub"></p></header>
<section class="kpis" id="kpis"></section>
<section class="resumo"><div class="box"><h2>Tipo de gancho · média de views</h2><div id="g-gancho"></div></div><div class="box"><h2>Formato · média de views</h2><div id="g-formato"></div></div></section>
<div class="filtros" id="filtros"><button data-f="todos" class="on">Todos</button><button data-f="pendente">Pendentes</button><button data-f="ok">✅ Certos</button><button data-f="erro">❌ Errados</button>
<span class="dir placar" id="placar"></span><button id="baixar">⬇ Baixar revisões</button></div>
<main class="grade" id="grade"></main>
<script id="dados" type="application/json">__DADOS__</script>
<script>
const D=JSON.parse(document.getElementById('dados').textContent), R=D.rotulos, V=D.videos, CH='aprendiz-revisao-'+D.chave;
const rev=JSON.parse(localStorage.getItem(CH)||'{}'); V.forEach(v=>{if(!rev[v.video_id]&&v.revisao)rev[v.video_id]={r:v.revisao,c:v.comentario||''}});
const fmt=n=>n==null?'—':n>=1e6?(n/1e6).toFixed(1).replace('.',',')+' mi':n>=1e3?Math.round(n/1e3)+' mil':String(n);
const rot=k=>R[k]||k, esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const conta=u=>{const m=/tiktok\.com\/(@[^/]+)/.exec(u||'');return m?m[1]:(u||'vídeo')};
function salvar(){localStorage.setItem(CH,JSON.stringify(rev));placar()}
function placar(){const vs=Object.values(rev).filter(x=>x.r);const ok=vs.filter(x=>x.r==='ok').length;const p=vs.length?Math.round(ok/vs.length*100):0;
document.getElementById('placar').innerHTML=`${vs.length}/${V.length} revisados · ${ok} certos (${p}%) <span class="meta">· meta 80%</span>`}
function kpis(){const views=V.map(v=>v.views||0),tot=views.reduce((a,b)=>a+b,0),custo=V.reduce((a,v)=>a+(+v.custo_usd||0),0);
const med=[...views].sort((a,b)=>a-b)[Math.floor(views.length/2)]||0,dur=V.reduce((a,v)=>a+(+v.duracao_s||0),0)/V.length;
const k=[[V.length,'vídeos analisados'],[fmt(tot),'views somadas'],[fmt(med),'mediana de views'],[Math.round(dur)+'s','duração média'],['US$ '+custo.toFixed(3).replace('.',','),'custo da análise']];
document.getElementById('kpis').innerHTML=k.map(([b,s])=>`<div class="kpi"><b>${b}</b><span>${s}</span></div>`).join('');
document.getElementById('sub').textContent=(D.nicho?D.nicho+' · ':'')+'gerado em '+D.gerado}
function barras(id,campo){const g={};V.forEach(v=>{const k=v[campo]||'outro';(g[k]=g[k]||[]).push(v.views||0)});
const l=Object.entries(g).map(([k,a])=>[k,a.reduce((x,y)=>x+y,0)/a.length,a.length]).sort((a,b)=>b[1]-a[1]);const mx=l[0]?l[0][1]:1;
document.getElementById(id).innerHTML=l.map(([k,m,n])=>`<div class="barra"><span>${esc(rot(k))} <span class="meta">(${n})</span></span><i style="width:${Math.max(4,m/mx*100)}%"></i><em>${fmt(Math.round(m))}</em></div>`).join('')}
let filtro='todos';
function cards(){const g=document.getElementById('grade');g.innerHTML='';
[...V].sort((a,b)=>(b.views||0)-(a.views||0)).forEach(v=>{const r=(rev[v.video_id]||{}).r||'';if(filtro==='pendente'&&r)return;if((filtro==='ok'||filtro==='erro')&&r!==filtro)return;
const pq=(v.por_que_funciona||'').split(' | ').filter(Boolean);const c=document.createElement('article');c.className='card '+r;
c.innerHTML=`<div class="topo"><a href="${esc(v.url)}" target="_blank" rel="noopener">${esc(conta(v.url))} ↗</a><span class="views">${fmt(v.views)}</span></div>
${v.tema?`<div>${esc(v.tema)}</div>`:''}
<div class="tags">${v.nichos?`<span class="tag">🏷 ${esc(v.nichos)}</span>`:''}<span class="tag">🎣 ${esc(rot(v.tipo_gancho))}</span><span class="tag">🎬 ${esc(rot(v.formato))}</span><span class="tag">🔊 ${esc(rot(v.audio))}</span><span class="tag">confiança ${esc(v.confianca)}</span></div>
<div class="gancho"><small>Gancho (3 primeiros segundos)</small>${esc(v.gancho_fala||v.gancho_texto||'(sem fala nem texto)')}${v.gancho_fala&&v.gancho_texto?`<br><small style="margin-top:4px">Texto na tela: ${esc(v.gancho_texto)}</small>`:''}</div>
${pq.length?`<ul class="porque">${pq.map(p=>`<li>${esc(p)}</li>`).join('')}</ul>`:''}
<div class="nums"><span>⏱ ${Math.round(v.duracao_s||0)}s</span><span>✂ ${v.cortes_por_min??'—'} cortes/min</span></div>
<div class="acoes"><button class="b-ok ${r==='ok'?'on':''}">✅ Certo</button><button class="b-err ${r==='erro'?'on':''}">❌ Errado</button></div>
<textarea placeholder="Comentário (o que o aprendiz errou?)">${esc((rev[v.video_id]||{}).c||'')}</textarea>`;
const marca=x=>{rev[v.video_id]={r:(rev[v.video_id]||{}).r===x?'':x,c:c.querySelector('textarea').value};salvar();cards()};
c.querySelector('.b-ok').onclick=()=>marca('ok');c.querySelector('.b-err').onclick=()=>marca('erro');
c.querySelector('textarea').onchange=e=>{rev[v.video_id]={r:(rev[v.video_id]||{}).r||'',c:e.target.value};salvar()};g.appendChild(c)})}
document.querySelectorAll('#filtros [data-f]').forEach(b=>b.onclick=()=>{filtro=b.dataset.f;document.querySelectorAll('#filtros [data-f]').forEach(x=>x.classList.toggle('on',x===b));cards()});
document.getElementById('baixar').onclick=()=>{const q=s=>'"'+String(s||'').replace(/"/g,'""')+'"';
const csv='video_id,revisao,comentario\n'+V.map(v=>{const x=rev[v.video_id]||{};return [v.video_id,x.r||'',q(x.c)].join(',')}).join('\n');
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['﻿'+csv],{type:'text/csv'}));a.download='revisoes.csv';a.click()};
kpis();barras('g-gancho','tipo_gancho');barras('g-formato','formato');cards();placar();
</script></body></html>"""


def gerar_html(linhas: list[dict], nicho: str | None, gerado: str, chave: str) -> str:
    dados = {"videos": linhas, "rotulos": ROTULOS, "nicho": nicho, "gerado": gerado, "chave": chave}
    js = json.dumps(dados, ensure_ascii=False).replace("</", "<\\/")
    return MODELO.replace("__DADOS__", js)
