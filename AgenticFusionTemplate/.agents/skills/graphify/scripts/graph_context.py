"""Optional, source-verified Graphify discovery. Standard library; no startup hooks."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile

GRAPHIFY_VERSION = "0.9.126"
SUFFIXES = set(".md .mdx .txt .rst .html .pdf .docx .xlsx .py .ps1 .js .jsx .ts .tsx .c .cpp .h .hpp .cs .go .rs .java .kt .rb .sh .json .yaml .yml .toml".split())
BLOCKED = set(".git .local .completion-guard .updater .codex .claude .graphify .aws .ssh credentials secrets graphify-out __pycache__ node_modules .venv venv cache logs log sessions".split()) | {"Output CAD", "Reference CAD"}
SECRET_NAMES = {".credentials.json", ".claude.json", "auth.json", "credentials.json", "secrets.json", "token.json", "tokens.json", "providers.json", "secret.txt", "secrets.txt", "password.txt", "passwords.txt", "token.txt", "credentials.txt"}
GENERATED_NAMES = {".skill-registration.json", "Graphify.json", "Graphify.settings.json"}
DEFAULT_SETTINGS = {"schema": 1, "graphify_version": GRAPHIFY_VERSION, "runtime": None, "query": {"budget": 3000, "depth": 1, "max_chars": 12000}, "passage_chars": 700, "presets": {}}
TEXT_SUFFIXES = set('.md .mdx .txt .rst .html .ps1 .json .toml .yaml .yml'.split())
DEFAULT_ROOTS = ["Project.md", "Project/Context", "Project/skills", "Project/scripts", "Project-History", ".agents/skills", "Agentic-Fusion.md", "AGENTS.md", "CLAUDE.md", "FDM-Slicing.md", "DfAM.md", "Printers.json"]
FALLBACK = "Use Project.md links, canonical skills and targeted text search; verify live CAD through Fusion MCP."
MAX_FILE = 2 * 1024 * 1024
MAX_TOTAL = 20 * 1024 * 1024


class Unavailable(Exception):
    pass


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_path(root, relative):
    p = PurePosixPath(relative)
    if not relative or p.is_absolute() or any(v in {"", ".", ".."} or v.endswith((".", " ")) for v in relative.split("/")) or "\\" in relative or re.search(r'[<>:"|?*\x00-\x1f]', relative):
        raise Unavailable("Paths must be explicit project-relative paths without parent traversal.")
    cursor = root
    for part in p.parts:
        cursor /= part
        if cursor.is_symlink() or (cursor.exists() and getattr(cursor.lstat(), "st_reparse_tag", 0) in {0xA0000003, 0xA000000C}):
            raise Unavailable("Filesystem links are outside graph scope: " + relative)
    if not cursor.resolve().is_relative_to(root.resolve()):
        raise Unavailable("Path escaped the project.")
    return cursor


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def load_json(path):
    if path.stat().st_size > 32 * 1024 * 1024:
        raise Unavailable("Oversized generated metadata; use direct retrieval.")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def settings(root, path):
    data = load_json(path) if path.exists() else json.loads(json.dumps(DEFAULT_SETTINGS))
    if not isinstance(data, dict) or set(data) != set(DEFAULT_SETTINGS) or data.get('schema') != 1:
        raise Unavailable('Unsupported project Graphify settings.')
    if data['graphify_version'] != GRAPHIFY_VERSION:
        raise Unavailable('Project/runtime version requires compatibility review; do not rewrite the project setting automatically.')
    if data['runtime'] is not None:
        if not isinstance(data['runtime'], str):
            raise Unavailable('Runtime must be a project-relative interpreter path or null.')
        safe_path(root, data['runtime'])
    q = data['query']
    if (not isinstance(q, dict) or set(q) != {'budget', 'depth', 'max_chars'} or
            any(type(v) is not int for v in q.values()) or
            not 200 <= q['budget'] <= 4000 or not 1 <= q['depth'] <= 3 or not 500 <= q['max_chars'] <= 12000):
        raise Unavailable('Project query bounds are invalid.')
    if type(data['passage_chars']) is not int or not 200 <= data['passage_chars'] <= 1500:
        raise Unavailable('Passage size must be 200–1500 characters.')
    if (not isinstance(data['presets'], dict) or len(data['presets']) > 50 or
            not all(isinstance(k, str) and 0 < len(k) <= 100 and isinstance(v, str) and 0 < len(v) <= 1000 for k, v in data['presets'].items())):
        raise Unavailable('Named queries must be short project-owned questions.')
    return data


class Context:
    def __init__(self, project):
        self.root = Path(project).resolve(strict=True)
        self.repository = (self.root / "AgenticFusionTemplate/Fusion-Claude.bat").is_file() and (self.root / "Benchmarking").is_dir()
        self.config_path = safe_path(self.root, ".local/template-maintenance/Graphify.json" if self.repository else "Project/Graphify.json")
        self.state = safe_path(self.root, ".local/graphify" if self.repository else "Project/.graphify")
        self.corpus = self.state / "corpus"
        self.output = self.state / "graphify-out"
        for relative in ("corpus", "graphify-out", "receipt.json", "snapshot.json", "operation.lock"):
            safe_path(self.root, (self.state / relative).relative_to(self.root).as_posix())
        roots = ["Readme.md"] + ["AgenticFusionTemplate/" + r for r in DEFAULT_ROOTS if not r.startswith("Project")] if self.repository else DEFAULT_ROOTS.copy()
        self.config = {"schema": 1, "include": roots, "exclude": []}
        self.defaults = self.config.copy()
        if self.config_path.exists():
            self.config = load_json(self.config_path)
        if not isinstance(self.config, dict) or set(self.config) != {"schema", "include", "exclude"} or self.config["schema"] != 1:
            raise Unavailable("Unsupported scope configuration.")
        for key in ("include", "exclude"):
            if not isinstance(self.config[key], list) or len(self.config[key]) > 100 or not all(isinstance(s, str) and s for s in self.config[key]):
                raise Unavailable("Scope must contain short lists of relative paths/globs.")
        self.config_hash = digest(json.dumps(self.config, sort_keys=True).encode())
        self.settings_path = safe_path(self.root, '.local/template-maintenance/Graphify.settings.json' if self.repository else 'Project/Graphify.settings.json')
        self.settings = settings(self.root, self.settings_path)
        self.settings_hash = digest(json.dumps(self.settings, sort_keys=True).encode())

    def config_is_current(self):
        current = load_json(self.config_path) if self.config_path.exists() else self.defaults
        return (digest(json.dumps(current, sort_keys=True).encode()) == self.config_hash and
                digest(json.dumps(settings(self.root, self.settings_path), sort_keys=True).encode()) == self.settings_hash)

    def files(self):
        selected = {}
        omitted = {}
        # Omit only fingerprint-proven generated adapters, not customized skills
        # or extra authored files beside an adapter.
        registered = {}
        try:
            registry = safe_path(self.root, "Project/.skill-registration.json")
            data = load_json(registry) if registry.is_file() else {}
            if isinstance(data, dict) and data.get("schema_version") == 1:
                entries = data.get("entries", [])
                registered = {e["name"]: e["sha256"] for e in entries if isinstance(e, dict) and isinstance(e.get("name"), str) and isinstance(e.get("sha256"), str)} if isinstance(entries, list) else {}
        except (OSError, ValueError, Unavailable):
            pass  # Uncertain ownership includes the native source instead.
        def visit(path):
            rel = path.relative_to(self.root).as_posix()
            safe_path(self.root, rel)
            parts = rel.split("/")
            if any(p.casefold() in {x.casefold() for x in BLOCKED} for p in parts) or any(fnmatch.fnmatchcase(rel, pattern) for pattern in self.config["exclude"]):
                omitted[rel] = "excluded"
                return
            if path.is_dir():
                for child in sorted(path.iterdir()):
                    visit(child)
                return
            if not path.is_file():
                return
            marker = ".agents/skills/graphify/"
            if marker in rel and rel.split(marker, 1)[1] in {"SKILL.md", "scripts/graph_context.py", "references/maintenance.md"}:
                omitted[rel] = "retrieval infrastructure (read directly)"
                return
            if path.name == "SKILL.md" and path.parent.name.startswith("project-") and path.parent.parent.name == "skills" and path.parent.parent.parent.name == ".agents" and (self.root / "Project/skills" / path.parent.name / "SKILL.md").is_file() and registered.get(path.parent.name) == digest(path.read_bytes()):
                omitted[rel] = "fingerprint-owned discovery adapter"
                return
            if path.name in GENERATED_NAMES:
                omitted[rel] = "discovery configuration/metadata"
                return
            if path.name.casefold() in SECRET_NAMES or path.name.casefold().startswith(".env") or path.suffix.lower() in {".pem", ".key", ".pfx"}:
                omitted[rel] = "credential filename"
                return
            if path.suffix.lower() not in SUFFIXES:
                omitted[rel] = "unsupported"
                return
            if path.stat().st_size > MAX_FILE:
                raise Unavailable("Scope review required: file exceeds 2 MiB: " + rel)
            selected[rel] = path.read_bytes()
            if len(selected) > 2000 or sum(map(len, selected.values())) > MAX_TOTAL:
                raise Unavailable("Scope exceeds 2,000 files or 20 MiB; narrow include roots.")
        for relative in self.config["include"]:
            path = safe_path(self.root, relative)
            if path.exists():
                visit(path)
        return dict(sorted(selected.items())), omitted

    @contextmanager
    def locked(self):
        safe_path(self.root, self.state.relative_to(self.root).as_posix())
        self.state.mkdir(parents=True, exist_ok=True)
        lock = self.state / "operation.lock"
        try:
            fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise Unavailable("Graph operation busy (or an interrupted operation needs lock review).")
        try:
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            yield
        finally:
            lock.unlink(missing_ok=True)

    def status(self, files):
        receipt_path = self.state / "receipt.json"
        if not receipt_path.is_file():
            return {"state": "absent", "sources": len(files)}
        receipt = load_json(receipt_path)
        if not isinstance(receipt, dict) or not isinstance(receipt.get("pending"), list):
            raise Unavailable("Unsupported graph freshness receipt.")
        graph = self.output / "graph.json"
        hashes = {p: digest(v) for p, v in files.items()}
        current = (self.config_is_current() and receipt["schema"] == 1 and receipt["location"] == digest(str(self.root).encode()) and receipt["config"] == self.config_hash and receipt["sources"] == hashes and receipt["helper"] == digest(Path(__file__).read_bytes()) and graph.is_file() and graph.stat().st_size <= 32 * 1024 * 1024 and receipt["graph"] == digest(graph.read_bytes()))
        current = current and receipt.get('settings', digest(json.dumps(DEFAULT_SETTINGS, sort_keys=True).encode())) == self.settings_hash
        return {"state": "fresh" if current and not receipt["pending"] else "partial" if current else "stale", "sources": len(files), "pending_count": len(receipt["pending"]), "pending": receipt["pending"][:10], "graphify": receipt["version"], "mode": receipt.get('mode', 'legacy'), "semantic_inference": receipt.get('mode') == 'semantic'}

    def snapshot(self, files):
        ownership = self.state / "snapshot.json"
        previous = load_json(ownership) if ownership.exists() else {}
        if not isinstance(previous, dict) or not all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in previous.values()):
            raise Unavailable("Unsupported snapshot ownership metadata.")
        self.corpus.mkdir(parents=True, exist_ok=True)
        # Check the entire snapshot before changing it. Never adopt unknown files.
        def snapshot_files(folder):
            for path in folder.iterdir():
                safe_path(self.corpus, path.relative_to(self.corpus).as_posix())
                if path.is_dir():
                    yield from snapshot_files(path)
                elif path.is_file():
                    yield path.relative_to(self.corpus).as_posix()
        actual = set(snapshot_files(self.corpus))
        for relative in actual | set(previous):
            target = safe_path(self.corpus, relative)
            if target.exists() and (relative not in previous or digest(target.read_bytes()) != previous[relative]):
                raise Unavailable("Unowned or edited derived snapshot file: " + relative)
        for relative in previous.keys() - files.keys():
            safe_path(self.corpus, relative).unlink(missing_ok=True)
        for relative, data in files.items():
            target = safe_path(self.corpus, relative)
            if not target.exists() or digest(data) != previous.get(relative):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        write_json(ownership, {p: digest(v) for p, v in files.items()})


def environment(ctx, semantic=False):
    env = os.environ.copy()
    # Fixed per-process policy: no global skill writes, implicit provider or query logs.
    for key in list(env):
        if key.startswith("GRAPHIFY_"):
            del env[key]
    env.update(GRAPHIFY_OUT=str(ctx.output), GRAPHIFY_NO_AUTO_REFRESH="1", GRAPHIFY_QUERY_LOG_DISABLE="1", GRAPHIFY_ALLOW_LOCAL_PROVIDERS="0", GRAPHIFY_MAX_OUTPUT_TOKENS="4096", GRAPHIFY_PY_FACT_WORKERS="1", GRAPHIFY_BACKEND="none", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    if semantic:
        env.pop("GRAPHIFY_BACKEND")
    return env


def executable(value, env):
    path = shutil.which(value or "graphify")
    if not path:
        raise Unavailable("Optional Graphify executable missing; install only with permission.")
    if Path(path).suffix.lower() in {".bat", ".cmd", ".ps1"}:
        raise Unavailable("Select the Graphify executable directly, not a shell wrapper.")
    command = [path]
    if re.fullmatch(r"python(?:\d+(?:\.\d+)*)?w?(?:\.exe)?", Path(path).name, re.I):
        command += ["-m", "graphify"]
    elif os.name == "nt":
        # A pip console launcher is a relay process. Resolve its stock entry to
        # the adjacent interpreter so timeout/cancel cannot leave the real CLI
        # running behind a terminated relay. Custom launch policy is not skipped.
        stock = "# -*- coding: utf-8 -*-\nimport re\nimport sys\nfrom graphify.__main__ import main\nif __name__ == '__main__':\n    sys.argv[0] = re.sub(r'(-script\\.pyw|\\.exe)?$', '', sys.argv[0])\n    sys.exit(main())\n"
        try:
            with zipfile.ZipFile(path) as archive:
                info = archive.getinfo("__main__.py")
                if info.file_size > 4096 or archive.read(info).decode("utf-8").replace("\r\n", "\n") != stock:
                    raise ValueError("Custom launcher")
            runtime = next((p for p in [Path(path).resolve().parent/"python.exe", Path(path).resolve().parent.parent/"python.exe"] if p.is_file()), None)
            if runtime is None:
                raise ValueError("Matching interpreter unavailable")
            command = [str(runtime), "-m", "graphify"]
        except (ValueError, KeyError, zipfile.BadZipFile):
            raise Unavailable("Unsupported Windows launcher; select its Graphify environment's python.exe with --executable.")
    probe = subprocess.run([*command, "--version"], env=env, capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if probe.returncode or not re.search(rb"(?<![\d.])" + GRAPHIFY_VERSION.encode() + rb"(?![\d.])", probe.stdout):
        raise Unavailable("Graphify CLI compatibility requires graphifyy==" + GRAPHIFY_VERSION)
    return command


def run_cli(ctx, command, env, timeout):
    ctx.output.mkdir(parents=True, exist_ok=True)
    log = ctx.state / ("attempt-" + uuid.uuid4().hex + ".log")
    started = time.monotonic()
    with log.open("wb") as stream:
        result = subprocess.run(command, cwd=ctx.corpus, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    with log.open("rb") as stream:
        output = stream.read(48000).decode("utf-8", errors="replace")
    return result.returncode, output, log, round(time.monotonic() - started, 3)


def runtime_selection(ctx, explicit):
    if explicit:
        return explicit
    configured = ctx.settings['runtime']
    if configured:
        path = safe_path(ctx.root, configured)
        if not path.is_file():
            raise Unavailable('Project runtime missing; recreate its environment on this device. No fallback was selected.')
        return str(path)
    for relative in ('Project/.graphify/venv/Scripts/python.exe', 'Project/.graphify/venv/bin/python'):
        path = safe_path(ctx.root, relative)
        if path.is_file():
            return str(path)
    return None


def passages(relative, raw, size):
    """Literal bounded fragments with line/column citations, including long lines."""
    text = raw.decode('utf-8-sig')
    file_id = 'source_' + digest(relative.encode())[:24]
    nodes = [{'id': file_id, 'label': relative, 'file_type': 'document', 'node_kind': 'page',
              'source_file': relative, 'source_location': 'L1'}]
    edges = []
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        for offset in range(0, len(line), size):
            fragment = line[offset:offset + size]
            if not fragment.strip():
                continue
            ident = file_id + '_L%d_C%d' % (number, offset + 1)
            location = 'L%d:C%d' % (number, offset + 1)
            nodes.append({'id': ident, 'label': fragment, 'file_type': 'document', 'node_kind': 'source_passage',
                          'source_file': relative, 'source_location': location})
            edges.append({'source': file_id, 'target': ident, 'relation': 'contains', 'confidence': 'EXTRACTED',
                          'weight': 1.0, 'source_file': relative, 'source_location': location})
            if len(nodes) > 20000:
                raise Unavailable('Too many source passages; narrow the document scope.')
    return nodes, edges


def structural_extract(corpus, state, size, destination):
    # Called in the verified Graphify interpreter, with the parent's operation lock.
    from importlib.metadata import version
    from graphify.extract import extract, _DISPATCH
    if version('graphifyy') != GRAPHIFY_VERSION:
        raise Unavailable('Recreate the project runtime with the reviewed Graphify version.')
    owned = load_json(state / 'snapshot.json')
    files = {p: safe_path(corpus, p).read_bytes() for p in owned}
    if any(digest(data) != owned[p] for p, data in files.items()):
        raise Unavailable('Snapshot changed before structural extraction.')
    result = extract([corpus / p for p in files if Path(p).suffix.lower() in _DISPATCH],
                     root=corpus, cache_root=state, parallel=False, max_workers=1)
    if result.get('failed_sources'):
        raise Unavailable('Structural extraction has failed sources; previous receipt retained.')
    nodes = []
    for item in result['nodes']:
        node = dict(item)
        source = str(node.get('source_file', '')).replace('\\', '/')
        if source.startswith(corpus.as_posix() + '/'):
            source = source[len(corpus.as_posix()) + 1:]
        if source in files:
            node['source_file'] = source
            nodes.append(node)
    ids = {n['id'] for n in nodes}
    edges = [e for e in result['edges'] if e['source'] in ids and e['target'] in ids]
    for relative, raw in files.items():
        if Path(relative).suffix.lower() in TEXT_SUFFIXES:
            try:
                extra, links = passages(relative, raw, size)
            except UnicodeError:
                continue
            nodes.extend(extra)
            edges.extend(links)
            if len(nodes) > 100000:
                raise Unavailable('Too many graph nodes; narrow project scope.')
    graph = {'nodes': nodes, 'edges': edges, 'hyperedges': [], 'multigraph': False,
             'graph': {'mode': 'structural', 'semantic_inference': False, 'graphify_version': GRAPHIFY_VERSION}}
    if len(json.dumps(graph).encode()) > 32 * 1024 * 1024:
        raise Unavailable('Structural graph exceeds bounds; narrow project scope.')
    write_json(destination, graph)


def refresh_structural(ctx, files, args):
    if ctx.status(files).get('mode') == 'structural' and ctx.status(files)['state'] == 'fresh':
        return dict(ctx.status(files), refreshed=False)
    env = environment(ctx)
    cli = executable(runtime_selection(ctx, args.executable), env)
    if len(cli) < 3 or cli[-2:] != ['-m', 'graphify']:
        raise Unavailable('Select the Graphify environment interpreter with --executable for structural extraction.')
    ctx.snapshot(files)
    candidate = ctx.output / ('structural-' + uuid.uuid4().hex + '.json')
    # Never import Graphify into the agent's unrelated interpreter or mutate its environment.
    program = ('import importlib.util,sys;from pathlib import Path;'
               's=importlib.util.spec_from_file_location("shared_graph_context",sys.argv[1]);'
               'm=importlib.util.module_from_spec(s);s.loader.exec_module(m);'
               'm.structural_extract(Path(sys.argv[2]),Path(sys.argv[3]),int(sys.argv[4]),Path(sys.argv[5]))')
    code, _, log, seconds = run_cli(ctx, [*cli[:-2], '-B', '-c', program, str(Path(__file__).resolve()),
                                        str(ctx.corpus), str(ctx.state), str(ctx.settings['passage_chars']), str(candidate)], env, 1800)
    if code or not candidate.is_file():
        raise Unavailable('Structural extraction failed; retained log: ' + log.relative_to(ctx.root).as_posix())
    if not ctx.config_is_current() or ctx.files()[0] != files:
        raise Unavailable('Sources/settings changed; no freshness receipt advanced.')
    graph = load_json(candidate)
    represented = {n['source_file'] for n in graph['nodes']}
    pending = sorted(set(files) - represented)
    os.replace(candidate, ctx.output / 'graph.json')
    receipt = {'schema': 1, 'version': GRAPHIFY_VERSION, 'location': digest(str(ctx.root).encode()),
               'config': ctx.config_hash, 'settings': ctx.settings_hash, 'sources': {p: digest(v) for p, v in files.items()},
               'helper': digest(Path(__file__).read_bytes()), 'graph': digest((ctx.output / 'graph.json').read_bytes()),
               'pending': pending, 'mode': 'structural', 'seconds': seconds, 'log': log.relative_to(ctx.root).as_posix()}
    write_json(ctx.state / 'receipt.json', receipt)
    return ctx.status(files)


def refresh(ctx, files, args):
    if args.semantic and not (args.allow_inference and args.backend and args.model):
        raise Unavailable("Semantic extraction needs explicit inference approval plus a named backend and model.")
    env = environment(ctx, args.semantic)
    cli = executable(runtime_selection(ctx, args.executable), env)
    ctx.snapshot(files)
    command = [*cli, "extract", str(ctx.corpus), "--no-cluster", "--no-dedup", "--no-gitignore", "--max-workers", "1", "--max-concurrency", "1"]
    command += ["--backend", args.backend, "--model", args.model] if args.semantic else ["--code-only"]
    code, _, log, seconds = run_cli(ctx, command, env, 1800)
    if code:
        raise Unavailable("Graph extraction failed; retained log: " + log.relative_to(ctx.root).as_posix())
    # Upstream success alone cannot certify extraction coverage or original-file freshness.
    if not ctx.config_is_current() or ctx.files()[0] != files:
        raise Unavailable("Sources changed during extraction; no freshness receipt was advanced.")
    manifest = load_json(ctx.output / "manifest.json")
    graph_path = ctx.output / "graph.json"
    graph = load_json(graph_path)
    if not isinstance(manifest, dict) or not isinstance(graph, dict):
        raise Unavailable("Unsupported Graphify metadata structure.")
    nodes = graph.get("nodes")
    if not isinstance(nodes, list) or not isinstance(graph.get("edges", graph.get("links")), list):
        raise Unavailable("Unsupported Graphify graph structure.")
    represented = set()
    for node in nodes:
        if not isinstance(node, dict):
            raise Unavailable("Unsupported Graphify node structure.")
        source = str(node.get("source_file", "")).replace("\\", "/")
        if source.startswith(ctx.corpus.as_posix() + "/"):
            source = source[len(ctx.corpus.as_posix()) + 1:]
        represented.add(source)
    pending = []
    for relative, data in files.items():
        # Sibling output manifests use output.parent as their storage anchor;
        # node paths instead use the scan root. Keep both coordinate systems.
        entry = manifest.get("corpus/" + relative, manifest.get(relative, {}))
        if not isinstance(entry, dict):
            raise Unavailable("Unsupported Graphify manifest entry.")
        key = "semantic_hash" if Path(relative).suffix.lower() in {".md", ".mdx", ".txt", ".rst", ".html", ".pdf", ".docx", ".xlsx"} else "ast_hash"
        if entry.get(key) != hashlib.md5(data, usedforsecurity=False).hexdigest() or (relative not in represented and not (key == "ast_hash" and entry.get("ast_empty") is True)):
            pending.append(relative)
    receipt = {"schema": 1, "version": GRAPHIFY_VERSION, "location": digest(str(ctx.root).encode()), "config": ctx.config_hash, "sources": {p: digest(v) for p, v in files.items()}, "helper": digest(Path(__file__).read_bytes()), "graph": digest(graph_path.read_bytes()), "pending": pending, "seconds": seconds, "mode": "semantic" if args.semantic else "code-only", "log": log.relative_to(ctx.root).as_posix()}
    receipt['settings'] = ctx.settings_hash
    write_json(ctx.state / "receipt.json", receipt)
    return ctx.status(files)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "scope", "status", "refresh", "query"])
    parser.add_argument("question", nargs="?")
    parser.add_argument("--project-dir", default=str(Path(__file__).resolve().parents[4]))
    parser.add_argument("--executable")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--code-only", action="store_true")
    mode.add_argument("--semantic", action="store_true")
    mode.add_argument("--structural", action="store_true")
    parser.add_argument("--allow-inference", action="store_true")
    parser.add_argument("--backend", choices=["ollama", "openai", "claude", "gemini"])
    parser.add_argument("--model")
    parser.add_argument("--budget", type=int)
    parser.add_argument("--depth", type=int)
    parser.add_argument("--max-chars", type=int)
    parser.add_argument("--preset")
    args = parser.parse_args(argv)
    try:
        ctx = Context(args.project_dir)
        for name in ('budget', 'depth', 'max_chars'):
            if getattr(args, name) is None:
                setattr(args, name, ctx.settings['query'][name])
        if not 200 <= args.budget <= 4000 or not 1 <= args.depth <= 3 or not 500 <= args.max_chars <= 12000:
            raise Unavailable('Query bounds: budget 200–4000; depth 1–3; max-chars 500–12000.')
        if args.preset:
            if args.question or args.preset not in ctx.settings['presets']:
                raise Unavailable('Choose one project query preset or a literal question.')
            args.question = ctx.settings['presets'][args.preset]
        files, omitted = ctx.files()
        with ctx.locked():
            if args.action == "init":
                if not ctx.config_path.exists():
                    write_json(ctx.config_path, ctx.config)
                if not ctx.settings_path.exists():
                    write_json(ctx.settings_path, ctx.settings)
                if not ctx.repository and safe_path(ctx.root, "Project.md").is_file():
                    project = safe_path(ctx.root, "Project.md")
                    original = project.read_bytes()
                    text = original.decode("utf-8-sig")
                    if "](Project/Graphify.json)" not in text:
                        with project.open("ab") as stream:
                            stream.write(b"\n- [Optional Graphify scope](Project/Graphify.json)\n")
                    if '](Project/Graphify.settings.json)' not in text:
                        with project.open('ab') as stream:
                            stream.write(b'\n- [Optional Graphify settings](Project/Graphify.settings.json)\n')
                print("Scope configured; no extraction: " + ctx.config_path.relative_to(ctx.root).as_posix())
            elif args.action == "scope":
                result = {"included": [], "omitted": {}, "included_count": len(files), "omitted_count": len(omitted), "bytes": sum(map(len, files.values())), "truncated": False}
                for key, values in (("included", files), ("omitted", omitted)):
                    for path in values:
                        if len(json.dumps(result, ensure_ascii=False)) + len(path) + 100 > args.max_chars:
                            result["truncated"] = True
                            break
                        if key == "included":
                            result[key].append(path)
                        else:
                            result[key][path] = omitted[path]
                print(json.dumps(result, ensure_ascii=False))
            elif args.action == "status":
                print(json.dumps(ctx.status(files), ensure_ascii=False)[:args.max_chars])
            elif args.action == "refresh":
                result = refresh(ctx, files, args) if args.code_only or args.semantic else refresh_structural(ctx, files, args)
                print(json.dumps(result, ensure_ascii=False)[:args.max_chars])
            else:
                if not args.question or len(args.question) > 1000 or args.question.startswith("-"):
                    raise Unavailable("Supply a short discovery question, not CLI options.")
                if ctx.status(files)["state"] != "fresh":
                    raise Unavailable("Graph is absent, stale or incomplete.")
                env = environment(ctx)
                cli = executable(runtime_selection(ctx, args.executable), env)
                code, output, log, _ = run_cli(ctx, [*cli, "query", args.question, "--graph", str(ctx.output / "graph.json"), "--budget", str(args.budget), "--depth", str(args.depth), "--no-doc-demotion"], env, 30)
                if code:
                    raise Unavailable("Graph query unavailable/no match; log: " + log.relative_to(ctx.root).as_posix())
                if ctx.files()[0] != files or ctx.status(files)["state"] != "fresh":
                    raise Unavailable("Sources or graph changed during the query; use current original sources.")
                output = output.replace(str(ctx.corpus), ".").replace(ctx.corpus.as_posix(), ".")
                print(output[:args.max_chars - 60] + ("\n[Output bounded; verify original source sections.]" if len(output) > args.max_chars - 60 else ""))
        return 0
    except (Unavailable, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(("Graphify unavailable: " + str(error)[:600] + "\n" + FALLBACK)[:12000])
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
