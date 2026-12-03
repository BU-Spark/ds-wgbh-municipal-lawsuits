const $ = id => document.getElementById(id);
const textNode = (tag, text) => {
  const element = document.createElement(tag);
  element.textContent = text ?? '';
  return element;
};
let page = 1;
let totalCount = 0;
let requestNumber = 0;
let params = '';
let mapData = [];
let rateCoverage = null;
let geography = null;
let currentCase = null;
let historyOffset = 0;

function formParams() {
  const values = new URLSearchParams(new FormData($('filters')));
  values.set('topic', values.getAll('topic').filter(Boolean).join('|'));
  return values.toString();
}

function showMaps(enabled) {
  $('navCases').setAttribute('aria-current', enabled ? 'false' : 'page');
  $('navMaps').setAttribute('aria-current', enabled ? 'page' : 'false');
  $('explorer').hidden = enabled;
  $('mapview').hidden = !enabled;
  if (enabled) {
    drawMaps();
    if (!$('mapframe').src) $('mapframe').src = '/maps/municipal_defendant_counts.html';
  }
}

function bars(id, values) {
  const target = $(id);
  target.replaceChildren();
  const maximum = Math.max(1, ...values.map(row => row[1]));
  for (const [label, value] of values) {
    const row = textNode('div', '');
    const bar = textNode('i', '');
    row.className = 'bar';
    bar.style.width = `${value / maximum * 100}%`;
    row.append(textNode('span', label), bar, textNode('span', value.toLocaleString()));
    target.append(row);
  }
}

function clearResults() {
  for (const id of ['total', 'unique', 'covered', 'strong', 'related', 'broad']) $(id).textContent = '—';
  for (const id of ['years', 'towns', 'results']) $(id).replaceChildren();
  $('pagination').textContent = '';
  $('searchAssessment').textContent = '';
  rateCoverage = null;
  mapData = [];
  if (!$('mapview').hidden) drawMaps();
}

async function load(newPage = 1) {
  const request = ++requestNumber;
  page = newPage;
  $('status').textContent = 'Loading…';
  try {
    const response = await fetch(`/api/cases?${params}&page=${page}&population_covered=${$('populationCovered').checked}`);
    if (!response.ok) throw Error((await response.json()).detail || `HTTP ${response.status}`);
    const data = await response.json();
    if (request !== requestNumber) return;
    totalCount = data.total;
    for (const id of ['total', 'unique', 'covered']) $(id).textContent = data[id].toLocaleString();
    const search = new URLSearchParams(params);
    const hasQuery = Boolean(search.get('q')?.trim());
    const hasTopics = Boolean(search.get('topic'));
    for (const [id, queryLabel, topicKey, topicLabel] of [
      ['strong', 'Strong matches', 'direct', 'Direct topic matches'],
      ['related', 'Related matches', 'related', 'Related topic matches'],
      ['broad', 'Broad leads', 'broad', 'Broad topic matches'],
    ]) {
      $(id + 'Stat').hidden = !hasQuery && !hasTopics;
      $(id + 'Label').textContent = hasQuery ? queryLabel : topicLabel;
      $(id).textContent = (hasQuery ? data.categories[id] || 0 : data.topic_tiers[topicKey]).toLocaleString();
    }
    $('relevanceHeader').hidden = !hasQuery;
    const anyTopic = search.get('topic_match') === 'any';
    const noTopicOverlap = !anyTopic && (search.get('topic')?.split('|').length || 0) > 1 && data.unique === 0;
    $('topicTierCounts').hidden = !noTopicOverlap && (!hasTopics || !hasQuery);
    $('topicTierCounts').textContent = noTopicOverlap
      ? 'No cases matched every selected topic with these filters. Choose “Match any selected topic” in Topics to search for either.'
      : `Selected topic matches by tier: direct ${data.topic_tiers.direct}, related ${data.topic_tiers.related}, broad ${data.topic_tiers.broad}. ${anyTopic ? 'Each case is counted at its strongest matching tier.' : 'Each case is counted at the weakest tier needed to match all selected topics.'}`;
    bars('years', data.years);
    bars('towns', data.towns);
    $('results').replaceChildren();
    for (const item of data.rows) {
      const row = textNode('tr', '');
      for (const value of [item.municipality, `${item.case_number} — ${item.title}`,
        item.date, item.type, item.outcome.replaceAll('_', ' '), ...(hasQuery ? [item.relevance] : [])]) {
        row.append(textNode('td', value));
      }
      const cell = textNode('td', '');
      const button = textNode('button', 'Evidence');
      button.onclick = () => inspect(item);
      cell.append(button);
      row.append(cell);
      $('results').append(row);
    }
    $('pagination').textContent = `Page ${page} of ${Math.max(1, Math.ceil(data.total / 50))}`;
    mapData = data.map;
    rateCoverage = {years: data.map_rate_years, count: data.map_rate_count};
    if (!$('mapview').hidden) drawMaps();
    const status = [`${data.municipalities} municipalities`, `filing years ${data.year_coverage.join('–') || 'none'}`];
    const info = data.info;
    if (new URLSearchParams(params).get('q')?.trim()) status.push(`${info.mode} search`);
    if (info.bounded) status.push(`up to ${info.candidate_limit} cases per retrieval source`);
    if (info.embedding_device) status.push(`query encoder on ${info.embedding_device}`);
    if (info.semantic_error) status.push('semantic unavailable, using keyword retrieval');
    if (info.reranking_active) status.push(`reranked on ${info.rerank_device} in ${info.rerank_ms} ms`);
    else if (info.reranking_status === 'fallback') status.push('reranker unavailable, using fusion ranking');
    else if (info.bounded && info.mode === 'hybrid') status.push(`reranking ${info.reranking_status}`);
    $('searchAssessment').textContent = info.query_concepts?.essential.length && info.bounded && !data.categories.strong
      ? 'No strong matches in the retrieved docket evidence. Review related results or include broader investigative leads.' : '';
    $('status').textContent = status.join(' · ');
  } catch (error) {
    if (request !== requestNumber) return;
    clearResults();
    $('status').textContent = `Search failed: ${error.message}`;
  }
}

function evidenceArticle(entry, label, highlight = '') {
  const article = textNode('article', '');
  article.append(textNode('strong', `${label} · ${entry.date || 'Date unavailable'}\n`));
  const content = entry.text || entry.normalized || '';
  const position = highlight ? content.toLowerCase().indexOf(highlight.toLowerCase()) : -1;
  if (position < 0) article.append(document.createTextNode(content));
  else article.append(document.createTextNode(content.slice(0, position)),
    textNode('mark', content.slice(position, position + highlight.length)),
    document.createTextNode(content.slice(position + highlight.length)));
  return article;
}

function queryHighlight(content) {
  const words = ($('q').value.match(/\p{L}[\p{L}\p{N}]*/gu) || [])
    .filter(word => word.length > 3 && !['because', 'during', 'their', 'with', 'from', 'that'].includes(word.toLowerCase()))
    .sort((a, b) => b.length - a.length);
  return words.find(word => content.toLowerCase().includes(word.toLowerCase())) || '';
}

async function history() {
  const response = await fetch(`/api/detail/${encodeURIComponent(currentCase.case_id)}?offset=${historyOffset}&limit=50`);
  if (!response.ok) throw Error('History unavailable');
  const data = await response.json();
  for (const entry of data.entries) $('historyEntries').append(evidenceArticle(entry, entry.source));
  historyOffset += data.entries.length;
  $('historyMore').hidden = historyOffset >= data.total_entries;
  $('historyCount').textContent = `${historyOffset} of ${data.total_entries} deduplicated entries`;
}

async function inspect(item) {
  currentCase = item;
  historyOffset = 0;
  $('detailTitle').textContent = `${item.case_number} — ${item.municipality}`;
  $('detailBody').textContent = 'Loading…';
  $('detail').showModal();
  try {
    const response = await fetch(`/api/detail/${encodeURIComponent(item.case_id)}?${params}`);
    if (!response.ok) throw Error('Evidence unavailable');
    const data = await response.json();
    const body = $('detailBody');
    body.replaceChildren();
    body.append(textNode('p', `${item.title} · Filed ${item.date} · ${item.type} · ${item.defendant ? 'Municipal defendant' : 'Municipal plaintiff'} · ${item.relevance} match`));
    body.append(textNode('h3', 'Why this case matched'));
    if (item.relevance === 'broad') body.append(textNode('p', 'Contextual lead only: the retrieved passages do not establish every requested allegation.'));
    if (!item.passages.length) body.append(textNode('p', 'No query passage was retained for this result.'));
    if (item.assessment.supported?.length) body.append(textNode('p', `Supported: ${item.assessment.supported.join(', ')}`));
    if (item.assessment.unsupported?.length) body.append(textNode('p', `Still unsupported: ${item.assessment.unsupported.join(', ')}`));
    if (item.assessment.linked_essential === false && item.assessment.supported?.length) {
      body.append(textNode('p', 'The selected entries do not connect all essential concepts.'));
    }
    for (const passage of item.passages) {
      body.append(evidenceArticle(passage, passage.evidence_kind || passage.source, queryHighlight(passage.text)));
    }
    body.append(textNode('h3', 'Identified topics'));
    if (!data.topics.length) body.append(textNode('p', 'No topic evidence identified.'));
    for (const topic of data.topics) {
      const tag = textNode('span', `${topic.topic} · ${['', 'Direct', 'Related', 'Broad'][topic.tier]}`);
      tag.className = `tag ${topic.tier === 1 ? 'strong' : topic.tier === 3 ? 'broad' : ''}`;
      body.append(tag);
    }
    const topics = textNode('details', '');
    topics.append(textNode('summary', 'Inspect topic evidence'));
    for (const topic of data.topics) topics.append(evidenceArticle(topic, topic.topic, topic.matched));
    body.append(topics);
    body.append(textNode('h3', 'Outcome evidence'));
    body.append(textNode('p', `Original provisional outcome: ${item.outcome.replaceAll('_', ' ')}`));
    body.append(textNode('p', `Case-level docket disposition signal: ${item.enriched_outcome || 'none identified'}`));
    const municipalOutcome = data.municipal_outcomes[item.municipality];
    body.append(textNode('p', municipalOutcome
      ? `Municipality-specific outcome evidence: ${municipalOutcome.disposition}`
      : 'Municipality-specific outcome is uncertain.'));
    if (item.outcome_uncertainty) body.append(textNode('p', `Uncertainty: ${item.outcome_uncertainty}`));
    if (!data.outcomes.length) body.append(textNode('p', 'No supporting outcome entry was identified. Missing evidence does not establish that the case is unresolved.'));
    for (const outcome of data.outcomes) body.append(evidenceArticle(outcome, `${outcome.kind}${outcome.party_attribution ? ' · ' + outcome.party_attribution : ''}${outcome.scope_uncertain ? ' · scope uncertain' : ''}`));
    const docket = textNode('details', '');
    docket.append(textNode('summary', 'Full chronological docket history'));
    const count = textNode('p', '');
    count.id = 'historyCount';
    const entries = textNode('div', '');
    entries.id = 'historyEntries';
    const more = textNode('button', 'Load 50 more');
    more.id = 'historyMore';
    more.onclick = () => history().catch(error => { count.textContent = error.message; });
    docket.append(count, entries, more);
    body.append(docket);
    for (const entry of data.entries) entries.append(evidenceArticle(entry, entry.source));
    historyOffset = data.entries.length;
    count.textContent = `${historyOffset} of ${data.total_entries} deduplicated entries`;
    more.hidden = historyOffset >= data.total_entries;
  } catch (error) {
    $('detailBody').textContent = error.message;
  }
}

function syncTopics() {
  const selected = [...$('topic').selectedOptions];
  $('topicSummary').textContent = selected.length === 0 ? 'All topics' :
    selected.length === 1 ? selected[0].textContent : `${selected.length} topics selected`;
  for (const checkbox of $('topicChoices').querySelectorAll('input')) {
    checkbox.checked = selected.some(option => option.value === checkbox.value);
  }
}

function initTopics(groups) {
  for (const [group, topics] of Object.entries(groups)) {
    $('topicChoices').append(textNode('strong', group));
    for (const topic of topics) {
      const option = new Option(topic, topic);
      $('topic').append(option);
      const label = textNode('label', '');
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = topic;
      checkbox.onchange = () => { option.selected = checkbox.checked; syncTopics(); };
      label.append(checkbox, document.createTextNode(topic));
      $('topicChoices').append(label);
    }
  }
  syncTopics();
}

function polygonPath(geometry) {
  const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates;
  return polygons.flatMap(polygon => polygon.map(ring => ring.map(([lon, lat], index) =>
    `${index ? 'L' : 'M'}${((lon + 73.55) * 230).toFixed(1)},${((42.9 - lat) * 300).toFixed(1)}`).join(' ') + 'Z')).join(' ');
}

async function drawMaps() {
  if (!geography) {
    try { geography = await fetch('/municipalities.geojson').then(response => response.json()); }
    catch { return; }
  }
  const values = new Map(mapData.map(row => [String(row.dor_code), row]));
  for (const [metric, targetId, legendId] of [['count', 'countMap', 'countLegend'], ['rate', 'rateMap', 'rateLegend']]) {
    const target = $(targetId);
    target.replaceChildren();
    const maximum = Math.max(1, ...mapData.map(row => row[metric] || 0));
    for (const feature of geography.features) {
      const name = feature.properties.municipality;
      const row = values.get(String(feature.properties.dor_code));
      const value = row ? row[metric] : metric === 'count' ? 0 : null;
      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute('d', polygonPath(feature.geometry));
      path.setAttribute('fill', value === null ? '#d4d4d4' : value === 0 ? '#f3edf5' :
        `rgb(${Math.round(240 - 67 * Math.sqrt(value / maximum))},${Math.round(218 - 154 * Math.sqrt(value / maximum))},${Math.round(247 - 30 * Math.sqrt(value / maximum))})`);
      path.setAttribute('tabindex', '0');
      path.setAttribute('aria-label', `${name}: ${value === null ? 'population coverage unavailable' : value + (metric === 'rate' ? ' per 100,000 person-years' : ' records')}`);
      path.appendChild(document.createElementNS('http://www.w3.org/2000/svg', 'title'));
      path.firstChild.textContent = path.getAttribute('aria-label');
      path.addEventListener('click', () => filterTown(name));
      path.addEventListener('keydown', event => { if (event.key === 'Enter') filterTown(name); });
      target.append(path);
    }
    $(legendId).textContent = `Zero: pale · Higher: purple · Missing denominator: gray · Maximum ${maximum.toFixed(metric === 'rate' ? 1 : 0)}`;
  }
  const years = rateCoverage?.years || [];
  const continuous = years.length && years.at(-1) - years[0] + 1 === years.length;
  const period = continuous && years.length > 1 ? `${years[0]}–${years.at(-1)}` : years.join(', ');
  $('mapInfo').textContent = period
    ? `Rate analysis period ${period}. The rate numerator includes ${rateCoverage.count.toLocaleString()} of ${totalCount.toLocaleString()} matching records based on filing year. Each municipality needs population data for every analysis year.`
    : 'No population-covered years in the selected search range.';
}

function filterTown(name) {
  $('municipality').value = name;
  params = formParams();
  showMaps(false);
  load(1);
}

$('navCases').onclick = () => showMaps(false);
$('populationCovered').onchange = () => load(page);
$('navMaps').onclick = () => showMaps(true);
$('originalCounts').onclick = () => { $('mapframe').src = '/maps/municipal_defendant_counts.html'; };
$('originalRates').onclick = () => { $('mapframe').src = '/maps/municipal_defendant_rates.html'; };
$('closeDetail').onclick = () => $('detail').close();
$('previous').onclick = () => load(Math.max(1, page - 1));
$('next').onclick = () => { if (page * 50 < totalCount) load(page + 1); };
$('export').onclick = () => { window.location.href = `/api/cases?${params}&export=true`; };
$('filters').onsubmit = event => { event.preventDefault(); params = formParams(); load(1); };
$('topicSearch').oninput = () => {
  for (const element of $('topicChoices').children) {
    element.hidden = element.tagName === 'LABEL' && !element.textContent.toLowerCase().includes($('topicSearch').value.toLowerCase());
  }
};
document.addEventListener('click', event => {
  if (!$('topicPicker').contains(event.target)) $('topicPicker').open = false;
});
$('clearFilters').onclick = () => {
  $('filters').reset();
  for (const option of $('topic').options) option.selected = false;
  $('topicSearch').value = '';
  $('topicSearch').oninput();
  syncTopics();
  $('topicPicker').open = false;
  params = formParams();
  load(1);
};
fetch('/api/options').then(response => response.json()).then(data => {
  for (const [id, key] of [['municipality', 'municipalities'], ['type', 'types'], ['outcome', 'outcomes']]) {
    for (const value of data[key]) if (value) $(id).append(new Option(value.replaceAll('_', ' '), value));
  }
  initTopics(data.topics);
  const saved = new URLSearchParams(location.search);
  for (const [key, value] of saved) {
    const field = $('filters').elements.namedItem(key);
    if (field && key !== 'topic') field.value = value;
  }
  params = formParams();
  load(1);
}).catch(() => { $('status').textContent = 'Database unavailable. Run migrate_v3.py first.'; });
