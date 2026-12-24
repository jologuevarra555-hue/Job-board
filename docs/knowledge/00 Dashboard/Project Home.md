# Job Finder — Project Home

## Project overview

Job Finder is a web application that collects job postings from multiple employers and presents them through traditional job listings and an interactive cinematic Universe interface.

## Main goals

- Help users discover relevant employment opportunities.
    
- Organize jobs by employer, department, match strength, and deadlines.
    
- Create an immersive Universe experience with constellations and interactive job stars.
    
- Develop evidence-based career profiles and job matching.
    
- Preserve accurate job data and reliable deadline calculations.
    

## Status update, 2026-12-14: job board only

**The owner's decision (2026-12-14):** for now, Job Finder's one job is to bring jobs from many employers' sites into one
place. The fit features are scrapped and removed from `main`: the fit list (good fit / possible fit / gaps), Radar and
Horizon, the Universe, the matcher and the profile. They remain in the git history (and the camera-tilt work on the
branch `phase-p12-tilt`) if they are ever wanted again.

- The app is the **job board**: every open job from every employer, with its full posting text, search and filters,
  published to GitHub Pages after every collection and opened with the passkey.
- **Employers:** Government of Alberta, City of Edmonton, City of Calgary, Vancouver Police (civilian), Bissell Centre,
  Strathcona County, City of Beaumont, City of Grande Prairie; added 2026-12-14: CFSEU-BC (civilian jobs), Legislative
  Assembly of Alberta, CAMH (Toronto) and GC Jobs (all Government of Canada jobs open to the public). Alberta Health
  Services has a reader but is paused: its site refuses the collector (HTTP 403). civicjobs.ca (which re-posts other
  employers' jobs; the owner wants the original employer's copy kept when both exist) is not added yet: it sits behind
  a Cloudflare robot check.
- **City of Grande Prairie** postings are read with Scrapling first; Firecrawl is only the last resort.
- **Checks:** unit tests before every merge; one quick browser check of the job board after app changes. The old
  browser checks of the removed screens are gone.
- The sections below (Universe, P1.2, Phase 3R) describe the earlier plan and are kept as history.

## Status update, 2026-12-13

- **One repository.** The knowledge notes (this folder) and the Universe screen from `job-finder-explore` now live in
  `Job-finder`. The two old repositories can be archived.
- **P1.1 (accepted) is in `main`.** The Universe is the home page; the job list is at `/list` (Codespace) or `list.html`
  (published site); Radar and Horizon are at `/explore?classic` or `classic.html`.
- **P1.2 (2.5D camera tilt) is not merged.** It stays on the branch `phase-p12-tilt` (commit `420cfa2`), not accepted,
  with known failing checks, as recorded in the checkpoint.
- **No Codespace needed.** The *Publish site* workflow publishes the app to GitHub Pages after every job collection,
  with your matches locked by your passkey (see the README).
- **Job collection restored** (it had stopped on 2026-11-30 after a posting tripped the matcher's self-checks).

## Current development

**Active development:** Phase 3R — Cinematic refinement.

**Current focus:** P1.2 — 2.5D Camera Tilt.

**Previously accepted:** P1.1 — Cinematic Approach.

**Important:** Verify the latest GitHub branch, PR and test results before treating any milestone as complete.

## Development responsibilities

- **Claude Code:** Primary implementation agent for cinematic interface and visual refinement.
    
- **Codex:** Engineering review, debugging, testing and backend support.
    
- **ChatGPT:** Product planning, feature refinement and independent review.
    
- **GitHub:** Source of truth for application code, pull requests and test results.
    
- **Obsidian:** Shared knowledge base for project plans, decisions and documentation.
    

## Project rules

- Do not modify the application without explicit approval.
    
- Do not merge pull requests without approval.
    
- Avoid unnecessary GitHub Actions runs.
    
- Keep experimental work on separate branches.
    
- Preserve existing job collection, matching and filtering functionality unless explicitly authorized.
    
- Keep personal profiles, credentials and sensitive data out of the knowledge repository.
    
- Treat documentation as context, not permission to execute changes.