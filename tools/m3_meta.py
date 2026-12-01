"""Check normal and deliberately regressed diagnostors on the frozen 36 cases."""
import argparse
import json
from pathlib import Path
import sys

from m2_adapters import ROOT
from evaltrace.protocol import digest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases",type=Path,required=True)
    parser.add_argument("--directory",type=Path,required=True)
    args=parser.parse_args()
    args.directory.mkdir(parents=True,exist_ok=False)
    manifest=json.loads((args.cases/"manifest.json").read_text(encoding="utf-8"))
    labels=json.loads((args.cases/"labels.json").read_text(encoding="utf-8"))
    source=(ROOT/"evaltrace/protocol.py").read_text(encoding="utf-8")
    replacements={
        "suppress_supported_causes":(
            'if linked and settings_match and differing == {component}',
            'if False and linked and settings_match and differing == {component}'),
        "force_reranking_default":(
            'finding = compare_case(case_id, left.get(case_id), right.get(case_id))',
            'finding = compare_case(case_id, left.get(case_id), right.get(case_id))\n        finding["stage"] = "reranking"'),
        "allow_multiple_changed_inputs":(
            'differing == {component}', 'component in differing'),
    }
    outcomes={}
    for name in ("normal",*replacements):
        altered=source
        if name!="normal":
            old,new=replacements[name]
            if source.count(old)!=1:
                raise ValueError("Mutation target changed; review the test design")
            altered=source.replace(old,new,1)
        namespace={"__name__":"evaltrace_controlled_mutant"}
        exec(compile(altered,str(ROOT/"evaltrace/protocol.py"),"exec"),namespace)
        failures=[]
        for item in manifest["cases"]:
            case_id=item["case_id"]
            document=json.loads((args.cases/(case_id+".json")).read_text(encoding="utf-8"))
            if digest(document)!=item["bundle_digest"]:
                raise ValueError("Frozen case changed")
            claim=namespace["diagnose"](document)["claims"][0]
            if any(claim.get(field)!=value for field,value in labels[case_id].items()):
                failures.append(case_id)
        outcomes[name]={"case_count":36,"failed_cases":failures,"failed_count":len(failures),
                        "gate":"rejected" if failures else "accepted","source_digest":digest(altered)}
    expected={"normal":0,"suppress_supported_causes":22,"force_reranking_default":16,
              "allow_multiple_changed_inputs":4}
    if any(outcomes[name]["failed_count"]!=count for name,count in expected.items()):
        raise AssertionError(outcomes)
    report={"protocol_digest":manifest["protocol_digest"],"baseline_cases":36,
            "normal_passed":36,"mutant_versions":3,"mutants_rejected":3,"outcomes":outcomes,
            "api_requests":0}
    (args.directory/"report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
