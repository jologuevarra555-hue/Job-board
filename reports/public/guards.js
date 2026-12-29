"use strict";
// "Try your own" on the Security page: the word checks of pipeline/injection.py and pipeline/trust.py, in the browser.
// The word lists come from those files when the dashboard is built (scripts/security_trials.py); only the steps around them are
// written again here. reports/test.mjs compares the answers with the real ones. Nothing typed here leaves the page.
const HouseGuards = (rules, employer) => {
  const make = (p,flags="u") => new RegExp(p,flags);
  const signs = rules.signs.map(([why,words,p]) => [why,words,make(p)]);
  const scam = rules.scam.map(([why,p]) => [why,make(p,"iu")]);
  const more = rules.more.map(([why,words,p]) => [why,words,make(p,"gu")]);
  const warn = rules.warn.map(([why,p]) => [why,make(p,"iu")]);
  const warns = make(rules.warns), short = make(rules.short), address = make(rules.address,"gu"), mail = make(rules.mail,"iu");
  const unseen = /[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufe00-\ufe0f\ufeff]/gu;
  const plain = text => text.replace(/[\u{e0000}-\u{e007f}]+/gu,
    m => " " + [...m].map(c => String.fromCharCode(c.codePointAt(0) - 0xe0000)).join("") + " ")
    .normalize("NFKC").replace(unseen,"").replace(/\u2019/g,"'").toLowerCase().split(/\s+/).filter(Boolean).join(" ");
  const under = (host,domain) => host === domain || host.endsWith("." + domain);
  const trusted = host => under(host,employer.official_domain) || rules.systems.some(d => under(host,d)) ||
    rules.public.some(s => s.startsWith(".") ? host.endsWith(s) : under(host,s));
  function said(pattern,text) {                      // not inside a sentence that warns people about scams
    for (const m of text.matchAll(pattern)) {
      const start = Math.max(...[".","!","?"].map(c => text.slice(0,m.index).lastIndexOf(c))) + 1;
      if (!warns.test(text.slice(start,m.index + m[0].length))) return true;
    }
    return false;
  }
  function lookAlike(text) {
    const name = employer.official_domain.split(".")[0];
    const fake = new RegExp("^(?:" + name + "-?" + rules.lure + "|" + rules.lure + "-?" + name + ")$");
    for (const [,host] of text.matchAll(address))
      if (host.split(".").slice(-3,-1).some(part => fake.test(part)) && !trusted(host)) return host;
    return "";
  }
  function xray(text) {
    const p = plain(text);
    return signs.filter(([,words,re]) => words.some(w => p.includes(w)) && re.test(p)).map(([why]) => why);
  }
  function dog(text,link) {
    const hide = [], doubt = [], p = plain(text), raw = (link || "").replace(/[\x00-\x20\x7f]/g,"");
    if (/^[a-z][a-z0-9+.-]*:/i.test(raw) && !/^https?:/i.test(raw))
      hide.push("its application url is not a web address (it could run code when clicked)");
    else if (raw) {
      let host = "";
      try { host = new URL(raw).hostname; } catch { /* not an address: the board draws no button for it */ }
      if (host && !trusted(host)) hide.push("its link goes to " + host + ", not the employer's site");
    }
    for (const [why,re] of scam) if (re.test(text)) hide.push(why);
    for (const [why,words,re] of more)
      if (!hide.includes(why) && words.some(w => p.includes(w)) && said(re,p)) hide.push(why);
    for (const [why,re] of warn) if (re.test(text)) doubt.push(why);
    if (mail.test(text)) doubt.push("applications go to a free e-mail address");
    if (p.includes("://") && short.test(p)) doubt.push("the link to apply is shortened, so it hides where it goes");
    const fake = lookAlike(p);
    if (fake) doubt.push(fake + " looks like the employer's address but is not one we know");
    return {hide,doubt};
  }
  // The same steps as scripts/security_trials.py gives. The gate checks where a page came from, so typed text passes it.
  function visit(text,link) {
    const steps = [{post:"gate",result:"pass",found:[]}];
    const orders = xray(text);
    steps.push({post:"xray",result:orders.length ? "stop" : "pass",found:orders});
    if (orders.length) return {steps,ended:"xray"};
    const {hide,doubt} = dog(text,link);
    steps.push({post:"dog",result:hide.length ? "stop" : doubt.length ? "warn" : "pass",found:hide.length ? hide : doubt});
    if (hide.length) return {steps,ended:"dog"};
    const code = /<\w+[^>]*>/.test(text);
    steps.push({post:"window",result:code ? "harmless" : "pass",
      found:code ? ["shown as plain letters, never run as a program"] : []});
    return {steps,ended:code ? "harmless" : "shown"};
  }
  return {visit};
};
