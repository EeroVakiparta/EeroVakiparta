# Profile stats images

`build_stats.py` reads my GitHub data and draws the charts shown on the profile
into `assets/`, each in a light and a dark version.

## Update now

```powershell
./scripts/update.ps1
```

This redraws the images with the `gh` login on this computer, commits and pushes.

## Update every week

`.github/workflows/stats.yml` runs on Mondays. It needs the repository secret
`STATS_TOKEN`: a fine-grained personal access token with read-only "Contents" and
"Metadata" on all repositories. Without the secret the job does nothing.

A fine-grained token sees only my own repositories, so two numbers can come out
lower than from the local run: contributions and merged pull requests made in
organisations' private repositories.

## Change something

- **Leave a repository out** of the language share and the commit clock: add its
  name to `EXCLUDE_REPOS`.
- **Leave a repository out of the hour-of-day chart only**, because a scheduled job
  commits there under my name: add it to `CLOCK_EXCLUDE`.
- **Add a chart**: write a function like `overview`, `activity` or `habits`, add it
  to `CHARTS`, and add a `<picture>` block for it to the profile `README.md`.
- **Colours and width**: `THEMES` and `WIDTH` at the top of the script.

## What is counted

- Contributions come from GitHub's contribution calendar: commits, pull requests,
  issues and reviews, private work included.
- Languages are GitHub's own per-repository language sizes, summed over my own
  repositories, forks left out, for the languages the script is set to count
  (`SKIP_LANGUAGES`).
- The hour-of-day chart counts commits I authored on the default branch of my own
  repositories, in Finnish time.
