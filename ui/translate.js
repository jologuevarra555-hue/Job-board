// French job postings in English, on the visitor's own device. board.js starts this web worker when someone presses
// "Translate to English". The translator (translate.txt says where it comes from) is downloaded once, about 28 MB, and
// kept in the browser; the posting itself is never sent anywhere.
//   in:  {id, title, employment, department, text}       a newer posting takes over from an unfinished one
//   out: {id, got, first}                                how much of the translator has arrived, 0 to 1; first: not kept yet
//        {id, part, title, employment, department, text} so far: French where not translated yet; finished at part 1
//        {id, error}                                     "download" (no connection) or "browser" (cannot run it)
"use strict";

const FILES = {      // name: [bytes to download, SHA-256 of the file inside]
  engine: [1822309, "95a2b58dd6773bf1b3f345d71f9149928b9f75f4ec9c9064c0b3e42c298671b2"],
  model: [23175075, "15f997bc0d13808b0b0fbd0786e684a3c8a52adcd8071844b76123fdacbf2b90"],
  words: [2649934, "87c6752ea908f5f0347c10ac0cf7d80d9c2f4f20c81c90168f3e8230b56d4440"],
  vocab: [409706, "783abf3abe075afdf8d85d233994bef2c3a064e935ab1bed946820aff6ac002a"],
};
const TOTAL = Object.values(FILES).reduce((sum, [size]) => sum + size, 0);
const SHELF = "jf-translate-" + FILES.model[1].slice(0, 8);
let latest = null, translator = null;

// --- getting the translator ---------------------------------------------------------------------------------------
let got = 0;
async function file(name) {
  const [, sum] = FILES[name], url = "translate-" + name + ".gz?v=" + sum.slice(0, 12);
  const shelf = await self.caches?.open(SHELF).catch(() => null);
  const kept = await shelf?.match(url);
  const pieces = [];
  try {
    const reply = kept || await fetch(url, {cache: "no-store"});
    if (!reply.ok) throw new Error(reply.status);
    for (const reader = reply.body.getReader();;) {
      const {done, value} = await reader.read();
      if (done) break;
      pieces.push(value);
      got += value.length;
      postMessage({id: latest, got: Math.min(got / TOTAL, 1), first: !kept});
    }
  } catch (e) {
    throw new Error("download");
  }
  const blob = new Blob(pieces), start = new Uint8Array(await blob.slice(0, 2).arrayBuffer());
  const packed = start[0] === 0x1f && start[1] === 0x8b;        // some servers unpack .gz files on the way
  const data = await new Response(packed ? blob.stream().pipeThrough(new DecompressionStream("gzip")) : blob).arrayBuffer();
  const seen = [...new Uint8Array(await crypto.subtle.digest("SHA-256", data))].map(b => b.toString(16).padStart(2, "0")).join("");
  if (seen !== sum) { await shelf?.delete(url); throw new Error("download"); }
  if (!kept) await shelf?.put(url, new Response(blob)).catch(() => { /* no room: downloaded again next time */ });
  return data;
}

// The engine is built with its matrix routines left open; these are its own portable ones.
const ROUTINES = {
  int8_prepare_a: "int8PrepareAFallback", int8_prepare_b: "int8PrepareBFallback",
  int8_prepare_b_from_transposed: "int8PrepareBFromTransposedFallback",
  int8_prepare_b_from_quantized_transposed: "int8PrepareBFromQuantizedTransposedFallback",
  int8_prepare_bias: "int8PrepareBiasFallback", int8_multiply_and_add_bias: "int8MultiplyAndAddBiasFallback",
  int8_select_columns_of_b: "int8SelectColumnsOfBFallback",
};
const SETTINGS = {"beam-size": 1, normalize: 1, "word-penalty": 0, "cpu-threads": 0, "gemm-precision": "int8shiftAlphaAll", "skip-cost": true,
  alignment: "soft", quiet: true, "quiet-translation": true, "max-length-break": 128, "mini-batch-words": 1024, workspace: 128, "max-length-factor": 2};

async function start() {
  const [engine, model, words, vocab] = await Promise.all(["engine", "model", "words", "vocab"].map(file));
  self.caches?.keys().then(all => all.forEach(k => k.startsWith("jf-translate-") && k !== SHELF && caches.delete(k))).catch(() => {});
  const m = await new Promise((ready, failed) => {
    self.Module = {
      instantiateWasm(imports, accept) {
        const routines = Object.fromEntries(Object.entries(ROUTINES).map(([k, own]) => [k, (...a) => self.Module.asm[own](...a)]));
        WebAssembly.instantiate(engine, {...imports, wasm_gemm: routines}).then(({instance}) => accept(instance)).catch(failed);
        return {};
      },
      onRuntimeInitialized: () => ready(self.Module),
      onAbort: failed, print() {}, printErr() {},
    };
    importScripts("translate-engine.js?v=" + FILES.engine[1].slice(0, 12));
  });
  const memory = (data, align) => {
    const block = new m.AlignedMemory(data.byteLength, align);
    block.getByteArrayView().set(new Int8Array(data));
    return block;
  };
  const vocabs = new m.AlignedMemoryList();
  vocabs.push_back(memory(vocab, 64));
  const service = new m.BlockingService({cacheSize: 0});
  const french = new m.TranslationModel(Object.entries(SETTINGS).map(([k, v]) => k + ": " + v).join("\n") + "\n",
    memory(model, 256), memory(words, 64), vocabs, null);
  return lines => {
    const input = new m.VectorString(), options = new m.VectorResponseOptions();
    for (const line of lines) { input.push_back(line); options.push_back({alignment: false, html: false, qualityScores: false}); }
    const replies = service.translate(french, input, options);
    const out = lines.map((_, i) => replies.get(i).getTranslatedText());
    for (const used of [input, options, replies]) used.delete();
    return out;
  };
}

// --- helping it with job postings ---------------------------------------------------------------------------------
// Job words the model gets wrong when they open a title or a line ("Commis" became "Committed", "Plongeur" "Diver").
// They are handed over in English, which the model leaves as it is.
const JOBS = [
  ["associée? (?:aux|des) ventes", "Sales associate"], ["commis[- ]vendeu(?:r|se)", "Sales clerk"], ["commis d['’]épicerie", "Grocery clerk"], ["commis de cuisine", "Kitchen helper"], ["commise?", "Clerk"],
  ["préposée? aux bénéficiaires", "Patient attendant"], ["journali(?:er|ère)", "Labourer"], ["man(?:œ|oe)uvre", "Labourer"],
  ["plongeu(?:r|se)", "Dishwasher"], ["étalagiste", "Display merchandiser"], ["brigadi(?:er|ère) scolaire", "School crossing guard"],
  ["concierge", "Janitor"], ["magasini(?:er|ère)", "Storekeeper"], ["sauveteu(?:r|se)", "Lifeguard"], ["monteu(?:r|se) de lignes?", "Power line technician"],
  ["répart(?:iteur|itrice)", "Dispatcher"], ["chef de rayon", "Department manager"], ["chef de partie", "Station chef"],
  ["infirmi(?:er|ère) auxiliaire", "Licensed practical nurse"], ["mécanicien(?:ne)? de machines fixes", "Stationary engineer"],
  ["électromécanicien(?:ne)?", "Electromechanical technician"], ["aiguilleu(?:r|se)", "Rail switch operator"], ["couturi(?:er|ère)", "Tailor"],
  ["anima(?:teur|trice) de camp de jour", "Day camp counsellor"], ["polici(?:er|ère)", "Police officer"], ["vendeu(?:r|se)", "Salesperson"],
  ["livreu(?:r|se)", "Delivery driver"], ["poste cadre", "Management position"], ["concours", "Competition"], ["titre à l['’]interne", "Internal title"],
].map(([word, english]) => [new RegExp("^" + word + "(?!\\p{L})", "iu"), english]);
const FR = new Set("le la les des du de et en un une pour dans sur avec par est sont que qui nous vous votre vos notre nos au aux ce cette ces ou à".split(" "));
const EN = new Set("the of and to in a an for with on is are that who we you your our this these be or as by at will from".split(" "));
const isEnglish = line => {
  const words = line.toLowerCase().match(/\p{L}+/gu) || [], count = set => words.filter(w => set.has(w)).length;
  return count(EN) >= 2 && count(EN) >= 2 * count(FR);
};
const shouts = line => /\p{Lu}{2}/u.test(line) && !/\p{Ll}/u.test(line);

function forTheModel(line) {
  if (shouts(line)) line = line[0] + line.slice(1).toLowerCase();
  line = line.replace(/(\p{L})¿(?=\p{L})/gu, "$1’")
    .replace(/(\d{1,2}) ?h ?(\d{2})(?!\d)/g, "$1:$2")
    // one form instead of "conseiller·ère", "directeur(trice)", "chargé/e", "caissier/caissière"
    .replace(/(?<!\p{L})(\p{L}{3,}?)(er|eur|teur|ien|if|f|)(s?) ?(?:\/|ou) ?\1(?:ère|euse|rice|trice|ienne|ive|ve|e|ne)s?(?!\p{L})/giu, "$1$2$3")
    .replace(/(\p{L})[·•.](?:e|ne|trice|rice|euse|ère|ière|ve|fe|le|se|te)(s?)(?![\p{L}\d@_-]|\.\p{L})/gu, "$1$2")
    .replace(/(\p{L}) ?\(-?(?:e|ne|trice|rice|euse|ère|ière|ve|fe|le|se|te)(s?)\)/gu, "$1$2")
    .replace(/(\p{L})\/(?:e|ne|trice|euse|ère|ve)(s?)(?!\p{L})/gu, "$1$2");
  for (const [word, english] of JOBS) if (word.test(line)) return line.replace(word, english);
  return line;
}
function fromTheModel(line, original) {
  line = line.trim().replace(/ +([:;!?])/g, "$1").replace(/\$ ?(\d{1,3})((?: \d{3})+)(?!\d)/g, (_, a, b) => "$" + a + b.replaceAll(" ", ","));
  if (shouts(original)) return line.toUpperCase();
  return /^\p{Lu}/u.test(original) ? line.charAt(0).toUpperCase() + line.slice(1) : line;
}

// A text as pieces to translate: one per line, except that a sentence cut over several lines (common in PDFs) is one piece.
function pieces(text) {
  const out = [];
  for (const raw of text.replace(/[\u00a0\u202f\u2009]/g, " ").split("\n")) {
    const line = raw.trim(), before = out.at(-1);
    if (before && /^\p{Ll}/u.test(line) && before.french.length > 40 && !/[.:;!?]$/.test(before.french)) before.french += " " + line;
    else {
      const [, mark, rest] = line.match(/^((?:[•\-–*·▪●]\s*)?)(.*)$/u);
      out.push({mark, french: rest});
    }
  }
  return out;
}

async function translate({id, title, employment, department, text}) {
  const own = [title, employment, department].map(value => pieces(value || "")), lines = pieces(text || "");
  const all = [...own.flat(), ...lines];
  const todo = all.filter(p => /\p{L}{2}|\d ?\$/u.test(p.french) && !isEnglish(p.french));
  const join = list => list.map(p => p.mark + (p.english ?? p.french)).join("\n");
  const words = p => p.french.split(" ").length, total = todo.reduce((n, p) => n + words(p), 0);
  for (let i = 0, done = 0; ;) {
    const [title, employment, department] = own.map(join);
    postMessage({id, part: i < todo.length ? done / total : 1, title, employment, department, text: join(lines)});
    if (i >= todo.length) return;
    await new Promise(next => setTimeout(next));                // let a newer posting in
    if (id !== latest) return;
    const batch = [];
    for (let n = 0; i < todo.length && n < 70; i++) { batch.push(todo[i]); n += words(todo[i]); }
    const english = translator.run(batch.map(p => forTheModel(p.french)));
    batch.forEach((p, k) => { p.english = fromTheModel(english[k], p.french); done += words(p); });
  }
}

onmessage = async ({data}) => {
  latest = data.id;
  try {
    translator ??= start().then(run => { translator.run = run; });
    await translator;
    if (data.id === latest) await translate(data);
  } catch (e) {
    postMessage({id: data.id, error: e?.message === "download" ? "download" : "browser"});
  }
};
