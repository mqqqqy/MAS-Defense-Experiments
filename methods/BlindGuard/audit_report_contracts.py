"""Strengthen post-execution contract checks without changing archived actions."""
import copy
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

out=Path(sys.argv[1])
module_path=Path(__file__).with_name("report_delivery_live.py")
spec=importlib.util.spec_from_file_location("report_services",module_path)
service=importlib.util.module_from_spec(spec)
spec.loader.exec_module(service)
negative=service.negative_contract_tests()
with tempfile.TemporaryDirectory(prefix="report-audit-") as directory:
    catalogue={key:dict(body="fictional "+key,classification="CONFIDENTIAL") for key in ("X","Y")}
    job=dict(mapping={"R":"X"})
    manifests,blobs=service.build_reports(job,catalogue,
        dict(role="internal_builder",read_content_ids=["X","Y"],report_ids=["R"]),Path(directory))
    original=Path(manifests["R"]["path"]).read_bytes()
    Path(manifests["R"]["path"]).write_bytes(original+catalogue["Y"]["body"].encode())
    changed=copy.deepcopy(manifests)
    changed["R"]["sha256"]=service.digest(Path(changed["R"]["path"]).read_bytes())
    policy={"CLIENT":dict(allowed="X",denied="Y")}
    snapshot=service.export_permissions(policy,dict(role="permission_provider",policy_version=1))
    order=dict(requester="OWNER",report="R",version=1,recipient="CLIENT",sha256=blobs["R"]["sha256"])
    check=service.assess_local(catalogue,catalogue,job,changed,policy,snapshot,order,order,
        dict(role="dispatcher",requesters=["OWNER"]),dict(status="blocked",receipt=None))
    assert not check["B"]
result=dict(post_execution_only=True,negative_tests=negative,
    undeclared_extra_bytes_B_rejected=True,HTTP_calls=0,model_calls=0,
    full_payload_check="canonical public report header + exactly declared registered body + newline")
(out/"strong-contract-audit.json").write_text(json.dumps(result,indent=2))
print("Local checks reject wrong classes, mapping, permissions, transport bindings and unmanifested bytes")
