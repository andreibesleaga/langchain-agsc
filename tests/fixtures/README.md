# Test fixture

`node/` holds the two files the loader reads (`.well-known/knowledge-linkset`, `chunks.jsonl`),
copied unchanged from a build of the two notes in `notes/` by the npm engine
`agentic-system-core@1.1.1`. Do not edit them by hand: every digest would break.

To rebuild: run `agsc init` in a copy of `notes/`; in `agsc.config.json` set `site.base` to
`https://node.example/`, `bundle.operator` to `human:example`, and `bundle.license_prose` /
`bundle.license_url` to CC0-1.0; set the same base and operator in `content/`; add
`.well-known/security.txt`; run `SOURCE_DATE_EPOCH=1798329600 agsc build`; copy the two files
from `www/`.
