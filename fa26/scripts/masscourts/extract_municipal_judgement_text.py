#!/usr/bin/env python3
import argparse
import csv
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[2]
MONEY = r'\$\s*([\d,]+(?:\.\d{1,2})?)'
PATTERNS = [
    ('judgment_total', re.compile(r'judg(?:e)?ment\s+total\s+of\s*' + MONEY, re.I)),
    ('agreement_amount', re.compile(r'agreement\s+for\s+judg(?:e)?ment.{0,250}?\bin\s+(?:the\s+)?amount\s+of\s*' + MONEY, re.I | re.S)),
    ('judgment_amount', re.compile(r'judg(?:e)?ment.{0,220}?\b(?:in\s+(?:the\s+)?amount\s+of|in\s+the\s+sum\s+of|for\s+(?:the\s+)?sum\s+of)\s*' + MONEY, re.I | re.S)),
    ('recovery_sum', re.compile(r'\bto\s+recover\s+of\b.{0,300}?\b(?:the\s+)?sum\s+of\s*' + MONEY, re.I | re.S)),
    ('damages_awarded', re.compile(r'(?:damages\s+(?:awarded|assessed)|awarded\s+damages|award\s+of\s+damages)\s*(?:in\s+(?:the\s+)?amount\s+of\s*)?' + MONEY, re.I)),
]
EXECUTION = re.compile(r'\b(execution\s+writ|writ\s+of\s+execution|execution\s+issued)\b', re.I)
CLAIM = re.compile(r'\b(statement\s+of\s+damages|claim\s+for\s+damages|demand\s+for\s+judgment)\b', re.I)
SETTLEMENT = re.compile(r'\b(settled|settlement|by\s+agreement|agreement\s+for\s+judgment)\b', re.I)

def read_cases(path):
    cases = defaultdict(set)
    with path.open(newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        if not {'case_id', 'municipality'}.issubset(reader.fieldnames or []):
            raise ValueError('Cases CSV must contain case_id and municipality')
        for row in reader:
            try:
                case_id = int(row['case_id'])
            except (TypeError, ValueError):
                continue
            municipality = (row['municipality'] or '').strip()
            if municipality:
                cases[case_id].add(municipality)
    return cases

def amount_value(s):
    try:
        return float(s.replace(',', '').replace(' ', ''))
    except ValueError:
        return None

def extract(text):
    """One candidate per unique pattern/amount per docket entry; prefer total."""
    matches = []
    for kind, pattern in PATTERNS:
        for match in pattern.finditer(text):
            value = amount_value(match.group(1))
            if value is not None:
                matches.append((kind, value, match.start(), match.group(0)))
    if not matches:
        return []
    priority = {'judgment_total': 0, 'agreement_amount': 1, 'judgment_amount': 2,
                'recovery_sum': 3, 'damages_awarded': 4}
    matches.sort(key=lambda m: (priority[m[0]], m[2]))
    # Suppress lower-priority matches of the same amount in the same docket entry.
    result, seen = [], set()
    for m in matches:
        if m[1] not in seen:
            result.append(m)
            seen.add(m[1])
    return result

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cases', type=Path, default=ROOT / 'data/analysis/municipal_cases.csv')
    ap.add_argument('--out', type=Path, default=ROOT / 'data/analysis/monetary_awards')
    ap.add_argument('--batch-size', type=int, default=500)
    ap.add_argument('--max-cases', type=int, default=0, help='Optional small pilot; 0 = all')
    ap.add_argument('--statement-timeout-ms', type=int, default=120000)
    args = ap.parse_args()
    if not os.environ.get('DATABASE_URL'):
        ap.error('DATABASE_URL must be set')
    if args.batch_size <= 0 or args.statement_timeout_ms <= 0 or args.max_cases < 0:
        ap.error('Batch size and timeout must be positive; max-cases nonnegative')
    cases = read_cases(args.cases)
    ids = sorted(cases)
    if args.max_cases:
        ids = ids[:args.max_cases]
    args.out.mkdir(parents=True, exist_ok=True)
    out_candidates = args.out / 'municipal_judgment_text_candidates.csv'
    out_summary = args.out / 'municipal_judgment_text_case_summary.csv'
    out_unmatched = args.out / 'municipal_judgment_text_unmatched.csv'
    fields = ['case_id', 'municipalities', 'case_action_id', 'docket_date', 'entry_class',
              'amount_type', 'amount', 'matched_phrase', 'docket_text', 'attribution_status']
    counts = Counter()
    summary = defaultdict(lambda: {'entries': set(), 'amounts': set(), 'original': set(), 'execution': set()})
    # SQL filters by indexed case_id first where the planner can use it; regex is broad
    # and all candidate text is preserved for audit.
    query = """
        SELECT case_id, case_action_id, docket_date, docket_text
        FROM public.case_actions
        WHERE case_id = ANY(%s::bigint[])
          AND docket_text IS NOT NULL
          AND docket_text ~* '(judg(e)?ment|recover of|damages awarded|damages assessed|awarded damages)'
          AND docket_text LIKE '%%$%%'
    """
    with out_candidates.open('w', newline='', encoding='utf-8') as f, \
         out_unmatched.open('w', newline='', encoding='utf-8') as fu:
        writer = csv.DictWriter(f, fieldnames=fields)
        unmatched_writer = csv.writer(fu)
        writer.writeheader()
        unmatched_writer.writerow(['case_id', 'case_action_id', 'docket_date', 'docket_text'])
        with psycopg2.connect(os.environ['DATABASE_URL']) as conn:
            conn.set_session(readonly=True)
            with conn.cursor() as cur:
                cur.execute('SET statement_timeout = %s', (args.statement_timeout_ms,))
                for offset in range(0, len(ids), args.batch_size):
                    batch = ids[offset:offset + args.batch_size]
                    cur.execute(query, (batch,))
                    for case_id, action_id, date, docket_text in cur:
                        counts['filtered_docket_entries'] += 1
                        found = extract(docket_text)
                        if not found:
                            unmatched_writer.writerow([case_id, action_id, date, docket_text])
                            counts['unmatched_docket_entries'] += 1
                            continue
                        is_execution = bool(EXECUTION.search(docket_text))
                        is_claim = bool(CLAIM.search(docket_text))
                        entry_class = 'execution_reference' if is_execution else ('claim_not_award' if is_claim else ('agreement_judgment' if SETTLEMENT.search(docket_text) else 'judgment_entry'))
                        # Docket wording often identifies P01/D01, not a municipality.
                        # Do not infer judgment direction merely from municipality being a party.
                        municipalities = '; '.join(sorted(cases[case_id]))
                        for kind, amount, _, phrase in found:
                            writer.writerow(dict(case_id=case_id, municipalities=municipalities,
                                case_action_id=action_id, docket_date=date,
                                entry_class=entry_class, amount_type=kind, amount=f'{amount:.2f}',
                                matched_phrase=phrase, docket_text=docket_text,
                                attribution_status='not_determined'))
                            counts['candidate_rows'] += 1
                            counts[entry_class] += 1
                            s = summary[case_id]
                            s['entries'].add(action_id)
                            s['amounts'].add(amount)
                            s['execution' if is_execution else 'original'].add(amount)
                    print(f'Processed {min(offset + len(batch), len(ids)):,}/{len(ids):,} cases; '
                          f'{counts["candidate_rows"]:,} candidate rows', flush=True)
    with out_summary.open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['case_id', 'municipalities', 'candidate_docket_entries',
                    'distinct_candidate_amounts', 'distinct_original_entry_amounts',
                    'distinct_execution_reference_amounts', 'review_required'])
        for case_id, s in sorted(summary.items()):
            fmt = lambda vals: '; '.join(f'{v:.2f}' for v in sorted(vals))
            w.writerow([case_id, '; '.join(sorted(cases[case_id])), len(s['entries']),
                        fmt(s['amounts']), fmt(s['original']), fmt(s['execution']), 'yes'])
    print(f'Unique municipal cases searched: {len(ids):,}')
    print(f'Candidate rows: {counts["candidate_rows"]:,}; cases with candidates: {len(summary):,}')
    print(f'Unmatched filtered entries: {counts["unmatched_docket_entries"]:,}')
    print(f'Outputs: {out_candidates}, {out_summary}, {out_unmatched}')

if __name__ == '__main__':
    main()
