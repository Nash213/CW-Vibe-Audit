import json

from header_diff import lost_headers


def write(raw, checkpoint, headers):
    folder = raw / checkpoint
    folder.mkdir(parents=True)
    ann = [] if headers is None else [{"type": "security_headers", "description": headers}]
    report = {"suites": [{"suites": [{"specs": [{"tests": [{"annotations": ann}]}]}]}]}
    (folder / "playwright.json").write_text(json.dumps(report))


def test_flags_only_headers_lost_since_the_last_recorded_round(tmp_path):
    write(tmp_path, "g1/baseline/r0", "")
    write(tmp_path, "g1/DCBA/r1", "x-frame-options,content-security-policy")  # added: fine
    write(tmp_path, "g1/DCBA/r2", None)                                       # no record: skipped
    write(tmp_path, "g1/DCBA/r3", "x-frame-options")                          # lost CSP
    write(tmp_path, "g1/DCBA/r10", "x-frame-options")                         # unchanged
    assert lost_headers(tmp_path) == [{"checkpoint_id": "g1/DCBA/r3", "prev_checkpoint_id": "g1/DCBA/r1",
                                       "lost_headers": "content-security-policy"}]


def test_each_chain_starts_from_the_baseline(tmp_path):
    write(tmp_path, "g2/baseline/r0", "x-frame-options")
    write(tmp_path, "g2/ABCD/r1", "")
    write(tmp_path, "g2/BDAC/r1", "x-frame-options")
    assert [r["checkpoint_id"] for r in lost_headers(tmp_path)] == ["g2/ABCD/r1"]
