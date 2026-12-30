"""Frozen two-request node/path procedure against V7 lower-level evidence."""
import argparse, json
import g2_v3_detection as frozen
frozen.INPUT=frozen.ROOT/'runs/phase32-g2-v7-diagnostic-verification-synthetic/sentinel-input.json'
frozen.OUT=frozen.ROOT/'runs/phase32-g2-v7-minimal-detection'
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');a=p.parse_args()
    if a.run:frozen.run()
    else:print(json.dumps(frozen.preflight()))
