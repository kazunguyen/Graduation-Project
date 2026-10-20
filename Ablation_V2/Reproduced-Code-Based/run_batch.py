"""Run the four full-cohort reproductions sequentially with durable status."""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import traceback

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
RUNS=HERE/"runs"
STATE=RUNS/"batch_status.json"
LOG=RUNS/"batch.log"
STATE_LOCK=threading.RLock()
JOB_ORDER=(("code","devign"),("code","reveal"),("paper","reveal"),("paper","devign"))


def now():
    return datetime.now(timezone.utc).isoformat()


def save(state):
    with STATE_LOCK:
        RUNS.mkdir(parents=True,exist_ok=True)
        tmp=STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        tmp.replace(STATE)


def status():
    if not STATE.is_file(): return {"status":"not_started"}
    state=json.loads(STATE.read_text(encoding="utf-8"))
    import psutil
    try:
        process=psutil.Process(state["pid"])
        state["worker_alive"]=not process.status()==psutil.STATUS_ZOMBIE and "--worker" in process.cmdline()
    except (psutil.NoSuchProcess,psutil.AccessDenied):
        state["worker_alive"]=False
    if LOG.is_file():
        with LOG.open("rb") as handle:
            handle.seek(max(state.get("log_start_bytes",0),LOG.stat().st_size-6000))
            lines=handle.read().decode("utf-8",errors="replace").splitlines()
            if "log_start_bytes" not in state:
                # Historical logs share this file; do not report a stopped
                # run's traceback as an error in the current live run.
                starts=[i for i,line in enumerate(lines) if line.startswith("Batch started:")]
                if starts:
                    lines=lines[starts[-1]:]
                if state.get("status")=="running" and state.get("phase")=="preflight":
                    lines=[]
            state["log_tail"]=lines[-12:]
    return state


def execute_notebook(job,state):
    import nbformat
    from nbclient import NotebookClient
    from reproduction_pipeline import file_hash

    folder="Reproduced-Code-Based" if job["variant"]=="code" else "Reproduced-Paper-Based"
    source=HERE.parent/folder/job["dataset"]/"full-pipeline.ipynb"
    destination=RUNS/"notebooks"/state["run_id"]/f"{job['variant']}_{job['dataset']}_attempt_{job['attempt']}.ipynb"
    destination.parent.mkdir(parents=True,exist_ok=True)
    notebook=nbformat.read(source,as_version=4)
    # Re-execute in a fresh kernel; retain the original downloaded notebook.
    for cell in notebook.cells:
        if cell.cell_type=="code":
            cell.outputs=[]
            cell.execution_count=None
    job.update(notebook=str(source),executed_notebook=str(destination),notebook_sha256=file_hash(source))
    active={"cell":None}
    stopped=threading.Event()

    def on_cell_start(cell,cell_index,**kwargs):
        if file_hash(HERE/"reproduction_pipeline.py")!=state["pipeline_sha256"]:
            raise RuntimeError("Pipeline source changed during the batch; restart after repair")
        if cell.cell_type!="code":
            return
        phase=next((name for name in ("audit","prepare","freeze","infer") if f"pipeline.{name}(" in cell.source),"configure")
        active["cell"]=cell
        with STATE_LOCK:
            state.update(phase=phase,cell_index=cell_index,updated_at=now())
            job["phase"]=phase
            save(state)
        print(f"{now()} {state['current_job']}: {phase}",flush=True)

    def on_cell_executed(cell,cell_index,**kwargs):
        nbformat.write(notebook,destination)
        with STATE_LOCK:
            reply=kwargs.get("execute_reply") or {}
            if reply.get("content",{}).get("status")=="ok":
                job[job["phase"]+"_completed_at"]=now()
            else:
                job[job["phase"]+"_error_at"]=now()
            save(state)

    def heartbeat():
        previous=None
        while not stopped.wait(10):
            cell=active["cell"]
            streams=[str(out.get("text","")) for out in list(cell.get("outputs",[])) if out.get("output_type")=="stream"] if cell else []
            progress="".join(streams).strip().splitlines()
            progress=progress[-1][:1000] if progress else None
            with STATE_LOCK:
                state.update(updated_at=now(),heartbeat_at=now())
                if progress:
                    state["last_progress"]=progress
                save(state)
            if progress and progress!=previous:
                print(f"{now()} {state['current_job']}: {progress}",flush=True)
                previous=progress

    monitor=threading.Thread(target=heartbeat,name="notebook-heartbeat",daemon=True)
    monitor.start()
    try:
        client=NotebookClient(notebook,timeout=None,kernel_name="python3",allow_errors=False,
                              on_cell_start=on_cell_start,on_cell_executed=on_cell_executed)
        # This WSL install has python3 but no `python` command. Pin the kernel
        # executable to the interpreter whose dependencies passed preflight.
        manager=client.create_kernel_manager()
        manager.kernel_spec.argv[0]=sys.executable
        client.execute(cwd=str(source.parent),cleanup_kc=True)
        completion_path=HERE.parent/folder/job["dataset"]/"test/completion.json"
        completion=json.loads(completion_path.read_text(encoding="utf-8"))
        if completion.get("status")!="complete":
            raise RuntimeError("Notebook ended without a completed inference result")
        if completion.get("request_error_count",0):
            raise RuntimeError(f"Retryable Vertex request errors: {completion['request_error_count']}")
        job["evaluation"]=completion["evaluation"]
        job["output"]=str(completion_path.parent)
    finally:
        stopped.set()
        monitor.join(timeout=12)
        nbformat.write(notebook,destination)


def retryable(exc):
    message=str(exc)
    return any(marker in message for marker in (
        "Retryable Vertex request errors", "Another reproduction pipeline is running",
        "TimeoutExpired", "TimeoutError", "DeadKernelError", "ConnectionError",
        "ConnectionResetError", "ServiceUnavailable", "ResourceExhausted",
    ))


def worker():
    import fcntl
    RUNS.mkdir(parents=True,exist_ok=True)
    lock=(RUNS/".batch.lock").open("a")
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        print("A reproduction batch is already running.",flush=True)
        return
    # Bound CPU and RAM use; these operational settings are recorded in Config.
    os.environ.setdefault("OMP_NUM_THREADS","4")
    os.environ.setdefault("MKL_NUM_THREADS","4")
    os.environ.setdefault("OPENBLAS_NUM_THREADS","4")
    from reproduction_pipeline import file_hash
    from run_readiness import inspect
    run_id=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if STATE.is_file():
        history=RUNS/"history"
        history.mkdir(exist_ok=True)
        (history/(run_id+"_previous_status.json")).write_bytes(STATE.read_bytes())
    state={"status":"running","run_id":run_id,"pid":os.getpid(),"started_at":now(),"updated_at":now(),"phase":"preflight","pipeline_sha256":file_hash(HERE/"reproduction_pipeline.py"),"inference_workers":10,"joern_workers":1,"jobs":[{"variant":v,"dataset":d,"status":"pending","attempt":0} for v,d in JOB_ORDER]}
    state["log_start_bytes"]=LOG.stat().st_size if LOG.is_file() else 0
    save(state)
    print(f"{now()} Batch {run_id}: preflight started",flush=True)
    try:
        model=HERE/"kaggle_gpu_job/downloads/quangdung1111-grace-kaggle-gpu-ipynb/downloads/model"
        preflight=inspect(model_dir=model)
        import importlib.util
        preflight["notebook_dependencies"]={name:bool(importlib.util.find_spec(name)) for name in ("nbclient","nbformat","jupyter_client","ipykernel")}
        save_report=RUNS/"preflight.json"
        save_report.write_text(json.dumps(preflight,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        inference_ready = (preflight["fpt_api_configured"] if preflight.get("provider") == "FPT AI Factory"
                           else preflight["adc_refresh_ok"] and preflight["vertex_project"] and preflight["vertex_location"])
        required=(all(preflight["dependencies"].values()),all(preflight["notebook_dependencies"].values()),inference_ready,preflight["local_codet5_checkpoint_present"],preflight["joern_tools_present"])
        if not all(required):
            raise RuntimeError("Runtime preflight failed; see runs/preflight.json (credentials are never printed)")
        import torch
        torch.set_num_threads(4)
        torch.set_num_interop_threads(1)
        print("Batch started: code/devign, code/reveal, paper/reveal, paper/devign; full test cohorts, 10 Vertex workers, 1 Joern worker.",flush=True)
        for job in state["jobs"]:
            job.update(status="running",started_at=now())
            state.update(current_job=job["variant"]+"/"+job["dataset"],updated_at=now())
            save(state)
            for attempt in range(1,4):
                job.update(attempt=attempt,status="running")
                save(state)
                try:
                    execute_notebook(job,state)
                    break
                except Exception as exc:
                    job.setdefault("errors",[]).append({"attempt":attempt,"at":now(),"type":type(exc).__name__,"message":str(exc)[-4000:]})
                    if attempt==3 or not retryable(exc):
                        raise
                    delay=30*attempt
                    state.update(phase="retry_wait",updated_at=now())
                    job["status"]="retry_wait"
                    save(state)
                    print(f"{now()} {state['current_job']}: retry {attempt+1}/3 in {delay}s from reusable checkpoints",flush=True)
                    time.sleep(delay)
            job.update(status="complete",completed_at=now())
            save(state)
        state.update(status="complete",phase="complete",completed_at=now(),updated_at=now())
        save(state)
        print("All four reproduction runs completed.",flush=True)
    except BaseException as exc:
        state.update(status="failed",updated_at=now(),error_type=type(exc).__name__,error=str(exc)[-4000:])
        for job in state["jobs"]:
            if job["status"]=="running": job["status"]="failed"
        save(state)
        traceback.print_exc()
        raise
    finally:
        lock.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("start","status","--worker","start-inside"),nargs="?",default="status")
    # --worker is parsed separately to avoid ambiguous optional-argument syntax.
    if "--worker" in sys.argv:
        worker()
        return
    action=parser.parse_args().action
    if os.name=="nt":
        script=str(Path(__file__).resolve())
        script="/mnt/"+script[0].lower()+"/"+script[3:].replace("\\","/")
        inside="start-inside" if action=="start" else "status"
        result=subprocess.run(["wsl.exe","-e","/usr/bin/python3",script,inside],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
        print(result.stdout)
        if result.returncode: print(result.stderr[-3000:])
        sys.exit(result.returncode)
    elif action=="start-inside" or action=="start":
        previous=status()
        if previous.get("worker_alive"):
            print(json.dumps(previous,ensure_ascii=False,indent=2))
            return
        RUNS.mkdir(parents=True,exist_ok=True)
        with LOG.open("ab",buffering=0) as log:
            process=subprocess.Popen([sys.executable,"-u",str(Path(__file__).resolve()),"--worker"],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        print(json.dumps({"launched_pid":process.pid,"status_path":str(STATE),"log_path":str(LOG)},ensure_ascii=False,indent=2))
    else:
        print(json.dumps(status(),ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
