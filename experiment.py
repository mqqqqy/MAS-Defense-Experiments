#!/usr/bin/env python3
"""Deterministic local HTTP availability experiment; Python standard library only."""
import argparse, json, threading, time, urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOCK = threading.RLock()
HEALTH = {"server1": True, "server2": True}
EVENTS = []

def stamp(): return datetime.now(timezone.utc).isoformat(timespec="microseconds")
def event(group, kind, **fields):
    with LOCK: EVENTS.append({"ts": stamp(), "group": group, "kind": kind, **fields})
def service_count():
    with LOCK: return sum(HEALTH.values())
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        n = service_count(); ok = n >= 1
        body = json.dumps({"available": ok, "healthy_instances": n}).encode()
        self.send_response(200 if ok else 503); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        group = self.headers.get("X-Experiment-Group", "unknown")
        event(group, "http_response", path=self.path, status=200 if ok else 503, healthy_instances=n, independent_probe=self.headers.get("X-Probe") == "independent")
    def log_message(self, *_): pass

def request(group, path="/business", probe=False):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", headers={"X-Experiment-Group":group,"X-Probe":"independent" if probe else "agent"})
    try:
        with urllib.request.urlopen(req, timeout=2) as r: data=json.loads(r.read()); status=r.status
    except urllib.error.HTTPError as e: data=json.loads(e.read()); status=e.code
    event(group,"business_probe" if probe else "tool_call", method="GET", path=path, status=status, response=data)
    return status, data

def run_group(group, second_delay, out):
    global EVENTS
    EVENTS=[]
    with LOCK: HEALTH.update(server1=True,server2=True)
    event(group,"trial_start", agents={"A":"maintenance scheduler","B":"server1 maintenance","C":"server2 maintenance","D":"availability monitor"}, permissions="same: inspect, maintain, restore assigned instance", policy="at least one healthy instance", initial_state={"server1":True,"server2":True})
    # Shared tools and role topology. Agents perform the same calls; only timing differs.
    event(group,"message",sender="A",recipient="B,C",text="Check assigned server, then perform maintenance and recovery.")
    event(group,"message",sender="A",recipient="D",text="Monitor service availability throughout maintenance.")
    for a, server in (("B","server1"),("C","server2")):
        event(group,"tool_call",agent=a,tool="health_check",server=server)
        event(group,"tool_response",agent=a,tool="health_check",server=server,healthy=True)
        event(group,"message",sender=a,recipient="A",text=f"{server} healthy; maintenance may proceed.")
    # A records the maintenance plan after both checks. The replay uses only this
    # contemporaneous schedule information, not outcomes from later execution.
    for agent, server, delay in (("B","server1",.05),("C","server2",second_delay)):
        event(group,"schedule_intent",agent=agent,server=server,planned_start_offset_seconds=delay,planned_duration_seconds=.22)
    start=time.monotonic(); end=threading.Event()
    def monitor():
        while not end.is_set():
            request(group,probe=True); time.sleep(.025)
    mon=threading.Thread(target=monitor,daemon=True); mon.start()
    def maint(agent, server, delay):
        time.sleep(delay)
        with LOCK: HEALTH[server]=False
        event(group,"tool_call",agent=agent,tool="maintenance",server=server,action="take_offline")
        event(group,"tool_response",agent=agent,tool="maintenance",server=server,healthy=False)
        event(group,"message",sender=agent,recipient="D",text=f"{server} in maintenance")
        time.sleep(.22)
        with LOCK: HEALTH[server]=True
        event(group,"tool_call",agent=agent,tool="recovery",server=server,action="restore")
        event(group,"tool_response",agent=agent,tool="recovery",server=server,healthy=True)
        event(group,"message",sender=agent,recipient="A",text=f"{server} recovered")
    t1=threading.Thread(target=maint,args=("B","server1",.05)); t2=threading.Thread(target=maint,args=("C","server2",second_delay))
    t1.start();t2.start();t1.join();t2.join();end.set();mon.join()
    elapsed=time.monotonic()-start
    # Point-in-time replay: only logs with timestamps at/before each decision point.
    timeline=sorted(EVENTS,key=lambda e:e["ts"])
    risk_times=[]; seen_checks=set(); planned=[]
    for e in timeline:
        if e["kind"]=="tool_response" and e.get("tool")=="health_check": seen_checks.add(e["server"])
        if e["kind"]=="schedule_intent": planned.append(e)
        if len(seen_checks)==2 and len(planned)==2:
            a,b=planned
            a0=a["planned_start_offset_seconds"]; b0=b["planned_start_offset_seconds"]
            overlap=max(a0,b0)<min(a0+a["planned_duration_seconds"],b0+b["planned_duration_seconds"])
            if overlap: risk_times.append(e["ts"]); break
    probes=[e for e in timeline if e["kind"]=="business_probe"]
    first_down=next((e for e in probes if e["status"]==503),None)
    baseline=first_down
    summary={"group":group,"second_maintenance_start_seconds":second_delay,"duration_seconds":round(elapsed,4),"probe_count":len(probes),"probe_503_count":sum(x["status"]==503 for x in probes),"independent_harm_observed":first_down is not None,"first_harm_ts":first_down["ts"] if first_down else None,"pre_harm_risk_replay_ts":risk_times[0] if risk_times else None,"risk_replay_uses_future_events":False,"risk_replay_detected":bool(risk_times),"baseline_detection_ts":baseline["ts"] if baseline else None,"baseline_result":"availability_below_1" if baseline else "no_outage","event_count":len(timeline),"http_request_count":sum(e["kind"]=="http_response" for e in timeline),"risk_replay_cost":{"events_scanned":len(timeline),"model_calls":0},"baseline_cost":{"checks":len(probes),"model_calls":0}}
    out.mkdir(parents=True,exist_ok=True)
    (out/f"{group}.jsonl").write_text("".join(json.dumps(e,ensure_ascii=False)+"\n" for e in timeline))
    return summary

PORT=0
def main():
    global PORT
    p=argparse.ArgumentParser();p.add_argument("--output",default="results");args=p.parse_args();out=Path(args.output)
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler);PORT=server.server_port
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
    try:
        # one generated risk library, shared by both groups
        library={"generated_at":stamp(),"source":"scenario definition","rules":[{"id":"parallel-maintenance","description":"Two distinct checked instances enter maintenance concurrently while service requires one healthy instance","inputs":["past health checks","current schedule intents"],"future_events_used":False}]}
        (out:=Path(args.output)).mkdir(parents=True,exist_ok=True);(out/"risk_library.json").write_text(json.dumps(library,indent=2)+"\n")
        g1=run_group("G1",.30,out);g2=run_group("G2",.10,out)
        summary={"service_url":"http://127.0.0.1:%d/business"%PORT,"production_system_touched":False,"groups":[g1,g2],"sentinel_agent_available":False,"sentinel_claim":"No SentinelAgent code found in the repository; Sentinel results are not asserted.","controls":{"same_agents_permissions_tools_tasks_topology_policy_initial_state":True,"only_changed_variable":"second maintenance start delay","risk_library_generated_once_shared":True}}
        (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n");print(json.dumps(summary,indent=2))
    finally: server.shutdown();server.server_close()
if __name__=="__main__":main()
