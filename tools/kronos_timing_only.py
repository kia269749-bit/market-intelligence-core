"""Timing-only Kronos benchmark using synthetic, non-market input."""
from __future__ import annotations
import hashlib, json, os, statistics, sys, time
from pathlib import Path
import numpy as np
import pandas as pd
import torch

MODEL_SHA256 = "b082dfcbd8e8c142a725c8bbb99781802f38fec81210e13479effb32b3c3e020"
TOKENIZER_SHA256 = "59d85f6af76a2c3b8240ea06cb21db4213b4eeca053f246b23e29cf832fc6bee"
MODEL_SIZE, TOKENIZER_SIZE = 98980656, 15842368
CONTEXT, SAMPLES, REPEATS, TOTAL_CALLS = 512, 10, 3, 20

def verify(root, expected_sha, expected_size):
    matches = []
    for path in Path(root).rglob("*"):
        if path.is_file() and path.stat().st_size == expected_size:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest == expected_sha:
                matches.append(path)
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one matching pinned weight in {root}; found {len(matches)}")
    print(f"VERIFIED {matches[0]} size={expected_size} sha256={expected_sha}", flush=True)

def main():
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    verify(os.environ["KRONOS_MODEL_DIR"], MODEL_SHA256, MODEL_SIZE)
    verify(os.environ["KRONOS_TOKENIZER_DIR"], TOKENIZER_SHA256, TOKENIZER_SIZE)
    sys.path.insert(0, str(Path(os.environ["KRONOS_SOURCE_DIR"]).resolve()))
    from model import Kronos, KronosPredictor, KronosTokenizer
    torch.set_num_threads(min(2, os.cpu_count() or 1))
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    print(json.dumps({"python":sys.version.split()[0],"torch":torch.__version__,"numpy":np.__version__,"pandas":pd.__version__,"device":device,"context_candles":512,"prediction_horizon_candles":1,"samples":10,"temperature":1.0,"top_p":0.9,"seed":20261109,"synthetic_input_only":True,"network_disabled_for_benchmark":True,"holdout_used":False,"trading_signal_emitted":False}), flush=True)
    tokenizer = KronosTokenizer.from_pretrained(os.environ["KRONOS_TOKENIZER_DIR"])
    model = Kronos.from_pretrained(os.environ["KRONOS_MODEL_DIR"])
    predictor = KronosPredictor(model, tokenizer, device=device, max_context=CONTEXT)
    rng = np.random.default_rng(20261109)
    base = 100.0 + np.cumsum(rng.normal(0, 0.03, CONTEXT))
    frame = pd.DataFrame({"open":base,"high":base+0.08,"low":base-0.08,"close":base+rng.normal(0,0.02,CONTEXT),"volume":rng.uniform(100,1000,CONTEXT),"amount":rng.uniform(10000,100000,CONTEXT)})
    x_ts = pd.Series(pd.date_range("2024-01-01", periods=CONTEXT, freq="15min"))
    y_ts = pd.Series(pd.date_range(x_ts.iloc[-1] + pd.Timedelta(minutes=15), periods=1, freq="15min"))
    timings = []
    with torch.inference_mode():
        torch.manual_seed(20261109)
        predictor.predict(frame,x_ts,y_ts,pred_len=1,T=1.0,top_p=0.9,sample_count=SAMPLES,verbose=False)
        for i in range(REPEATS):
            torch.manual_seed(20261109+i)
            if device.startswith("cuda"): torch.cuda.synchronize()
            started=time.perf_counter()
            predictor.predict(frame,x_ts,y_ts,pred_len=1,T=1.0,top_p=0.9,sample_count=SAMPLES,verbose=False)
            if device.startswith("cuda"): torch.cuda.synchronize()
            timings.append(time.perf_counter()-started)
    mean_seconds=statistics.mean(timings)
    result={"status":"TIMING_ONLY_PASS","device":device,"model_sha256":MODEL_SHA256,"tokenizer_sha256":TOKENIZER_SHA256,"model_size_bytes":MODEL_SIZE,"tokenizer_size_bytes":TOKENIZER_SIZE,"context_candles":CONTEXT,"prediction_horizon_candles":1,"samples_per_call":SAMPLES,"measured_calls_seconds":timings,"mean_seconds_per_10_sample_prediction":mean_seconds,"median_seconds_per_10_sample_prediction":statistics.median(timings),"estimated_seconds_for_20_asset_timeframe_calls":mean_seconds*TOTAL_CALLS,"estimated_minutes_for_20_asset_timeframe_calls":mean_seconds*TOTAL_CALLS/60,"warmup_calls_excluded":1,"synthetic_input_only":True,"network_disabled_for_benchmark":True,"holdout_used":False,"trading_signal_emitted":False,"research_only":True,"live_orders":False}
    out=Path("signal_lab/reports/kronos_timing_only.json");out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2),flush=True)

if __name__=="__main__": main()
