#!/usr/bin/env python3
import argparse
import csv
import re
from collections import defaultdict, Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MONEY = r'\$\s*([\d,]+(?:\.\d{1,2})?)'
PATTERNS = [
 ('judgment_total', re.compile(r'judg(?:e)?ment\s+total\s+of\s*'+MONEY,re.I)),
 ('agreement_amount',re.compile(r'agreement\s+for\s+judg(?:e)?ment.{0,350}?\b(?:in\s+(?:the\s+)?(?:amount|sum)\s+of|for\s+(?:the\s+)?sum\s+of)\s*'+MONEY,re.I|re.S)),
 ('judgment_amount',re.compile(r'\bjudg(?:e)?ment\b.{0,240}?\b(?:in\s+(?:the\s+)?amount\s+of|in\s+(?:the\s+)?sum\s+of|for\s+(?:the\s+)?sum\s+of)\s*'+MONEY,re.I|re.S)),
 ('recovery_sum',re.compile(r'\bto\s+recover\s+of\b.{0,300}?\b(?:the\s+)?sum\s+of\s*'+MONEY,re.I|re.S)),
 ('damages_awarded',re.compile(r'(?:damages\s+(?:awarded|assessed)|awarded\s+damages)\s*(?:in\s+(?:the\s+)?amount\s+of\s*)?'+MONEY,re.I)),
 ('judgment_parenthetical',re.compile(r'\bjudg(?:e)?ment\s+(?:for\s+(?:the\s+)?plaintiff|against\s+(?:the\s+)?defendant)[^\n]{0,90}?\(\s*'+MONEY+r'\s*\)',re.I)),
 ('judgment_plain_amount',re.compile(r'\bjudg(?:e)?ment\b.{0,160}?\bin\s+(?:the\s+)?amount\s+of\s*'+MONEY,re.I|re.S)),
 ('judgment_sum_dollars',re.compile(r'\bjudg(?:e)?ment\b.{0,350}?\bin\s+(?:the\s+)?sum\s+of\b[^$\n]{0,130}?\('+MONEY+r'\)',re.I|re.S)),
]
DAMAGES = re.compile(r'\bDamage\s+Amt\s*:\s*\$?\s*([\d,]+(?:\.\d{1,2})?)',re.I)
EXECUTION = re.compile(r'\b(?:execution\s+writ|writ\s+of\s+execution|execution\s+issued)\b',re.I)
CLAIM = re.compile(r'\b(?:statement\s+of\s+damages|claim\s+for\s+damages|demand\s+for\s+judgment)\b',re.I)
PRIORITY = {'judgment_total':0,'agreement_amount':1,'judgment_amount':2,'recovery_sum':3,'damages_awarded':4,'judgment_parenthetical':5,'judgment_plain_amount':6,'judgment_sum_dollars':7,'damage_amt':8}

def dollars(s):
 try: return round(float(s.replace(',','')),2)
 except (TypeError,ValueError): return None

def normalize(s):
 return re.sub(r'[^a-z0-9]+',' ',s.lower()).strip()

def names_for(municipality):
 n=normalize(municipality)
 if not n:return []
 # Match full municipal legal entity names, never bare 'Boston' or 'Lowell'.
 return [r'(?:city|town|municipality)\s+of\s+'+re.escape(n)+r'\b',r'\b'+re.escape(n)+r'\s+(?:city|town|municipal)\b']

def direction(text, municipality):
 """Conservative attribution from explicit for/against clauses near a municipality name."""
 normalized=normalize(text)
 patterns=names_for(municipality)
 if not patterns:return 'uncertain','no_municipality'
 matches=[]
 for pat in patterns:
  for m in re.finditer(pat,normalized):
   start=max(0,m.start()-160); end=min(len(normalized),m.end()+160)
   before=normalized[start:m.start()]
   after=normalized[m.end():end]
   # Explicit judgment/recovery clauses only, with short proximity window.
   adverse=bool(re.search(r'(?:judgment\s+against|judgment\s+entered\s+against|against\s+(?:the\s+)?(?:defendant\s+)?|recover\s+of\s+)',before[-70:]))
   favored=bool(re.search(r'(?:judgment\s+for|judgment\s+in\s+favor\s+of|judgment\s+shall\s+enter\s+for|in\s+favor\s+of)',before[-85:]))
   # Explicit structured lines such as 'Judgment Against: Town of ...'
   if adverse:matches.append('municipality_adverse')
   if favored:matches.append('municipality_favored')
   # Inverse syntax 'City of X ... as plaintiff' is not sufficient for attribution.
   if re.match(r'\s+(?:as\s+)?(?:against|shall\s+pay)\b',after[:25]): pass
 if len(set(matches))==1:return matches[0],'explicit_judgment_clause'
 if matches:return 'uncertain','conflicting_clauses'
 return 'uncertain','municipality_not_in_explicit_judgment_clause' if any(re.search(p,normalized) for p in patterns) else 'municipality_not_named'

def parse_new(text):
 matches=[]
 for kind,pattern in PATTERNS:
  for m in pattern.finditer(text):
   value=dollars(m.group(1))
   if value is not None:matches.append((PRIORITY[kind],m.start(),kind,value,m.group(0)))
 # Damage Amt without $ only when in a formatted judgment entry.
 if re.search(r'Judgment\s+(?:Entered|For|Against)|Terms\s+of\s+Judgment',text,re.I):
  for m in DAMAGES.finditer(text):
   value=dollars(m.group(1))
   if value is not None:matches.append((PRIORITY['damage_amt'],m.start(),'damage_amt',value,m.group(0)))
 matches.sort()
 seen=set();out=[]
 for _,_,kind,value,phrase in matches:
  if value not in seen:
   out.append((kind,value,phrase));seen.add(value)
 return out

def read_rows(path):
 with path.open(encoding='utf-8-sig',newline='') as f:yield from csv.DictReader(f)

def write_csv(path,fields,rows):
 with path.open('w',encoding='utf-8',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)

def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--input-dir',type=Path,default=ROOT/'data/analysis/monetary_awards')
 ap.add_argument('--out',type=Path,default=None)
 ap.add_argument('--cases',type=Path,default=ROOT/'data/analysis/municipal_cases.csv',help='Municipal case master for mapping unmatched-only cases')
 args=ap.parse_args();source=args.input_dir;out=args.out or source;out.mkdir(parents=True,exist_ok=True)
 candidates=source/'municipal_judgment_text_candidates.csv';unmatched=source/'municipal_judgment_text_unmatched.csv'
 if not candidates.exists():ap.error(f'Missing {candidates}')
 if not unmatched.exists():ap.error(f'Missing {unmatched}')
 entries={};municipalities=defaultdict(set);old=defaultdict(list)
 for r in read_rows(candidates):
  key=(r['case_id'],r['case_action_id']);entries[key]=r
  municipalities[r['case_id']].update(x.strip() for x in r['municipalities'].split(';') if x.strip())
  old[key].append(r)
 if args.cases.exists():
  for row in read_rows(args.cases):
   if row.get('case_id') and row.get('municipality'):
    municipalities[row['case_id']].add(row['municipality'].strip())
 for r in read_rows(unmatched):
  key=(r['case_id'],r['case_action_id']);entries.setdefault(key,r)
 # For unmatched entries, municipality names are recoverable from candidate case records
 # only if the same case had candidates. Otherwise retain an unknown municipality label.
 allrows=[];counts=Counter()
 for (case_id,action_id),entry in entries.items():
  text=entry.get('docket_text') or ''
  detected=parse_new(text)
  # Retain existing extraction for backward compatibility.
  for prior in old[(case_id,action_id)]:
   value=dollars(prior.get('amount'))
   if value is not None and not any(v==value for _,v,_ in detected):
    detected.append((prior['amount_type'],value,prior['matched_phrase']))
  detected.sort(key=lambda x:PRIORITY.get(x[0],99))
  if not detected:counts['unmatched_after_expansion']+=1;continue
  entry_class=('execution_reference' if EXECUTION.search(text) else 'claim_not_award' if CLAIM.search(text) else 'agreement_judgment' if re.search(r'\bagreement\s+for\s+judgment\b|\bby\s+agreement\b',text,re.I) else 'judgment_entry')
  for muni in sorted(municipalities.get(case_id) or ['']):
   attr,reason=direction(text,muni) if muni else ('uncertain','municipality_not_in_input_for_unmatched_case')
   for kind,value,phrase in detected:
    flags=[]
    if entry_class=='execution_reference':flags.append('execution_not_new_judgment')
    if entry_class=='claim_not_award':flags.append('claim_not_award')
    if attr=='uncertain':flags.append('direction_unverified')
    if value==0:flags.append('zero_amount')
    if re.search(r'\$[\d,]+,\d{2}\b',text):flags.append('possible_malformed_currency')
    if kind=='damage_amt':flags.append('damages_field_not_total')
    if re.search(r'\b(amended|vacated|reversed|modified|remittitur|set\s+aside)\b',text,re.I):flags.append('amendment_or_postjudgment_change')
    allrows.append(dict(case_id=case_id,municipality=muni,case_action_id=action_id,docket_date=entry.get('docket_date',''),entry_class=entry_class,amount_type=kind,amount=f'{value:.2f}',attribution=attr,attribution_basis=reason,review_flags=';'.join(flags),matched_phrase=phrase,docket_text=text))
    counts['candidate_rows']+=1
 # Keep only the highest-priority original entry for each case, municipality, amount;
 # do not sum different amounts within a case (may be principal, costs, amended awards).
 groups=defaultdict(list)
 for r in allrows:groups[(r['case_id'],r['municipality'])].append(r)
 summary=[]
 for (case_id,muni),rows in sorted(groups.items(),key=lambda kv:(int(kv[0][0]),kv[0][1])):
  originals=[r for r in rows if r['entry_class'] not in ('execution_reference','claim_not_award')]
  originals.sort(key=lambda r:(PRIORITY.get(r['amount_type'],99),r['docket_date'] or '',r['case_action_id']))
  # Only a single distinct original amount and consistent explicit direction qualifies as provisional.
  amounts=sorted({r['amount'] for r in originals});directions={r['attribution'] for r in originals if r['attribution']!='uncertain'}
  selected=originals[0] if originals else None
  status='review_required';amount='';direction_value='uncertain';evidence=''
  if selected:
   amount=selected['amount'];evidence=selected['case_action_id']
   if len(amounts)==1 and len(directions)==1 and all(r['attribution'] in directions for r in originals) and not any('possible_malformed_currency' in r['review_flags'] or 'amendment_or_postjudgment_change' in r['review_flags'] for r in originals):
    direction_value=next(iter(directions));status='provisional_single_amount_explicit_direction'
   elif len(directions)==1:direction_value=next(iter(directions))
  reasons=[]
  if not originals:reasons.append('execution_only_or_claim_only')
  if len(amounts)>1:reasons.append('multiple_original_amounts')
  if len(directions)>1:reasons.append('conflicting_directions')
  if any(r['attribution']=='uncertain' for r in originals):reasons.append('unattributed_entries')
  if any('possible_malformed_currency' in r['review_flags'] for r in originals):reasons.append('malformed_currency')
  if any('amendment_or_postjudgment_change' in r['review_flags'] for r in originals):reasons.append('amended_or_modified')
  summary.append(dict(case_id=case_id,municipality=muni,original_entry_count=len({r['case_action_id'] for r in originals}),candidate_entry_count=len({r['case_action_id'] for r in rows}),distinct_original_amounts='; '.join(amounts),selected_candidate_amount=amount,selected_case_action_id=evidence,judgment_direction=direction_value,status=status,review_reasons='; '.join(reasons)))
 fields=['case_id','municipality','case_action_id','docket_date','entry_class','amount_type','amount','attribution','attribution_basis','review_flags','matched_phrase','docket_text']
 write_csv(out/'municipal_judgment_attributed_candidates.csv',fields,allrows)
 write_csv(out/'municipal_judgment_case_amounts.csv',list(summary[0]) if summary else ['case_id','municipality'],summary)
 review=[r for r in summary if r['status']=='review_required']
 write_csv(out/'municipal_judgment_review_queue.csv',list(summary[0]) if summary else ['case_id','municipality'],review)
 print(f'Input docket entries: {len(entries):,}; candidate amount rows: {len(allrows):,}')
 print(f'Case-municipality summaries: {len(summary):,}; provisional explicit-direction single-amount: {len(summary)-len(review):,}; review required: {len(review):,}')
 print(f'Unmatched after expansion: {counts["unmatched_after_expansion"]:,}')
 print('Municipality mapping:', args.cases if args.cases.exists() else 'master unavailable; unmatched-only cases have blank municipality')
 print(f'Outputs: {out}')
 print('No amounts are verified payouts. Do not sum candidate amounts as liabilities.')

if __name__=='__main__':main()