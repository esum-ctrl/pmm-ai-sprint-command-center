# PMM AI Sprint — Command Center

Live dashboard for Evelyn Sum's PMM AI Sprint at Justworks.
Hosted on GitHub Pages → auto-refreshes every Monday 8am ET + Friday 11am ET.

## Setup (one-time)

1. Go to **Settings → Secrets → Actions** and add:
   - `ASANA_TOKEN` — your Asana personal access token (get it at asana.com/0/my-profile/apps)
   - `ANTHROPIC_API_KEY` — your Anthropic API key

2. Go to **Settings → Pages** and set:
   - Source: **Deploy from a branch**
   - Branch: `main` / folder: `/docs`

Live URL: `https://esum-ctrl.github.io/pmm-ai-sprint-command-center/`

## Manual refresh

Go to **Actions → Rebuild Command Center → Run workflow**.
