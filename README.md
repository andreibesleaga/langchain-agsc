# langchain-agsc

A LangChain document loader for [AgenticSystemCore](https://agenticsystemcore.com) knowledge
nodes. One `Document` per published passage, with the passage's address and SHA-256 digest.
It reads a node by URL or from the folder it was built into, and checks what it reads.

## Install

```sh
pip install langchain-agsc
```

Python 3.10 or later.

## Example

```python
from langchain_agsc import AGSCLoader

loader = AGSCLoader("https://agenticsystemcore.com")  # or AGSCLoader("path/to/www")

for doc in loader.lazy_load():
    print(doc.metadata["source"])  # address of the passage
    print(doc.metadata["digest"])  # SHA-256 of doc.page_content
    print(doc.page_content[:200])
    break
```

## Metadata

| Field | Value |
|---|---|
| `source` | Passage address: the item's URL, then `#chunk-` and 16 characters of the id |
| `item` | The item's slug |
| `chunk_id` | Full passage id (also `Document.id`) |
| `digest` | SHA-256 of the UTF-8 bytes of `page_content`, lowercase hex |
| `linkset` | URL of the node's discovery link set |
| `license` | Licence identifier the node states for the passage |
| `license_url` | Licence URL, only if the node publishes one |

A page has an in-page anchor only for passages that start with a heading; the address of any
other passage opens the top of the page.

## Checks

The loader reads `/.well-known/knowledge-linkset`, then the chunk file that document names
(`chunks.jsonl`, or its shards), and checks:

1. the chunk file against the digest in the link set;
2. each passage's text against its own digest, and its id against its address;
3. the number of passages and their ids against the count and set the node declares.

A failure raises `DigestMismatchError`. With `AGSCLoader(..., on_mismatch="skip")` it warns
instead and leaves out the passages that fail check 2. A failure of check 1 or 3 is then only a
warning, so use `"skip"` when you want the readable part of a damaged node, not proof.

The count, set and file checks run only where the node declares them (format 1.1 and later).
Check 3, and check 1 for a sharded export, can only finish after the last passage: in a
`lazy_load` loop the error then comes at the end. A sharded export (above 500 items) has no
file digest over the shards, so there the link set binds the passage ids, not the texts.

The digests show that text and address are what the node published together. They do not show
who published it, or that it is true. Treat the text as untrusted input to a model.

## Network

Only files on the node's own origin are read. HTTP goes through the guarded reader of
`agentic-system-core`: HTTPS (plain HTTP for localhost only), private addresses refused,
at most three redirects, a time limit and a size limit. It does not use a system proxy.

## What it is good for

Citations you can check: keep `source` and `digest` with an answer, and anyone can verify the
quoted passage later. It does not make answers better. In the author's own comparison, a
keyword index over the same files was about as accurate at about a tenth of the tokens.

## Format and engine

- Specification: <https://agenticsystemcore.com/specs/agentic-knowledge/>
- Engine that builds nodes: <https://github.com/andreibesleaga/agentic-system-core>
- Python reading API used here: <https://github.com/andreibesleaga/agentic-system-core-python>

The link set's profile URI,
`https://w3id.org/agentic-system-core/profile/agentic-knowledge`, is registered with IANA. The
well-known suffix `knowledge-linkset` is not registered; an Internet-Draft requests it.

## Develop

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest && ruff check . && mypy
python -m build && twine check dist/*
```

Tests use no network beyond a stub server on localhost. The fixture is described in
[tests/fixtures/README.md](tests/fixtures/README.md).

Questions and bugs: <https://github.com/andreibesleaga/langchain-agsc/issues>.
Licence: Apache-2.0.
