import json,sys
c=json.load(open(sys.argv[1])); a,b=int(sys.argv[2]),int(sys.argv[3])
for i,x in enumerate(c[a:b],a):
    o=x["orders_after_call"]
    print(f"\n=== #{i} {x['call_id']} {x['direction']} {int(x['duration_sec'])}s order24h={[ (q['source'],q['items']) for q in o] if o else 'none'}")
    for s,t,ts in x["transcript"]: print(f"{'A' if s=='owner' else 'F' if s=='client' else (s or '?')[:1]}: {t or '(empty)'}")
