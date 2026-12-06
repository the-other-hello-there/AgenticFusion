"""Compare bounded text/graph discovery plus original evidence; no model calls."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("graph_context", ROOT / "AgenticFusionTemplate/.agents/skills/graphify/scripts/graph_context.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)


def excerpt(ctx, item):
    relative = item["path"]
    if Path(relative).name.casefold() in g.SECRET_NAMES or any(p.casefold() in {v.casefold() for v in g.BLOCKED} for p in relative.split("/")):
        raise ValueError("Evidence must be canonical knowledge, not account/generated data.")
    path = g.safe_path(ctx.root, item["path"])
    text = path.read_text(encoding="utf-8-sig")
    heading = item["heading"]
    lines = text.splitlines(keepends=True)
    starts = [i for i,line in enumerate(lines) if line.strip() == heading]
    if len(starts) != 1 or not heading.startswith("#"):
        raise ValueError("Evidence heading missing/ambiguous: " + item["path"])
    start = starts[0]
    level = len(heading) - len(heading.lstrip("#"))
    end = next((i for i in range(start+1, len(lines)) if re.match(r"^#{1,"+str(level)+r"} ", lines[i])),len(lines))
    result = item["path"] + "\n" + "".join(lines[start:end])
    if len(result) > 20000:
        raise ValueError("Evidence section too large; choose a narrower heading.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--tasks", required=True, help="JSON tasks with query, pattern, evidence[{path,heading}], required_literals")
    parser.add_argument("--executable")
    parser.add_argument("--output", required=True)
    parser.add_argument("--baseline-root", help="Optional preserved instruction tree for overhead comparison")
    parser.add_argument("--encoding", help="Optional installed tiktoken encoding; no automatic installation/download")
    args = parser.parse_args()
    ctx = g.Context(args.project_dir)
    encoder = None
    if args.encoding:
        import tiktoken
        # Populate tiktoken's local cache separately before an offline benchmark.
        encoder = tiktoken.get_encoding(args.encoding)
    def counts(text):
        return {"characters":len(text), "tokens":len(encoder.encode(text)) if encoder else None}
    tasks = json.loads(Path(args.tasks).read_text(encoding="utf-8-sig"))
    if not isinstance(tasks,list) or not 1 <= len(tasks) <= 30:
        raise ValueError("Supply 1–30 representative contextual tasks.")
    files, _ = ctx.files()
    results = []
    helper = ctx.root / ".agents/skills/graphify/scripts/graph_context.py"
    if ctx.repository:
        helper = ctx.root / "AgenticFusionTemplate/.agents/skills/graphify/scripts/graph_context.py"
    for task in tasks:
        start = time.monotonic()
        pattern = re.compile(task["pattern"], re.I)
        hits = []
        for path,data in files.items():
            if Path(path).suffix.lower() not in {".md",".mdx",".rst",".txt",".py",".ps1",".json"}:
                continue
            matched = 0
            for number,line in enumerate(data.decode("utf-8",errors="replace").splitlines(),1):
                if pattern.search(line):
                    hits.append(f"{path}:{number}:{line}\n")
                    matched += 1
                    if matched == 12:
                        break
        baseline = "".join(hits)[:6000]
        baseline_seconds = time.monotonic()-start
        start = time.monotonic()
        command = [sys.executable,"-X","utf8","-B",str(helper),"query",task["query"],"--project-dir",str(ctx.root)]
        if args.executable:
            command.extend(["--executable",args.executable])
        run = subprocess.run(command,capture_output=True,text=True,encoding="utf-8",timeout=60,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        seconds = time.monotonic()-start
        evidence = "\n".join(excerpt(ctx, item) for item in task["evidence"])
        literals_present = {literal:literal in evidence for literal in task["required_literals"]}
        paths = [item["path"] for item in task["evidence"]]
        skill = (helper.parents[1]/"SKILL.md").read_text(encoding="utf-8-sig")
        results.append({"query":task["query"],"evidence_sha256":g.digest(evidence.encode()),"source_evidence":counts(evidence),"oracle_literals_present":literals_present,
            "baseline":{"discovery":counts(baseline),"total_with_evidence":counts(baseline+evidence),"seconds":round(baseline_seconds,4),"paths_discovered":{p:p in baseline for p in paths},"output":baseline},
            "graph":{"exit_code":run.returncode,"discovery":counts(run.stdout),"skill_loading":counts(skill),"total_with_skill_and_evidence":counts(skill+run.stdout+evidence),"seconds":round(seconds,4),"paths_discovered":{p:p in run.stdout for p in paths},"output":run.stdout}})
    portable = ctx.root / "AgenticFusionTemplate" if ctx.repository else ctx.root
    def overhead(directory, agent):
        text = "".join((directory/name).read_text(encoding="utf-8-sig") for name in [agent,"Agentic-Fusion.md"])
        for skill in (directory/".agents/skills").glob("*/SKILL.md"):
            body = skill.read_text(encoding="utf-8-sig")
            match = re.match(r"---\s*\n(.*?)\n---",body,re.S)
            if match:
                text += match[1]
        return counts(text)
    ledger = ctx.output/"cost.json"
    report = {"schema":1,"scope":"Mechanical retrieval comparison; original sections checked against explicit literals. No agent reasoning, semantic recall or engineering outcome is graded.","encoding":args.encoding,"token_savings_measured":False,"tasks":results,"persistent_instructions":{a:overhead(portable,a) for a in ["AGENTS.md","CLAUDE.md"]},"graphify_cost_ledger":g.load_json(ledger) if ledger.exists() else None,"graphify_receipt":g.load_json(ctx.state/"receipt.json") if (ctx.state/"receipt.json").exists() else None,"limits":["Tokens are null without a real tokenizer; characters are not tokens.","Graphify ledger is provider-reported usage; it does not include primary-agent input/output or source/skill reads.","Baseline uses bounded line search; discovery/source oracles are supplied explicitly, so this is not a blind agent benchmark.","Use paired real Claude/Codex runs with native usage for total-token and requirement/skill-compliance conclusions."]}
    if args.baseline_root:
        report["baseline_persistent_instructions"] = {a:overhead(Path(args.baseline_root),a) for a in ["AGENTS.md","CLAUDE.md"]}
    g.write_json(Path(args.output).resolve(),report)
    print("Recorded retrieval counts, coverage, time and available build ledger. No inferred token savings.")


if __name__ == "__main__":
    main()
