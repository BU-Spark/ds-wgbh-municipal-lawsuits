#!/usr/bin/env python3
"""Stage 5: evidence-first correction of Stage 4 municipal monetary judgments.

No database connection. Reads stage4 candidates, stage4 case summary, and optional
validation audit. Never represents judgments as payments. Explicit amended/final
judgment totals take precedence over component amounts. Ambiguous histories are
held for review, not summed.
"""
import argparse
import re
from pathlib import Path
import pandas as pd

NUM = r'(?:\$\s*)?([0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{2})?|[0-9]+(?:\.[0-9]{2})?)'
PATTERNS = [
 ('final_judgment', re.compile(r'\bfinal\s+judgment\s+(?:in\s+)?(?:an?\s+)?amount\s+of\s*'+NUM,re.I)),
 ('judgment_total', re.compile(r'\bjudg(?:e)?ment\s+total\s*(?:of|:|=)?\s*'+NUM,re.I)),
 ('judgment_net', re.compile(r'\b(?:resulting\s+in\s+)?(?:a\s+)?net\s+(?:judgment\s+)?amount\s+of\s*'+NUM,re.I)),
 ('judgment_amount', re.compile(r'\bjudg(?:e)?ment\s+(?:against|in\s+favor\s+of|for)\b.{0,180}?\b(?:in\s+the\s+amount\s+of|in\s+an?\s+amount\s+of|in\s+amount\s+of)\s*'+NUM,re.I|re.S)),
]
AMEND = re.compile(r'\b(?:amended|modified|corrected|revised|vacated|reversed|superseded|set\s+aside)\b',re.I)
OFFSET = re.compile(r'\b(?:minus|offset|setoff|set-off|credit(?:ed)?|pro\s+tanto|liquidated\s+damages)\b',re.I)
PAYMENT = re.compile(r'\b(?:satisfaction|paid\s+in\s+full|payment\s+received)\b',re.I)

def money(s):
 try:return round(float(str(s).replace(',','').replace('$','')),2)
 except (ValueError,TypeError):return None

def choose(text):
 s=' '.join(str(text).split())
 hits=[]
 for kind,pat in PATTERNS:
  for m in pat.finditer(s):
   v=money(m.group(1))
   if v is not None and 0<v<1e9:
    hits.append((kind,v,m.group(0)))
 # A docket entry with multiple competing totals must not silently choose one.
 for kind in ['final_judgment','judgment_total','judgment_net','judgment_amount']:
  h=[x for x in hits if x[0]==kind]
  if h:
   amounts=sorted(set(x[1] for x in h))
   return (amounts[0] if len(amounts)==1 else None,kind,' | '.join(map(str,amounts)),len(amounts)>1)
 return None,'','','False'=='True'

def resolve(root,explicit,rel):
 p=Path(explicit) if explicit else root/rel
 if not p.exists():raise SystemExit(f'Missing {p}; pass its path explicitly')
 return p

def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[2])
 ap.add_argument('--candidates',type=Path)
 ap.add_argument('--summary',type=Path)
 ap.add_argument('--audit',type=Path,help='Optional stage4 validation audit')
 ap.add_argument('--out',type=Path)
 a=ap.parse_args();root=a.root
 cpath=resolve(root,a.candidates,'data/analysis/monetary_awards/stage4/municipal_judgment_refined_candidates.csv')
 spath=resolve(root,a.summary,'data/analysis/monetary_awards/stage4/municipal_judgment_refined_case_summary.csv')
 out=a.out or root/'data/analysis/monetary_awards/stage5';out.mkdir(parents=True,exist_ok=True)
 c=pd.read_csv(cpath,dtype={'case_id':str,'case_action_id':str},keep_default_na=False)
 s=pd.read_csv(spath,dtype={'case_id':str},keep_default_na=False)
 audit_path=a.audit or root/'data/analysis/monetary_awards/municipal_judgment_validation_audit.csv'
 audit=pd.read_csv(audit_path,dtype={'case_id':str},keep_default_na=False) if audit_path.exists() else pd.DataFrame()
 if not audit.empty:audit=audit.drop_duplicates(['case_id','municipality']).set_index(['case_id','municipality'])
 events=[]
 for (case,muni,action),g in c.groupby(['case_id','municipality','case_action_id'],sort=False):
  r=g.iloc[0];txt=str(r.get('docket_text',''))
  amount,kind,allamounts,conflict=choose(txt)
  execution=bool(g['stage4_excluded_execution'].astype(str).str.lower().eq('true').any())
  claim=bool(g['stage4_excluded_claim'].astype(str).str.lower().eq('true').any())
  directions=set(g['stage4_direction'].astype(str)) & {'municipality_adverse','municipality_favored','unrelated'}
  direction=next(iter(directions)) if len(directions)==1 else 'uncertain'
  flags=[]
  if execution:flags.append('execution_reference_not_new_judgment')
  if claim:flags.append('claim_not_award')
  if conflict:flags.append('multiple_totals_same_entry')
  if AMEND.search(txt):flags.append('amendment_or_change_language')
  if OFFSET.search(txt):flags.append('offset_or_credit_language')
  if PAYMENT.search(txt):flags.append('payment_or_satisfaction_language_not_proof_of_payment')
  if not amount:flags.append('no_unambiguous_explicit_total')
  if direction=='uncertain':flags.append('direction_uncertain')
  if str(r.get('stage4_municipal_party_confirmed','')).lower()!='true':flags.append('municipal_party_unconfirmed')
  events.append(dict(case_id=case,municipality=muni,case_action_id=action,docket_date=r.get('docket_date',''),
   explicit_amount=amount,explicit_amount_type=kind,explicit_amounts=allamounts,
   stage4_amount_candidates=' | '.join(str(x) for x in g['amount'].unique()),
   direction=direction,flags=' | '.join(flags),docket_text=txt))
 e=pd.DataFrame(events)
 e.to_csv(out/'municipal_judgment_stage5_events.csv',index=False)
 rows=[]
 for r in s.to_dict('records'):
  case=str(r['case_id']);muni=str(r['municipality']);g=e[(e.case_id==case)&(e.municipality==muni)]
  reasons=[];amount=None;source='';action=''
  direction=str(r.get('judgment_direction',''))
  if str(r.get('status',''))!='provisional_explicit_single_amount':reasons.append('stage4_not_provisional')
  if direction not in ('municipality_adverse','municipality_favored'):reasons.append('direction_unresolved')
  # Require consistent explicit direction across relevant entries.
  original=g[~g['flags'].str.contains('execution_reference_not_new_judgment|claim_not_award',regex=True,na=False)]
  relevant=original[original.direction.isin(['municipality_adverse','municipality_favored'])]
  if not relevant.empty and (relevant.direction!=direction).any():reasons.append('conflicting_explicit_directions')
  if original.direction.eq('uncertain').any():reasons.append('ambiguous_original_event_direction')
  if original['flags'].str.contains('municipal_party_unconfirmed',na=False).any():reasons.append('municipal_party_unconfirmed')
  if original['flags'].str.contains('offset_or_credit_language',na=False).any():reasons.append('offset_requires_netting_review')
  if original['flags'].str.contains('amendment_or_change_language',na=False).any():reasons.append('amendment_history_requires_review')
  if original['flags'].str.contains('multiple_totals_same_entry',na=False).any():reasons.append('multiple_totals_in_entry')
  vals=original[original.explicit_amount.notna()]
  # Prefer latest dated explicit final judgment, then latest amended total, then latest total.
  if not vals.empty:
   vals=vals.copy();vals['_date']=pd.to_datetime(vals.docket_date,errors='coerce')
   vals['_priority']=vals.explicit_amount_type.map({'final_judgment':0,'judgment_total':1,'judgment_net':2,'judgment_amount':3}).fillna(4)
   vals=vals.sort_values(['_priority','_date','case_action_id'],ascending=[True,False,False])
   best=vals.iloc[0];amount=float(best.explicit_amount);source=best.explicit_amount_type;action=str(best.case_action_id)
   distinct=set(vals.explicit_amount.round(2))
   if len(distinct)>1:
    reasons.append('multiple_explicit_judgment_amounts_check_history')
  else:
   # Retain stage4 amount as evidence only, not validated corrected amount.
   reasons.append('no_explicit_judgment_total_found')
  if not audit.empty and (case,muni) in audit.index:
   ar=audit.loc[(case,muni)]
   af=str(ar.get('flags',''))
   if 'netting_or_offset' in af:reasons.append('audit_netting_or_offset')
   if 'amendment_or_postjudgment_change' in af:reasons.append('audit_amendment_or_postjudgment_change')
   if 'explicit_judgment_total_differs' in af or 'explicit_final_judgment_differs' in af:reasons.append('audit_stage4_amount_discrepancy')
   if 'multiple_docket_events' in af:reasons.append('audit_multiple_docket_events')
  # Flag agreement judgments distinctly: agreement != payment, but can be an actual judgment.
  agreement=bool(original.docket_text.str.contains(r'\bagreement\s+for\s+judgment|\bby\s+agreement\b',case=False,regex=True).any())
  if agreement:reasons.append('agreement_judgment_not_payment')
  # Do not call automatic extraction validated, even when no flags.
  status='candidate_consistent_unverified' if not reasons and amount is not None else 'requires_review'
  rows.append({**r,'stage5_amount_candidate':amount,'stage5_amount_source':source,
   'stage5_evidence_action_id':action,'stage5_status':status,'stage5_review_reasons':' | '.join(dict.fromkeys(reasons)),
   'stage5_is_payment':False})
 result=pd.DataFrame(rows)
 result.to_csv(out/'municipal_judgment_stage5_case_summary.csv',index=False)
 result[result.stage5_status=='requires_review'].to_csv(out/'municipal_judgment_stage5_review_queue.csv',index=False)
 result[(result.judgment_direction=='municipality_adverse')&(result.stage5_status=='candidate_consistent_unverified')].to_csv(out/'municipal_judgment_stage5_adverse_candidates.csv',index=False)
 print('Docket events:',len(e),'Case-municipality records:',len(result))
 print('Consistent unverified candidates:',(result.stage5_status=='candidate_consistent_unverified').sum())
 print('Requires review:',(result.stage5_status=='requires_review').sum())
 print('Saved to:',out)

if __name__=='__main__':main()
