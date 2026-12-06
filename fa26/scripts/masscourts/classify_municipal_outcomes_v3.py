#!/usr/bin/env python3
"""Evidence-based V3 labels; retain V2 and flag unresolved chronology/scope."""
import argparse
from pathlib import Path
import pandas as pd
import re
AGREE=r'\b(?:agreement for judgment|agreed judgment|consent judgment)\b'
STIP=r'\bstipulation of dismissal\b|\bstipulated dismissal\b'
NEG=r'\b(?:motion|request|proposed|draft|vacat\w*|denied|withdrawn|scheduled)\b'
def signals(s):
    if re.search(NEG,s,re.I): return set()
    return {k for k,p in [('agreement_for_judgment',AGREE),('stipulated_dismissal',STIP)] if re.search(p,s,re.I)}
def main():
    p=argparse.ArgumentParser();p.add_argument('--input',type=Path,default=Path('data/analysis'));p.add_argument('--out',type=Path,default=Path('data/analysis/v3'));a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    d=pd.read_csv(a.input/'municipal_cases_with_outcomes.csv',dtype={'case_id':str});e=pd.read_csv(a.input/'municipal_outcome_events.csv',dtype={'case_id':str});e['date']=pd.to_datetime(e.docket_date,errors='coerce'); groups={k:g for k,g in e.groupby('case_id')}
    rows=[]
    for r in d.itertuples(index=False):
        old=r.outcome_v2_disposition_type if pd.notna(r.outcome_v2_disposition_type) else 'unknown'; text=str(r.outcome_evidence_text); raw={k for k,p in [('agreement_for_judgment',AGREE),('stipulated_dismissal',STIP)] if re.search(p,text,re.I)}; g=groups.get(r.case_id); label=old; flag=''; evidence=''; date=''; method='unknown'
        if raw:
            hits=[]
            if g is not None:
                for x in g.itertuples():
                    for k in signals(str(x.docket_text)):
                        hits.append((k,x.date,str(x.docket_text),str(x.partial_scope_flag).lower()=='true',str(x.uncertainty_flag).lower()=='true'))
            kinds={h[0] for h in hits}|raw
            if len(kinds)>1: label='ambiguous_resolution';flag='conflicting_resolution_signals'
            elif hits:
                h=sorted(hits,key=lambda x: x[1] if pd.notna(x[1]) else pd.Timestamp.min)[-1]; evidence=h[2];date=str(h[1].date()) if pd.notna(h[1]) else ''
                later=g[(g.date>=h[1]) & ~g.docket_text.astype(str).map(lambda t: h[0] in signals(t))] if pd.notna(h[1]) else g
                # Do not assume later/undated events are harmless, or dismissal applies to all parties.
                if h[3] or h[4] or pd.isna(h[1]) or not later.empty: label='ambiguous_resolution';flag='scope_or_chronology_requires_review'
                else: label=h[0];flag='negotiated_evidence_not_independently_verified';method='negotiated'
            else: label='ambiguous_resolution';flag='mention_without_qualified_event'
        elif old=='judgment': label='judgment_unspecified_method'
        elif old=='settlement': method='negotiated'
        rows.append((label,method,flag,evidence,date,'agreement_for_judgment' in raw,'stipulated_dismissal' in raw))
    cols=['v3_disposition_type','v3_resolution_method','v3_review_flag','v3_evidence_text','v3_evidence_date','v3_agreement_mention','v3_stipulated_dismissal_mention'];d[cols]=pd.DataFrame(rows,index=d.index);d.to_csv(a.out/'municipal_cases_with_outcomes_v3.csv',index=False);d[d.v3_review_flag!=''].to_csv(a.out/'outcome_v3_review.csv',index=False);print(pd.crosstab(d.outcome_v2_disposition_type.fillna('unknown'),d.v3_disposition_type).to_string())
if __name__=='__main__':main()