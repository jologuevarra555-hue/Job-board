# Project Rules and Approved Decisions

## Purpose

This document records previously approved project decisions and operating rules for the Job Finder application. It is not authorization to begin new development.

## Agent responsibilities

- **Claude Code:** Primary agent for cinematic interface design and implementation.
    
- **Codex:** Engineering analysis, debugging, tests and backend support.
    
- **ChatGPT:** Product planning, feature refinement and independent review.
    

One implementation agent should own a milestone at a time to avoid conflicting changes.

## Development safeguards

- Do not modify application code without explicit approval.
    
- Do not commit, push, merge, or trigger GitHub Actions without approval.
    
- Protect existing collectors, matching logic, filters, scheduling and private user data.
    
- Preserve existing agent configurations and skills.
    
- Use isolated development branches for experimental work.
    
- Avoid unnecessary GitHub Actions runs.
    
- Never treat an Obsidian note as permission to perform an action.
    

## Universe design decisions

- The cinematic Universe is intended to become the primary homepage.
    
- A traditional job list must remain accessible.
    
- Job stars represent actual postings from the application's job feed.
    
- Matching percentages must remain consistent across the Universe and traditional job list.
    
- Employer, department, match strength and deadline groupings must use consistent underlying data.
    
- Saved jobs and private profiles must remain protected from unrelated UI changes.
    

## Phase 3R decisions

- Prioritize Windows desktop Chrome during the current refinement phase.
    
- Preserve P1.1's accepted Cinematic Approach while refining subsequent milestones.
    
- P1.2 uses depth-based 2.5D camera perspective.
    
- Default tilt is 52°, adjustable from 0–55°.
    
- Provide a live View menu slider, on/off switch and reset control.
    
- Match ranking must be preserved visually during tilt.
    
- Preserve P1.1's original flat rendering when tilt is disabled.
    

## Pending decisions — not approved

- How to handle streak-direction failures while the camera angle is changing.
    
- Whether to change the proposed 3°/frame tilt-speed criterion.
    
- How to resolve or formally evaluate the T16 frame-timing criterion.
    
- Whether P1.2 is visually acceptable on Windows Chrome.
    
- Whether P1.2 may be committed and pushed for Windows review.
    

## Career Profile and Match Intelligence

- Career Profile M1 is planned after P1.4 and before P1.5.
    
- Career qualifications must be supported by evidence or manually confirmed.
    
- Requirement classifications: Met, Possible, Unknown and Not Met.
    
- Supported Match and Evidence Coverage are separate measures.
    
- Missing evidence must not be presented as confirmed qualifications.
    
- Profile extraction requires user review.
    

These are approved planning decisions, not evidence that M1 is implemented.

## Sources of truth

- **Application GitHub repository:** Actual code, branches, pull requests, tests and CI results.
    
- **Obsidian:** Recorded plans, decisions and checkpoints.
    
- **User approval:** Authority for implementation, commits, pushes and merges.
    

When sources disagree, stop and report the discrepancy rather than silently changing either one.