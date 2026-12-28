"""Synthetic CLI and independent Decimal/scalar oracle; no external dependencies."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_DOWN, localcontext
from fractions import Fraction
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
CLI = SKILL / "scripts" / "audit.py"
spec = importlib.util.spec_from_file_location("metric_audit", CLI)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
BASE = json.loads((SKILL / "examples" / "complete.json").read_text())


def reference(d):
    labels, pairs = d["labels"], d["pairs"]
    digits, zero = d["precision"], d["zero_denominator"]
    mode = {"half_even": ROUND_HALF_EVEN, "half_up": ROUND_HALF_UP, "truncate": ROUND_DOWN}[d["rounding"]]
    def div(a, b):
        if b:
            return Fraction(a, b)
        return Fraction(0) if zero == "zero" else None
    def vals(tp, fp, fn):
        return [div(tp, tp+fp), div(tp, tp+fn), div(2*tp, 2*tp+fp+fn)]
    def fmt(f):
        if f is None:
            return None
        with localcontext() as c:
            c.prec = 80
            return format((Decimal(f.numerator)/Decimal(f.denominator)).quantize(Decimal(1).scaleb(-digits), rounding=mode), "f")
    matrix = [[sum(p["truth"]==t and p["prediction"]==v for p in pairs) for v in labels] for t in labels]
    counts = []
    scores = []
    for label in labels:
        cats = [0,0,0,0]
        for p in pairs:
            t, v = p["truth"]==label, p["prediction"]==label
            cats[{(True,True):0,(False,True):1,(True,False):2,(False,False):3}[t,v]] += 1
        counts.append(cats)
        scores.append(vals(*cats[:3]))
    aggregates = {}
    if "micro" in d["averages"]:
        aggregates["micro"]=vals(*(sum(c[i] for c in counts) for i in range(3)))
    if "macro" in d["averages"]:
        aggregates["macro"]=[None if any(s[i] is None for s in scores) else sum(s[i] for s in scores)/len(scores) for i in range(3)]
    return matrix, counts, scores, aggregates, fmt


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "input.json"

    def invoke(self, value=None, raw=None, path=None):
        p=path or self.file
        if raw is not None:
            self.file.write_bytes(raw)
        elif value is not None:
            self.file.write_text(json.dumps(value),encoding="utf-8")
        proc=subprocess.run([sys.executable,str(CLI),str(p)],capture_output=True,timeout=4)
        self.assertEqual(proc.stderr,b"")
        return proc.returncode,json.loads(proc.stdout),proc.stdout

    def invalid(self, value=None, raw=None, path=None):
        code,result,_=self.invoke(value,raw,path)
        self.assertEqual(code,3)
        self.assertEqual(result,{"status":"INVALID","error":"invalid, unreadable, or changed input"})

    def test_examples(self):
        for name, expected in (("complete",0),("contradicted",1),("incomplete",2)):
            with self.subTest(name=name):
                code,result,raw=self.invoke(path=SKILL/"examples"/(name+".json"))
                self.assertEqual(code,expected)
                self.assertEqual(raw,(SKILL/"examples"/(name+".report.json")).read_bytes())

    def test_seeded_oracle(self):
        rng=random.Random(37820)
        for i in range(108):
            d={"labels":["α","café","red","blue","green","猫"][:1+i%6],
               "precision":i%9,"rounding":("half_even","half_up","truncate")[(i//9)%3],
               "zero_denominator":("zero","undefined")[(i//27)%2],
               "averages":(["micro","macro"],["macro"],["micro"],[])[(i//3)%4]}
            subset=d["labels"] if i%3 else d["labels"][:max(1,len(d["labels"])-1)]
            d["pairs"]=[{"truth":rng.choice(subset),"prediction":rng.choice(subset)} for _ in range(1+rng.randrange(80))]
            matrix,counts,scores,aggregates,fmt=reference(d)
            keys=("tp","fp","fn","tn")
            ms=("precision","recall","f1")
            d["claims"]=[{"label":l,**dict(zip(keys,c)),**dict(zip(ms,map(fmt,v)))} for l,c,v in zip(d["labels"],counts,scores)]
            d["aggregate_claims"]={a:dict(zip(ms,map(fmt,v))) for a,v in aggregates.items()}
            if i%3==1: del d["claims"][0]["fn"]
            if i%3==2:
                d["claims"][0]["tp"]=(d["claims"][0]["tp"]+1)%(len(d["pairs"])+1)
                d["claims"][0].pop("recall")
            expected=(0,2,1)[i%3]
            code,report,raw=self.invoke(d)
            self.assertEqual(self.invoke(d)[2],raw)
            self.assertEqual(code,expected)
            self.assertEqual(report["confusion_matrix"],matrix)
            findings={"PASS":0,"FAIL":0,"REVIEW":0}
            def check(entry,claim,key,v,metric=False):
                expected=fmt(v) if metric else v
                present=key in claim
                status="REVIEW" if not present else "PASS" if claim[key]==expected else "FAIL"
                findings[status]+=1
                wanted={"claimed":claim.get(key),"expected":expected,"present":present,"status":status}
                if metric:wanted["exact"]=None if v is None else {"numerator":v.numerator,"denominator":v.denominator}
                self.assertEqual(entry,wanted)
            for row,c,v,claim in zip(report["rows"],counts,scores,d["claims"]):
                self.assertEqual(row["label"],claim["label"])
                for k,x in zip(keys,c):check(row["counts"][k],claim,k,x)
                for k,x in zip(ms,v):check(row["metrics"][k],claim,k,x,True)
            for a,v in aggregates.items():
                for k,x in zip(ms,v):check(report["aggregates"][a][k],d["aggregate_claims"][a],k,x,True)
            self.assertEqual(report["findings"],findings)

    def test_rounding_lattice(self):
        for a in range(21):
            for b in range(max(1,a),22):
                f=Fraction(a,b)
                for digits in range(9):
                    for mode, dec in (("half_even",ROUND_HALF_EVEN),("half_up",ROUND_HALF_UP),("truncate",ROUND_DOWN)):
                        with localcontext() as c:
                            c.prec=80
                            expected=format((Decimal(a)/Decimal(b)).quantize(Decimal(1).scaleb(-digits),rounding=dec),"f")
                        self.assertEqual(audit.rounded(f,digits,mode),expected)

    def test_zero_denominator(self):
        d=copy.deepcopy(BASE)
        d["zero_denominator"]="zero"
        d["claims"]=[]
        d["aggregate_claims"]={}
        code,r,_=self.invoke(d)
        self.assertEqual(code,2)
        self.assertEqual(r["rows"][2]["metrics"]["precision"]["exact"],{"numerator":0,"denominator":1})
        self.assertEqual(r["aggregates"]["macro"]["precision"]["exact"],{"numerator":5,"denominator":9})

    def test_missing_vs_null(self):
        d=copy.deepcopy(BASE)
        d["claims"][2].pop("precision")
        code,r,_=self.invoke(d)
        self.assertEqual(code,2)
        self.assertEqual(r["rows"][2]["metrics"]["precision"],{"claimed":None,"expected":None,"exact":None,"present":False,"status":"REVIEW"})
        d["claims"][2]["precision"]="0.000"
        self.assertEqual(self.invoke(d)[0],1)

    def test_f1_from_exact_counts(self):
        d={"labels":["a","b"],"pairs":[{"truth":"a","prediction":"a"},{"truth":"b","prediction":"a"},{"truth":"a","prediction":"b"}],"precision":0,"rounding":"half_even","zero_denominator":"zero","averages":[]}
        _,r,_=self.invoke(d)
        self.assertEqual(r["rows"][0]["metrics"]["f1"]["exact"],{"numerator":1,"denominator":2})
        self.assertEqual(r["rows"][0]["metrics"]["f1"]["expected"],"0")

    def test_invalid_raw(self):
        for raw in (b"[]",b"{",b"\xff",b"{}",b'{"labels":[],"labels":[]}',b'{"x":NaN}',b'{"x":Infinity}',b'{"x":0.1}',b'{"x":999999999999999999999999999}',b"["*2000+b"]"*2000,b" "* (512*1024+1)):
            with self.subTest(raw=raw[:24]):self.invalid(raw=raw)

    def test_invalid_schema(self):
        changes=[
            ("labels",[]),("labels",["x","x"]),("labels",[True]),("labels",["\ud800"]),("labels",["x\n"]),("labels",["x"*81]),
            ("pairs",[]),("pairs",[{"truth":"red","prediction":"unknown"}]),("pairs",[{"truth":"red","prediction":"red","extra":1}]),
            ("precision",True),("precision",9),("precision",1.0),("rounding","floor"),("zero_denominator",False),
            ("averages",["micro","micro"]),("averages",["weighted"]),("averages",[{}]),("aggregate_claims",{"weighted":{"f1":"0.200"}}),
            ("claims",[{"label":"red","tp":True}]),("claims",[{"label":"red","tp":-1}]),("claims",[{"label":"red","tp":5}]),
            ("claims",[{"label":"red","precision":"1.001"}]),("claims",[{"label":"red","precision":"0.5"}]),
            ("claims",[{"label":"red","precision":0.500}]),("claims",[{"label":"red","precision":"٠.٥٠٠"}]),
            ("claims",[{"label":"red"},{"label":"red"}]),("claims",[{"label":"unknown"}]),
            ("claims",[{"label":"red","specificity":"0.500"}]),("extra",True),
        ]
        for field,val in changes:
            d=copy.deepcopy(BASE);d[field]=val
            with self.subTest(field=field,val=repr(val)):self.invalid(d)

    def test_missing_required(self):
        for field in ("labels","pairs","precision","rounding","zero_denominator","averages"):
            d=copy.deepcopy(BASE);del d[field];self.invalid(d)

    def test_file_types(self):
        self.file.write_text(json.dumps(BASE))
        symlink=self.file.with_name("link.json")
        symlink.symlink_to(self.file)
        fifo=self.file.with_name("fifo")
        os.mkfifo(fifo)
        for path in (symlink,fifo,self.file.parent,self.file.with_name("absent")):
            self.invalid(path=path)

    def test_change_after_open(self):
        self.file.write_text(json.dumps(BASE))
        original=os.open
        def changed(path,*args,**kwargs):
            fd=original(path,*args,**kwargs)
            self.file.write_text("{}")
            return fd
        with patch.object(audit.os,"open",side_effect=changed):
            with self.assertRaises(audit.Invalid):audit.read_stable(self.file)

    def test_change_during_read(self):
        self.file.write_text(json.dumps(BASE))
        original=os.read
        def changed(fd,n):
            data=original(fd,n)
            self.file.write_text(json.dumps(BASE)+" ")
            return data
        with patch.object(audit.os,"read",side_effect=changed):
            with self.assertRaises(audit.Invalid):audit.read_stable(self.file)

    def test_replacement_during_read(self):
        self.file.write_text(json.dumps(BASE))
        replacement=self.file.with_name("new")
        replacement.write_text(json.dumps(BASE))
        original=os.read
        done=False
        def changed(fd,n):
            nonlocal done
            result=original(fd,n)
            if not done:
                done=True
                os.replace(replacement,self.file)
            return result
        with patch.object(audit.os,"read",side_effect=changed):
            with self.assertRaises(audit.Invalid):audit.read_stable(self.file)

    def test_read_length_guard(self):
        self.file.write_text(json.dumps(BASE))
        with patch.object(audit.os,"read",return_value=b""):
            with self.assertRaises(audit.Invalid):audit.read_stable(self.file)

    def test_unrequested_aggregates_absent(self):
        d=copy.deepcopy(BASE);d["averages"]=[];d["aggregate_claims"]={}
        code,r,_=self.invoke(d)
        self.assertEqual(code,0)
        self.assertEqual(r["aggregates"],{})
        self.assertEqual(r["findings"],{"PASS":21,"FAIL":0,"REVIEW":0})


if __name__=="__main__":
    unittest.main()
