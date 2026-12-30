"""Load the passages of a knowledge node as LangChain documents, checking their digests.

The format is read with the ``agentic-system-core`` package (link set, chunk file,
digests, guarded HTTP). This module adds the per-passage checks and the mapping to
``Document``. Rule numbers (AGSC-06-xx) are those of the AgenticSystemCore specification.
"""

from __future__ import annotations

import hashlib
import os
import warnings
from collections.abc import Iterator
from typing import Any, Literal
from urllib.parse import urlsplit

from agentic_system_core import net
from agentic_system_core.reader import (
    DiscoveryDocument,
    DiscoveryError,
    Link,
    digest_of,
    local_path_for,
    read_chunks,
)
from agentic_system_core.urls import resolve
from langchain_core.document_loaders import BaseLoader
from langchain_core.documents import Document

_LINKSET_PATH = "/.well-known/knowledge-linkset"
_LOOPBACK = ("localhost", "127.0.0.1", "::1")


class DigestMismatchError(ValueError):
    """What the node serves does not match a digest, identifier or count it declares."""


class AGSCLoader(BaseLoader):
    """One ``Document`` per passage of an AgenticSystemCore knowledge node.

    ``source`` is the node's base URL (``https://...``; plain ``http`` only for
    localhost) or the folder a node was built into.

    ``on_mismatch="raise"`` (default) raises ``DigestMismatchError``. ``"skip"`` warns,
    leaves out each passage that fails its own check, and goes on.
    """

    def __init__(
        self,
        source: str | os.PathLike[str],
        *,
        on_mismatch: Literal["raise", "skip"] = "raise",
    ) -> None:
        if on_mismatch not in ("raise", "skip"):
            raise ValueError("on_mismatch must be 'raise' or 'skip'")
        self.source = os.fspath(source)
        self.on_mismatch = on_mismatch
        self._remote = self.source.startswith(("https://", "http://"))

    def lazy_load(self) -> Iterator[Document]:
        document, linkset_url = self._linkset()
        link = document.surfaces().get("chunks")
        if link is None:
            raise DiscoveryError("this node declares no chunk export (surface 'chunks')")
        ids: list[str] = []
        for record in self._records(document, link):
            ids.append(str(record.get("id")) if isinstance(record, dict) else "")
            if _is_intact(record):
                yield _to_document(record, linkset_url)
            else:
                self._mismatch(f"passage {ids[-1][:16]} fails its digest or identifier check")
        self._check_set(link, ids)

    def _linkset(self) -> tuple[DiscoveryDocument, str]:
        if not self._remote:
            path = os.path.join(self.source, *_LINKSET_PATH.split("/"))
            document = DiscoveryDocument.from_path(path)
            return document, document.wellknown_url
        url = self.source.rstrip("/") + _LINKSET_PATH
        return DiscoveryDocument.from_bytes(self._get(url, net.MAX_BYTES)), url

    def _records(self, document: DiscoveryDocument, link: Link) -> Iterator[Any]:
        data = self._target(document, link.href)
        # A node below format 1.1 may state no digest for the file (AGSC-06-44).
        if "digest" in link.attributes and not link.verify(data):
            self._mismatch("the chunk file does not match the digest in the link set")
        records = read_chunks(data)
        if isinstance(records, list):
            yield from records
            return
        for shard in records["shards"]:  # above 500 items (AGSC-06-31)
            href = resolve(document.anchor, shard)
            yield from read_chunks(self._target(document, href))

    def _target(self, document: DiscoveryDocument, href: str) -> bytes:
        """The bytes of a file of this node. Other origins are never read."""
        target, anchor = urlsplit(href), urlsplit(document.anchor)
        if (target.scheme, target.netloc) != (anchor.scheme, anchor.netloc):
            raise DiscoveryError(f"{href} is not on the node {document.anchor}")
        if self._remote:
            return self._get(self.source.rstrip("/") + target.path, net.TARGET_MAX_BYTES)
        path = local_path_for(document, href, self.source)
        if path is None:
            raise DiscoveryError(f"{href} points outside the folder {self.source}")
        with open(path, "rb") as handle:
            return handle.read()

    def _get(self, url: str, cap: int) -> bytes:
        loopback = urlsplit(self.source).hostname in _LOOPBACK
        body: bytes = net.fetch(url, dev=loopback, cap=cap)[2]
        return body

    def _check_set(self, link: Link, ids: list[str]) -> None:
        """Find passages added, dropped or moved: line count and id set (AGSC-06-44)."""
        count = link.attribute("agsc-chunk-count")
        if count is not None and count != str(len(ids)):
            self._mismatch(f"the node declares {count} passages, {len(ids)} were served")
        chunk_set = link.attribute("agsc-chunk-set")
        served = digest_of("".join(f"{i}\n" for i in ids).encode())
        if chunk_set is not None and chunk_set != served:
            self._mismatch("the passage identifiers do not match the node's chunk set")

    def _mismatch(self, message: str) -> None:
        if self.on_mismatch == "raise":
            raise DigestMismatchError(message)
        warnings.warn(f"{self.source}: {message}", stacklevel=3)


def _is_intact(record: Any) -> bool:
    """The text matches its digest, and the id matches the address (AGSC-06-28, -29)."""
    try:
        address = f"{record['iri']}\0{record['section']}\0{record['ordinal']}"
        return bool(
            _sha256(record["text"]) == record["digest"]
            and _sha256(address) == record["id"]
            and record["item"]
            and record["license"]
        )
    except (KeyError, TypeError, AttributeError, UnicodeError):
        return False


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _to_document(record: dict[str, Any], linkset_url: str) -> Document:
    metadata = {
        "source": f"{record['iri']}#chunk-{record['id'][:16]}",
        "item": record["item"],
        "chunk_id": record["id"],
        "digest": record["digest"],
        "linkset": linkset_url,
        "license": record["license"],
    }
    if "license_url" in record:
        metadata["license_url"] = record["license_url"]
    return Document(page_content=record["text"], metadata=metadata, id=record["id"])
