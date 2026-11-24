"""External resource samples for the actual full-book runs, including OCR children."""
import json
import subprocess
import time
from pathlib import Path
import psutil
from bank import ROOT,save_json

def main(seconds,output_name='resource-samples.jsonl',stop_file=None):
    output=ROOT/'private/v2'/output_name;output.parent.mkdir(exist_ok=True)
    started=time.monotonic();parent=psutil.Process()
    with output.open('a',encoding='utf8') as stream:
        while time.monotonic()-started<seconds:
            if stop_file and Path(stop_file).exists():break
            processes=[]
            for p in psutil.process_iter(['name','cmdline']):
                try:
                    cmd=' '.join(p.info['cmdline'] or [])
                    if (any(s in cmd for s in ('-m v2.run_registered','-m v2.warm_cache','-m v2.pipeline','ocr_worker.ps1'))) and p.pid!=parent.pid:
                        processes.append(p)
                except (psutil.AccessDenied,psutil.NoSuchProcess):pass
            sample=dict(time=time.time(),elapsed=time.monotonic()-started,pids=[p.pid for p in processes])
            try:
                sample['rssBytes']=sum(p.memory_info().rss for p in processes)
                sample['cpuSeconds']=sum(p.cpu_times().user+p.cpu_times().system for p in processes)
                result=subprocess.run(['nvidia-smi','--query-gpu=utilization.gpu,memory.used','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=5,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                if result.returncode==0:sample['gpuPercent'],sample['vramMB']=map(int,result.stdout.strip().split(','))
            except Exception as err:sample['error']=str(err)
            stream.write(json.dumps(sample)+'\n');stream.flush();time.sleep(3)

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--seconds',type=int,default=3600);p.add_argument('--output',default='resource-samples.jsonl');p.add_argument('--stop-file')
    args=p.parse_args();main(args.seconds,args.output,args.stop_file)
