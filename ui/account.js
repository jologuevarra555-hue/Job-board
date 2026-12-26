import {initializeApp} from "https://www.gstatic.com/firebasejs/12.6.0/firebase-app.js";
import {initializeAuth, browserSessionPersistence, browserPopupRedirectResolver,
  GoogleAuthProvider, signInWithPopup, signInWithCredential, onAuthStateChanged, signOut,
  reauthenticateWithPopup, reauthenticateWithCredential, deleteUser}
  from "https://www.gstatic.com/firebasejs/12.6.0/firebase-auth.js";
import {getFirestore, doc, onSnapshot, setDoc, arrayUnion, arrayRemove, deleteField, writeBatch}
  from "https://www.gstatic.com/firebasejs/12.6.0/firebase-firestore.js";
import {drive, merge, SCOPE} from "./drive.js";

// A visitor chooses where their stars and Tracker are kept: with Job Finder (Firestore) or in their own Google Drive
// (ui/drive.js). For Drive, Firestore keeps only this mark and the file's id in the star list ("storage:drive:<id>"), so every
// device knows where to look.
const MARK = "storage:drive:";
const HINT = "jf-storage", PASS = "jf-drive";

// show(keys, settled) gets the starred job keys (settled: loaded from the server, nothing waiting to be saved); track(stages, status) gets the application tracker's stages
// ({jobKey: {stage, title, employer, ...}}) and "loading", "ready", "error" or "reconnect". Both get null when signed out.
// place(where, note) gets "ours", "drive", "reconnect" (Drive needs the visitor's permission again) or null.
export function connect({project, apiKey}, show, track = () => {}, place = () => {}) {
  const app = initializeApp({projectId: project, apiKey, authDomain: project + ".firebaseapp.com"});
  const auth = initializeAuth(app, {persistence: browserSessionPersistence,
    popupRedirectResolver: browserPopupRedirectResolver});
  const db = getFirestore(app);
  const login = document.getElementById("login");
  const status = document.getElementById("syncStatus");
  // A job starred while signed out: starred as soon as the sign-in finishes and the list has loaded.
  let stop, ref, ready, pending = null;
  let stopStages, stagesRef, stagesReady = false;
  let mode = null, keysNow = [], stagesNow = {};  // where the data is, and what Firestore last sent
  let store = null, box = null, waiting = 0, readAt = 0;   // Google Drive: the file, its contents, changes being saved

  const message = text => { status.textContent = text; };

  // On iPhones and iPads, let Google return directly to this tab. The Firebase helper tab can
  // lose its initial state in Safari. Only load Google's client on its registered web origin.
  const direct = project === "easy-job-find-841d9" && location.origin === "https://www.easyjobfind.ca" &&
    (/iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1));
  if (direct) {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    document.head.append(script);
  }

  // Start the popup in the tap itself. Keep Firebase's popup on other devices or if Google's script is blocked.
  async function googleAccount(withDrive, user = null) {
    const google = direct && window.google?.accounts?.oauth2;
    if (!google) {
      const provider = withDrive ? askingForDrive() : new GoogleAuthProvider();
      if (!user) provider.setCustomParameters({prompt: "select_account"});
      const result = await (user ? reauthenticateWithPopup(user, provider) : signInWithPopup(auth, provider));
      if (withDrive) keepPass(result.user, GoogleAuthProvider.credentialFromResult(result)?.accessToken);
      return;
    }
    const response = await new Promise((resolve, reject) => {
      google.initTokenClient({
        client_id: "403567439270-vodfgisqs4pl66p73k5cf7r90vj1v9a7.apps.googleusercontent.com",
        scope: "openid email profile" + (withDrive ? " " + SCOPE : ""),
        include_granted_scopes: false,
        prompt: "select_account",
        login_hint: user?.email || undefined,
        callback: result => result.access_token && !result.error ? resolve(result) : reject(new Error("Google sign-in cancelled")),
        error_callback: error => reject({code: error.type === "popup_failed_to_open" ? "auth/popup-blocked" : "auth/popup-closed-by-user"})
      }).requestAccessToken();
    });
    const credential = GoogleAuthProvider.credential(null, response.access_token);
    const result = await (user ? reauthenticateWithCredential(user, credential) : signInWithCredential(auth, credential));
    if (withDrive) {
      if (google.hasGrantedAllScopes(response, SCOPE)) keepPass(result.user, response.access_token);
      else if (user) throw new Error("Drive permission declined");
    }
  }

  let signingIn = false;
  async function signIn(key = null) {
    if (signingIn || auth.currentUser) return false;
    signingIn = true;
    pending = key;
    login.disabled = true;
    const withDrive = hint();
    try {
      await googleAccount(withDrive);
      if (withDrive && mode === "drive" && !store) openDrive();
      return true;
    }
    catch (e) {
      pending = null;
      message(e.code === "auth/popup-blocked" ? "Allow pop-ups to sign in." : "Still signed out. Sign in to star jobs.");
      return false;
    } finally { signingIn = false; login.disabled = false; }
  }

  // Google's permission to use the visitor's Drive lasts an hour. It is kept for this tab only.
  const hint = () => { try { return localStorage.getItem(HINT) === "drive"; } catch { return false; } };
  function setHint(on) { try { on ? localStorage.setItem(HINT, "drive") : localStorage.removeItem(HINT); } catch { /* asked again later */ } }
  let memory = null;
  function pass() {
    let p = memory;
    try { p ??= JSON.parse(sessionStorage.getItem(PASS)); } catch { /* ask again */ }
    return p && p.uid === auth.currentUser?.uid && p.until > Date.now() ? p.token : null;
  }
  function dropPass() { memory = null; try { sessionStorage.removeItem(PASS); } catch { /* nothing kept */ } }
  function keepPass(user, token) {
    if (!token || user.uid !== auth.currentUser?.uid) throw new Error("no permission");
    memory = {uid: user.uid, token, until: Date.now() + 55 * 60000};
    try { sessionStorage.setItem(PASS, JSON.stringify(memory)); } catch { /* this page only */ }
  }
  function askingForDrive() {
    const provider = new GoogleAuthProvider();
    provider.addScope(SCOPE);
    if (auth.currentUser?.email) provider.setCustomParameters({login_hint: auth.currentUser.email});
    return provider;
  }
  async function askForDrive() {
    if (!auth.currentUser) throw new Error("Sign in first");
    await googleAccount(true, auth.currentUser);
  }
  const DRIVE_TROUBLE = {
    expired: "Reconnect Google Drive to see your stars and Tracker.",
    refused: "Google Drive didn’t give permission. Reconnect and tick the box that lets Job Finder use its own file.",
    broken: "The Job Finder file in your Google Drive can’t be read, so it was left as it is. In Drive, restore an earlier version of it, then reconnect.",
    offline: "Google Drive can’t be reached right now. Check your connection, then reconnect.",
  };

  function driveShow(settled) {
    message((auth.currentUser?.email || "Signed in") + " · " + (settled ? "Saved in your Google Drive" : "Saving to your Google Drive…"));
    track({...box.stages}, "ready");
    show([...box.keys], settled);
    place("drive");
  }
  function driveLost(kind) {
    if (kind === "expired" || kind === "refused") dropPass();
    store = box = null;
    message((auth.currentUser?.email || "Signed in") + " · Google Drive not connected");
    track({}, "reconnect");
    show([], false);
    place("reconnect", DRIVE_TROUBLE[kind] || DRIVE_TROUBLE.offline);
  }
  const isMark = key => key.startsWith(MARK);
  const fileId = () => keysNow.find(isMark)?.slice(MARK.length) || null;
  async function openDrive() {
    const token = pass(), source = ref;
    if (!token) { driveLost("expired"); return false; }
    try {
      const file = drive(token, fileId());
      const data = await file.read() || {version: 1, keys: [], stages: {}};
      if (source !== ref || mode !== "drive") return false;
      store = file;
      box = data;
      readAt = Date.now();
      driveShow(true);
      adopt();
      if (pending) { const key = pending; pending = null; if (!box.keys.includes(key)) driveChange(addStar(key)); }
      return true;
    } catch (e) {
      if (source === ref && mode === "drive") driveLost(e.kind);
      return false;
    }
  }
  const addStar = key => data => { if (!data.keys.includes(key)) data.keys.push(key); };
  const dropStar = key => data => { data.keys = data.keys.filter(k => k !== key); };
  // Shows a change at once, then saves it on the newest version of the file. True once saved.
  async function driveChange(edit) {
    if (!store) return false;
    if (!pass()) { driveLost("expired"); return false; }
    const file = store;
    edit(box);
    waiting++;
    driveShow(false);
    try {
      const data = await file.change(edit);
      waiting--;
      if (file === store && !waiting) { box = data; readAt = Date.now(); driveShow(true); }
      // its owner had deleted the file, so a new one was made: note where it is
      if (file === store && mode === "drive" && !adopting && file.id() !== fileId()) leaveOnlyMark(file.id()).catch(() => {});
      return true;
    } catch (e) {
      waiting--;
      if (file === store) {
        if (e.kind === "offline") await openDrive(); else driveLost(e.kind);
      }
      return false;
    }
  }
  // A page left open from before the move may still have saved something with Job Finder: bring it over, then clear it.
  // It waits a little and looks again, because a move back to Job Finder (here or on another device) arrives in two
  // parts and looks the same until the second one is in.
  let adopting = false, adoptSoon;
  const leftOver = () => mode === "drive" && !!store && !moving && (keysNow.some(k => !isMark(k)) || Object.keys(stagesNow).length > 0);
  function adopt() {
    clearTimeout(adoptSoon);
    if (leftOver()) adoptSoon = setTimeout(async () => {
      if (adopting || !leftOver()) return;
      adopting = true;
      const extra = keysNow.filter(k => !isMark(k)), left = stagesNow;
      const saved = await driveChange(data => { for (const k of extra) addStar(k)(data); merge(data.stages, left); });
      if (saved && leftOver() && left === stagesNow) {
        try { await leaveOnlyMark(store.id()); } catch { /* tried again next time */ }
      }
      adopting = false;
    }, 5000);
  }
  let moving = false;
  function leaveOnlyMark(id) {
    const batch = writeBatch(db);
    batch.set(ref, {keys: [MARK + id]});
    batch.delete(stagesRef);
    return batch.commit();
  }
  async function reconnect() {
    try { await askForDrive(); }
    catch { place("reconnect", DRIVE_TROUBLE.expired); return false; }
    return openDrive();
  }
  // Coming back to the tab shows what another device changed meanwhile.
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && mode === "drive" && store && !waiting && pass() && Date.now() - readAt > 60000) openDrive();
  });

  login.onclick = async () => {
    if (!auth.currentUser) return signIn();
    login.disabled = true;
    try { await signOut(auth); }
    catch { message("Sign-out failed. Try again."); }
    finally { login.disabled = false; }
  };

  onAuthStateChanged(auth, user => {
    stop?.();
    stopStages?.();
    ready = stagesReady = false;
    ref = stagesRef = null;
    mode = store = box = null;
    keysNow = [];
    stagesNow = {};
    login.disabled = signingIn;
    login.textContent = user ? "Sign out" : "Sign in with Google";
    if (!user) {
      dropPass();
      show(null);
      track(null, "ready");
      place(null);
      message("Sign in with Google to star jobs. Your stars follow you to any device.");
      return;
    }
    show([]);
    message("Loading your stars…");
    const source = ref = doc(db, "savedJobs", user.uid);
    stop = onSnapshot(source, {includeMetadataChanges: true}, snapshot => {
      if (source !== ref) return;
      const keys = new Set(snapshot.data()?.keys || []);
      ready = !snapshot.metadata.fromCache;
      keysNow = [...keys];
      if (fileId() !== null) {
        setHint(true);
        if (mode === "drive") return void adopt();
        mode = "drive";
        return void openDrive();
      }
      if (mode === "drive") {                     // moved back to Job Finder, here or on another device
        store = box = null;
        track(stagesNow, stagesReady ? "ready" : "loading");
      }
      if (ready) { mode = "ours"; setHint(false); place("ours"); }
      if (ready && pending) {
        const key = pending;
        pending = null;
        if (!keys.has(key)) change(arrayUnion(key));
      }
      message((user.email || "Signed in") + " · " + (!ready ? "Waiting for connection" :
        snapshot.metadata.hasPendingWrites ? "Saving…" : "Stars synced"));
      show([...keys], ready && !snapshot.metadata.hasPendingWrites);
    }, () => {
      if (source !== ref) return;
      ready = false;
      message("Can't load stars. Reload to retry or sign out.");
    });
    // Application stages live in their own document, so the star list's rules stay as they are.
    track({}, "loading");
    const stages = stagesRef = doc(db, "applications", user.uid);
    stopStages = onSnapshot(stages, {includeMetadataChanges: true}, snapshot => {
      if (stages !== stagesRef) return;
      stagesReady = !snapshot.metadata.fromCache;
      stagesNow = snapshot.data()?.stages || {};
      if (mode === "drive") return void adopt();
      track(stagesNow, stagesReady ? "ready" : "loading");
    }, () => {
      if (stages !== stagesRef) return;
      stagesReady = false;
      if (mode !== "drive") track({}, "error");
    });
  });

  // true once saved, false if it could not be
  async function write(action) {
    const source = ref;
    if (!ready) { message("Sync unavailable. Reconnect or reload before saving."); return false; }
    try { await action(); return true; }
    catch {
      if (source === ref) message("Couldn't save this change. Please try again.");
      return false;
    }
  }
  // Firestore applies each change against the current server list, even across devices.
  const change = operation => write(() => setDoc(ref, {keys: operation}, {merge: true}));
  return {
    // Taps come straight here, so if Drive's hour is up its window can open now and the tap still counts.
    async toggle(key, on) {
      if (mode === "drive") return ((store && pass()) || await reconnect()) && driveChange((on ? dropStar : addStar)(key));
      return change(on ? arrayRemove(key) : arrayUnion(key));
    },
    // Moves a job to a stage (entry: {stage, title, ...}), or takes it off the tracker (entry: null).
    async setStage(key, entry) {
      if (mode === "drive") {
        if (!store || !pass() && !await reconnect()) return false;
        return driveChange(data => { if (entry) merge(data.stages, {[key]: entry}); else delete data.stages[key]; });
      }
      const source = stagesRef;
      if (!stagesReady) return false;
      try {
        await setDoc(source, {stages: {[key]: entry || deleteField()}}, {merge: true});
        return true;
      } catch { return false; }
    },
    // Saves the full copies of several starred jobs in one go ({jobKey: entry}); stages and dates already there stay.
    async keepCopies(entries) {
      if (mode === "drive") return driveChange(data => { merge(data.stages, entries); });
      const source = stagesRef;
      if (!stagesReady) return false;
      try {
        await setDoc(source, {stages: entries}, {merge: true});
        return true;
      } catch { return false; }
    },
    inDrive: () => mode === "drive",
    reconnect,
    // Moves everything to the visitor's Drive. What Job Finder holds is deleted only once the copy in Drive has been
    // read back and is complete. Resolves to {ok, text}.
    async useDrive() {
      if (mode === "drive") return {ok: true, text: "Your data is already in your Google Drive."};
      if (mode !== "ours" || !ready || !stagesReady) return {ok: false, text: "Your data is still loading. Try again in a moment."};
      try { await askForDrive(); }
      catch { return {ok: false, text: "Google Drive wasn’t connected, so nothing was moved."}; }
      let data, had;
      const file = drive(pass());
      try {
        had = await file.read();
        await file.change(all => { for (const k of keysNow) addStar(k)(all); merge(all.stages, stagesNow); });
        data = await file.read();
        if (!data || !keysNow.every(k => data.keys.includes(k)) || !Object.keys(stagesNow).every(k => k in data.stages)) throw new Error();
      } catch (e) {
        dropPass();
        return {ok: false, text: e.kind === "refused" ? "Google Drive didn’t give permission, so nothing was moved. Try again and tick the box that lets Job Finder use its own file." :
          e.kind === "broken" ? "There is already a Job Finder file in your Google Drive that can’t be read. Nothing was moved. Rename or delete that file, then try again." :
          "Google Drive can’t be used right now. Nothing was moved."};
      }
      moving = true;
      mode = "drive"; store = file; box = data; readAt = Date.now();
      try { await leaveOnlyMark(file.id()); moving = false; }
      catch {
        moving = false;
        if (mode === "drive") { mode = "ours"; store = box = null; place("ours"); }
        if (!had) await file.remove(true).catch(() => {});
        return {ok: false, text: "The move couldn’t be finished. Your data is still kept with Job Finder."};
      }
      setHint(true);
      driveShow(true);
      return {ok: true, text: "Done. Your data is now in your Google Drive, and we’ve deleted our copy."};
    },
    // Moves everything back to Job Finder; the file goes to the Drive bin only after that is saved.
    async useOurs() {
      if (mode !== "drive") return {ok: true, text: "Your data is already kept with Job Finder."};
      if ((!store || !pass()) && !await reconnect()) return {ok: false, text: "Google Drive wasn’t connected, so nothing was moved."};
      const file = store;
      let data;
      try { data = await file.read() || {keys: [], stages: {}}; }
      catch { return {ok: false, text: "Google Drive can’t be reached right now. Nothing was moved."}; }
      if (new TextEncoder().encode(JSON.stringify(data)).length > 950000 || data.keys.length > 1000 || Object.keys(data.stages).length > 1000) {
        return {ok: false, text: "You have more saved postings than we can store. Unstar some jobs, then try again. Nothing was moved."};
      }
      moving = true;
      try {
        const batch = writeBatch(db);
        batch.set(ref, {keys: data.keys});
        batch.set(stagesRef, {stages: data.stages});
        await batch.commit();
        moving = false;
      } catch { moving = false; return {ok: false, text: "We couldn’t save your data. Nothing was moved, and it’s still in your Google Drive."}; }
      setHint(false);
      try { await file.remove(false); dropPass(); }
      catch { return {ok: true, text: "Done. We now keep your data for you. You can delete the old Job Finder file in your Google Drive yourself."}; }
      return {ok: true, text: "Done. We now keep your data for you, and the file is in your Google Drive bin."};
    },
    // Deletes everything kept for this account, then the account itself. Resolves to what to tell the visitor.
    // Google wants a fresh sign-in for this, so an older one is confirmed first, straight from the click.
    async erase() {
      const user = auth.currentUser;
      if (!user) return "Sign in first, then delete your data.";
      const inDrive = mode === "drive";
      if (!(Date.now() - Date.parse(user.metadata.lastSignInTime) < 4 * 60000) || inDrive && !pass()) {
        try { inDrive ? await askForDrive() : await googleAccount(false, user); }
        catch { return "Nothing was deleted. Confirm with the same Google account to delete your data."; }
      }
      if (inDrive) {
        try { await drive(pass()).remove(true); }
        catch { return "Nothing was deleted. Google Drive can’t be reached right now; try again in a moment."; }
        setHint(false);
      }
      try {
        const batch = writeBatch(db);
        batch.delete(doc(db, "savedJobs", user.uid));
        batch.delete(doc(db, "applications", user.uid));
        await batch.commit();
      } catch { return (inDrive ? "The file in your Google Drive is deleted, but your account isn’t yet." : "Nothing was deleted.") + " Check your connection and try again."; }
      try { await deleteUser(user); }
      catch {
        return "Your stars, saved postings and Tracker are deleted, but your sign-in record isn’t yet. Choose Delete my data again to finish.";
      }
      return "Your data and your Job Finder account are deleted.";
    },
    signIn: () => signIn(),
    // Signed out: open the Google sign-in, then star this job.
    signInAndStar: key => signIn(key)
  };
}
