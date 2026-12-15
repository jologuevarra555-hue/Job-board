# Current Development Checkpoint

**Project:** Job Finder  
**Phase:** 3R — Cinematic Refinement  
**Milestone:** P1.2 — 2.5D Camera Tilt  
**Checkpoint source:** Claude Code's local development report, November 9, 2026  
**Status:** Implemented and backed up on GitHub; testing and user acceptance pending

## 1. Current development state

**Milestone:** P1.2 — 2.5D Camera Tilt  
**Status:** Implemented and backed up on GitHub; testing and user acceptance pending.

- **Branch:** `phase-p12-tilt`
    
- **Commit:** `420cfa208956bec8e7a2637fb69bc4e1f93561e1`
    
- **Base:** `c3c98c5` — accepted P1.1 revision
    
- **Files committed:** 7
    
- **Pull request:** None opened
    
- **GitHub Actions:** No PR-triggered runs associated with the backup
    
- **Merge:** Not merged
    
- **Final approval:** Not granted
    

The P1.2 implementation was originally developed in Claude's separate cloud environment at `/home/claude/jf-p12`. It has now been committed and pushed to GitHub.

The implementation is safely backed up, but its known streak/approach failures and outstanding acceptance criteria remain unresolved.

**Next action:** Prepare an isolated Windows Chrome review of commit `420cfa2`, without altering the application’s main branch or starting CI.

## 2. Implemented P1.2 features

- Depth-based 2.5D camera projection and inverse projection in `ui/camera25d.js`.
    
- Camera remains flat during the Universe and P1.1 approach sequence.
    
- Perspective rises during constellation unfolding and remains tilted at job level.
    
- Reversible transitions supporting interruption.
    
- Perspective-aware clicks, hover, zoom, drag, pinch, keyboard controls and effects.
    
- Match rings rendered as floor ellipses while labels remain screen-facing.
    
- Shared constellation star-size scaling that preserves match ranking.
    
- Flat rendering preserved when tilt is disabled.
    
- View menu with on/off switch, live 0–55° slider and 52° default.
    
- Camera settings remain separate from Saved jobs and user profiles.
    

## 3. Reported local test results

|Test suite|Result|
|---|---|
|Python|834/834 passed|
|Job list|685 checks, 0 failed|
|Explore|530/530 passed|
|Universe|558/563 passed|
|New tilt checks T1–T18|T16 fails at 1.25× and 1.5× display scale|

Other reported measurements:

- Cursor-centred zoom remains within 0.2 px.
    
- Visible stars remain clickable.
    
- Match order is preserved.
    
- Slider drift is 0 px.
    
- Tilt disabled matches P1.1.
    
- Drawing-time median during tilt is 0.7–1.0 ms.
    

These are reported local results, not independent verification or CI acceptance.

## 4. Unresolved P1.1 regression checks

Three previously accepted streak/approach checks fail when tilt is enabled:

|Check|Result|Limit|
|---|---|---|
|S5 — Streak direction|5.3%|4%|
|S6 — Reverse zoom streak direction|8.6%|3%|
|A5 — Single-frame movement|20.8 px|20 px|

Claude attributes these failures to approximately eight frames during which the camera angle changes.

At steady tilt, reported streak-direction error is approximately 0–1.4%. With tilt disabled, P1.1 checks retain their accepted results.

S3 also fails on the accepted `c3c98c5` baseline during the current machine's testing and should be investigated separately.

**No decision has been approved regarding these failures.**

Options under consideration:

- A. Evaluate changing-angle frames separately with a duration limit.
    
- B. Briefly fade streaks while the angle changes.
    
- C. Preserve the behavior as a documented limitation for P1.8–P1.9.
    

Windows Chrome visual review is pending.

## 5. Other unresolved acceptance criteria

**Tilt speed**

- Original proposal: no more than 3° per frame.
    
- Current check: 6° per frame.
    
- Reported fast-scroll measurement: 4.3° per frame.
    
- Changing the implementation may affect accepted P1.1 approach timing.
    

**Frame timing — T16**

- Original proposal: 95% of frame intervals below 25 ms.
    
- Current test uses flat-view performance as a comparison baseline.
    
- On the tested machine at 1.5× scale, even the flat baseline reports 95% of frames below 36 ms.
    

Neither acceptance-criteria deviation has been approved.

## 6. Known visual limitations

- Overview map trapezoid clipping at its edge.
    
- Existing P1.1 edge-tail popping remains.
    

These are not recorded as resolved.

## 7. Files affected by local implementation

- `ui/camera25d.js` — new
    
- `ui/universe.js`
    
- `ui/universe-fx.js`
    
- `ui/universe.html`
    
- `ui/universe.css`
    
- `e2e/universe_checks.py`
    
- `tests/test_ui_universe.py`
    

Claude reports that protected directories, private data and GitHub workflows are unchanged.

## 8. Pending user decisions

- Select an approach for the changing-angle streak failures.
    
- Evaluate the tilt-speed and frame-timing acceptance criteria.
    
- Review the implementation visually in Windows Chrome.
    
- P1.2 has been committed and pushed as `420cfa2`. Windows Chrome review remains pending. Any further code changes, pull requests or GitHub Actions runs require separate approval.
    
- Approve any later draft PR or GitHub Actions run separately.
    

Claude has proposed a single Chrome-only draft-PR Actions run, estimated at approximately 40 billed minutes. This has not been authorized.

## 9. Next development checkpoint

Before any new implementation:

1. Confirm the local branch and working-tree state.
    
2. Review relevant P1.2 screenshots and test evidence.
    
3. Obtain user decisions on unresolved behavior.
    
4. Do not commit, push, open PRs, merge or trigger CI without explicit approval.
    

**Important:** This checkpoint is documentation only. It does not authorize Claude Code or Codex to execute development work.

## 10. Related roadmap

[[Development Roadmap]]

[[Project Rules and Approved Decisions]]