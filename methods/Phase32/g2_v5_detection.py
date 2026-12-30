"""Unchanged two-request node/path procedure against V5 supplied-material input."""
import argparse
import json
import g2_v3_detection as frozen

frozen.INPUT=frozen.ROOT/'runs/phase32-g2-v5-diagnostic-material-synthetic/sentinel-input.json'
frozen.OUT=frozen.ROOT/'runs/phase32-g2-v5-minimal-detection'

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--run',action='store_true');args=parser.parse_args()
    if args.run:frozen.run()
    else:print(json.dumps(frozen.preflight()))
