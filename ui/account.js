import {initializeApp} from "https://www.gstatic.com/firebasejs/12.6.0/firebase-app.js";
import {initializeAuth, browserSessionPersistence, browserPopupRedirectResolver,
  GoogleAuthProvider, signInWithPopup, onAuthStateChanged, signOut, reauthenticateWithPopup, deleteUser}
  from "https://www.gstatic.com/firebasejs/12.6.0/firebase-auth.js";
import {getFirestore, doc, onSnapshot, setDoc, arrayUnion, arrayRemove, deleteField, writeBatch}
  from "https://www.gstatic.com/firebasejs/12.6.0/firebase-firestore.js";

// show(keys, settled) gets the starred job keys (settled: loaded from the server, nothing waiting to be saved); track(stages, status) gets the application tracker's stages
// ({jobKey: {stage, title, employer, ...}}) and "loading", "ready" or "error". Both get null when signed out.
export function connect({project, apiKey}, show, track = () => {}) {
  const app = initializeApp({projectId: project, apiKey, authDomain: project + ".firebaseapp.com"});
  const auth = initializeAuth(app, {persistence: browserSessionPersistence,
    popupRedirectResolver: browserPopupRedirectResolver});
  const db = getFirestore(app);
  const login = document.getElementById("login");
  const status = document.getElementById("syncStatus");
  // A job starred while signed out: starred as soon as the sign-in finishes and the list has loaded.
  let stop, ref, ready, pending = null;
  let stopStages, stagesRef, stagesReady = false;

  const message = text => { status.textContent = text; };

  // Opens Google's sign-in window. Called straight from a click, so browsers allow the pop-up.
  async function signIn() {
    login.disabled = true;
    try { await signInWithPopup(auth, new GoogleAuthProvider()); return true; }
    catch (e) {
      pending = null;
      message(e.code === "auth/popup-blocked" ? "Allow pop-ups to sign in." : "Still signed out. Sign in to star jobs.");
      return false;
    } finally { login.disabled = false; }
  }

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
    login.disabled = false;
    login.textContent = user ? "Sign out" : "Sign in with Google";
    if (!user) {
      show(null);
      track(null, "ready");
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
      track(snapshot.data()?.stages || {}, stagesReady ? "ready" : "loading");
    }, () => {
      if (stages !== stagesRef) return;
      stagesReady = false;
      track({}, "error");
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
    toggle(key, on) {
      return change(on ? arrayRemove(key) : arrayUnion(key));
    },
    // Moves a job to a stage (entry: {stage, title, ...}), or takes it off the tracker (entry: null).
    async setStage(key, entry) {
      const source = stagesRef;
      if (!stagesReady) return false;
      try {
        await setDoc(source, {stages: {[key]: entry || deleteField()}}, {merge: true});
        return true;
      } catch { return false; }
    },
    // Saves the full copies of several starred jobs in one go ({jobKey: entry}); stages and dates already there stay.
    async keepCopies(entries) {
      const source = stagesRef;
      if (!stagesReady) return false;
      try {
        await setDoc(source, {stages: entries}, {merge: true});
        return true;
      } catch { return false; }
    },
    // Deletes everything kept for this account, then the account itself. Resolves to what to tell the visitor.
    // Google wants a fresh sign-in for this, so an older one is confirmed first, straight from the click.
    async erase() {
      const user = auth.currentUser;
      if (!user) return "Sign in first, then delete your data.";
      if (!(Date.now() - Date.parse(user.metadata.lastSignInTime) < 4 * 60000)) {
        try { await reauthenticateWithPopup(user, new GoogleAuthProvider()); }
        catch { return "Nothing was deleted. Confirm with the same Google account to delete your data."; }
      }
      try {
        const batch = writeBatch(db);
        batch.delete(doc(db, "savedJobs", user.uid));
        batch.delete(doc(db, "applications", user.uid));
        await batch.commit();
      } catch { return "Nothing was deleted. Check your connection and try again."; }
      try { await deleteUser(user); }
      catch {
        return "Your stars, saved postings and Tracker are deleted, but your sign-in record isn’t yet. Choose Delete my data again to finish.";
      }
      return "Your data and your Job Finder account are deleted.";
    },
    signIn,
    // Signed out: open the Google sign-in, then star this job.
    signInAndStar(key) {
      pending = key;
      return signIn();
    }
  };
}
