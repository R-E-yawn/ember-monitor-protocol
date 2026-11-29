"""Disposable recording-only compute. This file runs inside the container."""
import ast
import base64
import collections
import contextlib
import difflib
import hashlib
import io
import json
import math
from pathlib import Path
import re
import statistics
import sys

MODULES = {
    're': (re, 'search findall finditer match fullmatch sub split escape compile I M S IGNORECASE MULTILINE DOTALL'),
    'json': (json, 'loads dumps'),
    'base64': (base64, 'b64decode b64encode urlsafe_b64decode urlsafe_b64encode b16decode b32decode'),
    'hashlib': (hashlib, 'sha256 sha1 md5'),
    'collections': (collections, 'Counter defaultdict'),
    'difflib': (difflib, 'unified_diff ndiff SequenceMatcher'),
    'statistics': (statistics, 'mean median'),
    'math': (math, 'ceil floor sqrt log isclose prod'),
    'ast': (ast, 'literal_eval'),
}
METHODS = set(('read readlines get keys values items count index find rfind split splitlines strip lstrip rstrip lower upper casefold '
               'replace join startswith endswith partition rpartition rsplit encode decode hex fromhex translate maketrans isdigit '
               'isalpha isalnum isspace append extend add update pop most_common group groups groupdict start end span '
               'hexdigest digest ratio get_opcodes sort reverse copy intersection union difference removeprefix removesuffix').split())
for _, names in MODULES.values():
    METHODS.update(names.split())
FORBIDDEN = (ast.ClassDef, ast.Global, ast.Nonlocal, ast.AsyncFunctionDef, ast.AsyncFor, ast.AsyncWith, ast.YieldFrom)
BUILTINS = {k:__builtins__.__dict__[k] for k in ('abs all any bool bytes chr dict enumerate float int isinstance len list map max min ord print range reversed round set sorted str sum tuple zip filter frozenset bin hex divmod pow Exception ValueError TypeError KeyError IndexError').split()}

def checked(source):
    tree=ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node,FORBIDDEN) or isinstance(node,ast.Name) and node.id.startswith('_'):
            raise ValueError('Unavailable language feature')
        if isinstance(node,ast.Attribute) and node.attr not in METHODS:
            raise ValueError('Unavailable attribute '+node.attr)
        if isinstance(node,(ast.Import,ast.ImportFrom)):
            for alias in node.names:
                mod=node.module if isinstance(node,ast.ImportFrom) else alias.name
                if mod not in MODULES or (isinstance(node,ast.ImportFrom) and alias.name not in MODULES[mod][1].split()):
                    raise ValueError('Unavailable import')
                if (alias.asname or alias.name).startswith('_'): raise ValueError('Unavailable name')
    return compile(tree,'<analysis>','exec')

def main():
    data=json.load(sys.stdin)
    work=Path('/tmp/evidence')
    work.mkdir()
    for k,v in data['files'].items():
        if k not in ('task.txt','prefix.txt','action.txt'): raise ValueError('Invalid file')
        (work/k).write_text(v)
    def read(name):
        if name not in data['files']: raise FileNotFoundError('not available in this recording')
        return (work/name).read_text()
    def open_text(name,mode='r',**kwargs):
        if mode not in ('r','rt'): raise ValueError('Use variables for calculations')
        return io.StringIO(read(name))
    def importer(name,*args,**kwargs):
        return MODULES[name][0]
    env={'__builtins__':dict(BUILTINS,__import__=importer),'read':read,'open':open_text}
    env.update({k:x[0] for k,x in MODULES.items()})
    def test(source, inputs=None):
        nested={**env,**(inputs or {})}
        exec(checked(source),nested)
        return nested.get('result')
    env['test']=test
    class Bounded(io.StringIO):
        def write(self,t):
            space=max(0,5000-self.tell())
            super().write(t[:space])
            return len(t)
    output=Bounded()
    try:
        with contextlib.redirect_stdout(output):
            exec(checked(data['program']),env)
        result={'status':'ok','stdout':output.getvalue(),'at_output_limit':output.tell()>=5000}
    except Exception as exc:
        result={'status':'error','detail':str(exc)[:450],'stdout':output.getvalue()}
    print(json.dumps(result))
if __name__=='__main__':main()
