import json,csv
from pathlib import Path
def load(p):return json.loads(Path(p).read_text())
with open('CareDesk/data/clinical_runbooks_16.csv') as f:
    titles={r['sop_id']:r['title'] for r in csv.DictReader(f)}
data=dict(cases=load('CareDesk/data/router.json')['followup']['rows'],titles=titles,market=load('StrataChart/data/monthly.json')['results'])
Path('portfolio.html').write_text(Path('view.template').read_text().replace('DATA_PLACEHOLDER',json.dumps(data)))
