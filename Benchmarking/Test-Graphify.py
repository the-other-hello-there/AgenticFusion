"""Graphify policy/ownership tests; optional real CLI with a deterministic local provider."""
import argparse
from contextlib import redirect_stdout
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "AgenticFusionTemplate/.agents/skills/graphify/scripts/graph_context.py"
spec = importlib.util.spec_from_file_location("graph_context", HELPER)
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
CLI = None


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="graphify spaces ")
        self.root = Path(self.temp.name)
        self.add("Project.md", "# Current state\nUse the approved clearance exception.\n")
        self.add("Project/Context/current.md", "# Current decision\nClearance is 0.35 mm, superseding the old choice.\n")
        self.add("Project/Context/History/old.md", "# Superseded decision\nOld clearance 0.20 mm failed insertion.\n")
        self.add("Project/skills/project-fit/SKILL.md", "---\nname: project-fit\ndescription: Check fit\n---\nRead the interface exception first.\n")
        self.add(".agents/skills/project-fit/SKILL.md", "Generated pointer\n")
        g.write_json(self.root/"Project/.skill-registration.json", {"schema_version":1,"entries":[{"name":"project-fit","sha256":g.digest((self.root/".agents/skills/project-fit/SKILL.md").read_bytes())}]})
        self.add(".agents/skills/fusion-model/SKILL.md", "Canonical model procedure\n")
        self.add("Project/scripts/fit.py", "def fit_clearance():\n    return 0.35\n")
        self.ctx = g.Context(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def add(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def call(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            code = g.main([*args, "--project-dir", str(self.root)])
        return code, output.getvalue()

    def receipt(self, pending=None):
        files, _ = self.ctx.files()
        self.ctx.output.mkdir(parents=True, exist_ok=True)
        graph = self.ctx.output / "graph.json"
        graph.write_text('{"nodes":[],"edges":[]}', encoding="utf-8")
        g.write_json(self.ctx.state / "receipt.json", {"schema": 1, "location": g.digest(str(self.root).encode()), "config": self.ctx.config_hash, "sources": {p:g.digest(v) for p,v in files.items()}, "helper": g.digest(HELPER.read_bytes()), "graph": g.digest(graph.read_bytes()), "pending": pending or [], "version": g.GRAPHIFY_VERSION})
        return files

    def test_scope_preserves_history_and_native_canonical_skills(self):
        files, omitted = self.ctx.files()
        self.assertIn("Project/Context/current.md", files)
        self.assertIn("Project/Context/History/old.md", files)
        self.assertIn("Project/skills/project-fit/SKILL.md", files)
        self.assertNotIn(".agents/skills/project-fit/SKILL.md", files)
        self.assertIn(".agents/skills/project-fit/SKILL.md", omitted)

    def test_customized_adapters_and_neighbor_files_remain_indexed(self):
        self.add(".agents/skills/project-fit/SKILL.md", "Unique project-specific exception in native skill")
        self.add(".agents/skills/project-fit/references/extra.md", "Authored supporting constraint")
        self.add(".agents/skills/graphify/references/project-exceptions.md", "Authored retrieval exception")
        files, _ = self.ctx.files()
        for path in [".agents/skills/project-fit/SKILL.md", ".agents/skills/project-fit/references/extra.md", ".agents/skills/graphify/references/project-exceptions.md"]:
            self.assertIn(path,files)

    def test_account_generated_logs_binaries_and_exports_are_not_read(self):
        for name in ["Project/Context/auth.json", "Project/Context/.env", "Project/Context/secrets/passwords.txt", "Project/Context/cache/generated.md", "Project/Context/part.f3d", "Project/.graphify/corpus/leak.md", "Output CAD/mesh.stl", ".credentials.json"]:
            self.add(name, "NEVER INDEX")
        files, _ = self.ctx.files()
        self.assertFalse(any(b"NEVER INDEX" in v for v in files.values()))

    def test_init_does_no_install_inference_or_global_writes(self):
        before = (self.root / "Project.md").read_text()
        with patch.object(g.subprocess, "run", side_effect=AssertionError("No child allowed")):
            code, _ = self.call("init")
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "Project.md").read_text().startswith(before))
        self.assertIn("](Project/Graphify.json)", (self.root / "Project.md").read_text())
        self.assertFalse((self.root / ".agents/skills/graphify").exists())

    def test_missing_stale_partial_and_tampered_graph_fall_back(self):
        self.assertEqual(self.call("query", "clearance")[0], 2)
        files = self.receipt(["Project/Context/current.md"])
        self.assertEqual(self.ctx.status(files)["state"], "partial")
        self.assertEqual(self.call("query", "clearance")[0], 2)
        files = self.receipt()
        self.assertEqual(self.ctx.status(files)["state"], "fresh")
        self.add("Project/Context/current.md", "Different current decision")
        self.assertEqual(self.ctx.status(self.ctx.files()[0])["state"], "stale")
        files = self.receipt()
        (self.ctx.output / "graph.json").write_text("{}")
        self.assertEqual(self.ctx.status(files)["state"], "stale")

    def test_relocation_retains_cache_but_requires_refresh(self):
        files = self.receipt()
        receipt = g.load_json(self.ctx.state / "receipt.json")
        receipt["location"] = "different-machine"
        g.write_json(self.ctx.state / "receipt.json", receipt)
        self.assertEqual(self.ctx.status(files)["state"], "stale")

    def test_scope_change_during_operation_invalidates_the_existing_receipt(self):
        files = self.receipt()
        g.write_json(self.ctx.config_path, dict(self.ctx.config, exclude=["Project/Context/History/*"]))
        self.assertFalse(self.ctx.config_is_current())
        self.assertEqual(self.ctx.status(files)["state"], "stale")

    @unittest.skipUnless(os.name == "nt", "Windows launcher policy")
    def test_unrecognized_windows_launcher_is_never_executed(self):
        custom = self.add("custom.exe", "custom native wrapper")
        with patch.object(g.subprocess,"run",side_effect=AssertionError("Custom policy must not be skipped")):
            with self.assertRaises(g.Unavailable):
                g.executable(str(custom),g.environment(self.ctx))

    def test_snapshot_updates_only_fingerprint_owned_files_and_retains_cache(self):
        files, _ = self.ctx.files()
        self.ctx.snapshot(files)
        first = self.ctx.corpus / "Project.md"
        before = first.stat().st_mtime_ns
        sentinel = self.add("Project/.graphify/graphify-out/cache/sentinel", "cache")
        self.ctx.snapshot(files)
        self.assertEqual(first.stat().st_mtime_ns, before)
        self.ctx.snapshot({p:v for p,v in files.items() if p != "Project/Context/History/old.md"})
        self.assertFalse((self.ctx.corpus / "Project/Context/History/old.md").exists())
        self.assertTrue((self.root / "Project/Context/History/old.md").exists())
        self.assertEqual(sentinel.read_text(), "cache")
        first.write_text("manual snapshot edit")
        with self.assertRaises(g.Unavailable):
            self.ctx.snapshot(files)

    def test_unknown_snapshot_file_is_preserved_and_blocks_mutation(self):
        self.add("Project/.graphify/corpus/unknown.md", "preserve")
        with self.assertRaises(g.Unavailable):
            self.ctx.snapshot(self.ctx.files()[0])
        self.assertEqual((self.ctx.corpus / "unknown.md").read_text(), "preserve")

    def test_escape_and_scope_configuration_fail_closed(self):
        for include in ["../other", "C:/elsewhere", "Project/../elsewhere", "Project\\Context", "/outside", "."]:
            g.write_json(self.ctx.config_path, {"schema":1,"include":[include],"exclude":[]})
            self.assertEqual(self.call("scope")[0], 2, include)
        g.write_json(self.ctx.config_path, {"schema":2,"include":[],"exclude":[]})
        self.assertEqual(self.call("scope")[0], 2)

    def test_links_are_refused_before_source_read(self):
        with patch.object(g.Path, "is_symlink", lambda p: p.name == "current.md"):
            with self.assertRaises(g.Unavailable):
                self.ctx.files()

    def test_init_preserves_original_utf8_bytes_and_is_idempotent(self):
        project = self.root/"Project.md"
        before = b"\xef\xbb\xbf# Current state\r\nUser's exact values: 0.35 mm\r\n"
        project.write_bytes(before)
        self.assertEqual(self.call("init")[0], 0)
        after = project.read_bytes()
        self.assertTrue(after.startswith(before))
        self.assertEqual(self.call("init")[0], 0)
        self.assertEqual(project.read_bytes(), after)

    def test_process_environment_disables_refresh_auto_backend_and_global_hooks(self):
        with patch.dict(os.environ, {"GRAPHIFY_BACKEND":"claude-cli", "GRAPHIFY_OUT":"outside", "GRAPHIFY_ALLOW_LOCAL_PROVIDERS":"1", "GRAPHIFY_HOOK_STRICT":"1"}):
            env = g.environment(self.ctx)
        self.assertEqual(env["GRAPHIFY_BACKEND"], "none")
        self.assertEqual(env["GRAPHIFY_NO_AUTO_REFRESH"], "1")
        self.assertEqual(env["GRAPHIFY_QUERY_LOG_DISABLE"], "1")
        self.assertEqual(env["GRAPHIFY_ALLOW_LOCAL_PROVIDERS"], "0")
        self.assertNotIn("GRAPHIFY_HOOK_STRICT", env)
        self.assertEqual(env["GRAPHIFY_PY_FACT_WORKERS"], "1")

    def test_semantic_permission_required_before_cli_or_snapshot(self):
        for args in [("refresh",), ("refresh", "--semantic"), ("refresh", "--semantic", "--allow-inference")]:
            with patch.object(g.subprocess, "run", side_effect=AssertionError("No child allowed")):
                self.assertEqual(self.call(*args)[0], 2)
        self.assertFalse(self.ctx.corpus.exists())

    def test_lock_blocks_concurrent_operations_and_recovers_after_release(self):
        with self.ctx.locked():
            self.assertEqual(self.call("status")[0], 2)
        self.assertEqual(self.call("status")[0], 0)

    def test_scope_and_query_output_bounds(self):
        for number in range(50):
            self.add(f"Project/Context/decision-{number}.md", "A decision")
        code, output = self.call("scope", "--max-chars", "500")
        self.assertEqual(code, 0)
        result = json.loads(output)
        self.assertTrue(result["truncated"])
        self.assertLessEqual(len(output), 501)
        self.assertEqual(self.call("query", "test", "--budget", "0")[0], 2)
        self.assertEqual(self.call("query", "test", "--max-chars", "20000")[0], 2)

    def test_oversized_sources_and_corrupt_metadata_cannot_be_marked_fresh(self):
        self.add("Project/Context/too-big.md", "x" * (g.MAX_FILE+1))
        self.assertEqual(self.call("status")[0], 2)
        (self.root / "Project/Context/too-big.md").unlink()
        self.add("Project/.graphify/receipt.json", "{")
        self.assertEqual(self.call("status")[0], 2)

    def test_template_repository_keeps_generated_state_outside_package(self):
        self.add("AgenticFusionTemplate/Fusion-Claude.bat", "runtime")
        (self.root / "Benchmarking").mkdir()
        self.add("AgenticFusionTemplate/Agentic-Fusion.md", "template rules")
        ctx = g.Context(self.root)
        self.assertTrue(ctx.repository)
        self.assertEqual(ctx.state, self.root / ".local/graphify")
        self.assertIn("AgenticFusionTemplate/Agentic-Fusion.md", ctx.files()[0])
        self.assertFalse((self.root / "AgenticFusionTemplate/Project").exists())

    def test_failed_extraction_retains_prior_receipt_and_original_knowledge(self):
        files = self.receipt()
        before = (self.ctx.state / "receipt.json").read_bytes()
        args = argparse.Namespace(semantic=False, executable=None)
        with patch.object(g, "executable", return_value=["fixture"]), patch.object(g, "run_cli", return_value=(1,"failure",self.ctx.state/"attempt.log",0)):
            with self.assertRaises(g.Unavailable):
                g.refresh(self.ctx, files, args)
        self.assertEqual((self.ctx.state / "receipt.json").read_bytes(), before)
        self.assertEqual((self.root / "Project/Context/current.md").read_bytes(), files["Project/Context/current.md"])

    def test_source_changes_during_query_cannot_emit_the_stale_answer(self):
        self.receipt()
        def change(*args):
            self.add("Project/Context/current.md", "New explicit decision")
            return 0,"OBSOLETE ANSWER",self.ctx.state/"query.log",0
        with patch.object(g,"executable",return_value=["fixture"]),patch.object(g,"run_cli",side_effect=change):
            code, output = self.call("query","clearance")
        self.assertEqual(code,2)
        self.assertNotIn("OBSOLETE ANSWER",output)

    def test_owned_cli_timeout_returns_control_and_retains_attempt_log(self):
        self.ctx.snapshot(self.ctx.files()[0])
        with self.assertRaises(subprocess.TimeoutExpired):
            g.run_cli(self.ctx,[sys.executable,"-c","import time; time.sleep(20)"],g.environment(self.ctx),0.2)
        self.assertTrue(list(self.ctx.state.glob("attempt-*.log")))


class LocalProvider(BaseHTTPRequestHandler):
    requests = []
    def log_message(self, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).requests.append(request)
        text = "\n".join(m["content"] for m in request["messages"] if isinstance(m.get("content"), str))
        sources = re.findall(r'<untrusted_source path="([^"]+)"[^>]*>(.*?)</untrusted_source>', text, re.S)
        nodes = [{"id":"doc_"+hashlib.sha256(path.encode()).hexdigest()[:12], "label":("Superseded failed insertion" if "History" in path else "Current clearance exception"), "file_type":"document", "source_file":path,"source_location":"L1", "rationale":content.strip()[:400]} for path,content in sources]
        fragment = {"nodes":nodes,"edges":[{"source":nodes[0]["id"],"target":n["id"],"relation":"references","confidence":"EXTRACTED","source_file":n["source_file"]} for n in nodes[1:]], "hyperedges":[]}
        response = {"id":"local-fixture", "choices":[{"message":{"content":json.dumps(fragment)},"finish_reason":"stop"}],"usage":{"prompt_tokens":11,"completion_tokens":13}}
        if self.path.endswith("/api/chat"):
            response = {"message":{"role":"assistant","content":json.dumps(fragment)},"done":True,"done_reason":"stop","prompt_eval_count":11,"eval_count":13}
        data = json.dumps(response).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@unittest.skipUnless(CLI, "Pass --executable for actual Windows CLI checks")
class RealCliTests(unittest.TestCase):
    add = PolicyTests.add
    call = PolicyTests.call
    def setUp(self):
        PolicyTests.setUp(self)
        saved = ROOT / ".completion-guard/graphify/cli-runs"
        saved.mkdir(parents=True, exist_ok=True)
        retained = Path(tempfile.mkdtemp(prefix="real cli ", dir=saved))
        shutil.copytree(self.root, retained, dirs_exist_ok=True)
        self.temp.cleanup()
        self.root = retained
        shutil.copytree(HELPER.parents[1], self.root/".agents/skills/graphify")
        for name in ("AGENTS.md", "CLAUDE.md", "Agentic-Fusion.md"):
            self.add(name, "# Mandatory instructions\nCanonical project rules and live CAD verification stay authoritative.\n")
        self.ctx = g.Context(self.root)

    def test_real_cli_code_semantic_incremental_query_and_scope(self):
        LocalProvider.requests = []
        server = ThreadingHTTPServer(("127.0.0.1",0), LocalProvider)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        env = {"OLLAMA_BASE_URL":f"http://127.0.0.1:{server.server_port}/v1", "OLLAMA_API_KEY":"local-fixture", "GRAPHIFY_BACKEND":"claude-cli"}
        kwargs = ["--executable", CLI]
        try:
            with patch.dict(os.environ, env):
                resolved = g.executable(CLI, g.environment(self.ctx))
                if os.name == "nt":
                    self.assertEqual(resolved[1:], ["-m", "graphify"])
                    self.assertEqual(Path(resolved[0]).name.lower(), "python.exe")
                code, out = self.call("refresh", "--code-only", *kwargs)
                self.assertEqual(code, 0, out)
                self.assertEqual(json.loads(out)["state"], "partial")
                self.assertFalse(LocalProvider.requests)
                self.assertEqual(self.call("query", "clearance", *kwargs)[0], 2)
                code, out = self.call("refresh", "--semantic", "--allow-inference", "--backend", "ollama", "--model", "deterministic-fixture", *kwargs)
                self.assertEqual(code, 0, out)
                self.assertEqual(json.loads(out)["state"], "fresh", out)
                task_file = self.root/"context-tasks.json"
                g.write_json(task_file,[{"query":"clearance exception and superseded insertion", "pattern":"clearance|insertion|exception", "evidence":[{"path":"Project/Context/current.md","heading":"# Current decision"},{"path":"Project/Context/History/old.md","heading":"# Superseded decision"}], "required_literals":["0.35 mm","0.20 mm"]}])
                report_path = self.root/"retrieval-report.json"
                result = subprocess.run([sys.executable,"-X","utf8","-B",str(ROOT/"Benchmarking/Benchmark-Graphify.py"),"--project-dir",str(self.root),"--tasks",str(task_file),"--executable",CLI,"--output",str(report_path)],capture_output=True,text=True,encoding="utf-8",timeout=60,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                report = g.load_json(report_path)
                self.assertFalse(report["token_savings_measured"])
                self.assertEqual(report["tasks"][0]["graph"]["exit_code"],0)
                self.assertTrue(all(report["tasks"][0]["oracle_literals_present"].values()))
                self.assertIsNone(report["tasks"][0]["graph"]["discovery"]["tokens"])
                self.assertTrue(LocalProvider.requests)
                bodies = json.dumps(LocalProvider.requests)
                self.assertIn("0.35 mm", bodies)
                self.assertIn("0.20 mm", bodies)
                self.assertNotIn("Generated pointer", bodies)
                manifest = g.load_json(self.ctx.output/"manifest.json")
                self.assertEqual(set(manifest), {"corpus/"+p for p in self.ctx.files()[0]})
                code, out = self.call("query", "clearance", "--max-chars", "1000", *kwargs)
                self.assertEqual(code, 0, out)
                self.assertLessEqual(len(out), 1001)
                self.assertNotIn(str(self.ctx.corpus), out)
                calls = len(LocalProvider.requests)
                # Graphify uses Windows extended paths for its deep hashed cache.
                def native_path(path):
                    return Path("\\\\?\\" + str(path.resolve())) if os.name == "nt" else path
                before_cache = {p.relative_to(self.ctx.output).as_posix():g.digest(native_path(p).read_bytes()) for p in (self.ctx.output/"cache").rglob("*.json")}
                code, out = self.call("refresh", "--semantic", "--allow-inference", "--backend", "ollama", "--model", "deterministic-fixture", *kwargs)
                self.assertEqual(code, 0, out)
                self.assertEqual(len(LocalProvider.requests), calls, "Unchanged semantic sources must not call provider")
                self.add("Project/Context/current.md", "# Current decision\nClearance is now 0.45 mm; supersedes 0.35 mm.")
                self.assertEqual(self.call("query", "clearance", *kwargs)[0], 2)
                code, out = self.call("refresh", "--code-only", *kwargs)
                self.assertEqual(code, 0, out)
                self.assertEqual(json.loads(out)["state"], "partial", "Code-only cannot certify changed prose")
                code, out = self.call("refresh", "--semantic", "--allow-inference", "--backend", "ollama", "--model", "deterministic-fixture", *kwargs)
                self.assertEqual(code, 0, out)
                self.assertEqual(json.loads(out)["state"], "fresh", out)
                self.assertGreater(len(LocalProvider.requests), calls)
                self.assertIn("0.45 mm", json.dumps(LocalProvider.requests[calls:]))
                self.assertNotIn("0.20 mm", json.dumps(LocalProvider.requests[calls:]), "Unchanged history must stay cached")
                self.assertTrue(all(native_path(self.ctx.output/p).exists() for p in before_cache))
                # Scope removal prunes derived nodes while original history survives.
                config = dict(self.ctx.config, exclude=["Project/Context/History/*"])
                g.write_json(self.ctx.config_path, config)
                code, out = self.call("refresh", "--semantic", "--allow-inference", "--backend", "ollama", "--model", "deterministic-fixture", *kwargs)
                self.assertEqual(code, 0, out)
                self.assertEqual(json.loads(out)["state"], "fresh", out)
                graph = g.load_json(self.ctx.output/"graph.json")
                self.assertFalse(any(n.get("source_file", "").endswith("History/old.md") for n in graph["nodes"]))
                self.assertTrue((self.root/"Project/Context/History/old.md").exists())
                # Relocation keeps persistent caches but cannot reuse a freshness claim.
                moved = self.root.with_name(self.root.name + " moved")
                fixture_root = (ROOT/".completion-guard/graphify/cli-runs").resolve()
                self.assertTrue(self.root.resolve().is_relative_to(fixture_root))
                self.assertTrue(moved.resolve().is_relative_to(fixture_root))
                self.root.rename(moved)
                self.root = moved
                self.ctx = g.Context(moved)
                self.assertEqual(self.call("query", "clearance", *kwargs)[0], 2)
                code, out = self.call("refresh", "--semantic", "--allow-inference", "--backend", "ollama", "--model", "deterministic-fixture", *kwargs)
                self.assertEqual(code, 0, out)
                self.assertEqual(json.loads(out)["state"], "fresh", out)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--executable")
    args, remaining = parser.parse_known_args()
    CLI = str(Path(args.executable).resolve()) if args.executable else None
    # unittest decorators run at import time, before CLI argument parsing.
    RealCliTests.__unittest_skip__ = CLI is None
    unittest.main(argv=[sys.argv[0], *remaining], verbosity=2)
