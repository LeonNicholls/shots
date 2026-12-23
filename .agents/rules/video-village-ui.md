---
trigger: glob
globs: "src/village/**"
---

# Web Dashboard (Video Village UI)

- **No Native Thread-Blocking Dialogs:** Do not use native blocking dialogs (`alert`, `confirm`, `prompt`) for active UI operations like camera override selection or regeneration triggers. Native confirmations are blocked silently if a user checkmarks browser popup suppression or blocks alerts, causing clicks to fail silently. Build overlays or trigger operations promptlessly for a fast, responsive "director deck" workflow.
- **Incremental In-Place DOM Updates:** When updating the UI from Server-Sent Events (SSE), reconcile existing DOM elements using unique IDs (`shot-card-${shot.shot_id}`) instead of rebuilding the parent grid container (`grid.innerHTML = ''`). This prevents jarred layout reflows and flickering preview cards.
- **Modification-Time-Based Cache Busting:** Check file modification timestamps (`mtimeMs` from `fs.statSync`) on the server and propagate them as `media_mtime` to the client. Only reload image/video elements (appending a cache-buster query string `&cb=${Date.now()}`) when the file modification time changes on disk, ensuring instant preview refreshes upon job completion.
- **Persistent Server Jobs Registry:** Store active and historical background processes in a local JSON registry (`server_jobs.json`) and write stdout/stderr logs chunk-by-chunk to `.log` files on disk. Restore these registries on server startup so the logs and status states survive server restarts.
