import {initializeApp} from "https://www.gstatic.com/firebasejs/12.6.0/firebase-app.js";
import {initializeAuth, browserSessionPersistence, browserPopupRedirectResolver,
  GoogleAuthProvider, signInWithPopup, onAuthStateChanged, signOut}
  from "https://www.gstatic.com/firebasejs/12.6.0/firebase-auth.js";
import {getFirestore, doc, onSnapshot, setDoc, arrayUnion, arrayRemove}
  from "https://www.gstatic.com/firebasejs/12.6.0/firebase-firestore.js";

export function connect({project, apiKey}, guest, show) {
  const app = initializeApp({projectId: project, apiKey, authDomain: project + ".firebaseapp.com"});
  const auth = initializeAuth(app, {persistence: browserSessionPersistence,
    popupRedirectResolver: browserPopupRedirectResolver});
  const db = getFirestore(app);
  const login = document.getElementById("login");
  const copy = document.getElementById("importStars");
  const status = document.getElementById("syncStatus");
  let stop, ref, ready, missing = [];

  const message = text => { status.textContent = text; };

  login.onclick = async () => {
    login.disabled = true;
    try {
      if (auth.currentUser) await signOut(auth);
      else await signInWithPopup(auth, new GoogleAuthProvider());
    } catch (e) {
      message(auth.currentUser ? "Sign-out failed. Try again." :
        e.code === "auth/popup-blocked" ? "Allow pop-ups to sign in." :
        "Still signed out. Stars stay in this browser.");
    } finally { login.disabled = false; }
  };

  onAuthStateChanged(auth, user => {
    stop?.();
    ready = false;
    ref = null;
    copy.hidden = true;
    login.disabled = false;
    login.textContent = user ? "Sign out" : "Sign in with Google";
    if (!user) {
      show(null);
      message("Sign in to sync stars across devices.");
      return;
    }
    show([]);
    message("Loading your stars…");
    const source = ref = doc(db, "savedJobs", user.uid);
    stop = onSnapshot(source, {includeMetadataChanges: true}, snapshot => {
      if (source !== ref) return;
      const keys = new Set(snapshot.data()?.keys || []);
      ready = !snapshot.metadata.fromCache;
      missing = [...guest].filter(key => !keys.has(key));
      copy.hidden = !ready || !missing.length;
      copy.textContent = "Copy browser stars (" + missing.length + ")";
      message((user.email || "Signed in") + " · " + (!ready ? "Waiting for connection" :
        snapshot.metadata.hasPendingWrites ? "Saving…" : "Stars synced"));
      show([...keys]);
    }, () => {
      if (source !== ref) return;
      ready = false;
      copy.hidden = true;
      message("Can't load stars. Reload to retry or sign out.");
    });
  });

  async function write(action) {
    const source = ref;
    if (!ready) return message("Sync unavailable. Reconnect or reload before saving.");
    try { await action(); }
    catch {
      if (source === ref) message("Couldn't save this change. Please try again.");
    }
  }
  // Firestore applies each change against the current server list, even across devices.
  const change = operation => write(() => setDoc(ref, {keys: operation}, {merge: true}));
  copy.onclick = () => {
    if (missing.length) return change(arrayUnion(...missing));
  };
  return {
    toggle(key, on) {
      return change(on ? arrayRemove(key) : arrayUnion(key));
    }
  };
}
