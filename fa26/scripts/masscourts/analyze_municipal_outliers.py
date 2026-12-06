#!/usr/bin/env python3
"""Exploratory outlier signals, not causal estimates or confirmed anomalies."""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import nbinom,poisson,fisher_exact
from statsmodels.stats.multitest import multipletests
import statsmodels.formula.api as smf

def main():
 p=argparse.ArgumentParser();p.add_argument('--input',type=Path,default=Path('data/analysis/v3'));p.add_argument('--start',type=int,default=2020);p.add_argument('--end',type=int,default=2024);a=p.parse_args();o=a.input/'outliers';o.mkdir(parents=True,exist_ok=True);d=pd.read_csv(a.input/'municipal_litigation_finances_v3.csv');d=d[d.year.between(a.start,a.end)&(d.population>0)&d.defendant_case_count.notna()].copy();d['logpop']=np.log(d.population);d['spend_pc']=d.expenditure_total_expenditures/d.population;d['logspend']=np.log(d.spend_pc.where(d.spend_pc>0));d=d.dropna(subset=['logspend']);m=smf.negativebinomial('defendant_case_count ~ C(year) + logspend',d,offset=d.logpop).fit(disp=False,maxiter=300);d['expected']=m.predict();alpha=float(m.params['alpha']);d['upper_tail_p']=nbinom.sf(d.defendant_case_count-1,1/alpha,1/(1+alpha*d.expected)) if alpha>1e-8 else poisson.sf(d.defendant_case_count-1,d.expected);d['q']=multipletests(d.upper_tail_p,method='fdr_bh')[1];d['observed_expected']=d.defendant_case_count/d.expected;d.to_csv(o/'municipality_year_model.csv',index=False);r=d.groupby(['dor_code','municipality']).agg(cases=('defendant_case_count','sum'),expected=('expected','sum'),person_years=('population','sum'),years=('year','size'));r['rate_per_10000']=r.cases/r.person_years*10000;r['observed_expected']=r.cases/r.expected;r.sort_values('observed_expected',ascending=False).to_csv(o/'municipal_rankings.csv');h=pd.read_csv(a.input/'municipal_litigation_finances_v3.csv');h=h[h.year.between(2002,a.end)&(h.population>0)].sort_values(['dor_code','year']);g=h.groupby('dor_code');h['baseline_cases']=g.defendant_case_count.transform(lambda s:s.shift().rolling(5,min_periods=5).sum());h['baseline_population']=g.population.transform(lambda s:s.shift().rolling(5,min_periods=5).sum());h['expected_baseline']=h.population*h.baseline_cases/h.baseline_population;h['excess_cases']=h.defendant_case_count-h.expected_baseline;h[h.year.between(a.start,a.end)&h.expected_baseline.notna()].sort_values('excess_cases',ascending=False).to_csv(o/'temporal_spikes.csv',index=False);c=pd.read_csv(a.input/'municipal_cases_v3.csv');c=c[c.filing_fy.between(a.start,a.end)&(c.has_defendant==1)].copy();t=pd.crosstab(c.municipality,c.case_type);N=t.values.sum();rows=[]
 for muni,row in t.iterrows():
  n=row.sum()
  for typ,k in row.items():
   total=t[typ].sum(); other=N-n
   if k<5 or other<=0 or total-k<=0:continue
   enrichment=(k/n)/((total-k)/other);prob=fisher_exact([[k,n-k],[total-k,other-total+k]],alternative='greater').pvalue;rows.append((muni,typ,k,n,enrichment,prob))
 f=pd.DataFrame(rows,columns=['municipality','case_type','count','total','enrichment','p']);
 if len(f): f['q']=multipletests(f.p,method='fdr_bh')[1];f=f.sort_values('q')
 f.to_csv(o/'case_type_anomalies.csv',index=False);c.merge(f.head(30)[['municipality','case_type']],on=['municipality','case_type']).to_csv(o/'case_type_reporting_leads.csv',index=False);print(m.summary());print(r.sort_values('observed_expected',ascending=False).head(10))
if __name__=='__main__':main()
