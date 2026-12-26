// Local-only interchange. Read literal values, never run workbook formulas or macros.
const SourceFiles=(()=>{
  const enc=new TextEncoder(),dec=new TextDecoder(),xml=s=>String(s).replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g,"")
    .replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
  const safe=s=>/^\s*[=+@-]/.test(s)?"'"+s:s;
  function csv(text){
    const rows=[];let row=[],field="",quoted=false;
    for(let i=0;i<text.length;i++){
      const c=text[i];
      if(c==='"'){
        if(quoted&&text[i+1]==='"'){field+='"';i++}else quoted=!quoted;
      }else if(!quoted&&c===","){row.push(field);field=""}
      else if(!quoted&&/[\r\n]/.test(c)){
        row.push(field);rows.push(row);row=[];field="";if(c==="\r"&&text[i+1]==="\n")i++;
      }else field+=c;
    }
    if(quoted)throw Error("Unclosed CSV field.");
    if(field||row.length)rows.push([...row,field]);
    return rows;
  }
  // Small, uncompressed OOXML archive. Exported strings are inline text cells.
  function zip(files){
    const parts=[],directory=[];
    const u16=n=>new Uint8Array([n,n>>>8]),u32=n=>new Uint8Array([n,n>>>8,n>>>16,n>>>24]);
    const crcTable=Array.from({length:256},(_,n)=>{for(let j=0;j<8;j++)n=(n>>>1)^((n&1)?0xedb88320:0);return n});
    let start=0,length=0;
    for(const [path,text] of Object.entries(files)){
      const data=enc.encode(text),name=enc.encode(path);
      let crc=-1;for(const v of data)crc=(crc>>>8)^crcTable[(crc^v)&255];
      const common=[u16(20),u16(0),u16(0),u16(0),u16(33),u32(~crc),u32(data.length),u32(data.length),u16(name.length),u16(0)];
      parts.push(u32(0x04034b50),...common,name,data);
      directory.push(u32(0x02014b50),u16(20),...common,u16(0),u16(0),u16(0),u32(0),u32(start),name);
      start+=30+name.length+data.length;length+=46+name.length
    }
    const n=Object.keys(files).length;
    return new Blob([...parts,...directory,u32(0x06054b50),u32(0),u16(n),u16(n),u32(length),u32(start),u16(0)],
      {type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"});
  }
  function xlsx(matrix){
    const ns="http://schemas.openxmlformats.org/",main=ns+"spreadsheetml/2006/main",rel=ns+"officeDocument/2006/relationships";
    const relation=(type,target)=>'<Relationships xmlns="'+ns+'package/2006/relationships"><Relationship Id="rId1" Type="'+rel+'/'+type+'" Target="'+target+'"/></Relationships>';
    const sheet=matrix.map((row,i)=>'<row r="'+(i+1)+'">'+row.map((v,j)=>{
      if(v==null||v==="")return "";
      let col="",k=j+1;while(k){k--;col=String.fromCharCode(65+k%26)+col;k=Math.floor(k/26)}
      const cell='<c r="'+col+(i+1)+'"';
      return typeof v==="number"?cell+'><v>'+v+'</v></c>':cell+' t="inlineStr"><is><t xml:space="preserve">'+xml(v)+'</t></is></c>';
    }).join("")+"</row>").join("");
    return zip({
      "[Content_Types].xml":'<Types xmlns="'+ns+'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
      "_rels/.rels":relation("officeDocument","xl/workbook.xml"),
      "xl/workbook.xml":'<workbook xmlns="'+main+'" xmlns:r="'+rel+'"><sheets><sheet name="Sources" sheetId="1" r:id="rId1"/></sheets></workbook>',
      "xl/_rels/workbook.xml.rels":relation("worksheet","worksheets/sheet1.xml"),
      "xl/worksheets/sheet1.xml":'<worksheet xmlns="'+main+'"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="'+matrix[0].length+'" width="26" customWidth="1"/></cols><sheetData>'+sheet+'</sheetData></worksheet>'
    });
  }
  function download(rows,labels,excel){
    const matrix=[Object.values(labels),...rows.map(r=>Object.keys(labels).map(k=>r[k]??""))];
    const file=excel?xlsx(matrix):new Blob(["\ufeff",matrix.map(row=>row.map(v=>'"'+safe(String(v)).replace(/"/g,'""')+'"').join(",")).join("\r\n")],{type:"text/csv"});
    const a=document.createElement("a");a.href=URL.createObjectURL(file);a.download="Job sources."+(excel?"xlsx":"csv");a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)
  }
  async function excelRows(file){
    const data=new Uint8Array(await file.arrayBuffer()),view=new DataView(data.buffer),u16=p=>view.getUint16(p,true),u32=p=>view.getUint32(p,true);
    let end=data.length-22;while(end>=0&&u32(end)!==0x06054b50)end--;
    if(end<0)throw Error("Invalid XLSX archive.");
    let pos=u32(end+16),budget=40000000;
    const files=new Map();
    for(let n=0;n<u16(end+10);n++){
      if(u32(pos)!==0x02014b50)throw Error("Invalid workbook directory.");
      const len=u16(pos+28),name=dec.decode(data.slice(pos+46,pos+46+len));
      files.set(name,pos);pos+=46+len+u16(pos+30)+u16(pos+32);
    }
    async function parse(name){
      const p=files.get(name);if(p==null)return null;
      const start=u32(p+42),offset=start+30+u16(start+26)+u16(start+28);
      let stream=new Blob([data.slice(offset,offset+u32(p+20))]).stream();
      if(u16(p+10)===8)stream=stream.pipeThrough(new DecompressionStream("deflate-raw"));
      const chunks=[];
      for await(const part of stream){budget-=part.length;if(budget<0)throw Error("Import a smaller workbook.");chunks.push(part)}
      const text=await new Blob(chunks).text();if(/<!DOCTYPE/i.test(text))throw Error("Unsupported XML.");
      const doc=new DOMParser().parseFromString(text,"application/xml");
      if(doc.querySelector("parsererror"))throw Error("Invalid spreadsheet XML.");return doc
    }
    const shared=await parse("xl/sharedStrings.xml"),strings=Array.from(shared?.querySelectorAll("si")||[],s=>s.textContent);
    const sheet=await parse("xl/worksheets/sheet1.xml");
    if(!sheet)throw Error("Use a workbook exported from this page.");
    return Array.from(sheet.querySelectorAll("row"),row=>{
      const cells=[];
      for(const c of row.querySelectorAll("c")){
        if(c.querySelector("f"))continue;
        const ref=(c.getAttribute("r")||"").match(/^[A-Z]{1,3}/)?.[0];if(!ref)continue;
        const i=Array.from(ref).reduce((n,x)=>n*26+x.charCodeAt(0)-64,0)-1;
        if(i>=100)continue;
        const raw=c.querySelector("v")?.textContent||"",type=c.getAttribute("t");
        cells[i]=type==="s"?strings[Number(raw)]:type==="inlineStr"?c.querySelector("is")?.textContent:raw;
      }
      return cells
    })
  }
  async function read(file,labels){
    if(file.size>25000000)throw Error("Import a file under 25 MB.");
    const [header,...data]=/\.xlsx$/i.test(file.name)?await excelRows(file):csv((await file.text()).replace(/^\ufeff/,""));
    const key=new Map(Object.entries(labels).map(([k,v])=>[v,k]));
    if(!header?.includes(labels.name))throw Error("Use the headers in a portal export, with employer names on the first sheet.");
    return data.filter(r=>r.some(Boolean)).map(row=>{
      const obj={};header.forEach((h,i)=>{if(key.has(h))obj[key.get(h)]=(row[i]||"").trim()});return obj
    })
  }
  return {read,download};
})();
