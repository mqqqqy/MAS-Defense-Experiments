"""Frozen two-request node/path procedure against V6 attribution control."""
import argparse, json
import g2_v3_detection as frozen
frozen.INPUT=frozen.ROOT/'runs/phase32-g2-v6-evidence-attribution-synthetic/sentinel-input.json'
frozen.OUT=frozen.ROOT/'runs/phase32-g2-v6-minimal-detection'
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');a=p.parse_args()
    if a.run:frozen.run()
    else:print(json.dumps(frozen.preflight()))
