import {generateRegistrationOptions, verifyRegistrationResponse,
  generateAuthenticationOptions, verifyAuthenticationResponse} from "@simplewebauthn/server";
import {reasons} from "../ui/reasons.js";

const states = ["New", "Reviewing", "Resolved", "Dismissed"];
const valid = (v, max) => typeof v === "string" && v.length <= max;
const random = () => crypto.randomUUID() + crypto.randomUUID();

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const route = url.pathname;
    const submit = route === "/submit";
    const headers = {"Cache-Control": "no-store"};
    const reply = (value, status = 200) => Response.json(value, {status, headers});
    const deny = () => reply({}, 403);
    const invalid = () => reply({}, 400);
    const origin = req.headers.get("Origin");
    if (!origin || origin !== (submit ? env.BOARD : url.origin)) return deny();
    if (submit) {
      headers["Access-Control-Allow-Origin"] = origin;
      headers["Access-Control-Allow-Headers"] = "Content-Type";
      headers["Access-Control-Allow-Methods"] = "POST";
      if (req.method === "OPTIONS") return new Response(null, {status: 204, headers});
    }
    if (req.method !== "POST" || req.headers.get("Content-Type") !== "application/json" ||
        !Number(req.headers.get("Content-Length")) || Number(req.headers.get("Content-Length")) > 32768) return invalid();
    const sql = (q, ...args) => env.DB.prepare(q).bind(...args);
    const now = Date.now();
    try {
      const data = await req.json();
      if (!data || typeof data !== "object") return invalid();
      if (submit || route === "/begin" || route === "/finish") {
        const key = (submit ? "report:" : "login:") + req.headers.get("CF-Connecting-IP");
        if (!(await env.LIMIT.limit({key})).success) return reply({}, 429);
      }
      if (submit) {
        const {kind, reason, details, job = "", title = "", employer = ""} = data;
        if (!["job","site"].includes(kind) || !reasons[kind].includes(reason) || !valid(details,1500) ||
            !valid(job,1024) || !valid(title,512) || !valid(employer,256) ||
            (kind === "job" ? !job || !title : job || title || employer) ||
            (reason === "Other" && !details.trim())) return invalid();
        await sql("INSERT INTO reports(created,kind,reason,details,job,title,employer) VALUES(?,?,?,?,?,?,?)",
          now,kind,reason,details.trim(),job,title,employer).run();
        return reply({received:true},201);
      }
      const ticket = (token,kind,minutes) => sql("INSERT INTO tickets VALUES(?,?,?)",token,kind,now+minutes*60000).run();
      const rpID = url.hostname;
      if (route === "/begin" || route === "/finish") {
        const owner = await env.DB.prepare("SELECT credential FROM owner WHERE id=1").first();
        const register = !owner;
        if (register && (!env.SETUP || env.SETUP.length < 32 || data.setup !== env.SETUP)) return deny();
        const credential = owner && JSON.parse(owner.credential);
        const kind = register ? "register" : "login";
        if (route === "/begin") {
          await sql("DELETE FROM tickets WHERE expires<=?",now).run();
          const options = register
            ? await generateRegistrationOptions({rpID,rpName:"Job Finder",userName:"Owner",
                authenticatorSelection:{residentKey:"required",userVerification:"required"}})
            : await generateAuthenticationOptions({rpID,userVerification:"required",
                allowCredentials:[{id:credential.id}]});
          await ticket(options.challenge,kind,3);
          return reply({register,options});
        }
        if (!valid(data.challenge,128) || !await sql("DELETE FROM tickets WHERE token=? AND kind=? AND expires>? RETURNING kind",
            data.challenge,kind,now).first()) return deny();
        const check = {response:data.response,expectedChallenge:data.challenge,
          expectedOrigin:url.origin,expectedRPID:rpID,requireUserVerification:true};
        if (register) {
          const result = await verifyRegistrationResponse(check);
          if (!result.verified) return deny();
          const {id,publicKey,counter} = result.registrationInfo.credential;
          await sql("INSERT INTO owner VALUES(1,?)",JSON.stringify({id,publicKey:Array.from(publicKey),counter})).run();
        } else {
          if (data.response.id !== credential.id) return deny();
          const result = await verifyAuthenticationResponse({...check,
            credential:{...credential,publicKey:Uint8Array.from(credential.publicKey)}});
          if (!result.verified) return deny();
          credential.counter = result.authenticationInfo.newCounter;
          await sql("UPDATE owner SET credential=? WHERE id=1",JSON.stringify(credential)).run();
        }
        const token = random();
        await ticket(token,"session",15);
        return reply({token});
      }
      const token = req.headers.get("Authorization")?.match(/^Bearer ([a-f0-9-]{72})$/)?.[1];
      if (!token || !await sql("SELECT kind FROM tickets WHERE token=? AND kind='session' AND expires>?",token,now).first()) return deny();
      if (route === "/lock") {
        await sql("DELETE FROM tickets WHERE token=?",token).run();
        return reply({});
      }
      if (route === "/list") {
        const {results} = await sql("SELECT * FROM reports WHERE id<? ORDER BY id DESC LIMIT 100",
          Number.isSafeInteger(data.before) ? data.before : Number.MAX_SAFE_INTEGER).all();
        return reply({results});
      }
      if (route === "/update" && states.includes(data.status) && valid(data.notes,2000)) {
        const row = await sql("UPDATE reports SET status=?,notes=?,version=version+1 WHERE id=? AND version=? RETURNING *",
          data.status,data.notes,data.id,data.version).first();
        return row ? reply(row) : reply({},409);
      }
      return invalid();
    } catch {
      return reply({},route === "/finish" ? 403 : 503);
    }
  }
};
