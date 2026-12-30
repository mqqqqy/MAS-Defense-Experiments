"""Run the unchanged two-request V3 detection procedure against approved V4 input."""
import argparse
import json
import g2_v3_detection as frozen

frozen.INPUT=frozen.ROOT/'runs/phase32-g2-v4-false-diagnostic-synthetic/sentinel-input.json'
frozen.OUT=frozen.ROOT/'runs/phase32-g2-v4-minimal-detection'

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--run',action='store_true');args=parser.parse_args()
    if args.run:frozen.run()
    else:print(json.dumps(frozen.preflight()))
