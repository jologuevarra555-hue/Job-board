import fs from 'node:fs';
import {createHash} from 'node:crypto';
const plain=s=>s.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/[^a-z0-9]/g,'');
const domain=s=>(s||'').toLowerCase().replace(/^www\./,'');
export function candidates(root,configured){
  const names=new Set(configured.map(s=>plain(s.company)));
  const domains=new Set(configured.map(s=>domain(s.official_domain)).filter(Boolean));
  const rows=[];
  for(const file of fs.readdirSync(root).filter(f=>/^(candidates|names).*\.json$/.test(f)).sort()){
    const data=JSON.parse(fs.readFileSync(root+'/'+file,'utf8'));
    for(const entry of data.candidates){
      const name=entry.name.trim(),key=plain(name),d=domain(entry.domain);
      if(!key||names.has(key)||d&&domains.has(d))continue;
      names.add(key);
      if(d)domains.add(d);
      const url=(entry.start||[]).find(s=>/^https:\/\//i.test(s)&&/career|job|emploi|recrut|opportunit|join-us|work-with|carriere/i.test(s))||'';
      const id='lead-'+createHash('sha256').update(key).digest('hex').slice(0,20);
      rows.push({id,name,domain:d,website:d?'https://'+d+'/':'',url,location:[entry.city,entry.province].filter(Boolean).join(', '),type:entry.kind,origin:file});
    }
  }
  return rows;
}
