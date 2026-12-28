import json,sys,tempfile,subprocess,random,hashlib
from pathlib import Path
from fractions import Fraction
from decimal import Decimal,localcontext,ROUND_HALF_EVEN,ROUND_HALF_UP,ROUND_DOWN
script=Path(sys.argv[1]).resolve();rng=random.Random(207193);counts={}; digest=hashlib.sha256(); n=0
metric_names=['precision','recall','f1']; count_names=['tp','fp','fn','tn']; rounding={'half_even':ROUND_HALF_EVEN,'half_up':ROUND_HALF_UP,'truncate':ROUND_DOWN}
def rat(a,b,z):return Fraction(a,b) if b else Fraction(0) if z=='zero' else None
def metrics(tp,fp,fn,z):return dict(zip(metric_names,[rat(tp,tp+fp,z),rat(tp,tp+fn,z),rat(2*tp,2*tp+fp+fn,z)]))
def render(q,d,mode):
 if q is None:return None
 with localcontext() as c:
  c.prec=100;return format((Decimal(q.numerator)/Decimal(q.denominator)).quantize(Decimal(1).scaleb(-d),rounding=rounding[mode]),'f')
def verdict(expected, claim, key, exact=False):
 raw=render(expected,d,mode) if exact else expected
 r={'expected':raw,'claimed':claim.get(key),'present':key in claim,'status':'REVIEW' if key not in claim else 'PASS' if claim[key]==raw else 'FAIL'}
 if exact:r['exact']=None if expected is None else {'numerator':expected.numerator,'denominator':expected.denominator}
 return r
with tempfile.TemporaryDirectory() as td:
 p=Path(td)/'sample.json'
 for i in range(40):
  labels=['A','b','Q','other','absent'][:1+i%5]
  active=labels[:-1] if i%3==0 and len(labels)>1 else labels
  samples=[(rng.choice(active),rng.choice(active)) for _ in range(1+i%19)]
  for scenario in range(6):
   d=(i+scenario)%9;mode=list(rounding)[(i+2*scenario)%3];z=['zero','undefined'][(i+scenario)%2];avg=[['micro','macro'],['macro'],[],['micro']][(i+scenario)%4]
   matrix=[[sum(1 for t,q in samples if t==a and q==b) for b in labels] for a in labels]
   row_values=[];total=[0,0,0,0];claims=[];aggregates={}
   for label in labels:
    c=[sum(1 for t,q in samples if t==label and q==label),sum(1 for t,q in samples if t!=label and q==label),sum(1 for t,q in samples if t==label and q!=label),sum(1 for t,q in samples if t!=label and q!=label)]
    total=[a+b for a,b in zip(total,c)];m=metrics(*c[:3],z);cv=dict(zip(count_names,c));row_values.append((cv,m));claims.append({'label':label,**cv,**{k:render(v,d,mode) for k,v in m.items()}})
   aggregate_values={}
   for name in avg:
    if name=='micro':v=metrics(*total[:3],z)
    else:v={k:(None if any(m[k] is None for c,m in row_values) else sum((m[k] for c,m in row_values),Fraction(0))/len(labels)) for k in metric_names}
    aggregate_values[name]=v;aggregates[name]={k:render(q,d,mode) for k,q in v.items()}
   if scenario==1:claims[0].pop('tp')
   elif scenario in (2,3,4,5):claims[0]['tp']=0 if claims[0]['tp'] else 1
   if scenario==3:claims[-1].pop('recall')
   if scenario==4 and avg:aggregates[avg[0]].pop('f1')
   if scenario==5:claims[0]['precision']='0' if d==0 else '0.'+'0'*d
   inp=dict(labels=labels,pairs=[dict(truth=t,prediction=q) for t,q in samples],precision=d,rounding=mode,zero_denominator=z,averages=avg,claims=claims,aggregate_claims=aggregates)
   row_reports=[{'label':l,'counts':{k:verdict(v,cl,k) for k,v in c.items()},'metrics':{k:verdict(v,cl,k,True) for k,v in m.items()}} for l,cl,(c,m) in zip(labels,claims,row_values)]
   agg_reports={a:{k:verdict(q,aggregates[a],k,True) for k,q in v.items()} for a,v in aggregate_values.items()}
   findings={s:0 for s in ('PASS','FAIL','REVIEW')}
   for r in row_reports:
    for c in [r['counts'],r['metrics']]:
     for v in c.values():findings[v['status']]+=1
   for c in agg_reports.values():
    for v in c.values():findings[v['status']]+=1
   expected='FAIL' if findings['FAIL'] else 'REVIEW' if findings['REVIEW'] else 'PASS'
   p.write_text(json.dumps(inp)); results=[subprocess.run([sys.executable,str(script),str(p)],capture_output=True,text=True) for _ in range(2)]
   assert results[0].stdout==results[1].stdout and results[0].returncode==results[1].returncode, (i,scenario)
   r=json.loads(results[0].stdout); assert r=={'status':expected,'sample_count':len(samples),'labels':labels,'precision':d,'rounding':mode,'zero_denominator':z,'averages':avg,'confusion_matrix':matrix,'rows':row_reports,'aggregates':agg_reports,'findings':findings},(i,scenario,r)
   assert results[0].returncode=={'PASS':0,'FAIL':1,'REVIEW':2}[expected]
   n+=1;counts[expected]=counts.get(expected,0)+1;digest.update(results[0].stdout.encode())
print(json.dumps({'cases':n,'repeat_runs':n,'status_counts':counts,'sha256_concat_stdout':digest.hexdigest(),'oracle':'independent per-label list scans, exact rational metrics and Decimal rounding, full report field equality'},sort_keys=True,indent=2))
