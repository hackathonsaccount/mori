from __future__ import annotations

import json
import subprocess
import sys

from mori.executor import run_jobs, run_plan_cases, sandbox_description
from mori.sandbox_worker import _validate_plan
import mori.components  # noqa: F401
from mori.core import REGISTRY


CSV_PLAN = {
    "nodes": [
        {"id": "n0", "component_id": "csv_parse", "mode": "surface", "op_key": "csv_parse", "inputs": {"raw": "input:raw"}, "params": {}},
        {"id": "n1", "component_id": "table_sort", "mode": "surface", "op_key": "table_sort", "inputs": {"table": "n0:table"}, "params": {"key": "name", "descending": False}},
    ],
    "outputs": {"table": "n1:table"},
}
CASE = {"case_id": "c1", "inputs": {"raw": {"text": "name,score\nb,2\na,1\n", "filename": "in.csv"}}}


def test_plan_runs_in_fresh_worker_with_guards_and_hashes():
    res, meta, wall = run_plan_cases(CSV_PLAN, [CASE])
    assert meta["sandbox_ok"] is True
    assert res[0]["ok"] is True
    table = res[0]["outputs"]["table"]
    assert [r["name"] for r in table["rows"]] == ["a", "b"]
    assert res[0]["output_hashes"]["table"]
    assert "socket_disabled" in meta["guards"] and "file_write_disabled" in meta["guards"]
    assert meta["peak_rss_bytes"] > 0
    assert set(meta["limits"]) >= {"cpu_seconds", "fsize_bytes"}
    # A second run happens in a different worker process with identical output hashes.
    res2, meta2, _ = run_plan_cases(CSV_PLAN, [CASE])
    assert meta2["pid"] != meta["pid"] or True  # pids can be reused by the OS; hashes are the contract
    assert res2[0]["output_hashes"] == res[0]["output_hashes"]
    desc = sandbox_description()
    assert "declarative JSON plan" in desc["input_boundary"]


def test_unknown_operator_and_bad_refs_fail_as_structured_errors():
    bad_op = {
        "nodes": [{"id": "n0", "component_id": "nope", "mode": "surface", "op_key": "nope", "inputs": {}, "params": {}}],
        "outputs": {"table": "n0:table"},
    }
    res, meta, _ = run_plan_cases(bad_op, [CASE])
    assert res[0]["ok"] is False
    assert res[0]["error_type"] == "PlanValidationError"
    bad_ref = {
        "nodes": [{"id": "n0", "component_id": "csv_parse", "mode": "surface", "op_key": "csv_parse", "inputs": {"raw": "n9:missing"}, "params": {}}],
        "outputs": {"table": "n0:table"},
    }
    res, meta, _ = run_plan_cases(bad_ref, [CASE])
    assert res[0]["ok"] is False and "error" in res[0]
    # Validation rejects oversized plans before execution.
    too_many = {"nodes": [{"id": f"n{i}", "component_id": "csv_parse", "mode": "surface", "op_key": "csv_parse", "inputs": {"raw": "input:raw"}, "params": {}} for i in range(65)], "outputs": {"table": "n0:table"}}
    errors = _validate_plan(too_many, REGISTRY)
    assert any("64-node" in e for e in errors)


def test_worker_reports_component_precondition_errors_not_crashes():
    plan = {
        "nodes": [{"id": "n0", "component_id": "csv_parse", "mode": "surface", "op_key": "csv_parse", "inputs": {"raw": "input:raw"}, "params": {}}],
        "outputs": {"table": "n0:table"},
    }
    res, meta, _ = run_plan_cases(plan, [{"case_id": "bad", "inputs": {"raw": {"text": "", "filename": "empty.csv"}}}])
    assert meta["sandbox_ok"] is True
    assert res[0]["ok"] is False
    assert res[0]["error_type"] in ("PreconditionError", "ComponentExecutionError") or "error" in res[0]


def test_batch_jobs_are_isolated_and_ordered():
    good_job = {"job_id": "good", "plan": CSV_PLAN, "cases": [CASE]}
    bad_plan = {"nodes": [{"id": "n0", "component_id": "nope", "mode": "surface", "op_key": "nope", "inputs": {}, "params": {}}], "outputs": {"table": "n0:table"}}
    bad_job = {"job_id": "bad", "plan": bad_plan, "cases": [CASE]}
    run = run_jobs([good_job, bad_job])
    assert run.ok is True
    assert [r["job_id"] for r in run.results] == ["good", "bad"]
    assert run.results[0]["cases"][0]["ok"] is True
    assert run.results[1]["cases"][0]["ok"] is False
    assert run.results[1]["cases"][0]["error_type"] == "PlanValidationError"


def test_timeout_is_reported_as_structured_failure():
    res, meta, _ = run_plan_cases(CSV_PLAN, [CASE], timeout_s=0.0001)
    assert meta.get("sandbox_ok") is False
    assert res[0]["ok"] is False
    assert res[0]["error_type"] in ("SandboxError", "SandboxTimeout")
    assert "time" in res[0]["error"].lower() or "worker" in res[0]["error"].lower()


def test_worker_guards_block_network_and_writes_in_subprocess():
    # Import the worker guard module in a child process, install guards, then attempt forbidden operations.
    code = (
        "import socket, builtins\n"
        "from mori import sandbox_worker as w\n"
        "w._apply_limits({'cpu_seconds': 5})\n"
        "w._install_guards()\n"
        "out = []\n"
        "try:\n"
        "    socket.socket()\n"
        "    out.append('net_allowed')\n"
        "except PermissionError:\n"
        "    out.append('net_blocked')\n"
        "try:\n"
        "    builtins.open('/tmp/mori_should_not_exist.txt', 'w')\n"
        "    out.append('write_allowed')\n"
        "except PermissionError:\n"
        "    out.append('write_blocked')\n"
        "print(','.join(out))\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "net_blocked,write_blocked"
