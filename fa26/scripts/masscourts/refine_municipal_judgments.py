#!/usr/bin/env python3
import argparse, os, re
from pathlib import Path
import pandas as pd

MONEY = re.compile(r'\$\s*([\d,]+(?:\.\d{1,2})?)')
ROLE = re.compile(r'\b(?:P|D)\s*0*([1-9]\d*)\b',re.I)

def norm(s):
    s = re.sub(r'[^a-z0-9 ]',' ',str(s).lower())
    s = re.sub(r'\b(city|town|of|the|municipality|village)\b',' ',s)
    return ' '.join(s.split())

def names_match(municipality, name):
    a,b=norm(municipality),norm(name)
    if not a or not b: return False
    return a==b or bool(re.search(r'\b(?:city|town)\s+of\s+'+re.escape(municipality)+r'\b',str(name),re.I))

def get_path(explicit, root, options):
    if explicit: return Path(explicit)
    for name in options:
        p=root/name
        if p.exists(): return p
    return None

def fetch_parties(ids, output, batch):
    import psycopg2
    url=os.environ.get('DATABASE_URL')
    if not url: raise SystemExit('DATABASE_URL required for --fetch-parties')
    rows=[]
    with psycopg2.connect(url) as con:
        con.set_session(readonly=True)
        with con.cursor() as cur:
            for start in range(0,len(ids),batch):
                cur.execute('''SELECT cp.case_id,cp.case_party_id,cp.party_id,cp.party_type,p.name
                  FROM public.case_parties cp LEFT JOIN public.parties p ON p.party_id=cp.party_id
                  WHERE cp.case_id = ANY(%s)''',(ids[start:start+batch],))
                rows.extend(cur.fetchall())
                if (start//batch)%10==0: print('Fetched parties for',min(start+batch,len(ids)),'cases',flush=True)
    d=pd.DataFrame(rows,columns=['case_id','case_party_id','party_id','party_type','name'])
    output.parent.mkdir(parents=True,exist_ok=True);d.to_csv(output,index=False)
    return d

def party_role(t):
    t=str(t).lower()
    if 'plaintiff' in t or 'petitioner' in t or 'claimant' in t: return 'plaintiff'
    if 'defendant' in t or 'respondent' in t: return 'defendant'
    return 'other'

def direction_from_text(text, municipality, party_names):
    """Only direct explicit 'for X against Y' / 'recover of Y' evidence; never assume P01/D01 identity."""
    s=re.sub(r'\s+',' ',str(text))
    # Match explicit judgment beneficiary and obligor, including role prefixes.
    pat=[r'\bjudgment\s+for\s+(.{1,180}?)\s+(?:to\s+recover\s+of|against)\s+(.{1,180}?)(?:\s+(?:after|by|the\s+sum|in\s+amount|for\s+judgment|plus|\(|;|\.|$))',
         r'\bagreement\s+for\s+judgment\s+for\s+(.{1,180}?)\s+against\s+(.{1,180}?)(?:\s+(?:in\s+amount|for|plus|\(|;|\.|$))']
    for p in pat:
        m=re.search(p,s,re.I)
        if not m: continue
        beneficiary,obligor=m.group(1),m.group(2)
        # Require a named municipality, not just role codes; matching on party name.
        def has_muni(fragment):
            return names_match(municipality,fragment) or any(names_match(municipality,n) and norm(n) in norm(fragment) for n in party_names)
        f,a=has_muni(beneficiary),has_muni(obligor)
        if f!=a: return ('municipality_favored' if f else 'municipality_adverse','explicit_named_judgment_parties')
    # Some docket records have structured Judgment For / Judgment Against fields.
    m=re.search(r'Judgment\s+For\s*:\s*(.*?)\s+Judgment\s+Against\s*:\s*(.*?)(?:\s+Terms\s+of\s+Judgment|\s+Further\s+Orders|$)',s,re.I)
    if m:
        f,a=names_match(municipality,m.group(1)),names_match(municipality,m.group(2))
        if f!=a: return ('municipality_favored' if f else 'municipality_adverse','explicit_judgment_for_against')
    return None,None

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[2])
    ap.add_argument('--candidates',type=Path)
    ap.add_argument('--case-summary',type=Path)
    ap.add_argument('--parties',type=Path)
    ap.add_argument('--fetch-parties',action='store_true')
    ap.add_argument('--batch-size',type=int,default=500)
    ap.add_argument('--out',type=Path)
    args=ap.parse_args(); root=args.root
    cand=get_path(args.candidates,root,['data/analysis/monetary_awards/stage2/municipal_judgment_attributed_candidates.csv','data/analysis/monetary_awards/municipal_judgment_attributed_candidates.csv','municipal_judgment_attributed_candidates(1).csv','municipal_judgment_attributed_candidates.csv'])
    summary=get_path(args.case_summary,root,['data/analysis/monetary_awards/municipal_judgment_case_amounts.csv','municipal_judgment_case_amounts(1).csv','municipal_judgment_case_amounts.csv'])
    out=args.out or root/'data/analysis/monetary_awards/stage3'
    out.mkdir(parents=True,exist_ok=True)
    if cand is None: raise SystemExit('Candidates CSV not found; supply --candidates')
    d=pd.read_csv(cand,dtype={'case_id':str,'case_action_id':str}).fillna('')
    ids=sorted(set(d.case_id.astype(str)))
    parties_path=get_path(args.parties,root,['data/analysis/monetary_awards/case_parties_with_names.csv','case_parties_with_names.csv'])
    if args.fetch_parties:
        parties=fetch_parties([int(x) for x in ids],out/'case_parties_with_names.csv',args.batch_size)
    elif parties_path:
        parties=pd.read_csv(parties_path,dtype={'case_id':str}).fillna('')
    else:
        parties=pd.DataFrame(columns=['case_id','name','party_type'])
        print('WARNING: no party data; run with --fetch-parties for database party verification')
    if 'name' not in parties.columns: raise SystemExit('Parties file must contain name; use --fetch-parties')
    parties['case_id']=parties.case_id.astype(str)
    party_by_case={k:g.to_dict('records') for k,g in parties.groupby('case_id')}
    # A judgment row is stronger than execution text. No summing multiple distinct totals.
    rows=[]
    for r in d.to_dict('records'):
        case=str(r['case_id']); muni=str(r['municipality']); s=str(r.get('docket_text',''))
        ps=party_by_case.get(case,[])
        muni_parties=[p for p in ps if names_match(muni,p.get('name',''))]
        all_names=[p.get('name','') for p in ps]
        direction,basis=direction_from_text(s,muni,all_names)
        original=str(r.get('attribution','')).strip()
        if not direction:
            # Preserve existing classification, but do not upgrade without corroboration.
            direction=original if original in ('municipality_favored','municipality_adverse') else 'uncertain'
            basis='previous_text_classifier_unverified' if direction!='uncertain' else 'no_explicit_named_direction'
        # A municipality role is context, not proof of the direction of a monetary award.
        roles=sorted({party_role(p.get('party_type','')) for p in muni_parties})
        # Identify obvious unrelated judgments by named beneficiaries and obligors when municipality absent.
        unrelated=False
        if not muni_parties and ps:
            unrelated=True
        amount=pd.to_numeric(r.get('amount',''),errors='coerce')
        entry=str(r.get('entry_class','')).lower()
        execution=('execution' in entry or bool(re.search(r'\bexecution\s+writ\b',s,re.I)))
        claim=('claim' in entry or bool(re.search(r'\bstatement\s+of\s+damages\s+filed\b',s,re.I)))
        invalid=(pd.isna(amount) or amount<0 or amount>=1e9)
        rec={**r,'amount':amount,'stage3_direction':direction,'stage3_basis':basis,
             'municipality_party_names':' | '.join(str(p.get('name','')) for p in muni_parties),
             'municipality_party_roles':' | '.join(roles),'case_party_records':len(ps),
             'party_identity_confirmed':bool(muni_parties), 'possible_unrelated_case':unrelated,
             'is_execution_reference':execution,'is_claim_not_award':claim,'invalid_or_extreme_amount':invalid,
             'eligible_original':not (execution or claim or invalid),
             'explicit_direction':basis.startswith('explicit_')}
        rows.append(rec)
    enriched=pd.DataFrame(rows)
    enriched.to_csv(out/'municipal_judgment_party_attributed_candidates.csv',index=False)
    results=[]
    for (case,muni),g in enriched.groupby(['case_id','municipality'],sort=False):
        orig=g[g.eligible_original].copy()
        amounts=sorted(set(round(float(v),2) for v in orig.amount.dropna()))
        explicit=orig[orig.explicit_direction]
        dirs=set(explicit.stage3_direction)
        if len(dirs)==1: direction=next(iter(dirs)); direction_basis='explicit_named_parties'
        elif len(dirs)>1: direction='conflicting';direction_basis='conflicting_explicit_entries'
        else: direction='uncertain';direction_basis='no_explicit_party_attribution'
        # One amount is a candidate; multiple distinct amounts cannot be automatically summed or selected.
        amount=amounts[0] if len(amounts)==1 else None
        if len(amounts)==1 and direction in ('municipality_favored','municipality_adverse') and len(explicit)>0:
            selected=explicit[explicit.amount.round(2)==amount]
            if len(selected)==0: status='review_direction_amount_mismatch'
            elif not bool(selected.party_identity_confirmed.any()): status='review_party_identity_unconfirmed'
            else: status='provisional_explicit_party_and_amount'
        else: status='review'
        reasons=[]
        if not len(orig): reasons.append('no_original_monetary_entry')
        if len(amounts)>1: reasons.append('multiple_distinct_original_amounts')
        if direction=='uncertain': reasons.append('direction_unverified')
        if direction=='conflicting': reasons.append('conflicting_directions')
        if not bool(g.party_identity_confirmed.any()): reasons.append('municipality_not_verified_in_case_parties')
        if bool(g.possible_unrelated_case.any()): reasons.append('possibly_unrelated_judgment')
        if bool(g.invalid_or_extreme_amount.any()): reasons.append('invalid_or_extreme_amount')
        results.append(dict(case_id=case,municipality=muni,judgment_direction=direction,
            judgment_amount_candidate=amount,distinct_original_amounts=' | '.join(map(str,amounts)),
            original_entry_count=len(orig),execution_reference_count=int(g.is_execution_reference.sum()),
            explicit_direction_entry_count=len(explicit),municipality_party_names=g.municipality_party_names.iloc[0],
            municipality_party_roles=g.municipality_party_roles.iloc[0],status=status,
            review_reasons=' | '.join(reasons),evidence_case_action_ids=' | '.join(map(str,orig.case_action_id.unique()))))
    cases=pd.DataFrame(results)
    cases.to_csv(out/'municipal_judgment_party_case_summary.csv',index=False)
    cases[cases.status!='provisional_explicit_party_and_amount'].to_csv(out/'municipal_judgment_party_review_queue.csv',index=False)
    print('Candidate entries:',len(enriched),'Case-municipality summaries:',len(cases))
    print('Party rows:',len(parties),'Provisional explicit party+single amount:',(cases.status=='provisional_explicit_party_and_amount').sum())
    print('Direction counts:\n'+cases.judgment_direction.value_counts().to_string())
    print('Saved to',out)

if __name__=='__main__': main()
