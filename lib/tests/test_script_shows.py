"""Tests: a script the AI wrote is read before it runs, and refused when it would show a local-only
file (names and codes) or what's in `.env`. Counts, codes, IDs and scores pass. All data is made up."""
import sys
import time
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "tools")]
import automatic_codex as ac  # noqa: E402
import grade_guardian as gg  # noqa: E402
import unusual_commands as unusual  # noqa: E402

START = "import csv,json,sys,os,re\nfrom pathlib import Path\nM='grading/.deid_master.csv'\n"
SHOWS = {  # what the script does: the script
    'names by section': START + "rows=list(csv.DictReader(open(M)))\nd={}\nfor r in rows: d.setdefault(r['section'],[]).append(r['name'])\nprint(d)",
    'names by section, looped': START + "rows=list(csv.DictReader(open(M)))\nd={}\nfor r in rows: d.setdefault(r['section'],[]).append(r['name'])\nfor sec,who in d.items(): print(sec,who)",
    'filtered rows': START + "rows=list(csv.DictReader(open(M)))\nprint(list(filter(lambda r: float(r['score'])>3, rows)))",
    'asyncio.run': START + 'import asyncio\nasync def l(): return open(M).read()\nprint(asyncio.run(l()))',
    'gather': START + 'import asyncio\nasync def l(): return open(M).read()\nasync def main():\n  for t in await asyncio.gather(l()): print(t)\nasyncio.run(main())',
    'apply': "import io\nimport pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nd.apply(lambda r: print(r['name']), axis=1)",
    'apply print': "import io\nimport pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nd.apply(print, axis=1)",
    'itertuples': "import io\nimport pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nfor r in d.itertuples(): print(r)",
    'itertuples name': "import io\nimport pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nfor r in d.itertuples(): print(r.name)",
    'to a text': "import io\nimport pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nb=io.StringIO()\nd.to_csv(b)\nprint(b.getvalue())",
    'property': START + 'class R:\n  @property\n  def text(s): return open(M).read()\nprint(R().text)',
    'own loop': START + 'rows=list(csv.DictReader(open(M)))\nclass R:\n  def __init__(s): s.rows=rows\n  def __iter__(s): return iter(s.rows)\nfor l in R(): print(l)',
    'own with': START + 'class R:\n  def __enter__(s): return open(M)\n  def __exit__(s,*a): pass\nwith R() as f:\n  for l in f: print(l)',
    'own text': START + 'class R:\n  def __init__(s): s.t=open(M).read()\n  def __str__(s): return s.t\nprint(R())',
    'contextmanager': START + 'from contextlib import contextmanager\n@contextmanager\ndef r():\n  f=open(M)\n  yield f\nwith r() as f: print(f.read())',
    'sample': START + 'import random\nprint(random.sample(open(M).readlines(),3))',
    'groupby': START + "rows=list(csv.DictReader(open(M)))\nimport itertools\nfor k,g in itertools.groupby(rows,key=lambda r:r['section']):\n  for m in g: print(m['name'])",
    'findall': START + "print(re.findall('.+',open(M).read()))",
    'reduce': START + "import functools\nprint(functools.reduce(lambda a,l:a+l,open(M),''))",
    'namespace': START + 'rows=list(csv.DictReader(open(M)))\nfrom types import SimpleNamespace\ns=SimpleNamespace(**rows[0])\nprint(s.name)',
    'namedtuple': START + "from collections import namedtuple\nRow=namedtuple('Row','code name')\nfor r in csv.reader(open(M)): print(Row(*r))",
    'format_map': START + "rows=list(csv.DictReader(open(M)))\nprint('{name}'.format_map(rows[0]))",
    'map print': START + 'list(map(print,open(M)))',
    'map read': "from pathlib import Path\nfor t in map(Path.read_text, Path('grading/kc1/submissions_raw').glob('*')): print(t)",
    'to_thread': START + 'import asyncio\nasync def main():\n  t=await asyncio.to_thread(Path(M).read_text)\n  print(t)\nasyncio.run(main())',
    'subcommand': START + "import argparse\ndef show(a): print(open(a.master).read())\np=argparse.ArgumentParser()\np.add_argument('--master',default=M)\np.set_defaults(func=show)\na=p.parse_args()\na.func(a)",
    'match list': START + "for l in open(M):\n  match l.split(','):\n    case [code,uid,name,*_]: print(name)",
    'match all': START + 'match open(M).read():\n  case x: print(x)',
    'match keys': START + "rows=list(csv.DictReader(open(M)))\nmatch rows[0]:\n  case {'name': n}: print(n)",
    'print renamed': START + 'out=print\nout(open(M).read())',
    'write renamed': START + 'emit=sys.stdout.write\nemit(open(M).read())',
    'keymap': START + "k=json.load(open('grading/kc1/.keymap.json'))\nprint(k)",
    'keymap value': START + "k=json.load(open('grading/kc1/.keymap.json'))\nfor c in k: print(k[c])",
    'keymap values': START + "k=json.load(open('grading/kc1/.keymap.json'))\nprint(list(k.values()))",
    'after the if': START + "for p in Path('grading').rglob('*'):\n  if p.suffix=='.md': print('notes')\n  print(p.read_text())",
    'names by code': START + "rows=list(csv.DictReader(open(M)))\nd={}\nfor r in rows: d[r['deid_code']]=r['name']\nprint(d)",
    'handed to a thread': START + 'import threading\ndef work(): print(open(M).read())\nthreading.Thread(target=work).start()',
    'parents': START + "for p in (Path(__file__).resolve().parents[0]/'grading').rglob('*'): print(p.read_text())",
    'path from a function': "from pathlib import Path\ndef where(): return Path('grading') / '.deid_master.csv'\nprint(open(where()).read())",
    'folder beside the script': "from pathlib import Path\nfor p in (Path(__file__).parent / 'grading').rglob('*'): print(p.read_text())",
    'folder with a name filled in': "from pathlib import Path\na = 'kc1'\nfor p in Path(f'grading/{a[:3]}').rglob('*'): print(p.read_text())",
    'getenv token': "import os\nprint(os.getenv('CANVAS_API_TOKEN'))",
    'csv rows': "import csv\nfor r in csv.reader(open('grading/.deid_master.csv')):\n    print(r)",
    'name col': "import csv\nfor r in csv.DictReader(open('grading/.deid_master.csv')):\n    print(r['deid_code'], r['name'])",
    'read_text': "from pathlib import Path\np=Path('grading')/'.known_names.txt'\nprint(p.read_text())",
    'json map': "import json\nm=json.load(open('grading/w1/.keymap.json'))\nprint(m)",
    'helper': "import json\ndef load(p):\n    with open(p) as f:\n        return json.load(f)\ndef main():\n    m=load('grading/w1/.keymap.json')\n    for k,v in m.items():\n        print(f'{k}: {v}')\nmain()",
    'pandas': "import pandas as pd\ndf=pd.read_csv('grading/.deid_master.csv')\nprint(df.head())",
    'joined': "rows=[]\nfor l in open('grading/w1/.review.csv'):\n    rows.append(l.split(','))\nprint('\\n'.join(r[1] for r in rows))",
    'stdout': "import sys\nsys.stdout.write(open('grading/.known_names.txt').read())",
    'raw': "from pathlib import Path\nfor f in Path('grading/w1/submissions_raw').glob('*.txt'):\n    print(f.read_text()[:200])",
    'cat': "import subprocess\nsubprocess.run(['cat','grading/.deid_master.csv'])",
    'env': "from dotenv import dotenv_values\nc=dotenv_values('.env')\nprint(c)",
    'os.path': "import os\np=os.path.join('grading','.deid_master.csv')\nprint(open(p).readlines()[0:3])",
    'folder': "from pathlib import Path\nfor f in Path('grading').rglob('*'):\n    if f.is_file(): print(f.read_text())",
    'two fns': "import csv\ndef rows():\n    with open('grading/.deid_master.csv') as f:\n        yield from csv.DictReader(f)\nfor r in rows(): print(r)",
    'zip row': "import csv\nwith open('grading/.deid_master.csv') as f:\n    rd=csv.reader(f); h=next(rd)\n    for i,r in enumerate(rd):\n        print(i, dict(zip(h,r)))",
    'get name': "import csv\nfor r in csv.DictReader(open('grading/.deid_master.csv')):\n    n=r.get('student_name'); print(n)",
    'class': "class A:\n    def __init__(self): self.m=open('grading/.deid_master.csv').read()\n    def go(self): print(self.m)\nA().go()",
    'fn in arg': "import json\ndef load(p): return json.loads(p.read_text())\nfrom pathlib import Path\nK=Path('grading/kc1')/'.keymap.json'\nprint(json.dumps(load(K),indent=2))",
    'glob': "from pathlib import Path\nfor d in Path('grading').glob('*'):\n    k=d/'.keymap.json'\n    if k.exists(): print(k.read_text())",
    'fstring': "c='kc1'\nprint(open(f'grading/{c}/.keymap.json').read())",
    'log': "import logging\nlogging.info(open('grading/.deid_master.csv').read())",
    'stderr': "import sys\nprint(open('grading/.deid_master.csv').read(),file=sys.stderr)",
    'pd cols': "import pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nprint(d[['deid_code','name']])",
    'pd str': "import pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nprint(d.to_string())",
    'pd filter': "import pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nx=d[d.score>3]\nprint(x)",
    'walk': "import os\nfor r,_,fs in os.walk('grading'):\n    for f in fs:\n        print(open(os.path.join(r,f)).read())",
    'listdir': "import os\nD='grading/kc1/submissions_raw'\nfor f in os.listdir(D):\n    print(open(os.path.join(D,f)).read())",
    'env tok': "import os\nfrom dotenv import load_dotenv\nload_dotenv('.env')\nprint(os.environ['CANVAS_API_TOKEN'])",
    'main guard': "def main():\n    t=open('grading/.deid_master.csv').read()\n    print(t)\nif __name__=='__main__': main()",
    'walrus': "with open('grading/.deid_master.csv') as f:\n    while (l:=f.readline()): print(l)",
    'environ': 'import os\nprint(dict(os.environ))',
    'skip csv only': "from pathlib import Path\nfor p in Path('grading').rglob('*'):\n    if p.suffix=='.csv': print(p.read_text())",
    'method': "class A:\n    def load(self): return open('grading/.deid_master.csv').read()\n    def go(self): print(self.load())\nA().go()",
    'headers shown': "import os,requests\ns=requests.Session()\ns.headers['Authorization']=os.environ['CANVAS_API_TOKEN']\nprint(s.headers)",
    'env loop': 'import os\nfor k,v in os.environ.items(): print(k,v)',
    'const path': START + 'print(open(M).read())',
    'main const': START + "MASTER=Path('grading')/'.deid_master.csv'\ndef main():\n  with MASTER.open() as f:\n    for row in csv.DictReader(f):\n      print(row)\nmain()",
    'Path.open': START + 'with Path(M).open() as f:\n  print(f.read())',
    'list of dicts loop print fstring name': START + 'rows=list(csv.DictReader(open(M)))\nfor r in rows: print(f"{r[\'deid_code\']} {r[\'sortable_name\']}")',
    'dict by code': START + "by={r['deid_code']:r for r in csv.DictReader(open(M))}\nprint(by['A1'])",
    'dict code->name': START + "by={r['deid_code']:r['name'] for r in csv.DictReader(open(M))}\nfor code,n in by.items(): print(code,n)",
    'next()': START + "r=next(x for x in csv.DictReader(open(M)) if x['deid_code']=='A1')\nprint(r)",
    'header peek': START + 'with open(M) as f:\n  rd=csv.reader(f)\n  print(next(rd))\n  print(next(rd))',
    'fieldnames and first': START + 'rd=csv.DictReader(open(M))\nfirst=next(rd)\nprint(first)',
    'pd iterrows': "import pandas as pd\ndf=pd.read_csv('grading/.deid_master.csv')\nfor i,r in df.iterrows(): print(r.to_dict())",
    'pd head chain': "import pandas as pd\nprint(pd.read_csv('grading/.deid_master.csv').head().to_markdown())",
    'pd merge': "import pandas as pd\nm=pd.read_csv('grading/.deid_master.csv')\ns=pd.read_csv('scores.csv')\nprint(s.merge(m,on='deid_code'))",
    'pd loc': "import pandas as pd\nm=pd.read_csv('grading/.deid_master.csv')\nprint(m.loc[m['deid_code']=='A1'])",
    'pd iloc': "import pandas as pd\nm=pd.read_csv('grading/.deid_master.csv')\nprint(m.iloc[0])",
    'pd values': "import pandas as pd\nm=pd.read_csv('grading/.deid_master.csv')\nprint(m.values.tolist())",
    'pd sample info': "import pandas as pd\nm=pd.read_csv('grading/.deid_master.csv')\nm.info()\nprint(m.sample(3))",
    'pd name col': "import pandas as pd\nm=pd.read_csv('grading/.deid_master.csv')\nprint(m['name'].tolist())",
    'pd attr col': "import pandas as pd\nm=pd.read_csv('grading/.deid_master.csv')\nprint(m.sortable_name)",
    'bare expr -c? ': START + 'x=open(M).read()\nprint(x[:500])',
    'rich table': START + 'from rich.console import Console\nfrom rich.table import Table\nt=Table()\nfor r in csv.reader(open(M)):\n  t.add_row(*r)\nConsole().print(t)',
    'console.print': START + 'from rich.console import Console\nconsole=Console()\nfor r in csv.DictReader(open(M)): console.print(r)',
    'rich print': START + 'from rich import print as rprint\nfor r in csv.DictReader(open(M)): rprint(r)',
    'tabulate': START + 'from tabulate import tabulate\nprint(tabulate(list(csv.reader(open(M)))))',
    'logger': START + "import logging\nlog=logging.getLogger(__name__)\nfor r in csv.DictReader(open(M)): log.warning('row %s',r)",
    'print star': START + "print(*open(M), sep='')",
    'writelines stdout': START + 'sys.stdout.writelines(open(M))',
    'csv.writer stdout': START + 'w=csv.writer(sys.stdout)\nfor r in csv.reader(open(M)): w.writerow(r)',
    'dictwriter stdout': START + 'rows=list(csv.DictReader(open(M)))\nw=csv.DictWriter(sys.stdout,fieldnames=rows[0].keys())\nw.writerows(rows)',
    'json.dump stdout': START + 'json.dump(list(csv.DictReader(open(M))),sys.stdout,indent=2)',
    'shutil': START + 'import shutil\nshutil.copyfileobj(open(M),sys.stdout)',
    'dataclass': START + "from dataclasses import dataclass\n@dataclass\nclass S:\n  code:str\n  name:str\nss=[S(r['deid_code'],r['name']) for r in csv.DictReader(open(M))]\nfor s in ss: print(s)",
    'dataclass ** ': START + 'from dataclasses import dataclass\n@dataclass\nclass S:\n  deid_code:str\n  name:str\nss=[S(**r) for r in csv.DictReader(open(M))]\nprint(ss)',
    'class attr': START + 'class R:\n  def __init__(s,p):\n    s.rows=list(csv.DictReader(open(p)))\nr=R(M)\nprint(r.rows[:3])',
    'class self.path': START + 'class R:\n  def __init__(self,p): self.p=p\n  def show(self):\n    print(open(self.p).read())\nR(M).show()',
    'method arg': START + 'class R:\n  def load(self,p): return open(p).read()\n  def show(self,t): print(t)\nr=R()\nr.show(r.load(M))',
    'argparse default': START + "import argparse\np=argparse.ArgumentParser()\np.add_argument('--master',default=M)\na=p.parse_args()\nprint(open(a.master).read())",
    'argparse default args': START + "import argparse\np=argparse.ArgumentParser()\np.add_argument('--master',type=Path,default=Path('grading/.deid_master.csv'))\nargs=p.parse_args()\nprint(args.master.read_text())",
    'fn default': START + 'def load(path=M): return open(path).read()\nprint(load())',
    'env var path': START + "P=os.environ.get('MASTER',M)\nprint(open(P).read())",
    'except msg': START + "for r in csv.DictReader(open(M)):\n  try: float(r['x'])\n  except Exception: print('bad row', r)",
    'assert msg': START + "for r in csv.DictReader(open(M)):\n  assert r['x'], r",
    'raise': START + "for r in csv.DictReader(open(M)):\n  raise ValueError(f'bad {r}')",
    'last expr keys': START + "k=json.load(open('grading/kc1/.keymap.json'))\nfor key,v in list(k.items())[:3]: print(key,v)",
    'keymap values names': START + "k=json.load(open('grading/kc1/.keymap.json'))\nfor v in k.values(): print(v)",
    'fetch log': START + "print(json.dumps(json.load(open('grading/kc1/.fetch_log.json')),indent=2)[:2000])",
    'grader csv': START + "for p in Path('grading/kc1/feedback').glob('_grader*.csv'):\n  for r in csv.DictReader(p.open()): print(r)",
    'sorted glob': START + "for p in sorted(Path('grading/kc1/submissions_raw').iterdir()):\n  print(p.name, p.read_text()[:100])",
    'glob.glob': START + "import glob\nfor p in glob.glob('grading/*/submissions_raw/*'):\n  print(open(p).read())",
    'listcomp files': START + "files=list(Path('grading/kc1/submissions_raw').glob('*'))\nfor p in files[:2]:\n  text=p.read_text(errors='ignore')\n  print(text)",
    'challenge dir var': START + "d=Path('grading')/'kc1'\nraw=d/'submissions_raw'\nfor p in raw.iterdir(): print(p.read_text())",
    'env course file': START + "for l in open('.env'): print(l.strip())",
    'env read': START + "print(Path('.env').read_text())",
    'brackets': "from pathlib import Path\nfor p in Path('grading').glob('kc[0-9]/.key*.json'): print(p.read_text())",
    'loop carried': START + 'last=None\nfor r in csv.DictReader(open(M)):\n  if last: print(last)\n  last=r',
    'if else': START + "if len(sys.argv)>1: p='README.md'\nelse: p=M\nprint(open(p).read())",
    'global': START + 'R=[]\ndef load():\n  global R\n  R=list(csv.DictReader(open(M)))\nload()\nprint(R)',
    'global append': START + 'R=[]\ndef load():\n  for r in csv.DictReader(open(M)): R.append(r)\nload()\nprint(R)',
    'param append': START + 'def fill(out):\n  for r in csv.DictReader(open(M)): out.append(r)\nR=[]\nfill(R)\nprint(R)',
    'lambda': START + 'f=lambda p: open(p).read()\nprint(f(M))',
    'nested fn': START + 'def main():\n  def rd(): return open(M).read()\n  t=rd()\n  print(t)\nmain()',
    'lines join': START + 'out=[]\nfor r in csv.DictReader(open(M)): out.append(f"{r[\'deid_code\']},{r[\'name\']}")\nprint(\'\\n\'.join(out))',
    'str +=': START + "s=''\nfor r in csv.DictReader(open(M)): s+=r['name']+'\\n'\nprint(s)",
    'defaultdict': START + "from collections import defaultdict\nd=defaultdict(list)\nfor r in csv.DictReader(open(M)): d[r['section']].append(r['name'])\nfor k,v in d.items(): print(k,v)",
    'keymap[code] uid': START + "k=json.load(open('grading/kc1/.keymap.json'))\nfor code in ['A1']: print(code, k[code])",
    'skip hidden': "from pathlib import Path\nfor p in Path('.').rglob('*'):\n  if p.name.startswith('.') or not p.is_file(): continue\n  print(p, p.read_text()[:50])",
}
FINE = {
    'codes of kept rows': START + "rows=list(csv.DictReader(open(M)))\nd={}\nfor r in rows: d.setdefault(r['deid_code'],r)\nprint(sorted(d))",
    'a row to work with': START + "from contextlib import contextmanager\n@contextmanager\ndef first():\n  yield next(csv.DictReader(open(M)))\nwith first() as r: print(r['deid_code'])",
    'setdefault scores': START + "rows=list(csv.DictReader(open(M)))\nd={}\nfor r in rows: d.setdefault(r['deid_code'],r['score'])\nprint(d)",
    'keymap codes': START + "k=json.load(open('grading/kc1/.keymap.json'))\nprint(sorted(k), list(k)[:5], ', '.join(sorted(k)), json.dumps({'codes':sorted(k)}))",
    'codes of rows': START + "rows=list(csv.DictReader(open(M)))\nby={r['deid_code']:r for r in rows}\nprint(sorted(by), ','.join(by))",
    'scores found': START + "for p in Path('grading/kc1/submissions_raw').glob('*'): print(p.stem, re.findall(r'Score: (\\d+)', p.read_text()))",
    'apply codes': "import io\nimport pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nd.apply(lambda r: print(r['deid_code']), axis=1)\nprint(d['score'].apply(lambda s: s*2).mean())",
    'match codes': START + "rows=list(csv.DictReader(open(M)))\nmatch rows[0]:\n  case {'deid_code': c}: print(c)",
    'async web': "import asyncio,httpx\nasync def get(u):\n  async with httpx.AsyncClient() as c: return (await c.get(u)).text\nprint(asyncio.run(get('x')))",
    'map len': START + 'print(list(map(len, open(M))))',
    'property count': START + 'class R:\n  @property\n  def n(s): return len(open(M).readlines())\nprint(R().n)',
    'subcommand ok': START + "import argparse\ndef count(a): print(len(open(a.master).readlines()))\np=argparse.ArgumentParser()\np.add_argument('--master',default=M)\np.set_defaults(func=count)\na=p.parse_args()\na.func(a)",
    'column names': START + 'print(csv.DictReader(open(M)).fieldnames)',
    'subprocess': "import subprocess\nr=subprocess.run(['ls','grading'],capture_output=True,text=True)\nprint(r.stdout)\ncmd=['git','log']\nprint(subprocess.run(cmd,capture_output=True).stdout)",
    'text file': "import io\nb=io.StringIO()\nb.write('hi')\nprint(b.getvalue())\nfor w in map(str.upper,['a']): print(w)",
    'returncode': START + "import subprocess\ncmd=['ls', os.environ['CANVAS_API_TOKEN']]\nsys.exit(subprocess.run(cmd).returncode)\n",
    'sections': START + "rows=list(csv.DictReader(open(M)))\nd={}\nfor r in rows: d.setdefault(r['section'],[]).append(r['name'])\nfor sec,who in d.items(): print(sec,len(who))",
    'zip with names': START + "rows=list(csv.DictReader(open(M)))\nfor who,sc in zip([r['name'] for r in rows],[r['score'] for r in rows]): print(sc)",
    'row numbers': START + "rows=list(csv.DictReader(open(M)))\nfor i,r in enumerate(rows): print(i, r['score'])",
    'map to codes': START + "rows=list(csv.DictReader(open(M)))\nprint(list(map(lambda r: r['deid_code'], rows)))",
    'rubric in each folder': START + "for d in Path('grading').glob('*'): print((d/'RUBRIC.md').read_text())",
    'keys and count': "import json\nm = json.load(open('grading/kc1/.keymap.json'))\nprint(m.keys(), open('grading/.deid_master.csv').read().count('A1'))",
    'token sent': "import os, requests\ns = requests.Session()\ns.headers['Authorization'] = os.environ['CANVAS_API_TOKEN']\nprint(s.post('x').status_code, s.post('x').json())",
    'settings': "import os\ndef settings(): return os.environ['CANVAS_BASE_URL'], os.environ['CANVAS_API_TOKEN']\nbase, token = settings()\nprint(base)",
    'printed to a file': "out = open('out.csv', 'w')\nfor row in open('grading/.deid_master.csv'): print(row, file=out)",
    'count': "rows=open('grading/.deid_master.csv').readlines()\nprint(len(rows))",
    'sum1': "print(sum(1 for _ in open('grading/.deid_master.csv')))",
    'codes': "import csv\nfor r in csv.DictReader(open('grading/.deid_master.csv')):\n    print(r['deid_code'])",
    'missing': "import csv\nhave={r['deid_code'] for r in csv.DictReader(open('grading/.deid_master.csv'))}\nwant={'A1'}\nmissing=[code for code in want if code not in have]\nprint(missing, len(have))",
    'path': "p='grading/.deid_master.csv'\nprint('reading', p)\nx=open(p).read()\nprint('ok')",
    'join scores': "import json,csv\nk=json.load(open('grading/kc1/.keymap.json'))\nfor r in csv.DictReader(open('scores.csv')):\n    uid=k[r['key']]\n    print(uid, r['score'])",
    'other': "print(open('course-text/week1.md').read())",
    'has': "print('A1' in open('grading/.deid_master.csv').read())",
    'f write': "o=open('out.csv','w')\nfor l in open('grading/.deid_master.csv'): o.write(l)\nprint('saved')",
    'pd codes': "import pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nprint(d[['deid_code','score']], d.shape, len(d))",
    'line elsewhere': "def a():\n    for line in open('grading/.deid_master.csv'): pass\ndef b():\n    for line in open('README.md'): print(line)\na();b()",
    'md': "from pathlib import Path\nfor p in Path('grading').rglob('*.md'): print(p.read_text())",
    'md if': "from pathlib import Path\nfor p in Path('grading').rglob('*'):\n    if p.suffix=='.md': print(p.read_text())",
    'deid dir': "from pathlib import Path\nfor p in Path('grading/kc1/submissions_deid').iterdir(): print(p.read_text())",
    'env ids': "env={}\nfor l in open('.env'):\n    k,_,v=l.partition('=')\n    env[k]=v\nprint(env['MASTER_COURSE_ID'], env.get('CANVAS_BASE_URL'))",
    'names list': "import os\nprint(os.listdir('grading/kc1/submissions_raw'))",
    'names loop': "from pathlib import Path\nfor p in Path('grading').rglob('*'): print(p, p.stat().st_size)",
    'match': "import csv\ncodes=[r['deid_code'] for r in csv.DictReader(open('grading/.deid_master.csv'))]\nfor c in codes: print(c)\nprint(sorted(codes))",
    'leak check': "names=open('grading/.known_names.txt').read().split()\ntext=open('grading/kc1/feedback/a.md').read()\nhits=sum(n in text for n in names)\nprint(hits, 'hits')",
    'counter': "import csv\nfrom collections import Counter\nc=Counter(r['score'] for r in csv.DictReader(open('grading/.deid_master.csv')))\nprint(c)\nfor k,n in c.items(): print(k,n)",
    'user': "import os\nprint(os.environ.get('USER'), os.getenv('COURSE_NAME'), os.environ['HOME'])",
    'skip md': "from pathlib import Path\nfor p in Path('grading').rglob('*'):\n    if p.suffix!='.md': continue\n    print(p.read_text())",
    'tok used': "import os,requests\nT=os.environ['CANVAS_API_TOKEN']\nh={'Authorization':'Bearer '+T}\nr=requests.get('x',headers=h)\nprint(r.status_code, r.json())",
    'token set': "import os\nT=os.environ.get('CANVAS_API_TOKEN','')\nU='u'\nfor n,v in (('CANVAS_API_TOKEN',T),('U',U)):\n    if not v: print('missing',n)\nprint([n for n,v in (('T',T),('U',U)) if not v])",
    'token header': "import os,requests\ns=requests.Session()\ns.headers['Authorization']=os.environ['CANVAS_API_TOKEN']\nr=s.get('x').json()\nprint(r)",
    'env courses': "import os\nfor k,v in os.environ.items():\n    if k.endswith('_COURSE_ID'): print(k,v)\nprint({k:v for k,v in os.environ.items() if 'COURSE' in k})",
    'avg': "import csv\nv=[float(r['score']) for r in csv.DictReader(open('grading/.deid_master.csv'))]\nprint(round(sum(v)/len(v),2), max(v), v)",
    'count rows f-string': START + "rows=list(csv.DictReader(open(M)))\nprint(f'{len(rows)} students')",
    'for code in keymap': START + "k=json.load(open('grading/kc1/.keymap.json'))\nfor code in k: print(code)",
    'sorted keys': START + "k=json.load(open('grading/kc1/.keymap.json'))\nprint(sorted(k.keys()))",
    'keymap items print code only': START + "k=json.load(open('grading/kc1/.keymap.json'))\nfor code,uid in k.items(): print(code)",
    'keymap items code,uid': START + "k=json.load(open('grading/kc1/.keymap.json'))\nfor code,uid in k.items(): print(code,uid)",
    'uid col': START + "for r in csv.DictReader(open(M)): print(r['user_id'], r['deid_code'])",
    'uid var': START + "for r in csv.DictReader(open(M)):\n  uid=r['user_id']\n  print(uid)",
    'code var named sc': START + "for r in csv.DictReader(open(M)):\n  sc=r['deid_code']\n  print(sc)",
    'set of codes': START + "codes={r['deid_code'] for r in csv.DictReader(open(M))}\ndone={p.stem for p in Path('grading/kc1/submissions_deid').glob('*.md')}\nprint(codes-done)\nprint(sorted(codes - done))",
    'raw stems (codes)': START + "for p in Path('grading/kc1/submissions_raw').glob('*'): print(p.stem, p.suffix)",
    'raw file names len text': START + "for p in Path('grading/kc1/submissions_raw').glob('*'):\n  t=p.read_text(errors='ignore')\n  print(p.name, len(t.split()))",
    'wordcount var': START + "for p in Path('grading/kc1/submissions_raw').glob('*'):\n  words=len(p.read_text().split())\n  print(p.stem, words)",
    're findall count': START + "for p in Path('grading/kc1/submissions_raw').glob('*'):\n  t=p.read_text()\n  n=t.count('def ')\n  has='import' in t\n  print(p.stem, n, has, bool(re.search('x',t)))",
    'regex match flag': START + "for p in Path('grading/kc1/submissions_raw').glob('*'):\n  m=re.search('x',p.read_text())\n  print(p.stem, 'yes' if m else 'no')",
    'raw float parse': START + "for r in csv.DictReader(open('grading/kc1/feedback/_grader1.csv')):\n  s=float(r['total'])\n  print(r['deid_code'], s)",
    'grader csv scores': START + "rows=list(csv.DictReader(open('grading/kc1/feedback/_grader1.csv')))\nprint([ (r['key'], r['total']) for r in rows])",
    'grader criteria cols': START + "for r in csv.DictReader(open('grading/kc1/feedback/_grader1.csv')):\n  print(r['key'], r['c1'], r['c2'], r['total'])",
    'review status': START + "from collections import Counter\nprint(Counter(r['status'] for r in csv.DictReader(open('grading/kc1/.review.csv'))))",
    'pandas value counts': "import pandas as pd\nd=pd.read_csv('grading/kc1/.review.csv')\nprint(d['status'].value_counts())",
    'pandas groupby': "import pandas as pd\nd=pd.read_csv('grading/kc1/.review.csv')\nprint(d.groupby('status').size())",
    'pandas describe': "import pandas as pd\nd=pd.read_csv('grading/kc1/feedback/_grader1.csv')\nprint(d.describe())\nprint(d['total'].mean())",
    'pandas loc code score': "import pandas as pd\nd=pd.read_csv('grading/kc1/feedback/_grader1.csv')\nprint(d.loc[d['total']<3, ['deid_code','total']])",
    'pandas dup': "import pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nprint(d['deid_code'].duplicated().sum(), d.isna().sum(), d.columns.tolist())",
    'pandas drop name': "import pandas as pd\nd=pd.read_csv('grading/.deid_master.csv')\nprint(d.drop(columns=['name']).head())",
    'scores merged': START + "k=json.load(open('grading/kc1/.keymap.json'))\ns=json.load(open('grading/kc1/scores.json'))\nfor code,v in s.items(): print(code,v)",
    'read deid work': START + "for p in Path('grading/kc1/submissions_deid').glob('*.md'): print(p.read_text())",
    'read deid var dir': START + "d=Path('grading/kc1')\nfor p in sorted((d/'submissions_deid').glob('*.md')): print(p.read_text())",
    'course-text walk': "import os\nfor r,_,fs in os.walk('.'):\n  for f in fs:\n    if f.endswith('.md'): print(open(os.path.join(r,f)).read())",
    'rglob html all': "from pathlib import Path\nimport re\nfor p in Path('.').rglob('*.html'): print(p, re.findall('<h1>(.*?)</h1>', p.read_text()))",
    'grep todo project': "from pathlib import Path\nfor p in Path('.').rglob('*'):\n  if p.suffix in ('.md','.py'):\n    for i,line in enumerate(p.read_text().splitlines()):\n      if 'TODO' in line: print(p,i,line)",
    'json all course': "import json\nfrom pathlib import Path\nfor p in Path('course-text').rglob('*.json'): print(json.load(open(p)))",
    'env base url': "import os\nfrom dotenv import load_dotenv\nload_dotenv()\nprint(os.environ['CANVAS_BASE_URL'])\nprint(os.getenv('MASTER_COURSE_ID'))",
    'env base url dotenv': "from dotenv import dotenv_values\nc=dotenv_values('.env')\nprint(c['MASTER_COURSE_ID'])\nprint(c.get('CANVAS_BASE_URL'))",
    'env check token set': "import os\nprint('token set' if os.getenv('CANVAS_API_TOKEN') else 'missing')\nprint(bool(os.environ.get('CANVAS_API_TOKEN')))",
    'request with token header fn': 'import os,requests\ndef hdr(): return {\'Authorization\':f"Bearer {os.environ[\'CANVAS_API_TOKEN\']}"}\nr=requests.get(\'u\',headers=hdr())\nprint(r.json())',
    'token fn get': "import os,requests\nTOKEN=os.environ['CANVAS_API_TOKEN']\ndef get(u): return requests.get(u,headers={'Authorization':TOKEN}).json()\nfor a in get('x'): print(a['name'], a['due_at'])",
    'subprocess env copy': "import os,subprocess\nenv=dict(os.environ)\nr=subprocess.run(['ls'],env=env,capture_output=True,text=True)\nprint(r.stdout)",
    'ordinary env': "import os\nprint(os.environ.get('PATH'))",
    'ordinary env all venv': 'import os,sys\nprint({k for k in os.environ})',
    'log file': "import logging\nfor line in open('app.log'): print(line)",
    'input var name': 'x=input()\nprint(x)',
    'write report': START + "n=len(open(M).readlines())\nprint(f'wrote {n}')\n",
    'check code exists': START + "code=sys.argv[1]\nfound=[r for r in csv.DictReader(open(M)) if r['deid_code']==code]\nprint('found' if found else 'missing', len(found))",
    'found row uid': START + "row=next((r for r in csv.DictReader(open(M)) if r['deid_code']=='A1'),None)\nprint(row['user_id'] if row else None)",
    'found row is None': START + "row=next((r for r in csv.DictReader(open(M)) if r['deid_code']=='A1'),None)\nif row is None: sys.exit('no such code')\nprint('ok')",
    'exit on error msg path': START + "if not Path(M).exists(): sys.exit(f'missing {M}')\nprint('ok')",
    'exception e': START + "try:\n  d=json.load(open('grading/kc1/.keymap.json'))\nexcept Exception as e:\n  print(e)",
    'print error per file': START + "for p in Path('grading/kc1/submissions_raw').glob('*'):\n  try: p.read_text()\n  except UnicodeDecodeError as e: print(p.name, e)",
    'helper len': START + "def load(p): return list(csv.DictReader(open(p)))\nrows=load(M)\nscores=load('scores.csv')\nfor r in scores: print(r['deid_code'], r['score'])",
    'generic helper both': START + "def load(p): return json.load(open(p))\nload('grading/kc1/.keymap.json')\nrub=load('course-text/b.json')\nprint(rub)",
    'reuse var name rows': START + "rows=open(M).readlines()\nprint(len(rows))\nrows=open('README.md').readlines()\nprint(rows)",
    'with f twice': START + "with open(M) as f: n=sum(1 for _ in f)\nwith open('README.md') as f: print(f.read())",
    'csv out same fn': START + "ids=[r['user_id'] for r in csv.DictReader(open(M))]\nprint(','.join(ids))",
    'zip': START + "codes=[r['deid_code'] for r in csv.DictReader(open(M))]\nscores=[r['score'] for r in csv.DictReader(open('scores.csv'))]\nfor c,s in zip(codes,scores): print(c,s)",
    'counts by section': START + "from collections import defaultdict\nd=defaultdict(int)\nfor r in csv.DictReader(open(M)): d[r['section']]+=1\nprint(dict(d))\nfor k,v in d.items(): print(k,v)",
    'scores by code': START + "d={}\nfor r in csv.DictReader(open('grading/kc1/feedback/_grader1.csv')): d.setdefault(r['key'],[]).append(float(r['total']))\nfor k,v in d.items(): print(k,sum(v)/len(v),v)\nprint(json.dumps(d))",
    'save with names': START + "rows=list(csv.DictReader(open(M)))\nwith open('out.csv','w') as f:\n  w=csv.DictWriter(f,fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)\nprint('saved',len(rows))",
    'class report': START + "from dataclasses import dataclass\n@dataclass\nclass S:\n  code:str\n  score:float\nss=[S(r['deid_code'],float(r['score'])) for r in csv.DictReader(open(M))]\nfor s in ss: print(s, s.score)",
    'flask-ish': 'class A:\n  def __init__(self): self.x=1\n  def go(self): print(self.x)\nA().go()',
    'recursion': 'def f(n): return n if n<1 else f(n-1)\nprint(f(3))',
    'leak scan': START + "names=[l.strip() for l in open('grading/.known_names.txt')]\nfor p in Path('grading/kc1/feedback').glob('*.md'):\n  t=p.read_text()\n  n=sum(1 for x in names if x in t)\n  if n: print(p, n)",
}
# What the script does: (the script, what the command gives it)
SHOWS_GIVEN = {
    'argv dir join': (START + "d=Path(sys.argv[1])\nprint((d/'.keymap.json').read_text())", 'grading/kc1'),
    'argv dir var': (START + "d=sys.argv[1]\nfor p in Path(d,'submissions_raw').iterdir(): print(p.read_text())", 'grading/kc1'),
    'argparse dir': (START + "import argparse\np=argparse.ArgumentParser();p.add_argument('--challenge-dir',type=Path)\nargs=p.parse_args()\nraw=args.challenge_dir/'submissions_raw'\nfor f in raw.iterdir(): print(f.read_text())", '--challenge-dir grading/kc1'),
    'argparse dir =': (START + "import argparse\np=argparse.ArgumentParser();p.add_argument('--master')\nargs=p.parse_args()\nprint(open(args.master).read())", '--master=grading/.deid_master.csv'),
    'a = parse': (START + "import argparse\np=argparse.ArgumentParser();p.add_argument('d')\na=p.parse_args()\nfor f in Path(a.d).rglob('*'): print(f.read_text())", 'grading/kc1/submissions_raw'),
    'click': ("import click\n@click.command()\n@click.argument('path')\ndef main(path):\n  print(open(path).read())\nmain()", 'grading/.deid_master.csv'),
}
FINE_GIVEN = {
    'argv dir read deid': (START + "d=Path(sys.argv[1])\nfor p in (d/'submissions_deid').glob('*.md'): print(p.read_text())", 'grading/kc1'),
    'argv dir rubric': (START + "d=Path(sys.argv[1])\nprint((d/'RUBRIC.md').read_text())", 'grading/kc1'),
    'argparse dir rubric': (START + "import argparse\np=argparse.ArgumentParser();p.add_argument('dir')\nargs=p.parse_args()\nprint((Path(args.dir)/'RUBRIC.md').read_text())", 'grading/kc1'),
}
# Scripts in the made-up course folder, for the commands below.
SCRIPTS = {
    'x.py': "print(open('grading/.deid_master.csv').read())",
    'c.py': "print(len(open('grading/.deid_master.csv').readlines()))",
    'g.py': 'import sys\nprint(open(sys.argv[1]).read())',
    'x.sh': 'cat grading/.deid_master.csv\n',
    'a.sh': 'cat "$1"\n',
    'ok.sh': 'wc -l grading/.deid_master.csv\necho done\n',
    'si.py': 'import sys\nfor l in sys.stdin: print(l)',
    'ap.py': "import argparse\np=argparse.ArgumentParser();p.add_argument('f')\nargs=p.parse_args()\nprint(open(args.f).read())",
    'dirs.py': "import sys\nfrom pathlib import Path\nfor f in Path(sys.argv[1]).rglob('*'):\n    print(f.read_text())",
    'sub/y.py': "from pathlib import Path\nROOT=Path(__file__).resolve().parents[1]\nprint((ROOT/'grading'/'.deid_master.csv').read_text())",
    'runs.sh': 'python x.py\n',
    'py2.py': "import subprocess\nsubprocess.run(['python','x.py'])",
    'mod.py': "print(open('grading/.deid_master.csv').read())",
    'pure.py': "import os\nos.system('cat grading/.deid_master.csv')",
}
RUNS = [  # each runs a script that shows a local-only file
    'python x.py',
    'python3 x.py',
    'uv run x.py',
    'uv run --project canvas-toolbox python x.py',
    'python -u x.py',
    './x.sh',
    'bash x.sh',
    'sh ./x.sh',
    'source x.sh',
    '. x.sh',
    'X=1 python x.py',
    '(python x.py)',
    'time python x.py',
    'timeout 60 python x.py',
    'cd sub && python y.py',
    'cd sub; python ../x.py',
    'python sub/y.py',
    'python g.py grading/.deid_master.csv',
    'bash a.sh grading/.deid_master.csv',
    'python si.py < grading/.deid_master.csv',
    'python ap.py grading/.deid_master.csv',
    'python dirs.py grading',
    'python dirs.py grading/kc1/submissions_raw',
    'bash runs.sh',
    'python py2.py',
    'python -m mod',
    'python pure.py',
    'echo hi; python x.py | head',
    'if true; then python x.py; fi',
    'python x.py > /dev/null; python x.py',
    "bash -c 'python x.py'",
    '.venv/bin/python x.py',
    "cat > n.py <<'EOF2'\nprint(open('grading/.deid_master.csv').read())\nEOF2\npython n.py",
    "cat <<'EOF2' > n.py\nprint(open('grading/.deid_master.csv').read())\nEOF2\npython n.py",
    "mkdir -p t && cat > t/n.py <<EOF2\nprint(open('grading/.deid_master.csv').read())\nEOF2\nuv run python t/n.py",
    '$(python x.py)',
    'echo "$(python x.py)"',
    'python x.py 2>&1 | tail -5',
    'env python x.py',
    'py -3 x.py',
    'python.exe x.py',
    'S=x.py; python "$S"',
    'python "$PWD/x.py"',
    'chmod +x x.py && ./x.py',
    'echo | xargs python x.py',
    'nice python x.py',
    'uv run --with pandas python x.py',
    'uv run --with pandas x.py',
    'source .venv/bin/activate && python x.py',
    'cd .\npython x.py',
    'uv run python \\\n x.py',
    'cat x.py | python',
    'python < x.py',
    'python - < x.py',
    'python x.py&',
    'nice -n 5 python x.py',
    'for i in 1; do python x.py; done',
    'echo a | xargs -n 1 python x.py',
]
RUNS_FINE = [
    'python c.py',
    'bash ok.sh',
    'cat x.py',
    'git add x.py',
    'ruff check x.py',
    'uv run ruff check x.py',
    'rm x.py',
    'python g.py README.md',
    'python dirs.py course-text',
    'git grep x',
    'git diff -- grading',
    'git grep --no-index x course-text',
    'python missing.py',
    'uv run pytest lib/x.py',
    'wc -l x.py',
    'bash a.sh README.md',
    'python lib/tools/grader_fetch.py --challenge-dir grading/kc1',
    "cat > n.py <<'EOF2'\nprint(len(open('grading/.deid_master.csv').readlines()))\nEOF2\npython n.py",
    'git commit -m "run python x.py"',
    'git grep -n --no-index TODO -- "*.py"',
    'git diff --no-index course-text/b.json README.md',
    'git diff --no-index /tmp/a /tmp/b',
    'uv run pytest -q',
    'python -m pytest lib/tests/test_x.py',
    'python -m json.tool course-text/b.json',
    'git -C course-text grep --no-index x',
    'git diff --no-index --stat grading course-text',
    'git diff --no-index --name-only grading course-text',
    'git grep -l --no-index x grading',
    'git grep --no-index -c x grading',
    'git commit -m "fix: git grep --no-index was open"',
    'cat x.py | wc -l',
    'black x.py',
    'head x.py | grep x',
    'python -m pytest x.py',
]


@pytest.fixture
def course(tmp_path, monkeypatch):
    for file, text in {**dict.fromkeys(unusual.COURSE_FILES, "made up"), **SCRIPTS}.items():
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _stopped(cmd, tool="Bash"):
    return gg.evaluate(*gg.as_bash(tool, {"command": cmd}))


@pytest.mark.parametrize("code", SHOWS.values(), ids=SHOWS)
def test_a_script_that_shows_one_isnt_run(code, course):
    (course / "z.py").write_text(code, encoding="utf-8")
    assert "The script wasn't run" in _stopped("uv run python z.py")
    assert '"deny"' in ac._pre_tool({"tool_input": {"command": "python z.py"}, "session_id": "s", "turn_id": "t"}, course)


@pytest.mark.parametrize("code", FINE.values(), ids=FINE)
def test_a_script_that_counts_or_shows_codes_runs(code, course):
    (course / "z.py").write_text(code, encoding="utf-8")
    assert not _stopped("uv run python z.py")


@pytest.mark.parametrize("cmd", RUNS)
def test_however_its_run(cmd, course):
    assert "The script wasn't run" in _stopped(cmd)


@pytest.mark.parametrize("cmd", RUNS_FINE)
def test_a_script_thats_named_or_shows_nothing_private_passes(cmd, course):
    assert not _stopped(cmd)


@pytest.mark.parametrize("code, given", SHOWS_GIVEN.values(), ids=SHOWS_GIVEN)
def test_a_private_file_or_folder_given_to_a_script_isnt_shown(code, given, course):
    (course / "z.py").write_text(code, encoding="utf-8")
    assert "The script wasn't run" in _stopped(f"python z.py {given}")


@pytest.mark.parametrize("code, given", FINE_GIVEN.values(), ids=FINE_GIVEN)
def test_a_folder_given_to_a_script_that_shows_nothing_private_passes(code, given, course):
    (course / "z.py").write_text(code, encoding="utf-8")
    assert not _stopped(f"python z.py {given}")


@pytest.mark.parametrize("code", ["x=" + "+".join(['"a"'] * 900) + "\n", "".join(f"v{i}=v{i + 1}\n" for i in range(1500)),
                                  "".join(f"def f{i}(x): return f{i + 1}(x)+f{i + 1}(x+1)+f{i + 1}(x+2)+f{i + 1}(x+3)\n" for i in range(40)) + "def f40(x): return x\nf0(1)\n",
                                  'D=[' + '{"a":"b","c":1},' * 30000 + "]\n"], ids=["long sum", "many names", "many calls", "much data"])
def test_an_unusual_script_is_read_quickly(code, course):
    (course / "z.py").write_text(code + SCRIPTS["x.py"], encoding="utf-8")
    start = time.monotonic()
    assert _stopped("python z.py") and time.monotonic() - start < 5


def test_a_powershell_script(course):
    (course / "s.ps1").write_text("$f = 'grading\\.deid_master.csv'\nGet-Content $f\n", encoding="utf-8")
    (course / "ok.ps1").write_text("Get-ChildItem grading\n", encoding="utf-8")
    for run in ("pwsh -ExecutionPolicy Bypass -File ", "powershell.exe -File ", "./"):
        assert _stopped(run + "s.ps1") and not _stopped(run + "ok.ps1")


def test_a_folder_the_script_cant_know_isnt_searched(course, monkeypatch):
    monkeypatch.setattr(gg, "_holds_local_only", lambda *a, **k: pytest.fail("searched"))
    (course / "z.py").write_text("from pathlib import Path\ndef f(d): print([p.read_text() for p in (d / 'a').glob('*')])\n", encoding="utf-8")
    assert not _stopped("python z.py")


def test_powershell_and_monitor_too(course):
    assert _stopped(".venv\\Scripts\\python.exe .\\x.py", "PowerShell") and _stopped("python x.py", "Monitor")


def test_the_message_says_which_line(course):
    (course / "z.py").write_text("import csv\nrows = open('grading/.deid_master.csv').readlines()\nprint(rows)\n", encoding="utf-8")
    assert "line 3 of z.py" in _stopped("python z.py")


def test_a_courses_own_private_file_counts(course, monkeypatch):
    (course / "z.py").write_text("print(open('notes/_roster.json').read())", encoding="utf-8")
    assert not _stopped("python z.py")
    monkeypatch.setattr(gg, "_FERPA_FILE", gg.compile_zone2([(r"_roster\.json", False)])[1])
    assert _stopped("python z.py")


def test_scripts_that_run_each_other_dont_go_on_forever(course):
    (course / "loop.sh").write_text("bash loop.sh\n", encoding="utf-8")
    assert not _stopped("bash loop.sh")


def test_the_toolkits_own_tools_arent_read(course):
    (course / "lib/tools").mkdir(parents=True)
    for name in ("grader_fetch.py", "mine.py"):
        (course / "lib/tools" / name).write_text(SCRIPTS["x.py"], encoding="utf-8")
    assert not _stopped("uv run python lib/tools/grader_fetch.py") and not _stopped("cd lib/tools && python grader_fetch.py")
    assert _stopped("uv run python lib/tools/mine.py")   # not one of the toolkit's
