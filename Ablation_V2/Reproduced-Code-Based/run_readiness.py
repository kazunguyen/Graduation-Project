"""Inspect the real WSL runtime and credentials without printing secrets."""
from pathlib import Path
import importlib.util
import json
import os
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]

from fpt_provider import load_fpt_settings, fpt_identity, fpt_sdk


def load_vertex_environment(root=ROOT):
    root=Path(root)
    allowed={"VERTEX_PROJECT","VERTEX_LOCATION","GOOGLE_CLOUD_PROJECT","GOOGLE_CLOUD_LOCATION","GOOGLE_APPLICATION_CREDENTIALS","JOERN_HOME"}
    joern_candidates=[]
    for path in (root/".env",root/"Graduation-Project/.env"):
        if path.is_file():
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                key,separator,value=line.strip().removeprefix("export ").partition("=")
                if separator and key.strip() in allowed:
                    key,value=key.strip(),value.strip().strip("\"'")
                    if key=="JOERN_HOME":
                        joern_candidates.insert(0,value)
                    elif value:
                        if key=="VERTEX_PROJECT":
                            # The project in the workspace .env must replace a
                            # stale value inherited by a restarted notebook.
                            os.environ[key]=value
                        else:
                            os.environ.setdefault(key,value)
    current=os.environ.get("JOERN_HOME")
    candidates=([current] if current else [])+joern_candidates+[
        str(Path.home()/"tools/joern/y/joern-cli"),
        "/home/yungn/tools/joern/y/joern-cli",
    ]
    if os.name=="nt":
        # Linux paths are resolved by WSL when Windows calls Joern.
        selected=next(iter(joern_candidates),current or candidates[-1])
    else:
        selected=next((candidate for candidate in candidates if all(
            (Path(candidate).expanduser()/name).is_file()
            and os.access(Path(candidate).expanduser()/name,os.X_OK)
            for name in ("joern-parse","joern-export")
        )),current or next(iter(joern_candidates),candidates[-1]))
    os.environ["JOERN_HOME"]=selected
    if not os.environ.get("VERTEX_PROJECT") and os.environ.get("GOOGLE_CLOUD_PROJECT"):
        os.environ["VERTEX_PROJECT"]=os.environ["GOOGLE_CLOUD_PROJECT"]
    if not os.environ.get("VERTEX_LOCATION") and os.environ.get("GOOGLE_CLOUD_LOCATION"):
        os.environ["VERTEX_LOCATION"]=os.environ["GOOGLE_CLOUD_LOCATION"]


def inspect(probe=False,model_dir=None):
    load_vertex_environment()
    modules=("torch","transformers","numpy","yaml","pyarrow","sklearn","rapidfuzz","google.genai","google.auth","psutil")
    settings=load_fpt_settings()
    if settings is not None:
        modules=tuple(name for name in modules if name not in ("google.genai","google.auth"))
    dependencies={}
    for name in modules:
        try:
            dependencies[name]=bool(importlib.util.find_spec(name))
        except (ModuleNotFoundError, ValueError):
            dependencies[name]=False
    import shutil
    cuda_available=False
    if dependencies["torch"]:
        import torch
        cuda_available=torch.cuda.is_available()
    report={"python":sys.executable,"dependencies":dependencies,"cuda_available":cuda_available,"disk_free_gb":round(shutil.disk_usage(ROOT).free/1024**3,2)}
    if dependencies["psutil"]:
        import psutil
        report["available_ram_gb"]=round(psutil.virtual_memory().available/1024**3,2)
        report["cpu_count"]=psutil.cpu_count()
    snapshots=Path.home()/".cache/huggingface/hub/models--Salesforce--codet5-base/snapshots"
    ref=snapshots.parent/"refs/main"
    checkpoint=snapshots/ref.read_text().strip() if ref.is_file() else None
    downloaded=HERE/"kaggle_gpu_job/downloads/quangdung1111-grace-kaggle-gpu-ipynb/downloads/model"
    if model_dir is not None:
        checkpoint=Path(model_dir).expanduser().resolve()
    elif downloaded.is_dir():
        checkpoint=downloaded
    report["local_codet5_checkpoint_present"]=bool(checkpoint and checkpoint.is_dir() and (list(checkpoint.glob("*.bin")) or list(checkpoint.glob("*.safetensors"))))
    report["model_dir"]=str(checkpoint) if checkpoint else None
    home=Path(os.environ.get("JOERN_HOME","/home/yungn/tools/joern/y/joern-cli"))
    report["joern_home"]=str(home)
    report["joern_tools_present"]=all((home/name).is_file() for name in ("joern-parse","joern-export"))
    if settings is None:
        try:
            import google.auth
            from google.auth.transport.requests import Request
            credentials,project=google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            credentials.refresh(Request())
            report["adc_refresh_ok"]=True
            if not os.environ.get("VERTEX_PROJECT") and project:
                os.environ["VERTEX_PROJECT"]=project
        except Exception as exc:
            report["adc_refresh_ok"]=False
            report["adc_error_type"]=type(exc).__name__
        report["vertex_project"]=os.environ.get("VERTEX_PROJECT")
        report["vertex_location"]=os.environ.get("VERTEX_LOCATION")
        if probe and report["adc_refresh_ok"] and report["vertex_project"] and report["vertex_location"]:
            from google import genai
            from google.genai import types
            import yaml
            contract=yaml.safe_load((ROOT/"Graduation-Project/STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml").read_text(encoding="utf-8"))
            inf=contract["inference_config"]
            try:
                client=genai.Client(vertexai=True,project=report["vertex_project"],location=report["vertex_location"])
                response=client.models.generate_content(model=contract["backbone_llm"]["model"],contents="Reply with exactly the single digit 0.",config=types.GenerateContentConfig(temperature=inf["temperature"],seed=inf["seed"],max_output_tokens=inf["max_tokens"]))
                report["vertex_model_request_ok"]=bool(response.text)
                client.close()
            except Exception as exc:
                report["vertex_model_request_ok"]=False
                report["vertex_error_type"]=type(exc).__name__
                report["vertex_error_code"]=getattr(exc,"code",None)
    else:
        report.update(fpt_identity(settings))
        report["fpt_api_configured"]=bool(settings["api_key"])
        if probe:
            try:
                genai,types=fpt_sdk(settings)
                client=genai.Client()
                response=client.models.generate_content(model=settings["model"],
                    contents="Reply with exactly the single digit 0.",
                    config=types.GenerateContentConfig(temperature=0.0,seed=42,max_output_tokens=256))
                report["fpt_model_request_ok"]=bool(response.text)
                client.close()
            except Exception as exc:
                report["fpt_model_request_ok"]=False
                report["fpt_error_type"]=type(exc).__name__
    report["outputs"]={}
    for folder in ("Reproduced-Code-Based","Reproduced-Paper-Based"):
        for dataset in ("devign","reveal"):
            path=HERE.parent/folder/dataset/"test"
            report["outputs"][folder+"/"+dataset]={name:(path/name).is_file() for name in ("run_manifest.json","freeze.json","completion.json")}
    return report


if __name__=="__main__":
    if os.name=="nt":
        path="/mnt/"+str(HERE/Path(__file__).name)[0].lower()+"/"+str(HERE/Path(__file__).name)[3:].replace("\\","/")
        result=subprocess.run(["wsl.exe","-e","python3",path,*sys.argv[1:]],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=120)
        print(result.stdout)
        if result.returncode:
            print(result.stderr[-3000:])
        sys.exit(result.returncode)
    print(json.dumps(inspect(probe="--probe" in sys.argv),ensure_ascii=False,indent=2))
