#!/usr/bin/env python3
import argparse
import re
from pathlib import Path
import pandas as pd

MONEY = r'\$\s*[\d,]+(?:\.\d{1,2})?'
PREFIX = re.compile(r'\b(?:P|D)\s*0*\d+\s+', re.I)
COMMON = {'city','town','of','the','municipality'}

def norm(s):
    s=re.sub(r'[^a-z0-9]+',' ',str(s).lower())
    return ' '.join(w for w in s.split() if w not in COMMON)

def muni_match(muni, name):
    a,b=norm(muni),norm(name)
    if not a or not b:return False
    if a==b:return True
    # Only explicit municipal corporate name; do not equate private persons or unrelated agencies.
    return bool(re.search(r'\b(?:city|town)\s+of\s+'+re.escape(muni)+r'\b',str(name),re.I))

def clean_party(s):
    s=PREFIX.sub('',str(s)).strip(' ,;:.')
    return re.sub(r'\s+',' ',s)

def party_mentions(text, names):
    n=norm(text)
    return [p for p in names if len(norm(p))>=5 and re.search(r'(?<!\w)'+re.escape(norm(p))+r'(?!\w)',n)]

def infer_direction(text, muni, parties):
    s=' '.join(str(text).split())
    muni_names=[p for p in parties if muni_match(muni,p)]
    if not muni_names: return 'uncertain','municipality_party_not_confirmed'
    # Explicit opposing parties: never infer direction from role alone.
    patterns=[
      (r'\bagreement\s+for\s+judgment\s+for\s+(.{1,180}?)\s+against\s+(.{1,180}?)(?=\s+(?:in\s+(?:the\s+)?amount|for\s+the\s+sum|plus|\(|;|\.|$))', 'agreement_for_against'),
      (r'\bjudgment\s+for\s+(.{1,180}?)\s+to\s+recover\s+of\s+(.{1,180}?)(?=\s+(?:after|by|the\s+sum|in\s+amount|plus|\(|;|\.|$))', 'judgment_recover_of'),
      (r'\bjudgment\s+(?:on\s+jury\s+verdict\s+)?for\s+(.{1,180}?)\s+(?:vs\.?\s+)?(?:against|vs\.?\s+defendant\(?s?\)?,?)\s+(.{1,180}?)(?=\s+(?:in\s+amount|in\s+the\s+amount|after|plus|\(|;|\.|$))','judgment_for_against'),
      (r'\bjudgment\s+against\s+(.{1,160}?)\s+in\s+(?:the\s+)?amount\s+of\s+\$', 'judgment_against_only')]
    for pat,basis in patterns:
        m=re.search(pat,s,re.I)
        if not m:continue
        if basis=='judgment_against_only':
            fragment=clean_party(m.group(1))
            if any(norm(p) in norm(fragment) for p in muni_names):return 'municipality_adverse',basis
            continue
        left,right=clean_party(m.group(1)),clean_party(m.group(2))
        f=any(norm(p) in norm(left) for p in muni_names)
        a=any(norm(p) in norm(right) for p in muni_names)
        if f!=a:return ('municipality_favored' if f else 'municipality_adverse'),basis
        # If both explicitly named parties are other known case parties, exclude as unrelated.
        other=[p for p in parties if not muni_match(muni,p)]
        if party_mentions(left,other) and party_mentions(right,other):return 'unrelated','named_parties_exclude_municipality'
    m=re.search(r'Judgment\s+For\s*:\s*(.*?)\s+Judgment\s+Against\s*:\s*(.*?)(?:\s+Terms\s+of\s+Judgment|\s+Further\s+Orders|$)',s,re.I)
    if m:
        f=any(norm(p) in norm(m.group(1)) for p in muni_names)
        a=any(norm(p) in norm(m.group(2)) for p in muni_names)
        if f!=a:return ('municipality_favored' if f else 'municipality_adverse'),'judgment_for_against_fields'
    return 'uncertain','no_explicit_monetary_judgment_parties'

def first_path(root, explicit, options):
    if explicit:return Path(explicit)
    for x in options:
        p=root/x
        if p.exists():return p
    raise SystemExit('Missing input; pass explicit --candidates or --parties path')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[2]);p.add_argument('--candidates',type=Path)
    p.add_argument('--parties',type=Path);p.add_argument('--out',type=Path)
    a=p.parse_args();root=a.root
    cp=first_path(root,a.candidates,['data/analysis/monetary_awards/stage3/municipal_judgment_party_attributed_candidates.csv','municipal_judgment_party_attributed_candidates(1).csv'])
    pp=first_path(root,a.parties,['data/analysis/monetary_awards/stage3/case_parties_with_names.csv','data/analysis/monetary_awards/case_parties_with_names.csv','case_parties_with_names.csv'])
    out=a.out or root/'data/analysis/monetary_awards/stage4';out.mkdir(parents=True,exist_ok=True)
    d=pd.read_csv(cp,dtype={'case_id':str,'case_action_id':str},keep_default_na=False)
    parties=pd.read_csv(pp,dtype={'case_id':str},keep_default_na=False)
    party_map={k:list(g.name.astype(str).unique()) for k,g in parties.groupby('case_id')}
    rows=[]
    for r in d.to_dict('records'):
        case=str(r['case_id']);muni=str(r['municipality']);s=str(r.get('docket_text',''))
        names=party_map.get(case,[])
        direction,basis=infer_direction(s,muni,names)
        # Protect against dollar strings like $150,000,00 and truncated amount tokens.
        malformed=bool(re.search(r'\$\s*\d{1,3}(?:,\d{3})*,\d{2}(?!\d)',s))
        amount=pd.to_numeric(r.get('amount'),errors='coerce')
        typ=str(r.get('amount_type',''));entry=str(r.get('entry_class',''))
        execution=bool(r.get('is_execution_reference')) if isinstance(r.get('is_execution_reference'),bool) else str(r.get('is_execution_reference')).lower()=='true'
        execution=execution or 'execution' in entry.lower() or bool(re.search(r'\bexecution\s+writ\b',s,re.I))
        claim='claim' in entry.lower() or bool(re.search(r'\bstatement\s+of\s+damages\s+filed\b',s,re.I))
        zero_invalid=pd.isna(amount) or amount<=0 or amount>=1e9
        # Highest priority: final judgment total, then stated judgment amount, then agreement, then principal.
        priority={'judgment_total':0,'judgment_amount':1,'agreement_amount':2,'judgment_sum_dollars':2,'judgment_parenthetical':2,'damages_awarded':2,'recovery_sum':3,'damage_amt':4}.get(typ,5)
        rows.append({**r,'amount':amount,'stage4_direction':direction,'stage4_direction_basis':basis,'stage4_priority':priority,
                     'stage4_malformed_currency':malformed,'stage4_excluded_execution':execution,
                     'stage4_excluded_claim':claim,'stage4_invalid_amount':zero_invalid,
                     'stage4_eligible':not(execution or claim or zero_invalid or malformed),
                     'stage4_municipal_party_confirmed':any(muni_match(muni,n) for n in names)})
    c=pd.DataFrame(rows)
    c.to_csv(out/'municipal_judgment_refined_candidates.csv',index=False)
    # One event per docket entry: principal + interest + costs are not independent awards.
    events=[]
    for (case,muni,action),g in c.groupby(['case_id','municipality','case_action_id'],sort=False):
        valid=g[g.stage4_eligible].sort_values(['stage4_priority','amount'])
        if valid.empty:continue
        best=valid.iloc[0]
        same=valid[valid.stage4_priority==best.stage4_priority]
        amounts=sorted(set(round(float(v),2) for v in same.amount))
        dirs=set(g.stage4_direction)-{'uncertain'}
        direction=next(iter(dirs)) if len(dirs)==1 else ('conflicting' if len(dirs)>1 else 'uncertain')
        events.append(dict(case_id=case,municipality=muni,case_action_id=action,docket_date=best.docket_date,
          amount=amounts[0] if len(amounts)==1 else None,amount_type=best.amount_type,
          event_direction=direction,direction_basis=best.stage4_direction_basis,
          event_status='single_selected_amount' if len(amounts)==1 else 'conflicting_equal_priority_amounts',
          candidate_amounts=' | '.join(map(str,amounts)),docket_text=best.docket_text,
          municipal_party_confirmed=bool(best.stage4_municipal_party_confirmed)))
    e=pd.DataFrame(events)
    e.to_csv(out/'municipal_judgment_refined_events.csv',index=False)
    summaries=[]
    for (case,muni),g in c.groupby(['case_id','municipality'],sort=False):
        eg=e[(e.case_id==case)&(e.municipality==muni)] if not e.empty else pd.DataFrame()
        reasons=[]
        if eg.empty:reasons.append('no_eligible_original_amount')
        if not bool(g.stage4_municipal_party_confirmed.any()):reasons.append('municipal_party_not_confirmed')
        if bool(g.stage4_malformed_currency.any()):reasons.append('malformed_currency')
        if bool(g.stage4_invalid_amount.any()):reasons.append('invalid_amount')
        if not eg.empty:
            distinct=sorted(set(round(float(v),2) for v in eg.amount.dropna()))
            directions=set(eg.event_direction)
            if 'conflicting' in directions or len(directions-{'uncertain','unrelated'})>1:reasons.append('conflicting_directions')
            if 'uncertain' in directions:reasons.append('some_events_direction_uncertain')
            if 'unrelated' in directions:reasons.append('unrelated_monetary_event')
            if len(distinct)>1:reasons.append('multiple_distinct_event_amounts')
            if (eg.event_status!='single_selected_amount').any():reasons.append('conflicting_amounts_in_event')
            strong=eg[eg.event_direction.isin(['municipality_adverse','municipality_favored']) & eg.municipal_party_confirmed]
            # Strict: only one distinct event amount, no competing ambiguous events, no malformed amounts.
            if not reasons and len(distinct)==1 and len(strong)==len(eg) and len(set(strong.event_direction))==1:
                status='provisional_explicit_single_amount';amount=distinct[0];direction=strong.event_direction.iloc[0]
            else:
                status='review';amount=None;direction=(strong.event_direction.iloc[0] if len(set(strong.event_direction))==1 and len(strong) else 'uncertain')
            if not strong.empty and not reasons and len(distinct)==1 and status=='review':reasons.append('direction_not_resolved')
            if strong.empty:reasons.append('no_explicit_municipal_judgment_direction')
        else:status='review';amount=None;direction='uncertain';distinct=[]
        summaries.append(dict(case_id=case,municipality=muni,judgment_direction=direction,
          judgment_amount_candidate=amount,distinct_event_amounts=' | '.join(map(str,distinct)),
          monetary_event_count=len(eg),status=status,review_reasons=' | '.join(dict.fromkeys(reasons)),
          evidence_case_action_ids=' | '.join(eg.case_action_id.astype(str)) if not eg.empty else ''))
    summary=pd.DataFrame(summaries)
    summary.to_csv(out/'municipal_judgment_refined_case_summary.csv',index=False)
    summary[summary.status!='provisional_explicit_single_amount'].to_csv(out/'municipal_judgment_refined_review_queue.csv',index=False)
    summary[(summary.status=='provisional_explicit_single_amount')&(summary.judgment_direction=='municipality_adverse')].to_csv(out/'municipal_judgment_adverse_provisional.csv',index=False)
    print('Candidates:',len(c),'distinct docket events:',len(e),'case-municipality records:',len(summary))
    print('Provisional explicit single amount:',sum(summary.status=='provisional_explicit_single_amount'))
    print('Provisional adverse:',sum((summary.status=='provisional_explicit_single_amount')&(summary.judgment_direction=='municipality_adverse')))
    print('Review:',sum(summary.status=='review'));print('Saved to:',out)

if __name__=='__main__':main()
