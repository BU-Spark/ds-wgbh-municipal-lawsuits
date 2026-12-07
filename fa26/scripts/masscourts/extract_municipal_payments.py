#!/usr/bin/env python3
"""Read-only payment/satisfaction evidence extraction; no inferred payouts."""
import argparse,os,re
from pathlib import Path
import pandas as pd
PAT=r'satisfaction of judgment|judgment (?:has been )?paid|paid in full|partial satisfaction|payment received|settlement payment|release of judgment|payment of judgment'
MONEY=r'\$\s*\d[\d,]*(?:\.\d{2})?'
def classify(t):
    if re.search(r'\b(?:motion|proposed|request|ordered|shall|will|denied|unpaid|not paid|fee|filing fee)\b',t,re.I): return 'ambiguous_or_nonpayment'
    if re.search(r'satisfaction|release of judgment',t,re.I):return 'discharge_signal'
    if re.search(r'paid|payment received',t,re.I):return 'payment_mention'
    return 'other_payment_signal'
def main():
    p=argparse.ArgumentParser();p.add_argument('--cases',type=Path,default=Path('data/analysis/municipal_cases.csv'));p.add_argument('--out',type=Path,default=Path('data/analysis/v3/payment_evidence.csv'));p.add_argument('--batch-size',type=int,default=500);a=p.parse_args();import psycopg2
    d=pd.read_csv(a.cases);ids=[int(x) for x in d.case_id.unique()];a.out.parent.mkdir(parents=True,exist_ok=True);tmp=a.out.with_suffix('.tmp');header=True
    with psycopg2.connect(os.environ['DATABASE_URL']) as conn:
        conn.set_session(readonly=True)
        with conn.cursor() as c:
            for i in range(0,len(ids),a.batch_size):
                c.execute('SELECT case_id,case_action_id,docket_date,docket_text FROM public.case_actions WHERE case_id = ANY(%s) AND docket_text ~* %s',(ids[i:i+a.batch_size],PAT.replace('(?:','(')));f=pd.DataFrame(c.fetchall(),columns=['case_id','case_action_id','docket_date','docket_text']);f['evidence_type']=f.docket_text.map(classify);f['currency_mentions']=f.docket_text.map(lambda t:' | '.join(re.findall(MONEY,t)));f['confirmed_municipal_payment_amount']=None;f.to_csv(tmp,mode='w' if header else 'a',header=header,index=False);header=False;print(f'{min(i+a.batch_size,len(ids))}/{len(ids)} cases',flush=True)
    tmp.replace(a.out)
if __name__=='__main__':main()
