// Search the bundled synthetic index without submitting queries to a server.
function retrieve(query, model, routed=true) {
  if (routed && new RegExp(model.admin,'i').test(query) && !new RegExp(model.issue,'i').test(query)) return [];
  const terms=(query.toLowerCase().match(/[a-z0-9]+/g)||[])
    .filter(t=>t.length>1 && !model.stop.includes(t))
    .map(t=>Object.hasOwn(model.alias,t)?model.alias[t]:t);
  const vocabulary=[...new Set(terms)].filter(t=>Object.hasOwn(model.idf,t));
  const evidence=vocabulary.filter(t=>!model.ignore.includes(t));
  const rows=model.docs.map((doc,i)=>{
    let bm=0,tf=0;
    for (const t of terms) {
      const f=Object.hasOwn(doc.tf,t)?doc.tf[t]:0;
      if(f) bm+=model.bm[t]*f*2.5/(f+1.5*(.25+.75*doc.len/model.average));
    }
    for (const t of vocabulary) {
      if(!Object.hasOwn(doc.tf,t)) continue;
      tf+=(1+Math.log(terms.filter(x=>x===t).length))*(1+Math.log(doc.tf[t]))*model.idf[t]**2/doc.norm;
    }
    const valid=evidence.some(t=>doc.topic.includes(t))||evidence.filter(t=>Object.hasOwn(doc.tf,t)).length>=2;
    return {i,bm,tf,valid,score:0};
  });
  for(const key of ['bm','tf']) {
    [...rows].sort((a,b)=>b[key]-a[key]).forEach((r,j)=>r.score+=1/(61+j));
  }
  return rows.filter(r=>r.valid).sort((a,b)=>b.score-a.score).slice(0,3).map(r=>model.docs[r.i].id);
}
if(typeof module!=='undefined') module.exports=retrieve;
