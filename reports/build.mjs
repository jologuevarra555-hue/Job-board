// Generate two standalone Code.gs files outside tracked source.
import {readFileSync,writeFileSync,mkdirSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {gzipSync} from "node:zlib";
import {candidates} from "./candidates.mjs";
const read = name => readFileSync(new URL(name,import.meta.url),"utf8");
export function bundles(sheet, email, inventory = {}) {
  if (!/^[a-zA-Z0-9_-]{20,120}$/.test(sheet) || !/^[^@\s]+@[^@\s]+$/.test(email))
    throw Error("Provide the spreadsheet ID and owner email.");
  const common = "const SHEET_ID = "+JSON.stringify(sheet)+";\n";
  const configs = JSON.parse(read("../sources.json")).sources;
  const leads = inventory.leads || candidates(fileURLToPath(new URL("../discover",import.meta.url)),configs);
  const seed = gzipSync(JSON.stringify({...inventory,leads})).toString("base64");
  const html = read("public/index.html")
    .replace('<link rel="stylesheet" href="/sources.css">',()=>"<style>"+read("public/sources.css")+"</style>")
    .replace('<script src="/sources.js"></script>',()=>"<script>"+read("public/exchange.js")+"\n"+read("public/sources.js")+"</script>")
    .replace('<link rel="stylesheet" href="/inbox.css">',()=>"<style>"+read("public/inbox.css")+"</style>")
    .replace('<script src="/inbox.js"></script>',()=>"<script>"+read("public/inbox.js")+"</script>");
  return {
    intake:common+read("../ui/reasons.js").replace("export const","const")+"\n"+read("intake.gs"),
    owner:common+"const OWNER = "+JSON.stringify(email.toLowerCase())+";\nconst INBOX = "+
      JSON.stringify(html)+";\n"+read("owner.gs")+"\n"+read("sources.gs")+"\nconst SOURCE_SEED = "+JSON.stringify(seed)+";\n"
  };
}
if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const inventory = process.env.SOURCE_INVENTORY ? JSON.parse(readFileSync(process.env.SOURCE_INVENTORY,"utf8")) : {};
  const files = bundles(process.env.REPORT_SHEET || "",process.env.REPORT_OWNER || "",inventory);
  for (const [name,code] of Object.entries(files)) {
    const dir = new URL("../local/google/"+name+"/",import.meta.url);
    mkdirSync(dir,{recursive:true});
    writeFileSync(new URL("Code.gs",dir),code);
    writeFileSync(new URL("appsscript.json",dir),JSON.stringify({
      timeZone:"America/Edmonton",runtimeVersion:"V8",
      webapp:{access:name==="owner"?"MYSELF":"ANYONE_ANONYMOUS",executeAs:"USER_DEPLOYING"}
    },null,2));
  }
}
