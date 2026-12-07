#!/usr/bin/env python3
"""Build conservative payment review queues from existing local CSVs; never infer cash paid from a judgment."""
import argparse
import re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
MONEY = re.compile(r'\$\s*(\d[\d,]*(?:\.\d{1,2})?)(?![\d.])')
DISCHARGE = re.compile(r'satisfaction of judgment|judgment (?:has been |was )?satisfied|satisfied in full|discharge of (?:judgment|lien)', re.I)
COMPLETED = re.compile(r'\b(?:has paid|have paid|had paid|paid to|payment received|tendered payment|made payments|making timely payments|paid in full)\b', re.I)
OBLIGATION = re.compile(r'\b(?:to be paid|shall pay|will pay|is to pay|payment plan|payment orders|per month|within \d+ days)\b', re.I)
FEES = re.compile(r'filing fee|bail check|bond returned|probation|indigent fee', re.I)


def classify(row):
    text = row.docket_text
    muni = re.escape(row.municipality)
    name = rf'(?:city|town)\s+of\s+{muni}\b'
    # Narrow explicit payer syntax. All matches still require human verification.
    paid = re.search(name + r'\s*,?\s+(?:has |had )?paid\s+to\s+(?:the\s+)?(.{1,150}?)\s*,?\s+the sum of\s+[^$]{0,100}\(?\s*\$\s*(\d[\d,]*(?:\.\d{1,2})?)', text, re.I)
    received = re.search(r'(?:paid|tendered payment)\s+to\s+(?:the\s+)?' + name, text, re.I)
    amounts = sorted(set(float(x.replace(',', '')) for x in MONEY.findall(text)))
    candidate, recipient = '', ''
    if paid and len(amounts) == 1 and not OBLIGATION.search(text) and not FEES.search(text):
        kind = 'explicit_municipal_payment_candidate'
        candidate = float(paid.group(2).replace(',', ''))
        recipient = paid.group(1).strip(' ,')
    elif received:
        kind = 'possible_payment_to_municipality'
    elif FEES.search(text):
        kind = 'fee_or_other_transaction_review'
    elif DISCHARGE.search(text):
        kind = 'discharge_signal_review'
    elif OBLIGATION.search(text):
        kind = 'obligation_review'
    elif COMPLETED.search(text):
        kind = 'payment_direction_unknown'
    else:
        kind = 'other_evidence_review'
    return pd.Series(dict(payment_class=kind, amount_mentions=' | '.join(f'{x:.2f}' for x in amounts),
                          has_currency=bool(amounts or row.currency_mentions), discharge_signal=bool(DISCHARGE.search(text)),
                          candidate_payment_amount=candidate, candidate_recipient=recipient))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, default=ROOT)
    args = ap.parse_args()
    base = args.root / 'data/analysis'
    out = base / 'v3/payment_attribution'
    out.mkdir(parents=True, exist_ok=True)
    def read(path):
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    p = read(base / 'v3/payment_evidence.csv')
    c = read(base / 'v3/municipal_cases_v3.csv')
    j = read(base / 'monetary_awards/stage5/municipal_judgment_stage5_case_summary.csv')
    keys = ['case_id', 'municipality']
    if p.case_action_id.duplicated().any() or c.duplicated(keys).any() or j.duplicated(keys).any():
        raise ValueError('Duplicate source keys; reconcile before attribution')
    c = c[keys + ['dor_code','case_number','case_title','case_type','has_defendant','has_plaintiff']]
    d = p.merge(c, on='case_id', how='left', validate='many_to_many', indicator=True)
    d['municipality'] = d.municipality.fillna('')
    d = pd.concat([d, d.apply(classify, axis=1)], axis=1)
    d['review_status'] = 'unreviewed'
    d['verified_payment_amount'] = ''
    d['verified_payment_date'] = ''
    d['review_notes'] = ''
    d['transaction_id'] = ''
    d.to_csv(out / 'payment_attributed_evidence.csv', index=False)
    q = d[d.has_currency].copy()
    q['priority'] = q.payment_class.ne('explicit_municipal_payment_candidate').astype(int)
    q.sort_values(['priority','case_id','case_action_id','municipality']).to_csv(out / 'monetary_payment_review.csv', index=False)
    links = d[d.discharge_signal | d.evidence_type.eq('discharge_signal')].merge(j, on=keys, how='left', validate='many_to_one', indicator='judgment_link')
    links['link_interpretation'] = 'same case and municipality only; discharge does not establish payment or amount'
    links.to_csv(out / 'discharge_judgment_links.csv', index=False)
    print('Source docket entries:', len(p), 'Unique cases:', p.case_id.nunique())
    print('Case-municipality evidence rows:', len(d), 'Unmatched entries:', d.loc[d._merge.eq('left_only'),'case_action_id'].nunique())
    print('Monetary review entries:', q.case_action_id.nunique(), 'Review rows:', len(q))
    print(d.payment_class.value_counts().to_string())
    print('Discharge links to Stage 5:', links.judgment_link.eq('both').sum())
    print('Verified payments: none assigned automatically')
    print('Outputs:', out)

if __name__ == '__main__':
    main()
