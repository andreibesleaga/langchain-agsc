"""Offline tests: the fixture node, read from disk and from a stub server on localhost."""

import json
import shutil
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from agentic_system_core.reader import DiscoveryError, digest_of
from langchain_core.document_loaders import BaseLoader

from langchain_agsc import AGSCLoader, DigestMismatchError

FIXTURE = Path(__file__).parent / "fixtures" / "node"
LINKSET = ".well-known/knowledge-linkset"


@pytest.fixture
def node(tmp_path):
    return Path(shutil.copytree(FIXTURE, tmp_path / "node"))


@pytest.fixture
def server(node):
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(node)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


def lines(node):
    return [json.loads(x) for x in (node / "chunks.jsonl").read_text("utf-8").split("\n") if x]


def write_lines(path, records):
    text = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in records)
    path.write_bytes(text.encode("utf-8"))


def edit_chunks_link(node, change):
    document = json.loads((node / LINKSET).read_text("utf-8"))
    surfaces = document["linkset"][0]["https://w3id.org/agentic-system-core/rel#surface"]
    change(next(s for s in surfaces if s["agsc-surface"] == ["chunks"]))
    (node / LINKSET).write_text(json.dumps(document), "utf-8")


def redigest(node):
    """Make the file digest true again, to reach the checks behind it."""
    data = (node / "chunks.jsonl").read_bytes()
    edit_chunks_link(node, lambda link: link.update(digest=[digest_of(data)]))


def test_one_document_per_passage_with_metadata():
    docs = AGSCLoader(FIXTURE).load()
    assert isinstance(AGSCLoader(FIXTURE), BaseLoader)
    assert [d.metadata["item"] for d in docs] == ["alpha", "alpha", "beta"]
    first = docs[0]
    assert first.page_content == "# Alpha\n\nAlpha is the first note.\n"
    assert first.id == first.metadata["chunk_id"]
    assert first.metadata == {
        "source": "https://node.example/concepts/alpha/#chunk-" + first.id[:16],
        "item": "alpha",
        "chunk_id": first.id,
        "digest": "e2f956b59b43d2e4a07342dfa15b75f1ad711fc61b6178711b213b7f86cef194",
        "linkset": "https://node.example/" + LINKSET,
        "license": "CC0-1.0",
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
    }


def test_http_gives_the_same_passages(server):
    remote = AGSCLoader(server + "/").load()
    local = AGSCLoader(FIXTURE).load()
    assert [d.page_content for d in remote] == [d.page_content for d in local]
    assert remote[0].metadata["linkset"] == f"{server}/{LINKSET}"


def test_lazy_load_is_an_iterator():
    iterator = AGSCLoader(FIXTURE).lazy_load()
    assert next(iterator).metadata["item"] == "alpha"


def tamper(node):
    path = node / "chunks.jsonl"
    path.write_bytes(path.read_bytes().replace(b"Beta links nothing.", b"Beta links EVERYTHING."))


def test_tampered_passage_fails(node):
    tamper(node)
    with pytest.raises(DigestMismatchError, match="chunk file"):
        AGSCLoader(node).load()


def test_tampered_passage_fails_even_if_the_file_digest_was_updated(node):
    tamper(node)
    redigest(node)
    with pytest.raises(DigestMismatchError, match="passage 55337ad4bd160955"):
        AGSCLoader(node).load()


def test_skip_leaves_out_only_the_tampered_passage(node):
    tamper(node)
    with pytest.warns(UserWarning) as seen:
        docs = AGSCLoader(node, on_mismatch="skip").load()
    assert [d.metadata["item"] for d in docs] == ["alpha", "alpha"]
    assert len(seen) == 2  # the file, then the passage


def test_changed_address_fails(node):
    records = lines(node)
    records[0]["iri"] = "https://node.example/concepts/other/"
    write_lines(node / "chunks.jsonl", records)
    redigest(node)
    with pytest.raises(DigestMismatchError, match="identifier"):
        AGSCLoader(node).load()


def test_dropped_passage_fails(node):
    write_lines(node / "chunks.jsonl", lines(node)[:-1])
    redigest(node)
    with pytest.raises(DigestMismatchError, match="declares 3 passages"):
        AGSCLoader(node).load()


def shard(node):
    records = lines(node)
    write_lines(node / "chunks-01.jsonl", records[:2])
    write_lines(node / "chunks-02.jsonl", records[2:])
    manifest = {"lines_total": 3, "shards": ["/chunks-01.jsonl", "/chunks-02.jsonl"]}
    (node / "chunks.jsonl").write_text(json.dumps(manifest, separators=(",", ":")) + "\n", "utf-8")
    redigest(node)


def test_sharded_export(node, server):
    shard(node)
    assert len(AGSCLoader(node).load()) == 3
    assert len(AGSCLoader(server).load()) == 3


def test_file_on_another_origin_is_not_read(node):
    edit_chunks_link(node, lambda link: link.update(href="https://other.example/chunks.jsonl"))
    with pytest.raises(DiscoveryError, match="not on the node"):
        AGSCLoader(node).load()


def test_path_outside_the_folder_is_not_read(node):
    edit_chunks_link(node, lambda link: link.update(href="https://node.example/%2e%2e/secret"))
    with pytest.raises(DiscoveryError, match="outside the folder"):
        AGSCLoader(node).load()


def test_node_without_chunk_export(node):
    edit_chunks_link(node, lambda link: link.update({"agsc-surface": ["other"]}))
    with pytest.raises(DiscoveryError, match="no chunk export"):
        AGSCLoader(node).load()


def test_unknown_option():
    with pytest.raises(ValueError, match="on_mismatch"):
        AGSCLoader(FIXTURE, on_mismatch="ignore")
