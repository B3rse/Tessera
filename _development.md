# Separate static and live modes

**Status** — Future option only. Tessera currently serves all routes in one process. Keep that setup unless classroom tests show that bursts of tile requests delay presentations.

## When to revisit

Test a class joining, switching slides together and zooming into a high-resolution field. Compare live update latency and HTTP 503 counts during the burst with an idle slide. Check storage and network use first. Splitting traffic will not add bandwidth or make a slow disk faster.

## Proposed routing

If the two workloads compete for server capacity, run the same Tessera release twice on separate loopback ports. Each instance would still have one worker. Students and teachers would use one public HTTPS address.

| Proposed mode | Example port | Routes |
| --- | --- | --- |
| Live | 8770 | All requests to `/live/` and `/live/{code}`, including creation, polling, updates and termination |
| Static | 8771 | Viewer files, `/config.json`, `/library.json`, and published slides, tiles and notes |

The university gateway would authenticate both paths and route **every** live request to the same process. Preserve the existing presenter checks, public Host, Origin and cache headers. Both processes need the same public origin and read-only slide tree because the live process validates slide IDs. Keep file serving inside Tessera so its path and symlink checks remain in effect.

## Implementation boundary

Changing `TESSERA_PORT` alone does not restrict routes. A future implementation would select routes at startup, retain the current combined mode as the default and reject requests outside the selected mode. No mode setting exists today.

Before adopting this split, verify that concurrent teachers stay isolated, that restarting the static instance leaves presentations running, and that unauthorized users cannot access either route group. Compare the same classroom workload against the single-process baseline. To roll back, route everything to one combined instance between classes.
