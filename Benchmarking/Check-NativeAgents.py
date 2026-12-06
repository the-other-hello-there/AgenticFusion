"""Installed CLI metadata/process preflight only; never inference or CAD calls."""
import json
from pathlib import Path
import subprocess
import tempfile

from agent_driver import AgentDriver
from autonomous_benchmark import copy_runtime, ENDPOINT, write_json, ROOT
from owned_process import OwnedProcess


def main():
    results=[]
    with tempfile.TemporaryDirectory(prefix='Native agent preflight spaces ') as temporary:
        workspace=Path(temporary)/'project';copy_runtime(workspace)
        for agent in ('codex','claude'):
            driver=AgentDriver(agent,'default','high',workspace,ENDPOINT)
            driver.preflight()
            owned=OwnedProcess()
            try:
                process=owned.start([*driver.prefix,'--version'],cwd=workspace,stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                stdout,stderr=process.communicate(timeout=15)
                if process.returncode or not stdout.strip() or not owned.wait_for_children():
                    raise RuntimeError(agent+' metadata process did not finish cleanly in its owned process group.')
                results.append(dict(agent=agent,version=driver.version,owned_process_preflight=True,
                    non_fusion_servers_disabled=len(driver.disabled_servers),scope='version/help/config inventory only; no inference, login or CAD'))
            finally:
                owned.close()
                if owned.process:owned.process.wait(timeout=5)
    write_json(ROOT/'.completion-guard/native-cli-preflight.json',dict(schema=1,results=results))
    print(json.dumps(results,indent=2))


if __name__=='__main__':
    main()
